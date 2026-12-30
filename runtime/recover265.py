"""Evidence-preserving retries for the natural-language Vlog lane."""
def enabled(plan):
    return bool(plan.get('engine27') or (plan.get('intent26') or {}).get('recovery265'))

def wording(plan,voice):
    if voice or not enabled(plan):return voice
    reading=plan.get('decision263',{}).get('selected',{}).get('resonance264') or {}
    concept=(reading.get('association') or {}).get('concept')
    return dict(selected=dict(twist=concept or reading.get('entry')),answer=reading.get('answer'))

def wider_seed(frames,peak,spec):
    """Use a longer baseline to locate a single moving region, never to interpolate masks."""
    import cv2 as cv,numpy as np
    import vlog23_track as tr
    if peak<3 or peak+3>=len(frames):raise tr.Reject('动作两侧证据不足')
    center=frames[peak]
    gray=cv.cvtColor(center,cv.COLOR_BGR2GRAY)
    fields=[]
    for j in (peak-3,peak+3):
        other=cv.cvtColor(frames[j],cv.COLOR_BGR2GRAY)
        if cv.absdiff(gray,other).mean()>55:raise tr.Reject('动作跨越切点')
        f=tr.flow(gray,other)
        fields.append(f-tr.background_flow(f,np.zeros_like(gray)))
    a,b=fields
    mag=np.minimum(np.linalg.norm(a,axis=2),np.linalg.norm(b,axis=2))
    moving=(mag>max(1.1,float(np.median(mag))*2.8))&((a*b).sum(axis=2)<0)
    human=tr.people(frames[peak-3:peak+1])[-1] if spec['kind'] in ('person','held') else None
    region=human>128 if spec['kind']=='person' else moving
    shape=cv.morphologyEx(np.uint8(region),cv.MORPH_CLOSE,np.ones((9,9),np.uint8))
    count,labels,stats,_=cv.connectedComponentsWithStats(shape)
    if spec['kind']=='person' and sum(stats[1:,4]>=shape.size*.006)!=1:
        raise tr.Reject('不能唯一确认行人')
    points=[]
    for i in range(1,count):
        if not .012<stats[i,4]/shape.size<.71:continue
        inside=labels==i
        if moving[inside].mean()<.22:continue
        seed=inside
        if spec['kind']=='held':
            # The object must touch a segmented hand, and have a distinct non-hand core.
            from continuity258 import connected
            if connected(np.uint8(inside)*255,human) is None:continue
            seed=inside & (human<70)
        dist=cv.distanceTransform(np.uint8(seed),cv.DIST_L2,3)
        _,radius,_,(x,y)=cv.minMaxLoc(dist)
        if radius>=4:points.append([(x+.5)/shape.shape[1],(y+.5)/shape.shape[0]])
    if len(points)!=1:raise tr.Reject('扩大观察间距仍无法确认唯一主体')
    return dict(spec,point=points[0])

def retry(frames,peak,spec,complete,reason):
    import reconsider253 as second,vlog23_track as tr
    trial=dict(strategy='temporal_consensus',accepted=False,trigger='原相邻帧无法核实动作')
    reason.setdefault('trials253',[]).append(trial)
    try:
        # Two new, independent seeds; both must agree through the original evidence frame.
        masks,energy=second.agree(frames,peak,spec,locate=wider_seed)
        result=complete(masks,energy)
    except tr.Reject as exc:
        trial['reason']=str(exc)
        raise
    trial.update(accepted=True,verified_frames=result[3]-result[2],evidence=peak)
    reason['location']=trial['strategy']
    return result

def local_focus(frames,masks,lo,hi,left,shot,plan,root,reason):
    """Use only a reviewed mask in the original environment if replacement plates failed."""
    import cv2 as cv,numpy as np
    import vlog23_motion as dyn,steady223
    policy=plan.get('intent26') or {'avoid':[]}
    if ('detail' in policy['avoid'] or shot['beat']['pressure']<2 or hi-lo<16
        or shot['role'] in ('rest','close') or len(frames)!=shot['n'] or left
        or any(t['strategy']=='caption_band' and t['accepted'] for t in reason.get('trials253',[]))):return
    peak=shot['evidence_frame']
    if not lo<=peak<hi:return
    gray=np.stack([cv.cvtColor(x,cv.COLOR_BGR2GRAY) for x in frames])
    stable=steady223.plan(gray)
    if stable['reason'] in ('abrupt_motion','cut_or_occlusion') or stable['zoom']>1.11:return
    densities=[]
    for j in (lo,peak,hi-1):
        bg=cv.dilate(masks[j],np.ones((13,13),np.uint8))<60
        if bg.mean()<.2:return
        densities.append(float(np.mean(cv.Canny(gray[j],55,145)[bg]>0)))
    if np.median(densities)<.03:return
    effect=dict(method='isolate',first=lo,last=hi,alpha=dyn.save_masks(root,masks[lo:hi]),
                reason='背景无法安全替换，在原景中保留主体清晰度并减弱周围干扰')
    if stable['mode']=='steady':effect['stabilizer']=stable
    return effect
