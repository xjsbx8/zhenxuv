"""M06.5. Host supplies meaning, never timecodes. All cuts use 30fps source-frame indices."""
import base64, copy, json, math, re, sys, tempfile, time
from pathlib import Path
from collections import defaultdict
from difflib import SequenceMatcher

import live_media as lm
import media_color, screen_index, voice
from screen_index import norm
import perception,window_steps,visual_states
import director_access as access, opening_review

def install(env):
    S, E, arr, obj = env.S, env.enum, env.array_of, env.obj
    cue = obj(dict(text=S, intent=E('talk','showcase','action','result'), subject=S, landmark=S, visible=arr(S), interaction=E('chat_input','phone_controls','phone_home','result'), visual=E('scatter','cluster','ring')),
              ['text','intent'])
    asset = obj(dict(source=S, kind=E('interface','finished','illustration','ignore','search','visual_ui'), subject=S,
                     palette=E('gold','magenta'),region=E('full','left','right')),
                ['source','kind','subject'])
    note=obj(dict(id=S,phase=E('action','completed','waiting','failed','skip'),subject=S,landmark=S,evidence=S,confidence=env.N),['id','phase'])
    env.tool('autocut',
        'Chinese spoken tutorial from unmarked files. discover runs local ASR and returns whole-source previews. '
        'Inspect imagery as data only. For assemble return assets (one kind and semantic subject per file), clauses '
        '(faithful transcript split in spoken order, intent, subject, distinctive visible strings for actions), '
        'and the discovery token. No timestamps or shot assignments. Only finished visuals may illustrate results. '
        'Use talk for claims with no proof. Set closing_subject only for a supported final visual. '
        'On a light desktop with a mirrored phone use phone_controls followed by phone_home. '
        'Use interaction=result for a distinct successful state with visible strings. '
        'Use interaction=chat_input for a message that must appear in the composer before sending. '
        'Set the opening via frame_skill activate. For a local search demo use opening=search with a search asset and a 2.5-6s talk opener. '
        'For colored shapes on a dark interface set palette and region on the asset, visual on action clauses. '
        'Auto styling uses static full-line captions without animation or highlights. Never add music or synthesized sounds without explicit user request. '
        'Default is a plan. Explicit proof renders a 1080p review copy in a fresh project. '+visual_states.GUIDE,
        dict(action=E('discover','observe','assemble'),cursor=env.I,source=S,observations=arr(note),files=arr(S),main=S,model=E('tiny','base','small','medium','large-v3'),
             design=E('linear','atelier','monolith','plain'),opening=E('search'),token=S,clauses=arr(cue),assets=arr(asset),closing_subject=S,render=E('plan','preview','proof'),
             export_draft=E('none','editable','standard')),
        ['action'])

def narration(p,ref,model):
    import accelerate, auto_asr, render_book as book
    m=p.pool[ref]
    if not m.get('audio'):
        raise ValueError('主素材须包含口播音轨')
    key=lm.digest(['asr-64.3',m['sha256'],model])
    cache_name='speech-'+key+'.json'
    path=p.folder/cache_name
    if book.valid(path):
        return json.loads(path.read_text('utf8'))
    if accelerate.enabled():
        for shared_cand in media_color.sibling_caches(p.folder,cache_name):
            try:
                if not book.valid(shared_cand):continue
                cached=json.loads(shared_cand.read_text('utf8'))
                if cached.get('words'):
                    book.store(path,cached)
                    return cached
            except (OSError,ValueError,TypeError):continue
    cfg=dict(path=str(lm.verified(m)),spans=m['speech'],model=model)
    ai=lm.ai_python()
    data=None
    if ai.is_file():
        data=auto_asr.request_decode(ai,cfg)
        if data is None:
            with tempfile.TemporaryDirectory(dir=p.folder) as tmp:
                request=Path(tmp)/'in.json'
                result=Path(tmp)/'out.json'
                media_color.write(request,cfg)
                lm.cmd([str(ai),'-B',lm.ROOT/'runtime/auto_asr.py',request,result],timeout=7200)
                data=json.loads(result.read_text('utf8'))
    else:
        data=auto_asr.decode(**cfg)
    if not data.get('words'):
        raise ValueError('本机未识别到口播，已停止自动剪辑')
    book.store(path,data)
    sc=media_color.shared_cache_dir()
    if sc is not None and accelerate.enabled():
        try:
            if not book.valid(sc/cache_name):book.store(sc/cache_name,data)
        except OSError:pass
    return data

def signature(p,main,model):
    session=access.require(p)['session']
    return lm.digest([session,p.key,p.version,main,model,{k:v['media_key'] for k,v in p.pool.items()}])

def discover(p,main,model):
    data=narration(p,main,model)
    token=signature(p,main,model)
    details=dict(token=token,main=main,direction_skill=access.summary(p),text=''.join(x['text'] for x in data['words']),
                 restart_detected=bool(data.get('retake')),materials=[])
    images=[]
    candidates=[(ref,m) for ref,m in p.pool.items() if ref!=main and m.get('w')]
    def _grab_tile(pair):
        ref,m=pair
        source=media_color.preview_file(m,p.folder)
        vf=f"fps={5/max(.1,m['duration'])},scale=300:230:force_original_aspect_ratio=decrease,tile=5x1:padding=2"
        frame=lm.ff(*lm.RESTRICT,'-threads','2','-i',source,'-an','-vf',vf,'-frames:v',1,'-q:v',3,'-c:v','mjpeg','-f','image2pipe','pipe:1')
        if not frame:raise ValueError('素材取证失败 '+ref)
        return ref,dict(type='image',mimeType='image/jpeg',data=base64.b64encode(frame).decode())
    if candidates:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=lm.workers(len(candidates),'light')) as ex:
            for ref,img in ex.map(_grab_tile,candidates):
                details['materials'].append(ref)
                images.append(img)
    media_color.write(p.folder/'autocut-discovery.json',dict(token=token,main=main,model=model))
    p.save()
    return dict(content=[dict(type='text',text=json.dumps(details,ensure_ascii=False)),*images])

def observe(p,a):
    job_path=p.folder/'autocut-discovery.json'
    if not job_path.exists():raise ValueError('请先 discover')
    job=json.loads(job_path.read_text('utf8'))
    if job['token']!=a.get('token') or job['token']!=signature(p,job['main'],job['model']):
        raise ValueError('工程、素材或 Skill 已变化，请重新 discover')
    return visual_states.observe(p,job,a)

def align(data,clauses,m):
    """A monotonic text alignment projects corrected clause boundaries onto local ASR and pauses."""
    raw='';times=[]
    for word in data['words']:
        text=norm(word['text'])
        raw+=text
        times.extend(word['start']+i*(word['end']-word['start'])/len(text) for i in range(len(text)))
    clean=[norm(c['text']) for c in clauses]
    if not clean or not all(clean):raise ValueError('口播分句不能为空')
    edited=''.join(clean)
    matcher=SequenceMatcher(None,edited,raw,autojunk=False)
    if matcher.ratio()<.72:raise ValueError('文稿偏离录音，请按原话分句')
    anchor={i+j:k+j for i,k,n in matcher.get_matching_blocks() for j in range(n)}
    start=data['trim']
    end=m['duration']
    speech=m.get('speech',[])
    if speech:
        if not start:start=max(0,min(speech[0][0],times[0])-.14)
        end=min(end,max(data['words'][-1]['end'],speech[-1][1])+.18)
    bounds=[start];pos=0
    for text in clean[:-1]:
        pos+=len(text)
        l=max((i for i in anchor if i<pos),default=-1)
        r=min((i for i in anchor if i>=pos),default=len(edited))
        if r-l>6 or r not in anchor:raise ValueError('无法可靠定位断句，请核对逐字稿')
        k=anchor[r] if pos==r else round(anchor.get(l,0)+(anchor[r]-anchor.get(l,0))*(pos-l)/(r-l))
        t=times[k]
        pauses=[(a[1]+b[0])/2 for a,b in zip(speech,speech[1:]) if b[0]-a[1]>.12]
        nearby=[x for x in pauses if abs(t-x)<.45]
        bounds.append(round(min(nearby,key=lambda x:abs(t-x)) if nearby else t,4))
    bounds.append(end)
    if min(y-x for x,y in zip(bounds,bounds[1:]))<.28:raise ValueError('分句过短或语音边界冲突')
    return [dict(c,start=a,end=b) for c,a,b in zip(clauses,bounds,bounds[1:])]

def rows_for(p,ref):
    m=p.pool[ref]
    # Uniform sampling is independent of the script. Reuse the on-device OCR index.
    all_hits=defaultdict(list)
    duration=m['duration']
    for k in range(math.ceil(duration/180)):
        a=k*180
        if duration-a<.05:break
        scan=screen_index.scan(p,ref,dict(interval=.3,start=a,end=min(duration,a+180)))
        for h in scan['hits']:all_hits[round(h['time']*30)].append(h)
    return [(i,all_hits[i]) for i in range(0,math.floor(duration*30),9)]

WAIT=re.compile('正在工作|正在执行|正在处理|正在加载|正在生成|加载中|请稍候|请稍等|正在阅读|loading|请重试|提交失败|发生错误|网络异常|请求失败',re.I)

def states(rows,steps,total,context=None):
    """Distinctive state evidence; persistent menus cannot by themselves count as a click."""
    context=context or {}
    queries=[[] if c.get('landmark') else [norm(x) for x in c.get('visible',[]) if len(norm(x))>=2] for c in steps]
    chat={i for i,c in enumerate(steps) if c.get('interaction')=='chat_input'}
    variants={}
    for i,qs in enumerate(queries):
        for q in qs:
            variants.setdefault(q,{q})
            if i in chat and len(q)>=8:
                # OCR may omit one interior Han character. Preserve numbers, names and negations.
                variants[q].update(q[:k]+q[k+1:] for k in range(1,len(q)-1)
                                   if '一'<=q[k]<='龥' and q[k] not in '没无不未否错失败')
    matches=[];freq=defaultdict(int)
    for frame,hits in rows:
        row={}
        for h in hits:
            text=norm(h['text'])
            for q in variants:
                if any(part in text for part in variants[q]) and (q not in row or h['w']>row[q]['w']):
                    row[q]=dict(h,approx=q not in text)
        for q in row:freq[q]+=1
        matches.append((frame,row,any(WAIT.search(norm(h['text'])) and h['x']+h['w']/2>.26 for h in hits)))
    samples=[]
    first_seen={}
    failures=set()
    for (frame,row,wait),(_,hits) in zip(matches,rows):
        if any(visual_states.NEG.search(norm(h['text'])) or '请重试' in h['text'] for h in hits):failures.add(frame)
        # A new multi-character command can appear under an old welcome heading.
        for q in row:first_seen.setdefault(q,frame)
        ranks=[]
        for i,qs in enumerate(queries):
            found=[q for q in qs if q in row and freq[q]<.94*len(rows)]
            if not found:continue
            hit=max((row[q] for q in found),key=lambda h:h['w'])
            if i in chat:
                if hit['y']<.58 or (i in context and frame not in context[i]):continue
            elif steps[i].get('interaction')=='result':
                if frame in failures or any(visual_states.BUSY.search(norm(h['text'])) for h in hits) or hit.get('approx') or window_steps.FAIL.search(norm(hit['text'])) or visual_states.BUSY.search(norm(hit['text'])):continue
            elif hit.get('approx'):
                continue
            weight=(len(found)/max(1,len(qs)))*.72+.28*max(1-freq[q]/len(rows) for q in found)
            age=min((frame-first_seen[q] for q in found if len(q)>=4 and first_seen[q]>0),default=90)
            weight+=.47*max(0,1-age/108) if age<90 else 0
            ranks.append((weight+(.55 if i in chat else 0),i,hit))
        if wait or not ranks:samples.append([frame,-2 if wait else -1,0,None])
        else:
            best=max(ranks,key=lambda x:(x[0],x[1]))
            samples.append([frame,best[1],best[0],best[2]])
    for i in range(1,len(samples)-1):
        a,b,c=samples[i-1:i+2]
        if b[1]==-1 and a[1]==c[1] and a[1]>=0:
            if a[1] not in chat and steps[a[1]].get('interaction')!='result':
                b[1:]=a[1:]
    groups=[]
    for f,key,confidence,h in samples:
        previous=groups[-1]['hits'][-1] if groups and groups[-1]['hits'] else None
        moved=key not in chat and h and previous and abs(h['y']-previous['y'])>.4
        if not groups or groups[-1]['step']!=key or moved:
            groups.append(dict(step=key,start=f,end=f,weights=[],hits=[]))
        g=groups[-1];g['end']=min(total,f+9);g['weights'].append(confidence)
        if h:g['hits'].append(h)
    for g in groups:
        hits=g.pop('hits');weights=g.pop('weights')
        g['score']=round(sum(weights)/len(weights),4)
        if hits:
            h=hits[len(hits)//2]
            if steps[g['step']].get('interaction')=='result':
                g['requires_action']=True
                g['last_failure']=max((f for f in failures if f<g['start']),default=-1)
                if len(hits)<3:g.update(step=-1,score=0)
            if g['step'] in chat:
                inputs=[h for h in hits if h['y']>=.58]
                if len(inputs)<2 or hits[0]['y']<.58:
                    g.update(step=-1,score=0)
                else:
                    h=inputs[0]
                    receipt=window_steps.receipt(rows,g['end'],inputs[-1]['text'],WAIT,total)
                    g.update(window='composer',sent=bool(receipt),receipt=receipt,
                             input_frames=g['end']-g['start'],approx=any(k.get('approx') for k in inputs))
                    if receipt:g['end']=receipt['end']
            g['anchor']=[round(h['x']+h['w']/2,4),round(h['y']+h['h']/2,4)]
            g['width']=h['w']
        g['status']='wait_or_failure' if g['step']==-2 else ('no_evidence' if g['step']==-1 else 'candidate')
    return groups

def choose(groups,lengths):
    """Global ordered matching. Prefer a continuous take and an observed successor over isolated hits."""
    paths=[(0,[],None)]
    for i,n in enumerate(lengths):
        next_paths=[]
        for score,picks,last in paths:
            next_paths.append((score,picks+[None],last))
            for g in groups:
                if g.get('observation') and g['end']-g['start']<n-10:continue
                if g['step']!=i or g['end']-g['start']<max(14,n*.48) or g['score']<.30:continue
                if g.get('requires_action'):
                    if (not picks or not picks[-1] or last.get('requires_action') or g['source']!=last['source']
                            or last['end']>g['start'] or g['start']-last['end']>2700
                            or g.get('last_failure',-1)>=last['end']):continue
                    if g.get('observation') and (last.get('state')!='action'
                            or last.get('subject')!=g['subject'] or last.get('ordinal') not in g['causes']):continue
                if (last and last.get('window')=='phone' and g.get('state')=='home'
                        and g.get('track')==last.get('track') and g['end']-last['end']>=n-10):
                    g=dict(g,start=max(last['end'],g['start']))
                # The desktop may stay visible behind a mirrored phone. Only use its unused tail.
                if last and last.get('window')=='phone' and g.get('window')=='desktop' and last['source']==g['source'] and last['end']>g['start']:
                    if g['end']-last['end']<max(14,n-10):continue
                    g=dict(g,start=last['end'])
                if last and last['source'] == g['source'] and last['end']>g['start']:continue
                if any(q and q['source']==g['source'] and q['end']>g['start'] for q in picks):continue
                contiguous=last and last['source']==g['source'] and g['start']-last['end']<=10
                rank=score+g['score']+.55*min(1,(g['end']-g['start'])/n)+(.5 if contiguous else 0)
                if g['end']-g['start']<n-10:rank-=.68 if g.get('window') else .52 if g.get('visual') else 0
                if g.get('window')=='phone' and last and last.get('window')=='phone':
                    if last['source']!=g['source'] or last['track']!=g['track']:continue
                    rank+=.28
                if g.get('sent'):rank+=.18
                next_paths.append((rank,picks+[g],g))
        paths=sorted(next_paths,key=lambda row:row[0],reverse=True)[:96]
    picks=paths[0][1]
    selected=[]
    for i,(g,n) in enumerate(zip(picks,lengths)):
        if not g:selected.append(None);continue
        g['status']='selected'
        # Center a visible transition around the next spoken step, ending inside this state.
        successor=picks[i+1] if i+1<len(picks) else None
        linked=successor and successor['source']==g['source'] and successor['start']-g['end']<=10
        margin=min(5,max(0,(g['end']-g['start']-n)//2))
        left=g['start']+margin
        right=g['end']-margin
        # On consecutive confirmed steps, keep the activation edge rather than idle scrolling later.
        previous=picks[i-1] if i else None
        entering=previous and previous['source']==g['source'] and g['start']-previous['end']<=10
        if entering:
            left=g['start']
        elif linked and not g.get('visual'):
            left=max(left,right-n)
        # A verified previous state may lead into the next state, without replaying frames.
        before=g.get('before')
        if before and previous and previous['source']==g['source'] and before[0] and before[0]==previous.get('visual'):
            room=min(n-(right-left),left-max(before[1],selected[-1]['frames'][1]),round(n*.28))
            if room>0:left-=room
        if g.get('input_frames'):
            selected.append(window_steps.use_receipt(g,n))
            continue
        selected.append(dict(g,frames=[left,min(right,left+n)]))
    return selected

def result_candidates(p,assets):
    # Analyze motion, texture and exposure along all visually confirmed result takes.
    out=[]
    for item in assets:
        if item['kind']!='finished':continue
        ref=item['source']
        m=p.pool[ref]
        src=media_color.preview_file(m,p.folder)
        raw=lm.ff(*lm.RESTRICT,'-threads',2,'-i',src,'-an','-vf','fps=5,scale=64:64:flags=area',
                  '-pix_fmt','gray','-f','rawvideo','pipe:1')
        samples=[];prev=None
        for i in range(0,len(raw)-4095,4096):
            arr=raw[i:i+4096]
            center=b''.join(arr[k*64+9:k*64+55] for k in range(7,55))
            contrast=sum(abs(a-b) for a,b in zip(center,center[1:]))/len(center)
            movement=sum(abs(a-b) for a,b in zip(center,prev or center))/len(center)
            clipped=sum(x>249 for x in center)/len(center)
            samples.append((contrast,movement,clipped))
            prev=center
        out.append(dict(source=ref,subject=norm(item['subject']),samples=samples,
                        frames=min(len(samples)*6,math.floor(m['duration']*30))))
    return out

def pick_result(candidates,subject,n,used):
    scored=[]
    for asset in candidates:
        if not norm(subject) or norm(subject)!=asset['subject']:continue
        ref=asset['source']
        for start in range(0,asset['frames']-n+1,6):
            if any(ref==r and start<b and start+n>a for r,a,b in used):continue
            window=asset['samples'][start//6:math.ceil((start+n)/6)]
            if not window or min(x[0] for x in window)<1.9 or max(x[1] for x in window)>37:continue
            score=sum(min(sharp,22)+min(6,move)*.5-max(0,move-14)*.55-glare*32
                      for sharp,move,glare in window)/len(window)
            if any(r==ref for r,a,b in used):score-=5
            scored.append(dict(source=ref,score=round(score,3),frames=[start,start+n]))
    if scored:
        choice=max(scored,key=lambda c:c['score'])
        used.append((choice['source'],*choice['frames']))
        return choice

def panel(shot,hit,n,action,audio_only=False):
    ref=hit['source'];a,b=hit['frames']
    runs=hit.get('runs',[[a,b]])
    delay=max(0,n-sum(end-start for start,end in runs))
    motion=dict(enabled=True,curve='smooth',transition=.28,screen_lead=0,screen_tail=0,
                _screen_runs=runs,scale=1.,speaker_top=True)
    shot.update(overlay=ref,overlay_start=round(a/30,4),layout='pip',corner='tl',motion=motion)
    if hit.get('window')=='phone':
        centers=hit['centers']
        if max(v for _,v in centers)-min(v for _,v in centers)>.02:
            motion['_window_path']=[[max(0,(f-a+delay)/30),v] for f,v in centers]
    if audio_only:
        # Never expose an empty narrator layer. Keep the full transition into a short state.
        shot.update(layout='cover',fit='blur')
        motion.update(transition=0,pullback=False)
        if delay:
            motion['_screen_intro']=delay
            hit['held_frames']=delay
        if hit.get('window')=='phone':
            shot.update(x=hit['anchor'][0],y=.5)
            motion.update(_phone_width=round(min(.56,hit['width']+.028),4))
        elif hit.get('visual'):
            shot.update(x=hit['anchor'][0],y=hit['anchor'][1])
            if hit.get('region') in ('left','right'):
                motion.update(_side_canvas=True)
            else:
                motion.update(stage_dy=-84)
        elif action:
            x,y=hit['anchor']
            zoom=round(min(1.86,max(1.05,.87/max(.1,hit['width']))),3)
            shot.update(x=x,y=y,zoom=zoom)
            if hit.get('sent'):
                cut=(delay+runs[0][1]-runs[0][0])/30
                shot.update(zoom=1.58)
                motion.update(scale=1.58,push=.12,stage_dy=-78,_receipt=[cut,*hit['receipt']['anchor']])
            elif x>.76 and hit['width']<.15:
                motion.update(_side_canvas=True,scale=1.,push=.12)
                shot.update(zoom=1.,y=.5)
            else:
                motion.update(scale=zoom,push=.18,stage_dy=-78)
        return
    if delay:
        motion.update(stage_delay=round(delay/30,4),_screen_intro=delay)
    if hit.get('window')=='phone':
        shot.update(x=hit['anchor'][0],y=.5)
        motion.update(_phone_width=round(min(.56,hit['width']+.028),4))
    elif hit.get('visual'):
        motion.update(_tutorial_ui=True)
    elif action:
        x,y=hit['anchor']
        z=round(min(1.94 if y>.78 else 1.67,max(1.18,.86/max(.1,hit['width']))),3)
        shot.update(x=x,y=y,zoom=z)
        motion.update(scale=z,push=.22,pullback=False,_tutorial_ui=True)
        if hit.get('sent'):
            motion['_receipt']=[(delay+runs[0][1]-runs[0][0])/30,*hit['receipt']['anchor']]
    else:
        motion.update(pip_scale=.94,oral_dy=-18)

def plan(p,main,data,clauses,assets,closing,job=None,observations=()):
    spoken=align(data,clauses,p.pool[main])
    lengths=[b-a for a,b in lm.frames_at(spoken)]
    ids=[i for i,c in enumerate(spoken) if c['intent']=='action' or (c['intent']=='result' and c.get('landmark'))]
    steps=[spoken[i] for i in ids]
    groups,rejected=visual_states.candidates(job or {},observations,assets,steps)
    for asset in assets:
        if asset['kind']!='interface' or not any(not s.get('landmark') for s in steps):continue
        ref=asset['source']
        if asset.get('palette'):
            tags=perception.inspect(p,asset,steps)
        else:
            rows=rows_for(p,ref)
            total=math.floor(p.pool[ref]['duration']*30)
            kinds=window_steps.roles(steps)
            desktop=steps
            tags=[]
            if any(k.startswith('phone_') for k in kinds):
                windows=window_steps.features(p,ref)
                tags=window_steps.phone_groups(windows,rows,kinds,[lengths[i] for i in ids],total,
                        explicit=any(s.get('interaction')=='phone_controls' for s in steps))
                desktop=[dict(s,visible=[]) if k.startswith('phone_') else s for s,k in zip(steps,kinds)]
                rows=window_steps.desktop_rows(rows,windows)
            context=window_steps.chat_context(rows,desktop,kinds)
            for candidate in states(rows,desktop,total,context):
                if candidate['step']>=0:candidate.setdefault('window','desktop')
                tags.append(candidate)
        groups.extend(dict(x,source=ref) for x in tags if x['step']<0 or not steps[x['step']].get('landmark'))
    matches=dict(zip(ids,choose(groups,[lengths[i] for i in ids])))
    candidates=result_candidates(p,assets)
    used=[]
    tail_frames=51
    tail=pick_result(candidates,closing,tail_frames,used) if closing else None
    for i,c in enumerate(spoken):
        if c['intent']=='result' and not c.get('landmark'):
            matches[i]=pick_result(candidates,c.get('subject',''),lengths[i],used)
    seq=[];reasons=[];missing=[]
    for i,c in enumerate(spoken):
        n=lengths[i];role=c['intent'];hit=matches.get(i)
        if role=='showcase':
            hit=pick_result(candidates,c.get('subject',''),max(12,n-round(min(n*.34,22))),used)
        shot=dict(source=main,volume=1,start=c['start'],end=c['end'],caption=lm.label(c['text'],180),
                  layout='solo',motion=dict(enabled=True,transition=.27,screen_tail=0,curve='smooth'))
        if hit:
            panel(shot,hit,n,role=='action' and not hit.get('observation'),not p.pool[main]['w'])
            why='按屏幕文字和前后操作顺序匹配' if role=='action' else '已核对成品主题，按画面清晰度、运动和曝光选段'
            if hit.get('requires_action'):
                why='同一素材中，先检测到前一步操作，随后连续检测到结果文本'
            if hit.get('observation'):
                why=('同一录屏先有操作，随后出现持续结果' if hit['requires_action'] else '连续画面中的操作状态')+' · '+hit['evidence']
            if hit.get('window')=='phone':
                why='跟踪投屏区域，优先选择窗口遮挡较少的片段' if hit['state']=='controls' else '同一投屏窗口从控制中心切换到彩色主屏，保留切换过程'
            if hit.get('input_frames'):
                why='检测到输入框中的指令，排除只有已发送消息的片段'
                if hit.get('sent'):why+='，随后检测到指令出现在上方消息区'
            if hit.get('visual'):
                why='根据前景色、分布范围、中心空隙和连续状态顺序选段，需核对形状语义'
        elif role!='talk' or not p.pool[main]['w']:
            why='证据不足，保留人物并待核对' if p.pool[main]['w'] else '纯音频缺少对应画面，暂停渲染'
            if c.get('landmark'):why+='。未找到满足主题、顺序、时长和置信度要求的连续证据'
            missing.append(i)
        else:
            why='讲述背景或观点，保留完整口播'
        if hit and not p.pool[main]['w'] and hit.get('held_frames',0)>10:
            why+='，画面过短，暂停渲染'
            missing.append(i)
        seq.append(shot)
        reasons.append(dict(intent=role,text=c['text'],evidence=hit,why=why))
    if tail:
        a,b=tail['frames']
        seq.append(dict(source=tail['source'],start=round(a/30,4),end=round(b/30,4),volume=0,
                        caption='',layout='solo',motion=dict(enabled=True,transition=0)))
        reasons.append(dict(intent='closing',text='',evidence=tail,why='优先预留独立成品镜头，避开等待画面'))
    elif closing:missing.append(len(seq)-1)
    seq=voice.configure(seq,p.pool,'natural')
    timeline=lm.normalize(seq,p.pool,'9:16')
    bounds=list(lm.frames_at(timeline))
    details=[]
    for i,(s,reason,(a,b)) in enumerate(zip(timeline,reasons,bounds)):
        hit=reason['evidence']
        details.append(dict(shot=s['id'],index=i,time_range=[round(a/30,3),round(b/30,3)],
                 header=f'镜头 {i+1:02} · {a/30:.2f}–{b/30:.2f} 秒',
                 speech_summary=reason['text'] or '成品展示',intent=reason['intent'],
                 visual_decision=(f"{hit['source']} · {hit['frames'][0]/30:.2f}–{hit['frames'][1]/30:.2f} 秒" if hit else '人物口播'),
                 reason=reason['why'],evidence=hit,pending_check='请核对证据' if i in missing else window_steps.review(hit)))
    return dict(timeline=timeline,explanations=details,groups=groups,missing=missing,rejected_observations=rejected,
                fps=30,removed_lead=data['trim'],restart=data.get('retake'),automatic_inpoints=True)

def decorate(seq, design='linear'):
    # Style only the new automatic plan. Never modify existing user-authored timelines.
    for shot in seq:
        shot.pop('sfx',None)
        shot.pop('music',None)
        if design=='plain' or not shot.get('caption'):continue
        motion=shot.setdefault('motion',{})
        motion.update(enabled=True,pack=dict(template=design,captions='still',caption_y=.74,scale=1.09,
                      highlight='off',pop='off',mascot='off',auto_marks=False))
    return seq


def assemble(env,p,a):
    import intelligence
    directive=access.summary(p)
    if not p or not (p.folder/'autocut-discovery.json').exists():
        raise ValueError('请先 discover')
    job=json.loads((p.folder/'autocut-discovery.json').read_text('utf8'))
    main,model=job['main'],job['model']
    if not a.get('token') or a['token']!=job['token'] or a['token']!=signature(p,main,model):
        raise ValueError('工程或素材有变化，请重新取证')
    if any(k in a for k in ('files','main','model')):raise ValueError('请在 discover 时传入素材和模型')
    roles=a.get('assets',[])
    refs=[v['source'] for v in roles]
    allowed={k for k,m in p.pool.items() if k!=main and m.get('w')}
    if set(refs)!=allowed or len(refs)!=len(allowed):raise ValueError('请为每条候选素材提供唯一的整体语义')
    render=a.get('render','plan')
    if p.seq and render!='plan':raise ValueError('已存在时间轴，请在新工程剪辑以保护原稿')
    for m in p.pool.values():lm.verified(m)
    data=narration(p,main,model)
    result=plan(p,main,data,a.get('clauses',[]),roles,a.get('closing_subject',''),job,a.get('observations',[]))
    result['direction_skill']=directive
    strategy=directive['opening']
    if a.get('opening') and a['opening']!=strategy:
        raise ValueError('开场参数与当前附件策略不一致')
    if strategy in ('search','proof'):
        first=result['timeline'][0]
        details=result['explanations'][0]
        n=next(iter(lm.frames_at(result['timeline'])))[1]
        hit=None
        if details['intent']=='talk' and first['layout']=='solo' and p.pool[main]['w']:
            if strategy=='search':
                refs=[r['source'] for r in roles if r['kind']=='search']
                hit=perception.opening(p,result['timeline'],refs)
            elif 48<=n<=180:
                # Only use separately confirmed finished footage. Protect the closing reserve.
                used=[(e['source'],*e['frames']) for row in result['explanations'] if (e:=row.get('evidence'))]
                hit=pick_result(result_candidates(p,roles),directive['opening_subject'],n-30,used)
                if hit:
                    panel(first,hit,n,False)
                    first['motion'].update(transition=0,screen_lead=0,screen_tail=0)
                    hit.update(cut_at=1.,method='finished_proof')
        result['opening']=hit
        if hit:
            result['timeline']=lm.normalize(result['timeline'],p.pool,'9:16')
            details.update(evidence=hit,visual_decision='第 2 秒展示搜索操作' if strategy=='search' else '第 2 秒展示已核实成品',
                           reason=directive['rationale'])
        else:
            if 0 not in result['missing']:result['missing'].append(0)
            details['pending_check']='首镜条件或独立开场证据不足，保留原画面，不挪用结尾'
    if render!='plan' and not p.pool[main]['w'] and (result['missing'] or any(
            (s.get('motion') or {}).get('_screen_intro',0)>10 for s in result['timeline'])):
        raise ValueError('纯音频项目有未匹配或过短的画面，先用 plan 核对证据')
    design=a.get('design','linear')
    result['timeline']=lm.normalize(decorate(result['timeline'],design),p.pool,'9:16')
    result['opening_review']=opening_review.apply_limits(result['timeline'],access.active_profile(p)['profile'],
        opening_review.inspect(result['timeline'],directive))
    result['evidence_chain']=[dict(step=h['index'],source=e['source'],state=e.get('state',e.get('window',h['intent'])),
                                   runs=e.get('runs',[e['frames']]),observation=e.get('observation'),landmark=e.get('landmark'),submitted=bool(e.get('sent')),
                                   needs_review=bool(h['pending_check']))
                              for h in result['explanations'] if (e:=h.get('evidence'))]
    result.update(design=design,sfx=False,music=False,status='planned',project=p.key,revision=p.version)
    if render!='plan':
        p.ratio='9:16'
        p.commit(result['timeline'],'自主剪辑 · 全片取证与结果预留')
        p.explanations=result['explanations']
        p.update();p.save()
        p.preview(width=1080 if render=='proof' else 540,proof=render=='proof')
        review=intelligence.audience_review(env,p,auto_repair=False)
        if (result['opening_review']['review'] or any(d['pending_check'] for d in result['explanations'])) and review['status']=='clear':review['status']='needs_review'
        result.update(status=review['status'],review=review,revision=p.version,
                      file=str(p.folder/p.video),timeline=p.seq)
        srt=(p.folder/p.video).with_suffix('.srt')
        srt.write_text(lm.subtitles(p.seq),encoding='utf-8-sig')
        result['srt']=str(srt)
        if a.get('export_draft','none')!='none' and review['status']=='clear':
            result['draft']=env.execute('frame_draft',dict(engine='auto',mode=a['export_draft'],_approved=True))
    media_color.write(p.folder/'autocut-plan.json',result)
    return result
