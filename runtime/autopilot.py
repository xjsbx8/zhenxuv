"""M06. Build a speech-led cut, inspect the encoded proof, retry only bad inserts."""
import base64
import copy
import re
import json
import tempfile
from pathlib import Path

import continuity
import director
import editorial
import meaning
import media_color
import motion
import auto_privacy
import live_media as lm
from live_media import digest, ff, frames_at, verified

GUIDE = """For autonomous narrated edits use frame_direct(smart=true, timed narration, screens if relevant), then frame_autopilot with brief, revision and action=proof. Pass observations only from inspected strips. If a short cue lacks text or appears to be filler, action=listen returns candidate audio in order. Use confirmed_fillers only for isolated fillers you heard. No automatic approval. Read all findings, inspect proof frames and resolve blockers before frame_decide. Use action=audit on an existing render."""
NAMES = {'intent':'讲述目标','negative':'说明限制','action':'演示操作','result':'验证结果',
         'context':'口播说明'}
REPAIRABLE = {'blank_insert','wait_insert','late_insert','flash_insert'}


def install(env):
    params = env.tools['frame_apply']['inputSchema']['properties']
    env.tool('autopilot', GUIDE + ' Default plan previews without editing. When replacing an existing timeline preview the diff first, then submit token after confirmation. repair defaults to true and permits one presenter fallback pass. audit does not edit the timeline. Only when requested, use privacy_check for local encoded OCR (checks only, never applies masks).',
             dict(action=env.enum('plan','proof','audit','listen'), revision=env.I, brief=env.S,
                  confirmed_fillers=dict(env.array_of(env.S),description='Only isolated, listened-to filler cue IDs from listen, never missing speech.'),
                  observations=params['observations'], voice=params['voice'], token=env.S,
                  repair=env.B, privacy_check=env.array_of(env.enum(*auto_privacy.TYPES))), ['revision'])


def guard_sources(p,b):
    for ref,key in b['direction']['keys'].items():
        if ref not in p.pool or key!=p.pool[ref]['media_key']:
            raise ValueError('取证后素材或打码版本变化，请重新取证')
    for req in b.get('privacy',[]):
        ref=req['source']
        m=p.pool[ref]
        mask=m.get('masked') or {}
        coverage=mask.get('coverage',{})
        expected=req.get('coverage',{})
        if (not mask.get('zones') or not expected or not coverage.get('protected_frames') or
                any(coverage.get(k)!=expected.get(k) for k in ('first','last','protected_frames','tracked_frames')) or
                media_color.sha256(verified(m))!=m['sha256']):
            raise ValueError(ref+' 打码记录或文件不匹配，停止出片，请重新核对')


def build(p,b,a):
    if b['revision']!=p.version or 'direction' not in b:
        raise ValueError('请用当前工程重新执行 frame_direct，开启 smart=true')
    if not p.pool[b['main']]['w'] or not p.pool[b['main']]['audio']:
        raise ValueError('自主模式需要带声音的口播视频，纯音频请使用 frame_apply 配图')
    if not any(u['text'].strip() for u in b['cues']):
        raise ValueError('缺少带时间的口播，请提供 lines、SRT 或转写')
    guard_sources(p,b)
    shots=[]
    omitted=[]
    fillers=set(a.get('confirmed_fillers',[]))
    if fillers-{u['id'] for u in b['cues']}:raise ValueError('未知口播片段')
    last=0
    for u in b['cues']:
        if u.get('source',b['main'])!=b['main'] or u['start']<last-.001:
            raise ValueError('主讲人或口播时间顺序不明确，请核对文稿')
        last=u['end']
        if u['id'] in fillers:
            if not filler_candidate(u):raise ValueError('只允许移除已听过的独立短语气词')
            omitted.append(dict(cue=u['id'],why='已试听确认独立语气词'))
            continue
        phase=u.get('meaning',{}).get('phase') or meaning.parse(u['text'])['phase']
        role={'action':'action','result':'result','intent':'scene','negative':'pain'}.get(phase)
        if not role:
            role=director.flow.infer('',u)
        beat=NAMES.get(phase,'口播说明')
        shot=dict(cue=u['id'],role=role,beat=beat,why='按原话顺序保留，依据操作证据选择展示画面',
                  intensity={'pain':3,'action':4,'result':5,'close':2}.get(role,2))
        if phase in ('negative','intent') or not u['text'].strip():
            shot['role']='pain' if phase=='negative' else 'scene'
            shot.update(layout='solo',why='保留讲述者，不提前展示操作或成功结果')
        shots.append(shot)
    plan=dict(brief=b['brief'],revision=p.version,concept=b['goal'][:190],
              shots=shots,omit=omitted,delivery='proof',observations=a.get('observations',[]),
              _autopilot=dict(repair=a.get('repair',True),privacy_check=a.get('privacy_check',[]),passes=[]))
    if 'voice' in a:plan['voice']=a['voice']
    return plan


def annotate(board,b,seq,config):
    """Save a human-readable, frame-addressed decision list on the director board."""
    cues={u['id']:u for u in b['cues']}
    trace=[]
    for row,c,(lo,hi) in zip(board['shots'],seq,frames_at(seq)):
        u=cues[row['cue']]
        phase=(u.get('meaning') or meaning.parse(u['text']))['phase']
        d=row.get('direction',{})
        reason=d.get('reason') or row['why']
        if c['overlay']:
            row['beat']='展示结果' if phase=='result' else '展示操作'
        elif phase in ('action','result'):
            row['beat']='口播 · 待核对画面'
        row['why']=reason
        trace.append(dict(cue=row['cue'],shot=c['id'],start=lo,end=hi,phase=phase,
                          layout=c['layout'],screen=c['overlay'],event=d.get('output_time'),
                          basis=d.get('basis',d.get('kind')),reason=reason))
    board['origin']='autopilot'
    board['story']['autopilot']=dict(decisions=trace,passes=config['passes'],privacy_check=config['privacy_check'])


def streak(values,count):
    """Return the first sustained run, in half-open frame coordinates."""
    start=None
    for i,yes in enumerate(values):
        if yes and start is None:start=i
        if not yes and start is not None:
            if i-start>=count:return start,i
            start=None
    if start is not None and len(values)-start>=count:return start,len(values)


def picture_checks(path,seq,bounds,pool,stream,add):
    # Read the actual composite, including the screen inside the presenter layout.
    # Chunked decode keeps RAM bounded. Skip the animated entry and rounded edges.
    W,H=stream['width'],stream['height']
    w,h=(96,160) if W<H else (160,96)
    stride=w*h
    total=bounds[-1][1]
    whole=bytearray(total)
    empty=bytearray(total)
    rois={}
    for i,c in enumerate(seq):
        ref=c.get('overlay')
        m=c.get('motion',{})
        if not ref or c['layout']!='pip' or not m.get('speaker_top') or m.get('hide_host'):continue
        aspect=pool[ref]['w']/pool[ref]['h']
        if H/W<=1.55 or aspect<1.45:continue
        x,y,bw,bh,*_=motion.layout(c,W,H,aspect)[1]
        left,right=round((x+.035*bw)*w/W),round((x+.965*bw)*w/W)
        top,bottom=round((y+.045*bh)*h/H),round((y+.955*bh)*h/H)
        if right-left<20 or bottom-top<8:continue
        settled=round(30*(m.get('stage_delay',0)+m.get('transition',.58)))+2
        rois[i]=(settled,[r*w+left for r in range(top,bottom)],right-left)
    idx=0
    for first in range(0,total,900):
        n=min(total-first,900)
        buf=ff('-threads',2,'-ss',first/30,'-i',path,'-an','-frames:v',n,
               '-vf',f'scale={w}:{h}:flags=area,format=gray','-threads',1,'-f','rawvideo','pipe:1')
        if len(buf)!=n*stride:raise ValueError('审片文件帧数不完整，请检查渲染')
        for j in range(n):
            pos=first+j
            while pos>=bounds[idx][1]:idx+=1
            frame=buf[j*stride:(j+1)*stride]
            whole[pos]=max(frame)<17 or min(frame)>241
            if idx not in rois:continue
            settle,rows,width=rois[idx]
            if pos-bounds[idx][0]<settle or bounds[idx][1]-pos<=3:continue
            roi=b''.join(frame[r:r+width] for r in rows)
            # A nearly uniform white / black panel. Do not infer a freeze from static UI.
            a,z=min(roi),max(roi)
            empty[pos]=(z-a<12 and (a>230 or z<24))
    for i,(lo,hi) in enumerate(bounds):
        for samples,rule,label,limit in [(whole,'blank_frame','成片持续近黑或近白',10),
                        (empty,'blank_insert','合成画面中的录屏持续空白',12)]:
            run=streak(samples[lo:hi],limit)
            if run:add(i,rule,label,'P0',lo+run[0],lo+run[1])
    return len(rois)


def audio_checks(path,stream,video,bounds,seq,add):
    if not stream:
        add(0,'missing_sound','成片缺少音轨','P0')
        return {}
    delta=float(stream.get('start_time',0))-float(video.get('start_time',0))
    length=float(stream.get('duration',0))
    if abs(delta)>.1 or (length and abs(length-bounds[-1][1]/30)>.14):
        add(0,'audio_clock','成片音视频起点或长度不一致','P0')
    # 300 mono samples per frame. Flag long silent speech, never delete pauses.
    samples=0
    quiet=bytearray()
    for first in range(0,bounds[-1][1],3600):
        n=min(3600,bounds[-1][1]-first)
        pcm=ff('-threads',1,'-ss',first/30,'-i',path,'-t',n/30,'-vn','-ar',9000,'-ac',1,'-f','s16le','pipe:1')
        pcm=memoryview(pcm).cast('h')
        samples+=len(pcm)
        for f in range(n):
            block=pcm[f*300:f*300+300]
            quiet.append(not block or (max(block)<110 and min(block)>-110))
    if not samples or all(quiet):add(0,'silent_master','成片未检测到有效声音','P0')
    else:
        for i,(lo,hi) in enumerate(bounds):
            if not seq[i]['caption']:continue
            run=streak(quiet[lo:hi],30)
            if run:add(i,'speech_gap','有字幕的镜头中出现长静音，核对原话和停顿','P1',lo+run[0],lo+run[1])
    return dict(start_delta=round(delta,4),seconds=round(samples/9000,4),quiet_frames=sum(quiet))


def mapped_gaps(c,lo,hi,gaps):
    m=c.get('motion',{})
    start=round(c['overlay_start']*30)
    spans=m.get('_screen_runs') or [(start,start+hi-lo)]
    at=lo+m.get('_screen_intro',0)
    visible=lo+round(m.get('stage_delay',0)*30)
    for first,last in spans:
        for gap in gaps:
            a=max(visible,at,at+gap['first']-first)
            b=min(hi,at+last-first,at+gap['last']-first)
            if b-a>=6:yield a,b
        at+=last-first


def privacy_pixels(path,bounds,kinds,add):
    """Local proof OCR. Do not store recognized text or unmasked review stills."""
    if not kinds:return 0
    total=bounds[-1][1]
    seen=set()
    checked=0
    idx=0
    for first in range(0,total,900):
        end=min(first+900,total)
        frames=set(range(first,end,15))
        frames.update(n for a,z in bounds for n in (a,z-1) if first<=n<end)
        frames=sorted(frames)
        with tempfile.TemporaryDirectory(dir=path.parent) as td:
            expr='+'.join(f'eq(n,{n-first})' for n in frames)
            ff('-threads',2,'-ss',first/30,'-i',path,'-an','-vf',f"select='{expr}'",
               '-fps_mode','vfr','-frames:v',len(frames),'-q:v',2,Path(td)/'%06d.jpg')
            if len(list(Path(td).glob('*.jpg')))!=len(frames):raise ValueError('隐私复查抽帧不完整')
            import host
            lines=lm.cmd([host.ocr_helper()],cwd=td,timeout=900).decode('utf-8-sig')
            rows={}
            for line in lines.splitlines():
                row=json.loads(line)
                rows.setdefault(row['i'],[]).append(row)
            for j,n in enumerate(frames,1):
                while n>=bounds[idx][1]:idx+=1
                for kind,_ in auto_privacy.classify(rows.get(j,[]),kinds,[],None):
                    if (idx,kind) in seen:continue
                    seen.add((idx,kind))
                    hard=kind in ('phone','email','aliyun')
                    add(idx,'privacy_visible','成片疑似仍显示敏感信息，核对 '+kind,
                        'P0' if hard else 'P1',n,min(bounds[idx][1],n+15))
            checked+=len(frames)
    return checked


def inspect(p,board=None,b=None,privacy_check=()):
    if not p.video or not p.seq:raise ValueError('请先生成当前版本的审片文件')
    path=p.folder/p.video
    stamp=media_color.sha256(path)
    _,video,sound=media_color.read_streams(path)
    if not video:raise ValueError('缺少视频流')
    seq=p.seq
    bounds=list(frames_at(seq))
    issues=[]
    def add(i,rule,reason,priority='P1',start=None,end=None):
        lo,hi=bounds[i]
        issues.append(dict(id='M%03d'%(len(issues)+1),rule=rule,reason=reason,priority=priority,
                           shot=seq[i]['id'],index=i,start=lo if start is None else start,
                           end=hi if end is None else end))
    if b:guard_sources(p,b)
    scans={x['source']:x['scan'] for x in (b or {}).get('step_scans',[])}
    config=(board or {}).get('story',{}).get('autopilot') or {}
    details=config.get('decisions',[])
    last={}
    for i,(c,(lo,hi)) in enumerate(zip(seq,bounds)):
        src=c['source']
        if c['start']<last.get(src,0)-.035:
            add(i,'out_of_order','口播倒序或重复，核对前后句','P0')
        last[src]=c['end']
        if not c['caption'].strip():add(i,'untimed','没有对应字幕，请核对是否为未转写口播')
        if c.get('timing')=='word' and any(
                t<c['start']-.01<z-.02 or t+.02<c['end']+.01<z for t,z,_ in c.get('lex',[])):
            add(i,'split_word','原话切点落在词内，请核对语音','P0')
        ref=c['overlay']
        if not ref:
            if details and details[i]['phase'] in ('action','result'):
                add(i,'unproven','已保留口播，仍缺少唯一匹配的操作或结果画面')
            continue
        if details:
            d=details[i]
            if d['phase'] in ('negative','intent'):
                add(i,'contradiction','否定或意图句展示了操作画面，核对语义')
            if d['event'] is not None:
                event=round(d['event']*30)
                if not lo<=event<hi or hi-event<5:
                    add(i,'late_insert','操作出现后可见时间不足 5 帧','P0')
        for a,z in mapped_gaps(c,lo,hi,scans.get(ref,{}).get('gaps',[])):
            add(i,'wait_insert','可见录屏仍包含加载或空白片段','P0',a,z)
            break
    cont=continuity.review(p,p.video)
    for q in cont['issues']:
        if q['state']=='open' and q['rule']=='flash' and seq[q['index']]['overlay']:
            add(q['index'],'flash_insert','录屏构图短暂闪回','P0')
    content=editorial.review(p)
    count=picture_checks(path,seq,bounds,p.pool,video,add)
    audio=audio_checks(path,sound,video,bounds,seq,add)
    privacy=[]
    kinds=set(privacy_check)|set(config.get('privacy_check',[]))
    required={q['source'] for q in (b or {}).get('privacy',[])}
    for ref in sorted({r for c in seq for r in (c['source'],c['overlay']) if r}):
        m=p.pool[ref]
        mask=m.get('masked') or {}
        if mask or ref in required:
            kinds.update(mask.get('policy',{}).get('types',[]))
            privacy.append(dict(source=ref,tracked=bool(mask.get('coverage')),zones=len(mask.get('zones',[])),
                                required=ref in required,visual_review=True))
            i=next(j for j,c in enumerate(seq) if ref in (c['source'],c['overlay']))
            add(i,'mask_review','请逐段查看 '+ref+' 的遮挡范围和页面切换，元数据无法证明没有漏码')
    # An app label can remain visible when only the contact list was requested.
    # Do not treat a chat title or message as a leak in that mode.
    sampled=privacy_pixels(path,bounds,kinds-{'contacts'},add)
    if stamp!=media_color.sha256(path):raise ValueError('检查过程中成片已变化，请重新审片')
    hard=[q['id'] for q in issues if q['priority']=='P0']
    report=dict(revision=p.version,render=p.video,sha256=stamp,frames=bounds[-1][1],fps=30,
                pip_checked=count,audio=audio,privacy=privacy,privacy_samples=sampled,
                privacy_types=sorted(kinds),issues=issues,blocking=hard,
                editorial_blocked=content['blocked'],continuity_blocked=cont['blocked'],
                pending=len(hard)+content['blocked']+len(cont['blocked']),
                other_markers=p.editorial['markers']+p.continuity['last']['markers'],
                status='needs_visual_review',passes=((board or {}).get('story',{}).get('autopilot') or {}).get('passes',[]))
    report['status']='blocked' if report['pending'] else 'needs_visual_review'
    file=p.folder/('M06-'+str(p.version)+'-'+stamp[:16]+'-'+digest(report)[:8]+'.json')
    report['report']=str(file)
    director.flow.persist(file,report)
    return report


def markers(p):
    board=director.current(p) or {}
    review=board.get('review') or {}
    if review.get('state')!='pending':return []
    return review.get('checks',{}).get('autopilot',{}).get('issues',[])


def retry(env,p,board,b,plan,result,history,report):
    cfg=plan['_autopilot']
    if not cfg['repair'] or cfg['passes']:return
    bad={q['index'] for q in report['issues'] if q['rule'] in REPAIRABLE}
    bad={i for i in bad if p.seq[i]['overlay'] and p.pool[p.seq[i]['source']]['w']
         and board['shots'][i].get('direction',{}).get('kind') in ('insert','step')}
    if not bad:return
    revised=copy.deepcopy(plan)
    revised['revision']=p.version
    shots={s['cue']:s for s in revised['shots']}
    for i in sorted(bad):
        cue=board['shots'][i]['cue']
        shots[cue].update(layout='solo',why='录屏检查未通过，保留同期人声和人物画面，待补证据')
    info=dict(revision=p.version,shots=[p.seq[i]['id'] for i in sorted(bad)],
              report=report['report'],original_speed=result['speed'],
              reasons=[q['rule'] for q in report['issues'] if q['index'] in bad])
    revised['_autopilot']['passes'].append(info)
    seq,_=director.compile_plan(p,b,revised,'')
    seq=motion.resolve(seq,p.pool,p.folder/'cache')
    # Do not allow a changed source choice to cascade to later steps.
    if len(seq)!=len(p.seq):return
    for i,(old,new) in enumerate(zip(p.seq,seq)):
        if any(old.get(k)!=new.get(k) for k in ('source','start','end','caption','lex','volume','voice','music')):return
        if i not in bad:
            def stable(c):
                x=copy.deepcopy(c)
                for k in ('transition','screen_tail','stage_delay'):x.get('motion',{}).pop(k,None)
                return x
            if stable(old)!=stable(new):return
        elif new['overlay']:return
    env.event('自动局部返修','、'.join(info['shots'])+' · 保留原话并复查合成画面')
    history=history+[dict(decision='auto_repair',revision=p.version,note='，'.join(info['reasons']))]
    return director.apply(env,revised,history=history)


def filler_candidate(u):
    return u['end']-u['start']<=1.2 and bool(re.fullmatch(r'(?:[嗯呃额唔]+[，。…]*)?',u['text'].strip()))


def listen(p,b):
    if p.version!=b['revision'] or 'direction' not in b:raise ValueError('请重新取证')
    guard_sources(p,b)
    samples=[u for u in b['cues'] if filler_candidate(u)][:12]
    items=[director.txt(dict(revision=p.version,brief=b['brief'],candidates=[
        {k:u[k] for k in ('id','start','end')} for u in samples],
        next='Listen in order. Pass only confirmed isolated filler IDs to confirmed_fillers. Keep all uncertain or spoken words.'))]
    for u in samples:
        m=p.pool[u.get('source',b['main'])]
        data=ff('-ss',u['start'],'-i',verified(m),'-t',u['end']-u['start'],'-vn',
                '-ar',16000,'-ac',1,'-c:a','pcm_s16le','-f','wav','pipe:1')
        items.append(dict(type='audio',mimeType='audio/wav',data=base64.b64encode(data).decode('ascii')))
    return dict(content=items)


def command(env,p,a):
    if a['revision']!=p.version:raise ValueError('工程已变化，请重新读取当前版本')
    action=a.get('action','plan')
    if action=='audit':
        board=director.current(p)
        b=director.load(p,board['brief']) if board and board.get('origin')=='autopilot' else None
        review=(board or {}).get('review',{})
        previous=review.get('checks',{}).get('autopilot',{})
        kinds=set(a.get('privacy_check',[]))|set(previous.get('privacy_types',[]))
        report=inspect(p,board,b,kinds)
        if report['blocking']:p.output=''
        if previous and previous.get('sha256')==report['sha256']:
            review['checks']['autopilot']=report
            if report['blocking']:
                review.update(state='pending')
                review.pop('receipt',None)
        p.update();p.save()
        return report
    if not a.get('brief'):raise ValueError('请先用 frame_direct 取得 brief')
    b=director.load(p,a['brief'])
    if action=='listen':return listen(p,b)
    import director_access
    director_access.require(p,b)
    plan=build(p,b,a)
    seq,board=director.compile_plan(p,b,plan,'')
    if p.seq:
        seq=motion.resolve(seq,p.pool,p.folder/'cache')
    changed=bool(p.seq and seq!=p.seq)
    token=continuity.propose(p,seq,a,action=='plan') if changed else None
    if action=='plan' or token:
        return dict(status='confirm_changes' if token else 'planned',committed=False,
                    brief=b['brief'],revision=p.version,token=token,
                    decisions=board['story']['autopilot']['decisions'],
                    timeline=seq,story=board['story'],omitted=board['omit'],listen=[u['id'] for u in b['cues'] if filler_candidate(u)],
                    diff=continuity.diff(p.seq,seq,p.pool,p.ratio) if changed else None)
    env.event('自主编导完成',f'{len(seq)} 镜 · 按原话顺序保留口播')
    return director.apply(env,plan)


