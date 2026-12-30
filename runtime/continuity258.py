"""Foreground and space checks on the actual proxy grid. No footage-specific coordinates."""
import re
import cv2 as cv
import numpy as np
from vlog23_track import Reject

def urgency(topic):
    from work254 import directions, prohibited
    text=directions(topic)
    if prohibited(topic) or re.search(r'(?:别|不|不要|不做|禁止|取消|不用).{0,7}快切|(?:开头|开场|首镜).{0,8}(?:留白|慢起|慢慢|长镜头|空镜)|先.{0,5}空镜',text):
        return False
    return bool(re.search(r'(?:开头|开场|首镜|第一秒|一开始|起手|起镜|首帧|前[一二三123]秒)[^。；\n]{0,15}(?:快切|快速换景|连切|连续换景)|(?:立即|直接|上来就|马上)快切',text))

def held(spec,shot):
    text=shot['beat'].get('detail','')+' '+shot['beat'].get('gesture','')
    return spec['kind']=='object' and bool(re.search(
        r'手(?:里|中|腕|指|持|拿|提|握|托|捧|举)|握着|拿着|举起|捧着|拎着|提着',text)) and not re.search(
        '无人|没有手|未握|没拿|放在桌|空手',text)

def connected(alpha,hand):
    """Require a real contact patch, including a hand already inside the silhouette."""
    n,labels,stats,_=cv.connectedComponentsWithStats(np.uint8(hand>110))
    near=cv.dilate(np.uint8(alpha>120),np.ones((7,7),np.uint8))>0
    counts=np.bincount(labels[near],minlength=n)
    keep=(counts>=45)&(stats[:,4]>=100)
    keep[0]=False
    if not keep.any():return None
    match=keep[labels]
    if np.count_nonzero((alpha>150)&~match)<max(45,.04*np.count_nonzero(alpha>150)):
        return None
    return cv.max(alpha,hand*cv.dilate(np.uint8(match),np.ones((5,5),np.uint8)))

def clean_plate(frame,prior,refs):
    """Register an earlier view using only landmarks outside the moving object."""
    gray=cv.cvtColor(frame,cv.COLOR_BGR2GRAY)
    usable=np.uint8(cv.dilate(prior,np.ones((19,19),np.uint8))<35)*255
    pts=cv.goodFeaturesToTrack(gray,250,.01,7,mask=usable)
    if pts is None or len(pts)<20:return prior
    diffs=[]
    for ref in refs:
        xy,ok,_=cv.calcOpticalFlowPyrLK(gray,cv.cvtColor(ref,cv.COLOR_BGR2GRAY),pts,None)
        sel=ok.ravel()>0
        if sel.sum()<18:continue
        mat,valid=cv.estimateAffinePartial2D(xy[sel],pts[sel],ransacReprojThreshold=2.)
        if mat is None or valid.mean()<.65 or not .88<np.linalg.det(mat[:,:2])<1.14:continue
        registered=cv.warpAffine(ref,mat,gray.shape[::-1],borderMode=cv.BORDER_REPLICATE)
        smooth=cv.GaussianBlur(frame,(5,5),1.1)
        base=cv.GaussianBlur(registered,(5,5),1.1)
        dist=cv.absdiff(smooth,base).max(axis=2)
        if np.percentile(dist[usable>0],70)>24:continue
        kernel=np.ones((5,5),np.uint8)
        diffs.append(cv.max(cv.subtract(smooth,cv.dilate(base,kernel)),
                            cv.subtract(cv.erode(base,kernel),smooth)).max(axis=2))
    if len(diffs)<2:return prior
    diff=np.maximum(*diffs[:2])
    core=prior>128
    # Do not erase an object already present in both reference frames.
    if (diff[core]>22).mean()<.24:return prior
    changed=cv.morphologyEx(np.uint8(diff>22),cv.MORPH_OPEN,np.ones((3,3),np.uint8))
    changed=cv.morphologyEx(changed,cv.MORPH_CLOSE,np.ones((7,7),np.uint8))
    near=cv.dilate(prior,np.ones((27,27),np.uint8))>100
    count,labels=cv.connectedComponents(np.uint8(near & (changed>0)))
    hits=np.bincount(labels[core],minlength=count)
    hits[0]=0
    if hits.max()<.24*core.sum():return prior
    region=np.uint8(labels==hits.argmax())
    # Fill holes inside the phone/product, never the whole convex hull.
    contours,_=cv.findContours(region,cv.RETR_EXTERNAL,cv.CHAIN_APPROX_SIMPLE)
    cv.drawContours(region,contours,-1,1,-1)
    if not .28<region.sum()/core.sum()<1.45:return prior
    init=np.zeros_like(prior)
    init[near]=cv.GC_PR_BGD
    init[region>0]=cv.GC_PR_FGD
    init[(cv.erode(region,np.ones((9,9),np.uint8))>0)&core&(diff>26)]=cv.GC_FGD
    if not np.any(init==cv.GC_FGD) or not np.any(init==0):return prior
    cv.grabCut(frame,init,None,None,None,2,cv.GC_INIT_WITH_MASK)
    _,groups=cv.connectedComponents(init%2)
    chosen=np.unique(groups[init==cv.GC_FGD])
    mask=np.uint8(np.isin(groups,chosen))
    if not .26<mask.sum()/core.sum()<1.5:return prior
    # Keep thin edges when supported by change. Remove static colour islands on the perimeter.
    rim=cv.erode(mask,np.ones((11,11),np.uint8))==0
    mask[rim & (diff<9) & (cv.blur(diff,(7,7))<14)]=0
    mask=cv.morphologyEx(mask,cv.MORPH_OPEN,cv.getStructuringElement(cv.MORPH_ELLIPSE,(5,5)))
    return cv.GaussianBlur(mask*255,(5,5),.85)

def support(masks,reverse):
    """Only borrow foot detail supported by a matched silhouette in reverse time."""
    result=[]
    for m,other in zip(masks,reverse):
        y,x=np.where(m>128)
        if not len(y):raise Reject('缺少完整人物')
        h=int(y.max()-y.min()+1)
        floor=int(y.max()-.22*h)
        radius=min(13,max(3,round(.055*h)))
        occupied=m>128
        near=cv.dilate(m,cv.getStructuringElement(cv.MORPH_ELLIPSE,(radius*2+1,)*2))>90
        labels=cv.connectedComponents(np.uint8(other>90))[1]
        counts=np.bincount(labels[occupied],minlength=labels.max()+1)
        counts[0]=0
        selected=(counts[labels]>max(30,.06*occupied.sum()))
        if (occupied&selected).sum()<.60*occupied.sum():
            result.append(m);continue
        allow=selected&near&(m>24)
        allow[:floor]=False
        out=m.copy()
        out[allow]=np.maximum(m[allow],other[allow])
        result.append(out)
    return result

def matte(frames,masks,person,report,refs=()):
    """Cross-check both time directions before editing a contour. Never invent missing limbs."""
    import vlog23_track as tr
    if len(frames)!=len(masks) or len(frames)<3:raise Reject('动作复核区间不足')
    if any(m is None for m in masks):raise Reject('跟踪中断')
    if person:
        reverse=tr.people(frames[::-1])[::-1]
        strengthened=support(masks,reverse)
        report['foot_frames']=sum(bool((a>b).any()) for a,b in zip(strengthened,masks))
        masks=strengthened
    if len(refs)>=2 and not person:
        fixed=[clean_plate(f,m,refs) for f,m in zip(frames,masks)]
        report['registered']=sum(a is not b for a,b in zip(fixed,masks))
        masks=fixed
    grays=[cv.cvtColor(f,cv.COLOR_BGR2GRAY) for f in frames]
    updated=[];changed=0;bad=[];feet=[]
    for j,m in enumerate(masks):
        if m is None:raise Reject('跟踪中断')
        core=m>128
        if core.mean()<.012:raise Reject('轮廓过小')
        y,x=np.where(core)
        feet.append((int(y.max()),int(y.max()-y.min())))
        votes=[];static=[]
        for k in (j-1,j+1):
            if not 0<=k<len(frames):continue
            f=tr.flow(grays[j],grays[k])
            yy,xx=np.indices(core.shape,dtype=np.float32)
            warped=cv.remap(masks[k],xx+f[:,:,0],yy+f[:,:,1],cv.INTER_LINEAR)
            votes.append(warped)
            if not person and not report.get('registered'):
                try:
                    v=f-tr.background_flow(f,cv.dilate(m,np.ones((9,9),np.uint8)))
                except Reject:continue
                speed=np.linalg.norm(v,axis=2)
                typical=float(np.median(speed[core]))
                if typical>1.6:static.append(speed<min(.9,typical*.18))
        # Confidently stationary patches touching the perimeter are likely old scenery.
        out=m.copy()
        if len(static)==2 and not report.get('registered'):
            shell=core&(cv.erode(m,np.ones((17,17),np.uint8))<100)
            leak=cv.morphologyEx(np.uint8(static[0]&static[1]&shell),cv.MORPH_OPEN,np.ones((3,3),np.uint8))
            if leak.sum()>.14*core.sum():raise Reject('主体夹带静止背景过多，请换观察点或动作')
            if leak.sum()>12:
                out[leak>0]=0
                changed+=1
        if len(votes)==2:
            both=cv.min(*votes)
            either=cv.max(*votes)
            missing=(both>180)&~core
            excess=(either<55)&core
            if (missing.sum()+excess.sum())/core.sum()>.14:bad.append(j)
            # Repair only narrow, temporally supported gaps near existing boundaries.
            add=missing&(cv.dilate(m,np.ones((9,9),np.uint8))>128)
            remove=excess&(cv.erode(m,np.ones((7,7),np.uint8))<128)
            if add.any() or remove.any():
                out[add]=both[add]
                out[remove]=either[remove]
                changed+=1
        if person and j and abs(feet[j][0]-feet[j-1][0])>max(10,.11*feet[j-1][1]):
            bad.append(j)
        if (out>128).sum()<.88*core.sum():bad.append(j)
        updated.append(out)
    report.update(checked=len(masks),edge_repairs=changed,unstable=sorted(set(bad)))
    if bad:raise Reject('轮廓突变或脚部断裂，改用完整动作')
    return updated

def obstacle(detail):
    if re.search(r'水面|水池|河面|湖面|泳池|悬崖|天空|天花板|栏杆|护栏|围栏|海面|墙面|俯拍|航拍',detail) and not re.search(
            r'下方.{0,4}(路面|地面|人行道)|前景.{0,5}(路面|地面|人行道)',detail):
        return '缺少可核实的落脚面'

def ground(bg,masks,detail):
    """Conservative foot support test. Explicit surface conflicts plus local perspective cues."""
    if obstacle(detail):return obstacle(detail)
    conflicts=0
    for im,m in zip(bg,masks):
        y,x=np.where(m>128)
        if not len(x):return '未找到脚部'
        foot=int(y.max());h=foot-int(y.min())+1
        if foot>=len(m)-2:continue  # original frame cuts off the feet
        if foot<.49*len(m) or h<.12*len(m):return '地面高度或主体尺度无法确认'
        reach=max(12,int(h*.18))
        x1=max(0,int(x.min())-reach);x2=min(m.shape[1],int(x.max())+reach)
        patch=cv.cvtColor(im[foot-reach:foot+reach+1,x1:x2],cv.COLOR_BGR2GRAY)
        # A ground marking has little vertical support. Look for posts or a high
        # contrast lip, not the mere presence of a horizontal pavement seam.
        smooth=cv.GaussianBlur(patch,(3,3),.8)
        edge=cv.Canny(smooth,55,145)
        lines=cv.HoughLinesP(edge,1,np.pi/180,threshold=max(10,edge.shape[1]//4),
                             minLineLength=max(9,int(edge.shape[1]*.44)),maxLineGap=4)
        rail=False
        if lines is not None:
            for a,b,c,d in lines.reshape(-1,4):
                if abs(d-b)>=.6*abs(c-a) or abs((b+d)/2-reach)>=.78*reach:continue
                posts=sum(abs(v-x)<.35*abs(w-y) and abs(w-y)>.65*reach
                          for v,y,x,w in lines.reshape(-1,4))
                cols=np.arange(min(a,c),max(a,c)+1)
                rows=np.rint(b+(cols-a)*(d-b)/(c-a)).astype(int)
                high=np.clip(rows-3,0,len(patch)-1)
                low=np.clip(rows+3,0,len(patch)-1)
                contrast=np.median(np.abs(smooth[high,cols].astype(float)-smooth[low,cols]))
                painted=bool(re.search('斑马线|道路标线|人行横道',detail))
                if posts>=2 or (contrast>55 and not painted):
                    rail=True;break
        if rail or np.ptp(patch)<3:conflicts+=1
    if conflicts>=max(1,len(bg)*.32):return '脚边有连续障碍线或地面纹理不足'

def composite(fg,bg,masks):
    """Measure visible change and edge continuity on composited RGB samples."""
    visible=[];seams=[]
    for f,b,m in zip(fg,bg,masks):
        w=cv.cvtColor(m,cv.COLOR_GRAY2BGR)
        rgb=cv.add(cv.multiply(f,w,scale=1/255),cv.multiply(b,255-w,scale=1/255))
        core=m>230
        free=m<20
        if core.mean()<.006 or free.mean()<.15:return '前景或背景有效面积不足'
        if cv.absdiff(rgb,f)[core].mean()>12:return '前景被冲淡'
        visible.append(float(cv.absdiff(rgb,f)[free].mean()))
        ring=(cv.dilate(m,np.ones((5,5),np.uint8))>160)&(m<64)
        if ring.any():seams.append(float(cv.absdiff(rgb,b)[ring].mean()))
    if not visible or np.median(visible)<5:return '背景替换不可辨认'
    if seams and np.median(seams)>24:return '合成边缘残留过强'

def lead(plan,shot,lo,hi,masks,cards,layers,read,report):
    """Remove the wait, keeping source cadence and text duration. Pay back time only with verified footage."""
    if shot['at'] or shot['role']!='hook' or lo<=9:return
    import work254,vlog23_render as render
    topic=plan.get('topic','')
    fast=urgency(topic)
    if not fast and (plan['arc']=='quiet' or shot['beat']['pressure']<2 or lo<shot['n']*.38):return
    if re.search('留白开场|开头.{0,8}(?:慢|留白|停顿|空镜)|先.{0,5}空镜|不要快切|不快切',work254.directions(topic)):return
    # Only a single opening caption may overlap a relocated action.
    caps=[c for c in plan['captions'] if c[0]<shot['n']]
    if len(caps)>1:return
    target=min(9,max(4,round(540/plan['bpm']-.5))) if fast else min(12,round(900/plan['bpm']))
    trim=lo-target
    if trim<1:return
    if caps:
        a,b,y,ink,_=render.label(caps[0])
        grid=np.zeros((1920,1080),np.uint8)
        grid[y:y+len(ink)]=ink
        glyphs=cv.resize(grid,(270,480),interpolation=cv.INTER_AREA)>40
        if glyphs.any() and any(a<=i-trim<b and (masks[i][glyphs]>120).mean()>.08 for i in range(lo,hi)):
            report['lead_skip']='提前后会遮挡字幕';return
    # Prefer continuing the same source. Otherwise cut to a real continuation of a chosen plate.
    for src in [shot]+list(reversed(layers)):
        c=cards[src['id']]
        speed=src['speed']
        start=src['start']+src['n']*speed/30
        # Continue the final plate directly instead of flashing back to the old scene.
        size=trim+(shot['n']-hi if src is layers[-1] else 0) if layers else trim
        stop=start+size*speed/30
        if stop>c['end']-.025 or (src is not shot and trim<12):continue
        others=plan['shots']+layers+[p for s in plan['shots'] for p in s.get('motion',{}).get('layers',[])]
        if any(p is not src and p['take']==src['take'] and p['start']<stop and
               p['start']+p['n']*p['speed']/30>start for p in others):continue
        tail=dict(id=src['id'],take=src['take'],speed=speed,start=start,n=size,crop=src.get('crop'),trim=trim)
        images=list(read(plan['provided'][src['take']],tail,True))
        if len(images)!=size or any(cv.absdiff(x,y).mean()>50 for x,y in zip(images,images[1:])):continue
        report.update(trim=trim,first=target,tail=src['id'])
        return tail
    report['lead_skip']='已核实的素材余量不足，不能补齐字幕时间'
