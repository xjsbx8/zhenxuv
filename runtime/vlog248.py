"""Use witnessed continuity to plan accents and pauses. No media discovery."""
import re

GUIDE=('先找同一件事在不同场合有什么不同，再选值得跟随的独立动作与可作对照的空景。'
       '在 discover 的各条 fact 可附 field，含 kind（person/held/object/scene）、subject（前或后帧原词）、'
       'thread（这些画面共享的具体经历）、safe（核实无隐私且可作艺术重组）。只交事实，不指定效果。'
       '在 compose 中用 beat.detail 保留主体，gesture 逐字引用可见动作，已登记的动作可省略 motion 和 visual，由引擎评估。若填写 visual，purpose=relate 表示这些经历能互相解释。'
       '关键证据、原声停顿、已经说透的画面保留 hold。不把静止、摇镜当成主体动作。'
       '若同一经历有真实空景且情绪落下，可选作无字 rest。缺少依据时宁可不合成。')

def field(raw, fact):
    from vlog23_plan import text
    from vlog23_transfer import matches
    if not isinstance(raw,dict) or set(raw)!={'kind','subject','thread','safe'}:
        raise ValueError('field 只收主体类别、主体、共同经历与重组安全判断')
    if raw['kind'] not in ('person','held','object','scene') or type(raw['safe']) is not bool:
        raise ValueError('主体或重组判断无效')
    subject=text(raw['subject'],30)
    if not any(list(matches(re.escape(subject),fact[k])) for k in ('early','late')):
        raise ValueError('主体必须出现在已确认的画面中')
    return dict(raw,subject=subject,thread=text(raw['thread'],30))

def inventory(discovery):
    groups={}
    for key,row in discovery.get('observations',{}).items():
        spec=row.get('field')
        if not spec or not spec['safe']:continue
        group=groups.setdefault(spec['thread'],dict(subjects=[],settings=[]))
        group['settings' if spec['kind']=='scene' else 'subjects'].append(key)
    return {k:g for k,g in groups.items() if g['subjects']}

def prepare(req, brief):
    """Carry the agent's earlier observations into planning, without inventing a subject."""
    from vlog23_transfer import matches
    notes=brief.get('observations')
    facts=req.get('discovery',{}).get('observations',{})
    if not facts or not isinstance(notes,list) or not all(isinstance(n,dict) for n in notes):
        return brief
    out=[];threads=set()
    for n in notes:
        if not isinstance(n.get('id'),str):raise ValueError('缺少观察编号')
        fact=facts.get(n['id'],{}); spec=fact.get('field')
        v=n.get('visual',{}); b=n.get('beat',{})
        if not isinstance(v,dict) or not isinstance(b,dict):
            raise ValueError('观察字段格式错误')
        if spec and not spec['safe'] and (n.get('motion') or v.get('safe') and v.get('purpose')!='hold'):
            raise ValueError('该素材已标为不可重组，请保留原镜或重新核对观察')
        if (spec and spec['safe'] and 'motion' not in n and ('visual' not in n or
                (v.get('purpose') in ('relate','notice') and v.get('safe') is True)) and isinstance(b.get('detail'),str) and list(matches(re.escape(spec['subject']),b['detail']))):
            if (spec['kind']=='scene' and n.get('role')=='rest' or
                    spec['kind']!='scene' and b.get('gesture') and n.get('role')!='rest'):
                n=dict(n,motion=dict(spec))
                if spec['kind']!='scene' and v.get('purpose')=='notice' and 'point' in v:
                    n['motion']['point']=v['point']
        m=n.get('motion')
        if isinstance(m,dict) and m.get('kind')!='scene' and m.get('safe') and isinstance(m.get('thread'),str):
            threads.add(m['thread'])
        out.append(n)
    used={n.get('id') for n in out}
    for key,fact in facts.items():
        m=fact.get('field')
        if len(out)>=36:break
        if key in used or not m or not m['safe'] or m['kind']!='scene' or m['thread'] not in threads:continue
        early=list(matches(re.escape(m['subject']),fact['early']))
        detail=fact['early' if early else 'late']
        out.append(dict(id=key,role='build',line='',seen=detail,meaning=m['thread'],motion=dict(m),
                        beat=dict(detail=detail,pressure=0,feeling='环境对照',sample='first' if early else 'last')))
    return dict(brief,observations=out)

def locate(frames,peak,spec):
    """Find one independently moving region, rejecting pans and ambiguous targets."""
    import cv2 as cv
    import numpy as np
    import vlog23_track as track
    if 'point' in spec:return spec
    gray=[cv.cvtColor(x,cv.COLOR_BGR2GRAY) for x in frames]
    if not 0<peak<len(gray)-1:raise track.Reject('缺少动作前后帧')
    motion=[]
    for j in (peak-1,peak+1):
        f=track.flow(gray[peak],gray[j])
        motion.append(f-track.background_flow(f,np.zeros_like(gray[peak])))
    prev,nxt=motion
    mag=np.minimum(np.linalg.norm(prev,axis=2),np.linalg.norm(nxt,axis=2))
    active=(mag>max(.65,float(np.median(mag))*2.8)) & ((prev*nxt).sum(2)<0)
    mask=cv.morphologyEx(np.uint8(active),cv.MORPH_CLOSE,np.ones((9,9),np.uint8))
    if spec['kind']=='person':
        mask=np.uint8(track.people(frames[max(0,peak-3):peak+1])[-1]>128)
    count,labels,stats,_=cv.connectedComponentsWithStats(mask)
    centers=[]
    for k in range(1,count):
        area=stats[k,4]/mask.size
        if not .012<area<.71:continue
        region=labels==k
        if active[region].mean()<.22:continue
        dist=cv.distanceTransform(np.uint8(region),cv.DIST_L2,3)
        _,radius,_,point=cv.minMaxLoc(dist)
        if radius>=4:centers.append(point)
    if len(centers)>1 and spec['kind']!='person':
        raise track.MultipleRegions('多个独立运动物件，不能确定对象身份')
    if len(centers)!=1:raise track.Reconsider('独立运动主体不唯一或不可见，保留现场')
    x,y=centers[0]
    return dict(spec,point=[(x+.5)/mask.shape[1],(y+.5)/mask.shape[0]])

def assess(plan,notes,plates,subjects,cards):
    """Decide which evidence earns a tracking pass before decorative effects."""
    import vlog23_motion as dyn
    shots=plan['shots']; decisions={}
    for i,s in enumerate(shots):
        key=s['id']; n=notes[key]; v=n.get('visual',{})
        beat=s.get('beat',{}); p=beat.get('pressure',0)
        before=shots[i-1].get('beat',{}) if i else {}
        after=shots[i+1].get('beat',{}) if i+1<len(shots) else {}
        delta=p-before.get('pressure',p)
        drop=p-after.get('pressure',p)
        changed=any(b and b.get('feeling')!=beat.get('feeling') for b in (before,after))
        echo=any(other is not s and other.get('beat',{}).get('feeling')!=beat.get('feeling')
                 and (s.get('motif') and s['motif']==other.get('motif') or
                      beat.get('gesture') and beat['gesture']==other.get('beat',{}).get('gesture'))
                 for other in shots)
        d=decisions[key]=dict(priority=0,pressure_change=delta,release=drop,echo=echo)
        if s['role']=='rest' or not p or v.get('purpose')=='hold' or v.get('safe') is False:
            d['hold']='原镜承载停顿或素材不宜重组'
        elif plan['arc']=='quiet' and p<3:
            d['hold']='平静段落保留现场'
        elif delta<0 and p<=1 and (s['role']=='close' or not echo):
            d['hold']='情绪已落下，给观众时间看原画'
        elif key in subjects and n['motion']['safe']:
            pool=dyn.selections(plan,cards,{a['id']:a['motion'] for a in plates},s,n['motion'],set())
            d['backgrounds']=len(pool)
            if len(pool)>=2:
                if not echo and not changed and not delta and not drop and (before or after or p<=1):
                    d['hold']='同一感受尚未发生变化'
                else:
                    d.update(priority=3+int(echo)+.5*max(0,delta,drop),
                             intent='同一动作承载不同感受' if echo else
                             '动作后留出余韵' if drop>0 else '让环境变化跟着动作推进')
            elif not v and not plates and p>=2 and s['n']>=34:
                # No background story was proposed. A visible, meaningful gesture can stand alone.
                from vlog24 import witnessed
                gesture=beat.get('gesture') or ''
                detail=beat.get('detail') or ''
                if (n.get('meaning','').strip() and witnessed(gesture,detail)
                    and n['motion']['subject'] in detail and (p>=3 or changed or delta or drop or echo)):
                    d.update(local_detail=True,intent='动作本身承载情绪，在现场辨认主体')
                else:d['missing']='核实这个动作对当前叙事的意义'
            else:d['missing']='缺少同一经历下两个独立的安全空景'
        elif (p>=2 and 'motion' not in n and (beat.get('gesture') or
              v.get('purpose')=='relate' or v.get('point') and echo)):
            d['missing']='核实独立主体、动作和同一经历的安全空景'
    return decisions

def conflicts(s,other,decision,arc,bpm):
    gap=max(other['at']-s['at']-s['n'],s['at']-other['at']-other['n'])
    if gap>=12:return False
    m=other.get('motion',{})
    if (not decision['priority'] or arc=='quiet' or 'first' not in m or 'last' not in m
            or not (decision['echo'] or decision['pressure_change'] or decision['release'])):
        return True
    # Bound the entire possible action window, not only its peak.
    peak=s['at']+s['evidence_frame']
    lo=max(s['at'],peak-52)
    hi=min(s['at']+s['n'],peak+53)
    separation=max(other['at']+m['first']-hi,lo-other['at']-m['last'])
    return separation<1800/bpm

def handoff(plan,notes,cards,root,read):
    """Ease a moving subject into an actual following, uncaptioned empty view."""
    import numpy as np
    import vlog23_motion as dyn
    for s,t in zip(plan['shots'],plan['shots'][1:]):
        m=s.get('motion')
        if s.get('tail258'):continue
        if not m or 'layers' not in m or t['role']!='rest' or t.get('motion') or t.get('visual'):continue
        n=notes[t['id']]; scene=n.get('motion',{})
        if (scene.get('kind')!='scene' or not scene.get('safe') or
                scene['thread']!=notes[s['id']]['motion']['thread'] or
                n.get('visual',{}).get('purpose','relate')!='relate' or
                not n.get('visual',{}).get('safe',True)):continue
        if t['beat']['pressure'] or s['beat']['feeling']==t['beat']['feeling']:continue
        c=cards[t['id']]
        if c['quality']<.38 or c.get('intrusion',0)>.18 or c['fps']*t['speed']<29.9:continue
        last=m['last']; tail=s['n']-last
        # Never jump over lost tracking or resume the original shot after a fade.
        if not 3<=tail<=max(4,s['n']//5):continue
        fade=min(round(1800/plan['bpm']*.55),last-s['evidence_frame']-1,m['layers'][-1]['n']-5)
        if fade<6:continue
        offset=last-fade; length=s['n']-offset
        if any(a<t['at']+t['n'] and b>s['at']+offset for a,b,*_ in plan['captions']):continue
        start=t['start']-length*t['speed']/30
        if start<c['start'] or t['at']!=s['at']+s['n']:continue
        layer=dict(crop=t.get('crop'),id=t['id'],take=t['take'],start=start,n=length,speed=t['speed'],offset=offset)
        # Do not reuse any interval that is already on the timeline.
        if any(z['take']==t['take'] and z['start']<t['start'] and
               z['start']+z['n']*z.get('speed',1)/30>start
               for shot in plan['shots'] for z in shot.get('motion',{}).get('layers',[])):continue
        if any(z is not t and z['take']==t['take'] and z['start']<t['start'] and
               z['start']+z['n']*z['speed']/30>start for z in plan['shots']):continue
        masks=dyn.load_masks(root,m)
        try:
            frames=list(read(plan['provided'][t['take']],layer,True))
            if len(frames)!=length or not dyn.compatible(frames[:fade],masks[-fade:],m['kind']=='person'):continue
            if m['kind']=='person':
                import continuity258
                if continuity258.ground(frames[:fade],masks[-fade:],n.get('seen') or n.get('beat',{}).get('detail','')):continue
        except (ValueError,OSError,RuntimeError):continue
        u=np.linspace(0,1,fade,dtype=np.float32)
        masks[-fade:]=np.rint(masks[-fade:]*(1-u*u*(3-2*u))[:,None,None]).astype(np.uint8)
        masks=np.pad(masks,((0,tail),(0,0),(0,0)))
        digest=dyn.save_masks(root,masks)
        m['layers'][-1]['n']-=fade
        m['layers'].append(layer)
        m.update(last=s['n'],alpha=digest,fade=fade)
        t['continuous_from']=s['id']
        yield s,t

