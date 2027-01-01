"""Bounded translation stabilization for observed visual spans, in output coordinates."""
import subprocess as sp
import cv2 as cv
import numpy as np

W,H=270,480


def orientation_review(rotations):
    from collections import Counter
    counts=Counter(rotations.values())
    return [k for k,v in rotations.items() if counts[(v+180)%360]>=counts[v]]


def displacement(a,b):
    # Forward/backward flow, prefer a coherent high-detail region near the viewer's focus.
    points=cv.goodFeaturesToTrack(a,160,.012,7,blockSize=5)
    if points is None or len(points)<7:return None
    points=points.reshape(-1,1,2)
    params=dict(winSize=(23,23),maxLevel=3)
    q,ok,err=cv.calcOpticalFlowPyrLK(a,b,points,None,**params)
    back,ok2,_=cv.calcOpticalFlowPyrLK(b,a,q,None,**params)
    back=back.reshape(-1,1,2)
    q=q.reshape(-1,1,2)
    keep=(ok.ravel()>0)&(ok2.ravel()>0)&(err.ravel()<25)&(np.linalg.norm(back-points,axis=2).ravel()<1.4)
    if keep.sum()<max(6,len(points)*.35):return None
    p=points[keep,0];v=q[keep,0]-p
    radius=np.linalg.norm(p/[a.shape[1],a.shape[0]]-.5,axis=1)
    center=radius<.295
    if center.sum()>=8:
        # Prefer a well-supported central cluster, never a lone bright point.
        local=v[center]
        good=np.linalg.norm(local-np.median(local,axis=0),axis=1)<2.4
        if good.sum()>=max(6,len(local)*.62):return np.median(local[good],axis=0)
    good=np.linalg.norm(v-np.median(v,axis=0),axis=1)<2.8
    if good.sum()<max(6,len(v)*.56):return None
    return np.median(v[good],axis=0)


def shake(path):
    return float(np.sqrt(np.mean(np.sum(np.diff(path,n=2,axis=0)**2,axis=1))))


def plan(frames):
    n,h,w=frames.shape
    def hold(reason,**stats):
        return dict(mode='hold',reason=reason,zoom=1.,**stats)
    if n<12:return hold('short_span')
    d=[]
    for a,b in zip(frames,frames[1:]):
        motion=displacement(a,b)
        if motion is None and cv.absdiff(a,b).mean()>32:return hold('cut_or_occlusion')
        d.append(motion)
    valid=np.array([x is not None for x in d])
    if valid.mean()<.86 or any(not any(valid[i:i+3]) for i in range(len(valid)-2)):
        return hold('insufficient_tracks')
    v=np.array([x if x is not None else [0.,0.] for x in d])
    for axis in (0,1):
        v[:,axis]=np.interp(np.arange(n-1),np.where(valid)[0],v[valid,axis])
    if np.any(np.abs(v)>np.array([w,h])*.09):return hold('abrupt_motion')
    track=np.vstack(([0.,0.],v.cumsum(axis=0)))
    raw=shake(track)
    stats=dict(reliable_pairs=int(valid.sum()),before=round(raw,4))
    # Smooth only deviations from the path. Linear extrapolation preserves deliberate pans.
    pad=min(12,n//3)
    left=np.arange(-pad,0)[:,None]*np.median(v[:5],axis=0)
    right=track[-1]+np.arange(1,pad+1)[:,None]*np.median(v[-5:],axis=0)
    u=np.arange(-pad,pad+1)
    kernel=np.exp(-.5*(u/(pad*.48))**2)
    extended=np.vstack((left,track,right))
    smooth=np.stack([np.convolve(axis,kernel/kernel.sum(),'valid') for axis in extended.T],axis=1)
    offset=smooth-track
    if raw<.22 or np.max(np.abs(offset))<.72:return hold('already_steady',**stats)
    # A single framing for the entire shot, never a zoom pulse. No reflected borders.
    offset-=np.median(offset,axis=0)
    strength=min(1.,.045/max(1e-8,float(np.max(np.abs(offset)/[w,h]))))
    offset*=strength
    zoom=round(1/(1-2*float(np.max((np.abs(offset)+.45)/[w,h]))),6)
    after=shake(track+offset)*zoom
    if after>raw*.86 or zoom>1.11:return hold('no_safe_gain',**stats)
    candidate=dict(mode='steady',reason='measured_jitter',zoom=zoom,predicted=round(after,4),
                   shifts=np.round(offset/[w,h],7).tolist(),**stats)
    # Track again on the warped proxy. Only compare adjacent valid pairs in both clips.
    corrected=[warp(f,candidate,i) for i,f in enumerate(frames)]
    measured=[displacement(a,b) for a,b in zip(corrected,corrected[1:])]
    common=valid & np.array([m is not None for m in measured])
    pairs=common[:-1]&common[1:]
    if pairs.sum()<.8*(n-2):return hold('recheck_unreliable',**stats)
    def rms(m):
        delta=np.diff(m,axis=0)[pairs]
        return float(np.sqrt(np.mean(np.sum(delta**2,axis=1))))
    final=rms(np.array([m if m is not None else [0.,0.] for m in measured]))
    if final>rms(v)*.86:return hold('recheck_no_gain',**stats)
    candidate.update(after=round(final,4),matched_before=round(rms(v),4),compared=int(pairs.sum()))
    return candidate


def proxy(cfg,e):
    k=e['take'];n=e['end']-e['start']
    filters=['fps=30',f'scale={W}:{H}:force_original_aspect_ratio=decrease:force_divisible_by=2',
             f'pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color=0x101114',cfg.get('chains',{}).get(k),
             'tpad=stop_mode=clone:stop_duration=0.1']
    raw=sp.check_output(['ffmpeg','-v','error','-nostdin','-threads','4','-ss',str(e['start']/30),
        '-i',str(cfg['files'][k]),'-an','-vf',','.join(f for f in filters if f),'-frames:v',str(n),
        '-pix_fmt','gray','-f','rawvideo','-'],timeout=150)
    if len(raw)!=n*W*H:raise ValueError('防抖代理帧数与实拍片段不一致')
    return np.frombuffer(raw,np.uint8).reshape(n,H,W)


def warp(frame,policy,i):
    if policy['mode']!='steady':return frame
    z=policy['zoom'];dx,dy=policy['shifts'][i]
    h,w=frame.shape[:2]
    M=np.array([[z,0,(1-z)*(w-1)/2+z*dx*w],[0,z,(1-z)*(h-1)/2+z*dy*h]],np.float64)
    return cv.warpAffine(frame,M,(w,h),flags=cv.INTER_CUBIC,borderMode=cv.BORDER_REPLICATE)


def prepare(cfg,events):
    import anchor223
    previous=region=None
    for e in events:
        if not e.get('visual_span') or e.get('insert284'):continue
        frames=proxy(cfg,e)
        p=plan(frames)
        head=warp(frames[0],p,0)
        tail=warp(frames[-1],p,len(frames)-1)
        if e.get('relay223'):
            def content(f):
                y,x=np.where(f>27)
                if not len(x):return anchor223.signature(f)
                return anchor223.signature(f[y.min():y.max()+1,x.min():x.max()+1])
            if previous is not None:
                match=anchor223.correspondence(previous,content(head))
                if not match:return False
                here=(match['x'],match['y'])
                if region is not None and here!=region:return False
                region=here
                p['match']=match
            previous=content(tail)
        e['layout19']['steady223']=p
    return True


def summary(e):
    policy=e.get('layout19',{}).get('steady223') or {}
    return {k:v for k,v in policy.items() if k!='shifts'}
