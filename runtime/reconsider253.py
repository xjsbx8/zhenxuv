"""Bounded second look at the current take. No project history, file lookup or new source."""
import re
import cv2 as cv
import numpy as np
import vlog23_track as track


def group_requested(spec, beat):
    """An explicit observed relationship is necessary. Two detections alone never suffice."""
    if spec['kind']!='person' or 'point' in spec:
        return False
    detail=beat.get('detail','')
    if not spec.get('subject') or spec['subject'] not in detail:
        return False
    if re.search('疑似|可能|似乎|看不清|路人|不是|没有|单独|一人|独自|三人|人群',detail):
        return False
    return bool(re.search(r'两(?:个)?人|二人|俩人|两位|他俩|她俩|并肩|手牵手|双人|一对|\b(?:pair|both|two people)\b',
                          spec['subject']+' '+beat.get('gesture',''),re.I))


def _parts(alpha):
    h,w=alpha.shape
    n,labels,stats,_=cv.connectedComponentsWithStats(np.uint8(alpha>128))
    ids=[k for k in range(1,n) if stats[k,4]>.006*alpha.size]
    if len(ids)!=2:return
    a,b=sorted(ids,key=lambda k:stats[k,0])
    x,y,dx,dy,area=stats[a]
    u,v,du,dv,area2=stats[b]
    if (min(x,u,y,v)<=0 or max(x+dx,u+du)>=w or max(y+dy,v+dv)>=h or
        not .25<area/area2<4 or u-(x+dx)>.27*w or
        abs((y+dy)-(v+dv))>.26*max(dy,dv) or min(dy,dv)<.10*h or
        (area+area2)/alpha.size>.65):return
    return [labels==a,labels==b]


def _agreement(lhs,rhs):
    return np.count_nonzero(lhs&rhs)/max(1,np.count_nonzero(lhs|rhs))


def pair(frames,peak):
    """Track *both* silhouettes independently and stop at the first ambiguous frame."""
    start=max(0,peak-23);end=min(len(frames),peak+24)
    alphas=track.people(frames[start:end])
    parts=[_parts(a) for a in alphas]
    gray=[cv.cvtColor(f,cv.COLOR_BGR2GRAY) for f in frames[start:end]]
    p=peak-start
    if not 2<=p<len(gray)-2:raise track.Reject('共同动作两侧缺少可核对画面')
    if not parts[p]:raise track.Reject('成组观察与画面人数、位置或边缘不一致')
    masks=[None]*len(frames);action=np.zeros(len(frames))
    y,x=np.indices(gray[0].shape,dtype=np.float32)
    def store(j):
        region=np.uint8(np.logical_or(*parts[j]))
        masks[start+j]=alphas[j]*cv.dilate(region,np.ones((5,5),np.uint8))
    store(p)
    for sign in (-1,1):
        for j in range(p+sign,len(gray) if sign>0 else -1,sign):
            prev=j-sign
            if not parts[j] or cv.absdiff(gray[prev],gray[j]).mean()>48:break
            flow=track.flow(gray[j],gray[prev])
            mx=x+flow[:,:,0];my=y+flow[:,:,1]
            rim=np.uint8(np.logical_or(*parts[j]))*255
            try:
                residual=flow-track.background_flow(flow,cv.dilate(rim,np.ones((13,13),np.uint8)))
            except track.Reject:break
            dist=cv.absdiff(frames[start+j],cv.remap(frames[start+prev],mx,my,cv.INTER_LINEAR))
            vectors=[];energy=[]
            for now,before in zip(parts[j],parts[prev]):
                warped=cv.remap(np.uint8(before),mx,my,cv.INTER_NEAREST)>0
                if (_agreement(warped,now)<.72 or
                    np.median(dist[now].max(axis=1))>36 or not .76<now.sum()/before.sum()<1.32):break
                vectors.append(np.median(residual[now],axis=0))
                energy.append(float(np.percentile(np.linalg.norm(residual[now],axis=1),76)))
            if len(vectors)!=2:break
            v,w=vectors
            if np.dot(v,w)<-.15 or np.linalg.norm(v-w)>max(1.25,.72*max(energy)):break
            action[start+j]=min(energy)
            store(j)
    action[peak]=min(action[peak-1],action[peak+1])
    if (not all(m is not None for m in masks[peak-2:peak+3]) or
            sum(m is not None for m in masks)<10):
        raise track.Reject('同伴轨迹出现遮挡、分离或身份变化')
    return masks,action


def agree(frames,peak,spec,locate=None):
    """Independent points before and after an action must track back to the same pixels."""
    import vlog248
    left=max(0,peak-18);right=min(len(frames),peak+19)
    chunk=frames[left:right];p=peak-left
    if not 4<=p<len(chunk)-4:raise track.Reject('缺少动作两侧的独立证据')
    result=[]
    # No inherited coordinates at a different instant.
    free={k:v for k,v in spec.items() if k!='point'}
    for anchor in (p-3,p+3):
        found=(locate or vlog248.locate)(chunk,anchor,free)
        masks,action=track.trace(chunk,anchor,found)
        if any(m is None for m in masks[p-3:p+4]):raise track.BrokenAnchor('前后追踪未穿过原证据帧')
        result.append((masks,action))
    (ma,ea),(mb,eb)=result
    common=[None]*len(frames)
    energy=np.zeros(len(frames))
    for j,(a,b) in enumerate(zip(ma,mb)):
        if a is None or b is None or _agreement(a>128,b>128)<.77:continue
        common[left+j]=cv.min(a,b)
        energy[left+j]=min(ea[j],eb[j])
    if any(m is None for m in common[peak-3:peak+4]):
        raise track.Reject('两侧追踪对同一主体的轮廓不一致')
    if 'point' in spec:
        x,y=spec['point'];h,w=common[peak].shape
        if common[peak][int(h*y),int(w*x)]<128:raise track.Reject('交叉追踪偏离原观察点')
    return common,energy


def window(frames,peak,a,tracker,shot,plan,left,reason):
    import vlog248,vlog23_motion as dyn,recover265
    local_peak=peak-left
    grouped=group_requested(a,shot['beat'])
    def complete(local,values):
        masks=[None]*left+local+[None]*(shot['n']-left-len(local))
        energy=np.pad(values,(left,shot['n']-left-len(local)))
        try:
            lo,hi=dyn.window(masks,energy,shot,plan,peak)
        except track.Reject:
            if not (plan.get('script254') or recover265.enabled(plan)) or masks[peak] is None:raise
            # Test a different band only on auto-laid-out text. Never move the evidence frame.
            cap=next((c for c in plan['captions'] if c[0]<=shot['at']+peak<c[1]),None)
            if not cap:raise
            cy=.735 if cap[2]<.5 else .24
            r=(len(cap[4])*cap[3]*.76+22)/1920
            start,end=int((cy-r)*480),int((cy+r)*480)
            if any(m is not None and np.any(m[start:end]>100) for m in local):raise
            if any(cv.Canny(cv.cvtColor(f[start:end],cv.COLOR_BGR2GRAY),60,160).mean()>30
                   for f in frames[::5]):raise
            new=list(cap);new[2]=cy
            alt=dict(plan,captions=[new if c is cap else c for c in plan['captions']])
            lo,hi=dyn.window(masks,energy,shot,alt,peak)
            reason.setdefault('trials253',[]).append(dict(strategy='caption_band',accepted=True,
                trigger='核对另一处字幕区域后主体动作可完整展示',cy=cy,caption=cap[0]))
        return masks,energy,lo,hi
    spec=a
    try:
        spec=vlog248.locate(frames,local_peak,a)
        reason['location']='agent' if 'point' in a else 'flow'
        if grouped:raise track.Reconsider('单目标无法代表已观察到的共同动作')
        return complete(*tracker(frames,local_peak,spec))
    except (track.Reconsider,track.MultipleRegions) as err:
        adaptive=(recover265.enabled(plan) and tracker is track.trace and not grouped
                  and a['safe'] and shot['beat']['pressure']>=2)
        if isinstance(err,track.MultipleRegions) and not (adaptive and a['kind']=='held'):raise
        if adaptive and (a['kind']=='person' or isinstance(err,track.MultipleRegions)):
            return recover265.retry(frames,local_peak,spec,complete,reason)
        if (tracker is not track.trace or shot['beat']['pressure']<2 or not a['safe']
            or (a['kind']=='person' and not grouped)):raise
        trial=dict(trigger=str(err),strategy='co_motion' if grouped else 'bidirectional',accepted=False)
        reason.setdefault('trials253',[]).append(trial)
        try:
            if grouped:local,values=pair(frames,local_peak)
            else:local,values=agree(frames,local_peak,spec)
            result=complete(local,values)
        except track.Reject as rejected:
            trial['reason']=str(rejected)
            if adaptive and (isinstance(rejected,(track.Reconsider,track.BrokenAnchor)) or
                             isinstance(rejected,track.MultipleRegions) and a['kind']=='held'):
                return recover265.retry(frames,local_peak,spec,complete,reason)
            raise
        except (OSError,ImportError,RuntimeError,ValueError,cv.error) as err:
            trial['reason']='复核不可用 '+type(err).__name__
            raise
        reason['location']=trial['strategy']
        trial.update(accepted=True,verified_frames=result[3]-result[2],evidence=peak)
        return result


def place(pool,plan,cards,brief,read,masks,energy,shot,kind,lo,hi,reason,source=None):
    """Keep the action window. Retry a failed greedy match with a constrained assignment."""
    import vlog23_motion as dyn
    from vlog23_story import POINT
    samples={v['id']:v['beat']['sample'] for v in brief['observations'] if v['id'] in pool}
    bounds=dyn.schedule(lo,hi,energy,shot,plan,len(pool))
    def review_cuts(cuts):
        if not plan.get('engine27'):return cuts
        import audit27
        return audit27.retime(cuts,source,masks,reason)
    bounds=review_cuts(bounds)
    slots=list(zip(bounds,bounds[1:]))
    previous=[l for s in plan['shots'] for l in (s.get('motion') or {}).get('layers',[])]
    previous.extend(s['tail258'] for s in plan['shots'] if s.get('tail258'))
    import continuity258 as review
    details={v['id']:v.get('seen') or v.get('beat',{}).get('detail','') for v in brief['observations']}
    cache={};thumbnails={};shifts=set()
    def distinct(layer,layers):
        # Ignore the area the foreground hides. An inventory ID isn't evidence of a change.
        pic,clear=thumbnails[layer['id'],layer['offset']]
        for old in layers:
            other,free=thumbnails[old['id'],old['offset']]
            both=clear&free
            if both.mean()<.15 or cv.absdiff(pic,other)[both].mean()<7:return False
        return True
    def match(key,slot):
        if (key,slot) in cache:return cache[key,slot]
        start,end=slot
        c=cards[key];size=end-start
        if (c['end']-c['start'])*30 < size+2:
            cache[key,slot]=None
            return
        point=c['start']+(c['end']-c['start'])*POINT[samples[key]]
        t=max(c['start'],min(point-size/60,c['end']-(size+1)/30))
        layer=dict(id=key,crop=c.get('crop'),take=c['take'],start=t,n=size,speed=1.,offset=start)
        if not disjoint(layer,previous):
            cache[key,slot]=None
            return
        value=None
        for delta in (0,-.4,.4):
            if delta:
                import recover265
                adaptive=recover265.enabled(plan)
                token=(key,delta) if adaptive else key
                if source is None or (kind!='person' and not adaptive) or len(shifts)>= (6 if adaptive else 3):break
                if token in shifts:continue
                if not c['start']<=t+delta<=c['end']-(size+1)/30:continue
                shifts.add(token)
                layer=dict(layer,start=t+delta)
                if not disjoint(layer,previous):continue
            if source is not None and kind=='person' and review.obstacle(details[key]):
                reason['review258'].setdefault('excluded',{})[key]='缺少可核实的落脚面'
                break
            bg=list(read(plan['provided'][c['take']],layer,True))
            if not dyn.compatible(bg,masks[start:end],kind=='person'):continue
            if source is not None:
                frames,left=source
                fail=review.ground(bg,masks[start:end],details[key]) if kind=='person' else None
                fail=fail or review.composite(frames[start-left:end-left],bg,masks[start:end])
                if fail:
                    reason['review258'].setdefault('excluded',{})[key]=fail
                    continue
            value=layer
            if delta:value['shift258']=delta
            break
        if value:
            mid=size//2
            thumb=lambda im:cv.resize(im,(27,48),interpolation=cv.INTER_AREA)
            thumbnails[key,start]=thumb(bg[mid]),thumb(masks[start+mid])<48
        cache[key,slot]=value
        return value
    def disjoint(layer,layers):
        return all(x['take']!=layer['take'] or x['start']+x['n']*x.get('speed',1)/30<=layer['start'] or
                   layer['start']+layer['n']/30<=x['start'] for x in layers)
    layers=[]
    remaining=iter(pool)
    for slot in slots:
        for key in remaining:
            layer=match(key,slot)
            if layer and disjoint(layer,layers) and distinct(layer,layers):
                layers.append(layer)
                break
        else:break
    if len(layers)==len(slots) and len(layers)>=2:return layers
    trial=dict(trigger='背景重复、轮廓冲突或时长不匹配',strategy='reassign',accepted=False)
    reason.setdefault('trials253',[]).append(trial)
    # Bound both decoding and search, even on large inventories.
    budget=len(cache)+12
    visits=0
    def assign(target,chosen):
        nonlocal visits
        visits+=1
        if visits>96:return
        if len(chosen)==len(target):return chosen
        for key in pool[:8]:
            if any(v['id']==key for v in chosen):continue
            slot=target[len(chosen)]
            if (key,slot) not in cache and len(cache)>=budget:continue
            layer=match(key,slot)
            if layer and disjoint(layer,chosen) and distinct(layer,chosen):
                found=assign(target,chosen+[layer])
                if found:return found
    for count in dict.fromkeys([len(slots),2]):
        if count<2:continue
        cuts=review_cuts(dyn.schedule(lo,hi,energy,shot,plan,count))
        if len(cuts)<3:continue
        found=assign(list(zip(cuts,cuts[1:])),[])
        if found:
            trial.update(accepted=True,initial=len(layers),revised=len(found),verified_frames=hi-lo)
            return found
    trial['reason']='替换仍无法完整覆盖动作'
    # A valid shorter sequence remains eligible only if it covers the original peak.
    return layers


def proof(plan):
    """Rank actual demonstrations after retries. Never promote proposed-only effects."""
    findings={r['id']:r for r in plan.get('visual_review',[])}
    results=[]
    for s in plan['shots']:
        info=findings.get(s['id'],{})
        if not info or s.get('role')=='rest':continue
        method=info['method'];m=s.get('motion') or {};v=s.get('visual') or {}
        if method=='exchange':
            if len(m.get('layers',[]))<2:continue
            start,end=m['first'],m['last']-m.get('fade',0)
        elif method in ('space','push','isolate') and method==v.get('method'):
            start,end=v.get('first',0),v.get('last',s['n'])
        else:continue
        p=s.get('evidence_frame',-1)
        if not 0<=start<=p<end<=s['n']:continue
        weight=info.get('demand',0)-info.get('attention_load',0)
        results.append(dict(id=s['id'],method=method,frame=s['at']+p,
                            span=[s['at']+start,s['at']+end],value=round(weight,3)))
    return sorted(results,key=lambda v:-v['value'])
