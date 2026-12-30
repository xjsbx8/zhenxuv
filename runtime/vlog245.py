"""Choose and seal visual treatments from approved beats. No paths or effect names from the host."""
import re
from vlog24 import witnessed

GUIDE=('先对照选题的处境、意外解释和回答，想观众此刻应该看见什么。每个有创作价值的 beat 可附 visual。'
       'notice 表示细节易漏，relate 表示多个时刻互相解释，hold 表示保留原镜。cue 摘自 beat.detail，'
       'why 摘自 meaning，说明删掉这个细节会漏掉什么。只有素材无敏感信息且重组不误导才填 safe=true。'
       'notice 已有安全的主体和可见动作时由引擎定位，歧义时再核实 point=[x,y]（归一化，焦点内部）。'
       '关联镜头各自填 relate，并用已核实的 motif 或 gesture 说明共同点。需要人物或物体分离时同时给 motion，notice 可仅在原场景突出主体，不需要备用背景。'
       '停顿、证据演示、纯记录或明确不要包装时填 hold。不要提交动效名、镜头参数、外部图片或时间码。')
FORMAT=dict(purpose='notice / relate / hold',cue='可见原词',why='表达意图原词',safe='布尔值')
def validate(note):
    v=note['visual']
    if not isinstance(v,dict) or set(v)-{'point'}!=set(FORMAT) or type(v['safe'])!=bool:
        raise ValueError('visual 只接收观看目的、依据和安全判断')
    b=note.get('beat')
    if not isinstance(b,dict) or v['purpose'] not in ('notice','relate','hold'):
        raise ValueError('观看目的或动作依据缺失')
    for k,t in [('cue',b.get('detail')),('why',note.get('meaning'))]:
        x=v[k]
        if not isinstance(x,str) or not isinstance(t,str) or not 2<=len(x.strip())<=45 or x not in t:
            raise ValueError('视觉依据须来自当前镜头 '+k)
    if v['safe'] and v['purpose']!='hold' and not witnessed(v['cue'],b['detail']):
        raise ValueError('不可强调未确认的细节')
    m=note.get('motion',{})
    if not isinstance(m,dict):raise ValueError('主体观察必须为对象')
    if 'point' in v:
        p=v['point']
        if (v['purpose']!='notice' or not isinstance(p,list) or len(p)!=2 or
            not all(type(x) in (float,int) and 0<x<1 for x in p) or p!=m.get('point',p)):
            raise ValueError('观察点必须在本镜目标内且与主体一致')

def eligible(s,v,notes,cards):
    m=notes[s['id']].get('motion',{})
    return (v.get('safe') is True and v['purpose']!='hold' and m.get('safe',True)
            and s['role']!='rest' and s.get('beat',{}).get('pressure',0)>0
            and cards[s['id']]['quality']>=.38 and cards[s['id']].get('intrusion',0)<=.18)

def phrase(plan,s,voice):
    # No new text. Highlight only a complete, unique phrase inside one original line.
    a=s['at']
    cap=next((c for c in plan['captions'] if a<=c[0]<a+s['n']),None)
    if cap is None or cap[1]-cap[0]<34:return
    token=voice.get('selected',{}).get('twist') if s['role']=='hook' else voice.get('answer')
    if not token or not 2<=len(token)<=7 or not re.fullmatch(r'[\w]+',token):return
    if ''.join(cap[4]).count(token)!=1 or not any(token in line for line in cap[4]):return
    start=max(cap[0]+7,min(s['evidence_frame']-3,cap[1]-19-a)+a)
    if s['role']=='hook':start=min(start,cap[0]+33)
    return dict(word=token,at=start-a,end=cap[1]-a)

def cap_band(plan,s):
    # Use the actual multiline ink envelope, with a margin for shadows.
    for a,b,y,size,lines in plan['captions']:
        if s['at']<=a<s['at']+s['n']:
            r=(len(lines)*size*.76+16)/1920
            return (y-r,y+r)

def album(s,previous,notes,cards,plan,fetch):
    import cv2 as cv,numpy as np,space20
    if s['n']<68:return
    band=cap_band(plan,s)
    if band and band[0]<.70:return
    v=s['beat']
    group=[]
    for old in reversed(previous):
        n=notes[old['id']]
        intent=n.get('visual',{})
        if not intent and n.get('motion',{}).get('safe') and n['motion']['kind']!='scene':
            other=notes[s['id']].get('motion',{})
            if n['motion']['thread']==other.get('thread'):intent=dict(purpose='relate',safe=True)
        if intent.get('purpose')!='relate' or not eligible(old,intent,notes,cards):continue
        if 'motion' in old or 'visual' in old:continue
        same=any([s.get('motif') and s['motif']==old.get('motif'),
                  v.get('gesture') and v['gesture']==old['beat'].get('gesture')])
        if not same or v['feeling']==old['beat']['feeling'] or s['why']==old['why']:continue
        if any(abs(np.array(cards[k['id']]['signature'],float)-cards[old['id']]['signature']).mean()<12 for k in group+[s]):continue
        group.append(old)
        if len(group)==3:break
    if not group:return
    group=group[::-1]+[s]
    images=[fetch(t)[t['evidence_frame']] for t in group]
    # The signature is a coarse prefilter. Check the exact sampled pixels too.
    tiles=[cv.resize(cv.cvtColor(pic,cv.COLOR_BGR2GRAY),(24,36),interpolation=cv.INTER_AREA) for pic in images]
    for i,tile in enumerate(tiles):
        if tile.std()<8 or any(cv.absdiff(tile,x).mean()<10 for x in tiles[:i]):return
    import hashlib
    items=[dict(id=t['id'],digest=hashlib.sha256(pic.tobytes()).hexdigest()) for t,pic in zip(group,images)]
    event=dict(intent='overview',focus20=s['id'],_narrative20=dict(anchor=dict(frame=0)))
    rig=space20.decide(event,items,s['n'],images)
    if rig['method']!='space' or rig['camera']['medium']=='document':return
    # Never bury the decisive frame in the gallery move.
    if s['evidence_frame']<rig['read'][0]+2:return
    return dict(method='space',rig=rig,reason='不同感受下的同一动作或物件，回看之后落到本镜')

def focus(s,n,plan,frames,root,tracker):
    import numpy as np,cv2 as cv,motion20,vlog23_track as track,vlog23_motion as dyn
    point=n.get('motion',{}).get('point') or n.get('visual',{}).get('point')
    if not point:return
    if len(frames)<34:raise track.Reject('动作前后余量不足，保留原镜')
    peak=s['evidence_frame']
    x,y=point
    band=cap_band(plan,s)
    if band and band[0]-.04<y<band[1]+.04:return
    if min(x,y,1-x,1-y)<.09:return
    # Require a residual at the named position, not a pan or unrelated movement.
    l=max(0,peak-10);r=min(len(frames),peak+11)
    gray=[cv.cvtColor(im,cv.COLOR_BGR2GRAY) for im in frames[l:r]]
    hits=[]
    for i in range(3,len(gray),2):
        d=motion20.local_change(gray[i-3],gray[i])
        if not d:continue
        a,b,w,h=d['rect']
        if a-.06<=x<=a+w+.06 and b-.06<=y<=b+h+.06 and w*h<.28:
            hits.append((d['strength'],l+i))
    if len(hits)<2:return
    lock=max(hits)[1]
    spec=n.get('motion')
    if spec and spec['kind']!='scene' and s['beat']['pressure']>=2:
        left=max(0,peak-31);right=min(len(frames),peak+32)
        try:
            local,rate=tracker(frames[left:right],peak-left,spec)
            masks=[None]*left+local+[None]*(len(frames)-right)
            lo,hi=dyn.window(masks,np.pad(rate,(left,len(frames)-right)),s,plan,peak)
            if hi-lo<16:raise track.Reject('动作过短')
            m=masks[peak]
            if m[int(y*480),int(x*270)]<120:raise track.Reject('偏离观察点')
            outside=cv.dilate(m,np.ones((13,13),np.uint8))<60
            if not outside.any() or np.mean(cv.Canny(gray[peak-l],55,145)[outside]>0)<.03:
                raise track.Reject('背景已足够干净')
            return dict(method='isolate',first=lo,last=hi,alpha=dyn.save_masks(root,masks[lo:hi]),
                        reason='现场背景干扰动作，仅分离主体和环境焦点')
        except (ImportError,RuntimeError,cv.error) as err:
            raise track.Reject('主体跟踪不可用，保留原镜') from err
    if lock<19 or lock>s['n']-7:return
    # A single gradual push, never a pulse back to the original framing.
    return dict(method='push',point=point,stop=lock,zoom=round(1+min(.057,.00145*lock),4),
                reason='局部动作与观察点一致，缓推后停住')

def direct(plan,cards,brief,root,read,angle,tracker=None):
    import cv2 as cv
    import vlog23_motion as dyn,vlog23_track as track
    shots=plan['shots']
    notes={v['id']:v for v in brief['observations']}
    views={k:n['visual'] for k,n in notes.items() if 'visual' in n}
    filtered=[]
    for n in notes.values():
        if n['id'] in views:
            validate(n)
            v=views[n['id']]
            if not v['safe'] or v['purpose']!='relate' or n['role']=='rest':
                n={k:x for k,x in n.items() if k!='motion'}
        filtered.append(n)
    if not views and not any('beat' in s for s in shots):return dyn.plan_changes(plan,cards,brief,root,read,tracker)
    plates=[n for n in filtered if n.get('motion',{}).get('kind')=='scene']
    subjects={n['id'] for n in filtered if n.get('motion',{}).get('kind') in ('held','person','object')}
    import vlog248,choice25
    direction=vlog248.assess(plan,notes,plates,subjects,cards)
    plan['direction']=direction
    motion=[];used=set();recalled=set()
    import recover265,direct26
    adaptive=recover265.enabled(plan)
    voice=recover265.wording(plan,angle.get('voice',{}))
    audit={}
    active=[s for s in shots if 'motion' in s]
    def fetch(s):
        frames=list(read(plan['provided'][s['take']],s,True))
        if len(frames)!=s['n']:raise ValueError('观察不足')
        return frames
    def weight(s):
        beat=s.get('beat',{})
        role=s['role']
        link={'hook':'first','pivot':'change','close':'last'}.get(role)
        grounded=bool(link and voice.get(link) and voice[link] in beat.get('detail',''))
        d=direction[s['id']]
        d['demand']=choice25.demand(s,d,cards[s['id']])
        # Reserve attention for user-required, verified actions before optional accents.
        required=s.get('slot') in plan.get('required256',())
        return d['priority']+d['demand']+.9*grounded+100*required
    accents=0
    for ix,s in sorted(enumerate(shots),key=lambda item:-weight(item[1])):
        k=s['id'];v=views.get(k,{})
        r=audit[k]=dict(id=k,method='hold',reason='保留原镜和情绪停顿')
        if v:r.update(cue=v['cue'],why=v['why'])
        if 'motion' in s:
            r.update(method='exchange',reason='用连贯动作联结不同环境')
            continue
        intent=direction[k]
        # A repeated feeling alone cannot veto an explicit request. Keep the safety,
        # stillness, real motion, occlusion, conflict and readability gates below.
        if (s.get('slot') in plan.get('required256',()) and intent.get('backgrounds',0)>=2
                and k in subjects and notes[k]['motion']['safe']):
            intent.pop('hold',None)
            intent.update(priority=max(3,intent['priority']),intent='按定稿核实连续动作与独立背景')
        if 'hold' in intent:
            r['reason']=intent['hold']
            continue
        if 'missing' in intent:r['recheck']=intent['missing']
        if k in recalled:
            r['reason']='此镜作为后文回看依据，保留原始构图'
            continue
        if k in subjects and not v:
            v=dict(safe=True,purpose='notice' if intent.get('local_detail') else 'relate')
            r['inferred']=v['purpose']
            if intent.get('local_detail'):
                r.update(cue=s['beat']['gesture'],why=notes[k]['meaning'])
        if not eligible(s,v,notes,cards):
            r['reason']='没有可安全用于强调的观察，或画面质量不足'
            continue
        if plan['arc']=='quiet' and s['beat']['pressure']<3:continue
        if any(vlog248.conflicts(s,t,intent,plan['arc'],plan['bpm']) for t in active):
            r['reason']='为相邻视觉重点留出间隔'
            continue
        n=notes[k]
        word=phrase(plan,s,voice) if not accents and s['role'] in ('hook','pivot') else None
        options=choice25.candidates(s,v,n,intent,word)
        load=choice25.fatigue(s,active,plan['arc'],plan['bpm'])
        if plan.get('intent26'):
            import direct26
            options=direct26.options(s,plan,options,load)
        r.update(candidates=options+['hold'],attention_load=load,demand=intent['demand'])
        if load and load+.75>intent['demand']:
            r['reason']='附近的视觉重点仍在占用注意力，保留实拍'
            continue
        effect=None
        try:
            if 'exchange' in options or 'space' in options:
                if 'exchange' in options:
                    eligible_plates=[p for p in plates if p['id'] not in used]
                    fallback={}
                    results=dyn.plan_changes(dict(plan,fallback265=fallback),cards,dict(observations=[n]+eligible_plates),root,read,tracker)
                    motion.extend(results)
                    if results and results[0].get('trials253'):
                        r['trials253']=list(results[0]['trials253'])
                    if results and results[0]['status']=='plain':
                        r['declined']=results[0]['reason']
                        r['reason']=r['declined']
                        if not adaptive and ('space' not in options or not results[0].get('eligible_reframe')):continue
                        if adaptive:
                            if not results[0].get('eligible_reframe'):
                                options=[opt for opt in options if opt!='space']
                            if 'detail' in direct26.options(s,plan,['detail'],load):
                                effect=fallback.get(k)
                            if effect:
                                r.setdefault('trials253',[]).append(dict(strategy='local_focus',trigger=r['declined'],
                                    accepted=True,committed=True,reason=effect['reason']))
                    if 'motion' in s:
                        used.update(z['id'] for z in s['motion']['layers'])
                        r.update(method='exchange',reason=intent.get('intent','动作串联不同环境'))
                        active.append(s)
                        continue
                tried_space=not effect and 'space' in options
                if tried_space:effect=album(s,shots[:ix],notes,cards,plan,fetch)
                if 'declined' in r and tried_space:
                    r.setdefault('trials253',[]).append(dict(strategy='space_reframe',trigger=r['declined'],
                        accepted=bool(effect),committed=bool(effect),
                        reason=effect['reason'] if effect else '缺少有意义且可见的前文呼应'))
                    if not effect and not adaptive:continue
                if effect and effect['method']=='space':recalled.update(effect['rig']['ids'][:-1])
            elif 'detail' in options:
                frames=fetch(s)
                if n.get('motion') and v.get('point') and not n['motion'].get('point'):
                    n=dict(n,motion=dict(n['motion'],point=v['point']))
                if n.get('motion') and not n['motion'].get('point'):
                    spec=vlog248.locate(frames,s['evidence_frame'],n['motion'])
                    n=dict(n,motion=spec)
                    r['location']='flow'
                effect=focus(s,n,plan,frames,root,tracker or track.trace)
                if effect:
                    import steady223,numpy as np
                    policy=steady223.plan(np.stack([cv.cvtColor(im,cv.COLOR_BGR2GRAY) for im in frames]))
                    if policy['reason'] in ('abrupt_motion','cut_or_occlusion') or policy['zoom']*effect.get('zoom',1)>1.11:
                        effect=None
                    elif policy['mode']=='steady':
                        effect['stabilizer']=policy
        except track.Reject as err:
            r['reason']=str(err)
            if not adaptive or 'accent' not in options:continue
            effect=None
        except (OSError,RuntimeError,ValueError,ImportError,cv.error) as err:
            r['reason']='视觉依据不可用 '+type(err).__name__
            continue
        if effect is None and 'accent' in options:
            effect=dict(method='accent',reason='只强调已选文案中的转折词',**word)
            if adaptive:
                r.setdefault('trials253',[]).append(dict(strategy='semantic_accent',trigger=r.get('declined') or r['reason'],
                    accepted=True,committed=True,reason=effect['reason']))
            accents+=1
        if not effect:
            r['reason']=r.get('declined') or r.get('recheck') or '缺少可靠动作、关联画面或足够展示时间'
            continue
        s['visual']=effect
        r.update(method=effect['method'],reason=effect['reason'])
        active.append(s)
    for source,target in vlog248.handoff(plan,notes,cards,root,read):
        audit[source['id']].update(continuation=target['id'],reason='动作退场，接入下一镜的真实空景')
        audit[target['id']]['reason']='延续同一空景，保留无字停顿'
        for item in motion:
            if item['id']==source['id'] and item['status']=='dynamic':
                item.update(continuation=target['id'],end=target['at'])
                item['backgrounds'].append(target['id'])
    plan['motion_review']=motion
    plan['visual_review']=[audit[s['id']] for s in shots]
    return motion

