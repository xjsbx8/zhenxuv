"""Object registration and conservative shot stabilization. All lengths in source-proxy pixels."""
import cv2 as cv,numpy as np,math

def follow(a,b,center,shape):
    x,y=center;w,h=shape
    mask=np.zeros_like(a)
    cv.rectangle(mask,(round(x-.42*w),round(y-.44*h)),(round(x+.42*w),round(y+.44*h)),255,-1)
    p=cv.goodFeaturesToTrack(a,85,.01,4,mask=mask)
    if p is None or len(p)<6:return
    p=p.reshape(-1,1,2)
    params=dict(winSize=(19,19),maxLevel=3)
    q,ok,_=cv.calcOpticalFlowPyrLK(a,b,p,None,**params)
    r,good,_=cv.calcOpticalFlowPyrLK(b,a,q,None,**params)
    p,q,r=[t.reshape(-1,2) for t in (p,q,r)]
    keep=(ok.ravel()>0)&(good.ravel()>0)&(np.linalg.norm(r-p,axis=1)<1.3)
    if keep.sum()<max(5,.5*len(p)):return
    d=q[keep]-p[keep]
    reliable=d[np.linalg.norm(d-np.median(d,axis=0),axis=1)<2.7]
    if len(reliable)<max(5,.6*len(d)):return
    move=np.median(reliable,axis=0)
    if np.linalg.norm(move)>min(w,h)*.22:return
    return move

def track(frames,box,peak):
    x,y,w,h=box
    path=np.zeros((len(frames),2),float)
    path[peak]=[x+w*.5,y+h*.5]
    for step in (-1,1):
        for i in range(peak+step,len(frames) if step>0 else -1,step):
            d=follow(frames[i-step],frames[i],path[i-step],(w,h))
            if d is None:return
            path[i]=path[i-step]+d
    return path

def register(items,aspect=16/9):
    # Solve common framing on a grid, one fixed scale per shot, never fill a missing border.
    if len(items)<3:return []
    unit=270.
    best=(-1,None)
    med=np.median([v['center'][0] for v in items])
    for target in np.arange(.65,.93,.025):
        for u in np.arange(.19,.82,.01):
            selected=[]
            for v in items:
                path=v['path'];w,h=v['box'][2:]
                cw=min(unit,max(unit*.74,h*aspect/target));ch=cw/aspect
                scale=h/ch
                if abs(scale-target)>.092 or scale>.94:continue
                pivot=np.array([u,.5])
                dims=np.array([cw,ch])
                orig=path-pivot*dims
                smooth=cv.GaussianBlur(orig.reshape(-1,1,2),(1,5),.88).reshape(-1,2)
                crop=np.clip(smooth,[0,0],[unit-cw,v['height']-ch])
                poses=(path-crop)/dims
                err=float(np.linalg.norm(poses-pivot,axis=1).max())
                if err>.036 or np.any(np.minimum(poses,1-poses)*dims<[w*.455,h*.45]):continue
                # Reject a sharp chase even when the object would be perfectly centered.
                if np.max(np.linalg.norm(np.diff(crop,axis=0)/dims,axis=1))>.048:continue
                merit=v['rank']-err*3-abs(target-scale)*.6
                selected.append((merit,dict(v,crop=np.column_stack([crop,np.full(len(path),cw)]).round(4).tolist(),
                     screen=poses.round(5).tolist(),error=round(err,4),height_ratio=round(scale,4))))
            quality=sum(z[0]+.5 for z in selected)-abs(u-med)*.2
            if quality>best[0]:best=quality,selected
    return [v for score,v in sorted(best[1],key=lambda x:x[1]['k'])]

def wide(frames,cy,aspect=16/9):
    import steady223
    n=len(frames);h,w=frames[0].shape
    height=w/aspect
    top=round(np.clip(cy*h-height/2,0,h-round(height)))
    strips=[g[top:top+round(height)] for g in frames]
    d=[steady223.displacement(a,b) for a,b in zip(strips,strips[1:])]
    valid=np.array([v is not None for v in d])
    if not len(d) or valid.mean()<.8:return
    shifts=np.array([v if v is not None else [0,0] for v in d],float)
    if np.percentile(np.linalg.norm(shifts,axis=1),90)>7:return
    track=np.vstack(([0.,0.],shifts.cumsum(axis=0)))
    # A soft bias to a straight path maintains source direction without hand tremor.
    t=np.linspace(0,1,n)[:,None]
    line=(1-t)*track[0]+t*track[-1]
    drift=track-line
    drift-=np.median(drift,axis=0)
    if np.max(np.abs(drift[:,0]))>19 or np.max(np.abs(drift[:,1]))>28:return
    if np.max(np.abs(drift))<.55:drift*=0
    width=w-2*np.max(np.abs(drift[:,0]))
    base=[(w-width)/2,cy*h-width/aspect/2]
    offsets=np.clip(drift+base,[0,0],[w-width,h-width/aspect])
    return np.column_stack([offsets,np.full(n,width)]).round(4).tolist()

def sample(m,v,n,detail=False):
    from index224 import read
    h=round(m['h']/m['w']*270)
    first=max(0,min(round(v['t']*30)-n//2,int(m['duration']*30)-n-1))
    seq=list(read(m['proxy'],270,h,30,at=first/30,n=n))
    if len(seq)!=n:return
    frames=[cv.cvtColor(im,cv.COLOR_BGR2GRAY) for im in seq]
    entry=dict(v,start=first/30,n=n,height=h,kind='detail' if detail else 'scene')
    if detail:
        mid=n//2
        path=track(frames,v['box'],mid)
        if path is None:return
        entry.update(path=path)
    else:
        crop=wide(frames,v['cy'])
        if crop is None:return
        entry.update(crop=crop)
    return entry
