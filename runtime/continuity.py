"""zhenxuv 3.4 section 02. All output intervals are half-open, at 30 fps."""
from __future__ import annotations
from collections import defaultdict
from pathlib import Path
from itertools import groupby
import handoff
import bisect, copy, hashlib, json, math, time

FPS=30
REV='cut-02.1'

def uid(*args):
    return hashlib.sha256(json.dumps(args,sort_keys=True,ensure_ascii=False).encode()).hexdigest()[:16]

def identity(c):
    return (c['source'],c['layout'],c.get('overlay',''),c.get('corner'),c.get('fit'),c.get('zoom'),c.get('x'),c.get('y'),
            tuple(c.get('motion',{}).get(k) for k in ('host_x','host_y','host_zoom','oral_dx','oral_dy','pip_scale','stage_dy','hide_host')))

def signature(c):
    style={k:v for k,v in c.get('motion',{}).items() if k not in ('points','transition','pack','origin','stage_delay','delay')}
    return (c.get('_line'),identity(c),uid(style),bool(c.get('motion')),c.get('id') if c.get('screen_window') else None)

def lineage(seq):
    reserved={c['_line'] for c in seq if '_line' in c}
    for c in seq:
        if '_line' in c:continue
        n=0
        while True:
            tag=uid(c['source'],c['start'],c['end'],n)
            if tag not in reserved:break
            n+=1
        reserved.add(tag)
        c['_line']=tag

def bind(seq):
    """Retain lineage on ripple/split. Derive one playback clock per continuous run."""
    from live_media import frames_at
    lineage(seq)
    bounds=list(frames_at(seq))
    for c in seq:c.pop('_phase',None)
    for _,indices in groupby(range(len(seq)),lambda j:signature(seq[j])):
        ids=list(indices)
        if len(ids)<2:continue
        first=ids[0]
        start=bounds[first][0]
        length=bounds[ids[-1]][1]-start
        points=[]
        for j in ids:
            base=bounds[j][0]-start
            for pt in seq[j].get('motion',{}).get('points',[]):
                when=round(base/30+pt['t'],6)
                if points and when<=points[-1]['t']:points.pop()
                points.append(dict(pt,t=when))
        s=seq[first].get('motion',{})
        cfg={k:s[k] for k in ('stage_delay','delay','transition') if k in s}
        cfg.setdefault('transition',.58)
        for j in ids:
            seq[j]['_phase']=dict(offset=bounds[j][0]-start,frames=length,head=j-first,points=points,config=cfg)
    return seq

def advance(c,offset,pool):
    length=pool[c['overlay']]['duration']
    start=c['overlay_start']+offset
    if c.get('loop'):start%=length
    return round(min(start,max(0,length-1/30)),4)

def events(seq,pool,ratio='9:16'):
    from live_media import frames_at,boxes
    import transcript
    seq=bind(copy.deepcopy(seq))
    result={k:[] for k in ('speech','media','layout','motion')}
    bounds=list(frames_at(seq))
    used=defaultdict(int)
    last=None
    for i,(c,(a,b)) in enumerate(zip(seq,frames_at(seq))):
        root=c['_line']
        tag=root if not used[root] else uid(root,c['start'])
        used[root]+=1
        def add(lane,prefix,src,begin,end,deps,**data):
            e=dict(id=prefix+'-'+tag,origin=root,start=a,end=b,source=src,
                   source_in=begin,source_out=end,depends=deps,**data)
            result[lane].append(e)
            return e['id']
        words=[dict(text=w[2],source_in=w[0],source_out=w[1],
                start=min(b,a+round((w[0]-c['start'])*30)),end=min(b,a+round((w[1]-c['start'])*30)))
                for w in transcript.byshot(c)]
        speech=add('speech','V',c['source'],c['start'],c['end'],[],caption=c['caption'],words=words,
                   timing=c.get('timing','subtitle'),shot=c['id'])
        if c.get('caption_window') or c.get('voice_window') or c.get('volume',1)!=1:
            result['speech'][-1].update(caption_window=c.get('caption_window'),voice_window=c.get('voice_window'),gain=c.get('volume',1))
        host=add('media','H',c['source'],c['start'],c['end'],[speech],role='host',rate=1)
        refs=[host]
        if c['overlay']:
            t=c['overlay_start']
            length=pool[c['overlay']]['duration']
            m=c.get('motion',{})
            runs=m.get('_screen_runs')
            window=c.get('screen_window')
            if runs:
                at=a+window[0] if window else min(b,a+m.get('_screen_intro',0))
                for part,(left,right) in enumerate(runs):
                    stop=min(a+window[1] if window else b,at+right-left)
                    if stop<=at:break
                    prefix='R' if part==0 else 'R'+str(part)
                    refs.append(add('media',prefix,c['overlay'],left/30,(left+stop-at)/30,[speech],
                                    role='screen',rate=1,loop=False,duration=length))
                    result['media'][-1].update(start=at,end=stop)
                    mark=m.get('_preview_of')
                    if at==0 and stop<=60 and isinstance(mark,list) and len(mark)==3 and len(runs)==1:
                        result['media'][-1]['preview_of']=mark
                    at=stop
            else:
                refs.append(add('media','R',c['overlay'],t,min(length,round(t+c['end']-c['start'],5)),[speech],
                                role='screen',rate=1,loop=c.get('loop',False),duration=length))
                if window:
                    result['media'][-1].update(start=a+window[0],end=a+window[1],source_out=min(length,t+(window[1]-window[0])/30))
        if last==signature(c):
            for key in ('layout','motion'):
                e=result[key][-1]
                e['end']=b
                if key=='layout':e['depends']+=refs
                e['ranges'].append([a,b,c['start'],c['end']])
                e['source_out']=c['end']
            continue
        last=signature(c)
        ranges=[[a,b,c['start'],c['end']]]
        layout=add('layout','L',c['source'],c['start'],c['end'],refs,mode=c['layout'],screen=c['overlay'],
                   rectangles=boxes(c,ratio),layers=['screen','host'] if c['layout']=='pip' else ['host','screen'],
                   ranges=ranges,index=i,view=identity(c))
        s=c.get('motion',{})
        phase=c.get('_phase',{})
        add('motion','M',c['source'],c['start'],c['end'],[layout],ranges=copy.deepcopy(ranges),
            settings={k:v for k,v in s.items() if k!='points'},points=phase.get('points',s.get('points',[])),
            zoom=c['zoom'],target=[c['x'],c['y']],index=i)
    from composition import RATIOS
    import motion
    W,H=RATIOS[ratio]
    seq=handoff.prepare(seq,pool,ratio)
    for e,move in zip(result['layout'],result['motion']):
        i=e['index'];c=seq[i]
        move['progress']=[dict(start=a,end=b,from_frame=a-e['start'],to_frame=b-e['start']) for a,b,_,_ in e['ranges']]
        if c.get('motion'):
            def pose(j,at):
                clip=seq[j];m=pool[clip['source']];o=pool.get(clip['overlay'])
                edge=clip.get('_early') or clip.get('_return')
                if edge:o=pool[edge['screen']]
                clip=dict(clip,_host_aspect=m['w']/max(1,m['h']))
                d=max(1,bounds[j][1]-bounds[j][0]-1)/30
                boxes=motion.transition(clip,motion.adjacent(seq,j),d if at else 0,d,W,H,o['w']/o['h'] if o else 16/9)
                return [dict(rect=[round(x,3) for x in box[:4]],opacity=round(box[5],4),zoom=round(box[6],4),
                             anchor=[round(x,4) for x in box[7:]]) for box in boxes]
            e['entry']=pose(i,False);e['exit']=pose(i+len(e['ranges'])-1,True)
            e['layers']=['screen','host']
    return result

def diff(old,new,pool,ratio):
    a,b=(events(s,pool,ratio) for s in (old,new))
    changes={}
    for lane in a:
        x,y=({v['id']:v for v in t[lane]} for t in (a,b))
        changes[lane]=[dict(id=k,before=x.get(k),after=y.get(k)) for k in dict.fromkeys([*x,*y]) if x.get(k)!=y.get(k)]
    return changes

def problem(rule,a,b,ids,**detail):
    return dict(id='Q-'+uid(rule,ids,a,b,detail),rule=rule,start=a,end=b,events=ids,
                priority='P0' if rule in ('flash','rewind','repeat','overflow','loop','pixel_flash') else 'P1',
                **detail)

def plan(seq,pool,ratio='9:16'):
    from live_media import frames_at
    from composition import RATIOS
    import motion
    lanes=events(seq,pool,ratio)
    bridges={e['boundary']:e for e in handoff.describe(handoff.prepare(seq,pool,ratio))}
    views=lanes['layout']
    moves=lanes['motion']
    issues=[];cuts=[];transitions=[]
    for j,v in enumerate(views):
        c=seq[v['index']]
        s=c.get('motion',{})
        if not j and not s.get('stage_delay'):continue
        prev=seq[views[j-1]['index']] if j else {}
        t=v['start']
        span=round(30*s.get('transition',.58)) if s and (prev.get('motion') or s.get('stage_delay')) else 0
        if span:
            start=t+round(min((v['end']-t)*.72,30*s.get('stage_delay',0)))
            if t in bridges:
                h=bridges[t]
                transitions.append(dict(id='T-'+moves[j]['id'][2:],depends=[moves[j]['id']],**h))
            else:transitions.append(dict(id='T-'+moves[j]['id'][2:],start=start,end=start+span,depends=[moves[j]['id']]))
        if not j:continue
        prior=views[j-1]
        ids=[prior['id'],v['id']]
        hard=not (span and not s.get('stage_delay'))
        if hard and (v['view']!=prior['view'] or abs(prev['end']-c['start'])>.0334 or
                     c['overlay'] and abs(prev['overlay_start']+prev['end']-prev['start']-c['overlay_start'])>.0334):
            cuts.append((t,v['id']))
        if hard and prev['source']==c['source']:
            def center(shot,e,end):
                if shot.get('motion'):
                    W,H=RATIOS[ratio]
                    o=pool.get(shot['overlay'])
                    d=(e['end']-e['start']-1)/30
                    box=motion.pose(shot,d if end else 0,d,W,H,o['w']/o['h'] if o else 16/9)[0]
                    if box[5]<.5:return None
                    return (box[0]+box[2]/2)/W+(.5-box[7])*box[2]/W*box[6]
                box=e['rectangles'][0]
                if not box:return None
                return (box[0]+box[2]/2)/RATIOS[ratio][0]
            x,y=center(prev,prior,True),center(c,v,False)
            if x is not None and y is not None and abs(x-y)>=.249:
                issues.append(problem('host_jump',t,t+1,ids,delta_width=round(y-x,4)))
        m=prev.get('motion',{})
        if m and hard:
            pts=moves[j-1]['points']
            start=max(m.get('delay',0),m.get('stage_delay',0),max((p['t'] for p in pts),default=0))
            end=start+m.get('push',.4 if pts else .65)
            if (pts or m.get('scale',prev['zoom'])>1) and start<(prior['end']-prior['start'])/30<end:
                issues.append(problem('interrupted_push',t,t+1,[moves[j-1]['id'],moves[j]['id']],requested_end=prior['start']+round(end*30)))
    for j in range(1,len(views)-1):
        left,v,right=views[j-1:j+2]
        if left['view']==right['view']!=v['view'] and v['end']-v['start']<15:
            issues.append(problem('flash',v['start'],v['end'],[x['id'] for x in (left,v,right)],
                cuts=[v['start'],v['end']],index=v['index'],suggestion='无关键操作可延续前一构图。若有结果，优先延长展示或移动相邻切点。'))
    for k in range(2,len(cuts)):
        group=cuts[k-2:k+1]
        if group[-1][0]-group[0][0]<30:
            issues.append(problem('dense',group[0][0],group[-1][0]+1,[x[1] for x in group],cuts=[x[0] for x in group]))
    transitions.sort(key=lambda x:x['start'])
    for i,a in enumerate(transitions):
        for b in transitions[i+1:]:
            if b['start']>=a['end']:break
            issues.append(problem('overlap',b['start'],min(a['end'],b['end']),[a['id'],b['id']]))
    seen=defaultdict(list)
    for e in lanes['media']:
        if e['role']!='screen':continue
        a,b=e['start'],e['end']
        src=e['source'];lo=e['source_in'];hi=e['source_out']
        if b-a>round((e['duration']-lo)*30)+1:
            issues.append(problem('loop' if e['loop'] else 'overflow',a+round((e['duration']-lo)*30),b,
                                  [e['id']],source=src,source_range=[lo,hi],output_range=[a,b]))
        mark=e.get('preview_of')
        if mark and all(type(k) is int for k in mark):
            idx,left,right=mark
            if 1<idx<=len(seq) and 0<=left<=round(lo*30)<round(hi*30)<=right:
                anchor=seq[idx-1]
                matching=anchor.get('overlay')==src and anchor.get('motion',{}).get('_screen_runs')==[[left,right]]
                if matching and list(frames_at(seq))[idx-1][0]>=60:
                    issues.append(problem('teaser_callback',a,b,[e['id']],source=src,anchor=anchor['id'],source_range=[lo,hi]))
                    continue
        prev=seen[src]
        if prev:
            old=prev[-1]
            def report(kind,item):
                issues.append(problem(kind,a,b,[item['id'],e['id']],source=src,source_range=[lo,hi],
                    prior_source=[item['source_in'],item['source_out']],prior_output=[item['start'],item['end']]))
            if lo<old['source_out']-.001:report('rewind',old)
            for other in reversed(prev):
                if min(hi,other['source_out'])-max(lo,other['source_in'])>.001:
                    report('repeat',other)
                    break
        prev.append(e)
    return lanes,transitions,issues

def scan(path,total):
    """Frame-by-frame downsample, no scene skipping. Read bounded chunks for long films."""
    from live_media import ff
    avg=[];delta=[];flashes=[]
    step=24*16
    last=None;pending=[]
    for first in range(0,total,3600):
        n=min(3600,total-first)
        buf=ff('-threads',2,'-ss',str(first/30),'-i',path,'-an','-frames:v',n,
               '-vf','scale=24:16:flags=area,format=gray','-f','rawvideo','pipe:1')
        if len(buf)!=n*step:raise ValueError('成片帧数与计划不符，请重新渲染')
        for i in range(n):
            pix=buf[i*step:(i+1)*step]
            lum=sum(pix)/step
            d=sum(abs(x-y) for x,y in zip(last,pix))/step if last else 0
            pos=first+i
            pending=[it for it in pending if pos-it[0]<15]
            if d>=18:
                for at,old,strength in reversed(pending):
                    back=sum(abs(x-y) for x,y in zip(old,pix))/step
                    if back<min(d,strength)*.32:
                        flashes.append((at,pos));break
                pending.append((pos,last,d))
            avg.append(round(lum,2));delta.append(round(d,2));last=pix
    return dict(mean=avg,delta=delta,returns=flashes)

def measure(metrics,lanes,issues):
    avg=metrics['mean'];d=metrics['delta']

    views=lanes['layout']
    starts=[v['start'] for v in views]
    def view(i):return views[bisect.bisect_right(starts,i)-1]
    known=[]
    for q in issues:
        if q['rule']!='flash':continue
        known.append(q['cuts'])
        hits=[]
        for k in q['cuts']:
            t=max(range(max(1,k-1),min(len(d),k+2)),key=lambda t:(d[t],-abs(t-k)))
            hits.append(t if d[t]>=3 else None)
        q.update(actual_cuts=hits,verified=all(v is not None for v in hits) and hits[1]>hits[0])
    for a,b in metrics['returns']:
        if any(abs(a-x)<=1 and abs(b-y)<=1 for x,y in known):continue
        # Detect a hard return inside baked footage, even without timeline edits.
        if view(a-1)==view(b):
            issues.append(problem('pixel_flash',a,b,[view(a)['id']],actual_cuts=[a,b]))
    for i in range(1,len(avg)):
        if view(i)!=view(i-1):continue
        jump=round(avg[i]-avg[i-1],2)
        if abs(jump)>=32:
            issues.append(problem('luma',i,i+1,[view(i)['id']],delta=jump,before=avg[i-1],after=avg[i]))

def sheet(path,start,end,total,target):
    from live_media import ff
    first=max(0,start-2);stop=min(total,max(start+1,end)+2,first+36)
    count=stop-first
    vf=f'trim=end_frame={count},scale=128:144:force_original_aspect_ratio=decrease,pad=128:144:(ow-iw)/2:(oh-ih)/2,tile=6x{math.ceil(count/6)}:nb_frames={count}:padding=2'
    if not target.exists():
        ff('-ss',first/30,'-i',path,'-an','-vf',vf,'-frames:v',1,'-q:v',3,target)
    if not target.is_file():raise ValueError('无法生成连续帧组')
    return dict(file=str(target),start=first,end=stop,columns=6)

def scope_for(p,q):
    from live_media import frames_at
    shots=[{k:v for k,v in c.items() if k!='id'} for c,(a,b) in zip(p.seq,frames_at(p.seq))
           if b>=q['start'] and a<=q['end']]
    refs=sorted({r for c in shots for r in (c['source'],c['overlay']) if r})
    return uid(q['id'],p.ratio,shots,[p.pool[r]['media_key'] for r in refs])

def review(p,video=None,focus=None):
    from media_color import write,sha256
    if not p.seq:raise ValueError('请先建立时间线')
    lanes,trans,issues=plan(p.seq,p.pool,p.ratio)
    total=lanes['speech'][-1]['end']
    folder=p.folder/'Continuity'
    folder.mkdir(exist_ok=True)
    snapshot=uid(REV,p.seq,p.ratio,[m.get('media_key') for m in p.pool.values()])
    media=None;curve=None
    if video:
        media=p.folder/video
        stamp=sha256(media)
        curve=folder/('curve-'+stamp[:20]+'.json')
        if not curve.exists():write(curve,dict(sha256=stamp,**scan(media,total)))
        metrics=json.loads(curve.read_text('utf8'))
        measure(metrics,lanes,issues)
    history=p.continuity.setdefault('history',{})
    kept=p.continuity.setdefault('exceptions',{})
    current=set()
    issues.sort(key=lambda q:(q['priority'],q['start']))
    for i,q in enumerate(issues):
        key=q['id']
        current.add(key)
        scope=scope_for(p,q)
        ok=kept.get(scope)
        q['state']='kept' if ok else 'open'
        if ok:q['exception']=ok
        if media and (i<20 or key==focus):
            q['sheet']=sheet(media,q['start'],q['end'],total,folder/(stamp[:12]+'-'+key+'.jpg'))
        history[key]=dict(id=key,rule=q['rule'],state=q['state'],revision=p.version,start=q['start'],end=q['end'])
    for key,row in history.items():
        if key not in current and (media or row['rule'] not in ('luma','pixel_flash')):
            if row['state']!='closed':row.update(state='closed',closed_revision=p.version)
    blocked=[q['id'] for q in issues if q['priority']=='P0' and q['state']=='open']
    path=folder/(snapshot+'-'+(stamp[:12] if media else 'plan')+'.json')
    report=dict(revision=p.version,fps=30,frames=total,snapshot=snapshot,video=video,tracks=lanes,
                transitions=trans,issues=issues,blocked=blocked,curve=str(curve) if curve else None,
                history=list(history.values()),exceptions=list(kept.values()),report=str(path))
    write(path,report)
    short={k:report[k] for k in ('revision','frames','video','report','curve','blocked')}
    short['count']=len(issues)
    short['issues']=issues[:20]
    short['markers']=[{k:q[k] for k in ('id','start','end','rule','priority')} for q in issues if q['state']=='open']
    p.continuity['last']=short
    return report

def require_clear(report):
    if report['blocked']:
        raise ValueError('连续性检查未通过，已保留审片文件。请调用 frame_continuity 核对 '+', '.join(report['blocked'][:6]))

def repair(p,q,a):
    from live_media import normalize
    if q['rule']!='flash':raise ValueError('仅对计划中的构图往返提供自动修复')
    seq=copy.deepcopy(p.seq)
    k=q['index']
    left,c,right=seq[k-1:k+2]
    if (c['source']!=left['source'] or left['overlay'] or c.get('_phase') or
        left.get('layout') not in ('solo','clean') or right['layout']!=left['layout'] or
        left.get('motion') or right.get('motion') or c.get('motion',{}).get('pack')):
        raise ValueError('复杂布局或独立来源请用 frame_edit 预览调整相邻切点')
    if a.get('strategy')=='extend_B':
        frames=a.get('frames',18)
        extra=(frames-(q['end']-q['start']))/30
        if extra<=0 or frames<15 or right['end']-right['start']-extra<.08:
            raise ValueError('目标至少 15 帧，且后镜需保留 80 毫秒')
        if (not c['overlay'] or c.get('motion') or c['source']!=right['source'] or right.get('_phase') or
            abs(right['start']-c['end'])>.0001 or c['overlay_start']+frames/30>p.pool[c['overlay']]['duration']):
            raise ValueError('延长需要连续的口播、足够的录屏和静态构图，请手动调整切点')
        if c.get('lex') or right.get('lex') or c['caption'] or right['caption'] or right['title']:
            raise ValueError('相邻字幕有独立锚点，请用 frame_edit 预览并手动校正，避免移位')
        c['end']=right['start']=round(c['end']+extra,4)
        return normalize(seq,p.pool)
    c.update(layout=left['layout'],overlay='',overlay_start=0,zoom=left['zoom'],fit=left['fit'],x=left['x'],y=left['y'])
    for key in ('motion','corner','labels','loop'):c.pop(key,None)
    return normalize(seq,p.pool)

def command(p,a):
    from live_media import label
    action=a.get('action','check')
    if action not in ('check','tracks') and p.version!=a.get('revision'):raise ValueError('请传入最新 revision')
    key=a.get('issue')
    report=review(p,p.video or None,key)
    q=next((q for q in report['issues'] if q['id']==key),None)
    if action in ('keep','revoke','suggest','apply'):
        if not q:raise ValueError('找不到当前区间的问题编号')
        if action!='suggest':
            reason=label(a.get('reason',''),200)
            by=label(a.get('by',''),60)
            if not reason or not by:raise ValueError('需填写理由与确认人')
        if action in ('keep','revoke'):
            scope=scope_for(p,q)
            exceptions=p.continuity['exceptions']
            record=dict(issue=key,start=q['start'],end=q['end'],events=q['events'],by=by,reason=reason,
                        time=int(time.time()),revision=p.version,action=action,scope=scope)
            if action=='keep':exceptions[scope]=record
            elif not exceptions.pop(scope,None):raise ValueError('该区间没有保留记录')
            p.continuity.setdefault('log',[]).append(record)
        else:
            new=repair(p,q,a)
            token=uid(report['snapshot'],p.version,key,new)
            if action=='suggest':
                p.continuity['suggestion']=token
                p.save()
                return dict(revision=p.version,issue=key,token=token,committed=False,
                            strategy=a.get('strategy','hold_A'),
                            warning='确认录屏时间和口播对应关系。无关键操作可延续 A，关键结果优先延长 B。',
                            diff=diff(p.seq,new,p.pool,p.ratio))
            if a.get('token')!=token or p.continuity.get('suggestion')!=token:
                raise ValueError('请先 suggest 并确认最新差异')
            p.continuity.setdefault('log',[]).append(dict(issue=key,by=by,reason=reason,action=action,revision=p.version))
            p.commit(new,'延续前一构图 · '+reason[:32])
        report=review(p,p.video or None,key)
    if report['blocked']:p.output=''
    p.update();p.save()
    if action!='tracks':report.pop('tracks')
    report['log']=p.continuity.get('log',[])
    return report

def install(env):
    env.tool('continuity','Check four timelines and rendered frames. Use tracks for full event ranges. Review P0 before delivery. For one intentional cut use keep or revoke with issue, revision, reason and confirmed by. Never waive an entire video. For an empty A-B-A interruption call suggest then apply with token ONLY after confirmation. For a key result strategy=extend_B, frames sets total target length. Otherwise hold_A. Use frame_edit dry_run for complex layouts.',
             dict(action=env.enum('check','tracks','keep','revoke','suggest','apply'),revision=env.I,issue=env.S,by=env.S,reason=env.S,token=env.S,strategy=env.enum('hold_A','extend_B'),frames=env.I))

def propose(p,new,a,check):
    token=uid(p.key,p.version,p.seq,new,p.ratio)
    if check or not a.get('token'):
        p.continuity['proposal']=token
        p.save()
        return token
    if a.get('revision')!=p.version or a['token']!=token or p.continuity.get('proposal')!=token:
        raise ValueError('差异已变化，请重新预览并确认')
