"""Evidence checks in proxy coordinates. No template, media lookup or output authorization."""
import cv2 as cv
import numpy as np

def alignment(a,b):
    # Match widely spread landmarks, not a point light, watermark or repeated corner.
    orb=cv.ORB_create(nfeatures=380,edgeThreshold=9,fastThreshold=10)
    ka,da=orb.detectAndCompute(a,None)
    kb,db=orb.detectAndCompute(b,None)
    if da is None or db is None or min(len(da),len(db))<20:return 0
    pairs=[(p.queryIdx,p.trainIdx) for p,q in cv.BFMatcher(cv.NORM_HAMMING).knnMatch(da,db,k=2)
           if p.distance<.72*q.distance and p.distance<60]
    if len(pairs)<16:return 0
    x=np.float32([ka[i].pt for i,j in pairs])
    y=np.float32([kb[j].pt for i,j in pairs])
    matrix,inliers=cv.estimateAffinePartial2D(x,y,ransacReprojThreshold=2.5)
    if matrix is None or inliers.sum()<14 or inliers.mean()<.75:return 0
    spread=np.ptp(x[inliers.ravel()>0],axis=0)
    if np.min(spread/np.array(a.shape[:2][::-1]))<.32:return 0
    scale=np.linalg.norm(matrix[:,0])
    if not .75<scale<1.35 or abs(matrix[1,0])/scale>.17:return 0
    return 1 if matrix[0,0]>0 else -1

def orientation(views,cards):
    """A relative outlier must disagree with two separately captured matching views."""
    if len({c['take'] for c in cards.values()})<3:return []
    small={k:cv.resize(v[1],(12,20),interpolation=cv.INTER_AREA).astype('float32') for k,v in views.items()}
    hints=[]
    for key,row in views.items():
        rev=small[key][::-1,::-1]
        near=sorted((float(np.abs(v-rev).mean()),k) for k,v in small.items()
                    if cards[k]['take']!=cards[key]['take'])
        voters={}
        for dist,k in near[:5]:
            if dist>38:break
            take=cards[k]['take']
            if take in voters:continue
            if sum(alignment(a,b)==-1 for a,b in zip(row,views[k]))>=2:
                voters[take]=k
        if len(voters)>=2:hints.append(dict(id=key,relative_to=list(voters.values())))
    return hints

def oriented(reader,ids):
    flip=set(ids)
    def read(src,s,proxy=False):
        seq=reader(src,s,proxy)
        if s.get('id') in flip:return (cv.rotate(x,cv.ROTATE_180) for x in seq)
        return seq
    read.rotations27=bool(flip)
    return read

def exit_verified(images,mask):
    """Certify outward motion across the border, never infer an exit from a failed track."""
    if not 3<=len(images)<=25:return False
    gray=[cv.cvtColor(f,cv.COLOR_BGR2GRAY) for f in images]
    core=np.uint8(mask>160)*255
    pts=cv.goodFeaturesToTrack(gray[0],120,.007,4,mask=core)
    if pts is None or len(pts)<10:return False
    h,w=core.shape
    n=len(pts)
    passed=np.zeros(4,int)
    for a,b in zip(gray,gray[1:]):
        if cv.absdiff(a,b).mean()>50:return False
        nxt,ok,_=cv.calcOpticalFlowPyrLK(a,b,pts,None)
        back,valid,_=cv.calcOpticalFlowPyrLK(b,a,nxt,None)
        good=(ok.ravel()>0)&(valid.ravel()>0)&(np.linalg.norm(back-pts,axis=2).ravel()<1.6)
        x,y=pts[:,0].T
        u,v=nxt[:,0].T
        out=np.stack([(u<=3)&(x-u>1),(u>=w-4)&(u-x>1),(v<=3)&(y-v>1),(v>=h-4)&(v-y>1)])
        passed+=(out&good).sum(axis=1)
        pts=nxt[good&~out.any(axis=0)]
        if not len(pts):break
    return bool(passed.max()>=.84*n and len(pts)<=.06*n)

def guard_tail(shot,hi,masks,frames,left,tail,report):
    if not tail:return
    first=shot['n']-tail['n']+tail['trim']
    continuous=(tail['take']==shot['take'] and tail['speed']==shot['speed']
                and abs(tail['start']-shot['start']-first*shot['speed']/30)<.001)
    if continuous:return tail
    visible=hi-1-left
    can_follow=0<=visible<first-left<=len(frames)
    passed=can_follow and exit_verified(frames[visible:first-left],masks[hi-1])
    report['exit27']=dict(cut=first-tail['trim'],verified=passed,
        action='keep' if passed else 'restore_source',candidate=tail['id'])
    if passed:return tail
    for k in ('trim','first','tail'):report.pop(k,None)
    report['lead_skip']='补时切点无法证实主体出画，恢复连续原镜并保留动态换景'

def alternates(plan,req,cards,brief,evaluate,failed):
    # Only spend another pass when an approved observation genuinely differs.
    import work254
    rows={v['id']:v for v in brief['observations']}
    tried=set()
    records=[]
    def covered(p):
        return {s['slot'] for s in p['shots'] if len(s.get('motion',{}).get('layers',[]))>=2}
    while len(records)<2:
        missing=failed(plan)
        declined={v['id'] for v in plan['visual_review'] if v.get('declined')}
        choices=[]
        for shot in plan['shots']:
            slot=shot['slot']
            old=rows[shot['id']]
            spec=old.get('motion') or {}
            if not spec.get('safe') or not old['beat']['pressure']:continue
            if slot not in missing and (shot['id'] not in declined or slot in covered(plan)):continue
            for key,v in rows.items():
                if key in tried or key==shot['id'] or v['slot']!=slot:continue
                m=v.get('motion',{})
                if not m.get('safe') or not v['beat']['pressure']:continue
                if any(m.get(k)!=spec.get(k) for k in ('kind','subject','thread')):continue
                choices.append((slot not in missing,-cards[key]['quality'],slot,shot['id'],key))
        if not choices:break
        _,_,slot,old,key=min(choices)
        tried.update((old,key))
        allowed={s['id'] for s in plan['shots'] if s['slot']!=slot}|{key}
        record=dict(slot=slot,original=old,candidate=key,accepted=False,reason='原动作或补时未通过')
        records.append(record)
        try:
            trial=work254.timeline(req,cards,brief,set(rows)-allowed)
            evaluate(trial)
        except ValueError as exc:
            record['reason']=str(exc)[:140]
            continue
        if (covered(plan)<=covered(trial) and failed(trial)<=missing
            and (covered(plan)<covered(trial) or failed(trial)<missing)
            and not set(work254.issues(trial))-set(work254.issues(plan))):
            plan=trial
            record['accepted']=True
        else:record['reason']='替代方案无改善或丢失已有动作'
    plan['alternate254']=records
    return plan

def prepare(plan,inverted,hints):
    plan['inverted27']=inverted
    audit=plan['audit27']=dict(cuts=[],issues=[],repairs=[],relative_inversion=hints)
    used=set()
    for s in plan['shots']:
        used.add(s['id'])
        used.update(x['id'] for x in s.get('motion',{}).get('layers',[]))
        if s.get('tail258'):used.add(s['tail258']['id'])
        used.update(s.get('visual',{}).get('rig',{}).get('ids',[]))
    for key in sorted(used.intersection(inverted)):
        audit['repairs'].append(dict(id=key,action='rotate180',source='board_review'))
    for hint in hints:
        if hint['id'] in used and hint['id'] not in inverted and not set(hint['relative_to']).intersection(inverted):
            audit['issues'].append(hint['id']+' 与两组实景方向相反，请核图补交 inverted27 或换用其他候选')
    for row in plan.get('motion_review',[]):
        check=row.get('review258',{}).get('exit27')
        if check and not check['verified']:
            audit['repairs'].append(dict(check,id=row['id']))
        for t in row.get('trials253',[]):
            if t.get('strategy')=='reschedule27' and t.get('committed'):
                audit['repairs'].append(dict(t,id=row['id']))
    for v in plan.get('alternate254',[]):
        if v.get('accepted'):audit['repairs'].append(dict(v,action='alternate'))

def boundary(prev,cur,left,right):
    common=(left>180)&(right>180)
    overlap=common.sum()/max(1,min((left>180).sum(),(right>180).sum()))
    delta=float(np.median(cv.absdiff(prev,cur)[common])) if common.any() else 255.
    return float(overlap),delta,bool(overlap<.27 or delta>60)

def retime(bounds,source,masks,reason):
    if not source or len(bounds)<3:return bounds
    frames,left=source
    new=bounds[:]
    def safe(i):
        return not boundary(frames[i-left-1],frames[i-left],masks[i-1],masks[i])[2]
    for j,cut in enumerate(bounds[1:-1],1):
        if safe(cut):continue
        options=(i for i in range(cut-4,cut+5) if new[j-1]+5<=i<=bounds[j+1]-5 and safe(i))
        chosen=min(options,key=lambda i:abs(cut-i),default=None)
        reason.setdefault('trials253',[]).append(dict(strategy='reschedule27',trigger='切点主体不连续',
            accepted=chosen is not None,original=cut,replacement=chosen))
        if chosen is None:return []
        new[j]=chosen
    return new

def scan(shot,frames,root,report):
    """Inspect actual composited proxy pixels on both sides of each plate boundary."""
    import vlog23_motion as dyn
    m=shot.get('motion')
    if not m:return
    alpha=dyn.load_masks(root,m)
    for b in m['layers'][1:]:
        cut=b['offset']
        if 'fade' in m and b is m['layers'][-1]:continue
        j=cut-m['first']
        if not 0<j<len(alpha):raise ValueError('换景切点越界')
        overlap,delta,suspect=boundary(frames[cut-1],frames[cut],alpha[j-1],alpha[j])
        report['cuts'].append(dict(id=shot['id'],frame=shot['at']+cut,shared=round(float(overlap),3),
                                   median_change=round(delta,2),risk=bool(suspect)))
        if suspect:report['issues'].append(f"{shot['id']} 第{shot['at']+cut}帧主体可能瞬移或残缺，请改用同一动作的其他候选")
    if shot.get('tail258'):
        t=shot['n']-shot['tail258']['n']
        if not m['last']<=t<shot['n']:raise ValueError('补时边界越界')
        report['cuts'].append(dict(id=shot['id'],frame=shot['at']+t,kind='tail',
                 pixel_change=round(float(cv.absdiff(frames[t-1],frames[t]).mean()),2)))
