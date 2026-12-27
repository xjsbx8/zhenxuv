"""Local motion in a take without dialogue. Never infer an action's meaning from motion."""
import math
import numpy as np
import cv2 as cv


def local_change(a,b):
    p=cv.goodFeaturesToTrack(a,180,.015,6)
    if p is None or len(p)<12:return
    q,state,_=cv.calcOpticalFlowPyrLK(a,b,p,None)
    back,ok,_=cv.calcOpticalFlowPyrLK(b,a,q,None)
    use=(state*ok).ravel().astype(bool)&(np.linalg.norm(p-back,axis=2).ravel()<1.4)
    if use.sum()<10:return
    M,mask=cv.estimateAffinePartial2D(p[use],q[use],ransacReprojThreshold=2.4)
    if M is None or mask.mean()<.32 or not .9<np.linalg.norm(M[0,:2])<1.1:return
    h,w=a.shape
    diff=cv.absdiff(cv.warpAffine(a,M,(w,h),borderMode=cv.BORDER_REPLICATE),b)
    diff[:5,:]=diff[-5:,:]=diff[:,:5]=diff[:,-5:]=0
    if (diff>30).mean()>.32:return
    mask=cv.morphologyEx((diff>25).astype('uint8'),cv.MORPH_CLOSE,np.ones((7,7),np.uint8))
    contours,_=cv.findContours(mask,cv.RETR_EXTERNAL,cv.CHAIN_APPROX_SIMPLE)
    if not contours:return
    x,y,l,r=cv.boundingRect(max(contours,key=cv.contourArea))
    fraction=l*r/(h*w)
    if not .003<fraction<.48:return
    patch=diff[y:y+r,x:x+l]
    strength=float(np.sum(np.maximum(patch.astype(float)-20,0))/(h*w))
    if strength<.12:return
    return dict(strength=round(strength,4),rect=[round(v,4) for v in (x/w,y/h,l/w,r/h)])


def near(a,b):
    x,y,w,h=a['rect']
    l,t,u,v=b['rect']
    return abs(x+w/2-l-u/2)<(w+u)/2+.04 and abs(y+h/2-t-v/2)<(h+v)/2+.04


def scan(frames,fps,limit=8):
    gray=[cv.GaussianBlur(cv.cvtColor(cv.resize(x,(180,320),interpolation=cv.INTER_AREA),cv.COLOR_BGR2GRAY),(3,3),0) for x in frames]
    hits=[None]+[local_change(a,b) for a,b in zip(gray,gray[1:])]
    chosen=[]
    for i in sorted(range(1,len(hits)),key=lambda i:-(hits[i] or {}).get('strength',0)):
        row=hits[i]
        if not row or any(abs(o['frame']-i)<fps*.85 for o in chosen):continue
        adjacent=[j for j in (i-1,i+1) if 0<j<len(hits) and hits[j] and near(row,hits[j])]
        if not adjacent:continue
        chosen.append(dict(**row,frame=i,source_ms=round(1000*i/fps),fps=fps,
                           span_ms=[round(1000*(min([i]+adjacent)-1)/fps),round(1000*max([i]+adjacent)/fps)]))
        if len(chosen)>=limit:break
    return sorted(chosen,key=lambda r:r['frame'])


def sheet(frames,cues,dest,source):
    # Per-event samples from the same decode used by the detector.
    rows=[]
    for c in cues:
        i=c['frame']
        images=[]
        for j in (max(0,i-2),i,min(len(frames)-1,i+2)):
            frame=cv.resize(frames[j],(162,288),interpolation=cv.INTER_AREA)
            images.append(frame)
        row=np.vstack((np.full((27,486,3),20,np.uint8),np.hstack(images)))
        token=f"{source}  {c['id']}  {c['source_ms']} ms"
        cv.putText(row,token,(8,19),cv.FONT_HERSHEY_SIMPLEX,.53,(232,232,232),1,cv.LINE_AA)
        rows.append(row)
    if rows:
        while len(rows)%2:rows.append(np.zeros_like(rows[0]))
        montage=np.vstack([np.hstack(rows[j:j+2]) for j in range(0,len(rows),2)])
        dest.write_bytes(cv.imencode('.jpg',montage,[cv.IMWRITE_JPEG_QUALITY,92])[1])


def windows(cues,duration):
    # Include separated regions of the take even if the scene never moves.
    intervals=[[max(0,c['source_ms']/1000-.72),min(duration,c['source_ms']/1000+.8)] for c in cues]
    intervals.extend([[max(0,t-.5),min(duration,t+.5)] for t in (0,duration*.5,duration)])
    out=[]
    for start,end in sorted(intervals):
        if out and start<=out[-1][1] and end-out[-1][0]<=2:out[-1][1]=max(out[-1][1],end)
        else:
            if out:start=max(start,out[-1][1])
            if end>start:out.append([start,end])
    return [(-1,a,b) for a,b in out]


def choose(e,scene,files):
    import narrative20
    src=e['evidence_take']
    if src==e['take'] or src not in files or scene.get('creative_moments') or not scene.get('silent20'):
        raise ValueError('未核实为无口播辅助素材')
    facts=e['motion20']
    if facts.get('privacy')!='clear' or not str(facts.get('seen') or '').strip():
        raise ValueError('动作缺少画面依据或隐私核准')
    if e.get('document_context') or e.get('intent')!='demonstrate' or e.get('action20'):
        raise ValueError('动作证据不能替代文档保护或其他动作锚点')
    if narrative20.outcome(''.join(r[2] for r in e['lines'])):
        e['declined20']='画面变化无法证明所述成败，保留原话待核对'
        return
    anchor=narrative20.timing(e)
    n=e['end']-e['start']
    if not facts.get('event') and len(scene['silent20'])>1:
        e['declined20']='多个动作尚未区分，保留口播'
        return
    options=[]
    for cue in scene['silent20']:
        if facts.get('event') and facts['event']!=cue['id']:continue
        peak=round(cue['source_ms']*.03)
        # Keep the 15 Hz verification grid anchored to source zero, including after a re-cut.
        start=max(0,peak-anchor['frame'])
        start-=start%2
        lo,hi=cue['span_ms']
        if start+n>math.floor(30*scene['duration']) or peak-start>=n:continue
        if abs(peak-start-anchor['frame'])>3 or start>lo*.03+.5 or start+n<hi*.03:continue
        options.append((cue['strength'],cue,start))
    if not options:
        e['declined20']='无完整、同步且已核对的动作，保留口播'
        return
    if len(options)>1:
        e['declined20']='同一拍次存在多个动作，不能猜测语义归属'
        return
    _,cue,start=options[0]
    e.update(picture_take=src,picture_start=start)
    e['_motion20']=dict(take=src,source_range=[start,start+n],cue=cue,seen=facts['seen'],
                        privacy=facts['privacy'],voice=anchor,kind='local_motion')


def verify(e,measured):
    # Confirm a second time in the exact selected interval at the finer rate.
    item=e['_motion20']
    anchor=item['voice']['frame']
    hits=[o for o in measured if near(o,item['cue']) and abs(o['source_ms']-anchor*1000/30)<=120
          and abs(o['source_ms']+e['picture_start']*1000/30-item['cue']['source_ms'])<=120]
    if len(hits)!=1:return False
    hit=hits[0]
    if hit['span_ms'][1]>(e['end']-e['start'])*1000/30:return False
    item.update(measured=hit,output_frame=e['at']+round(hit['source_ms']*.03),
                delta_ms=round(hit['source_ms']-anchor*1000/30))
    return True
