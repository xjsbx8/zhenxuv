"""Observe held silhouettes, moving implements, and hand/face timing on the same clock.
No speech or product class is inferred from a contour.
"""
import math
import cv2 as cv
import numpy as np

def dist(p, q):
    return math.hypot(p[0]-q[0], p[1]-q[1])

def landmarks(row,w,h):
    return [(round(p[0]*w),round(p[1]*h)) for hand in row.get('hands',[])
            for p in (hand.get('landmarks') or [hand.get('index'),hand.get('thumb'),hand.get('wrist')]) if p]

def outlines(im,row):
    h,w=im.shape[:2]
    pts=landmarks(row,w,h)
    face=(row.get('face') or {}).get('box')
    if not face and not pts:return []
    g=cv.cvtColor(im,cv.COLOR_BGR2GRAY)
    edge=cv.Canny(cv.GaussianBlur(g,(3,3),.8),35,94)
    hsv=cv.cvtColor(im,cv.COLOR_BGR2HSV)
    bright=np.uint8((g>max(122,np.percentile(g,68)))&(hsv[:,:,1]<112))*255
    chroma=np.uint8((hsv[:,:,1]>98)&(g>52))*255
    candidates=[]
    # A printed pack can contain many disconnected logos with similar luminance.
    # Merge saturated ink at package scale, without assuming its hue or identity.
    packs=np.uint8((hsv[:,:,1]>150)&(hsv[:,:,2]>74))*255
    packs=cv.morphologyEx(packs,cv.MORPH_CLOSE,np.ones((3,3),np.uint8))
    packs=cv.morphologyEx(packs,cv.MORPH_OPEN,np.ones((9,9),np.uint8))
    for idx,mask in enumerate([edge,bright,chroma,packs] if pts else [edge,bright,chroma]):
        if idx!=3:mask=cv.morphologyEx(mask,cv.MORPH_CLOSE,np.ones((5,5),np.uint8))
        for contour in cv.findContours(mask,cv.RETR_LIST,cv.CHAIN_APPROX_SIMPLE)[0]:
            x,y,a,b=cv.boundingRect(contour)
            if y<.12*h or not .007<a*b/(w*h)<.36 or min(a,b)<.076*w:continue
            area=cv.contourArea(contour)
            if area<.42*a*b:continue
            hull=cv.convexHull(contour)
            if area<cv.contourArea(hull)*(.70 if idx==3 else .78):continue
            poly=cv.approxPolyDP(hull,.019*cv.arcLength(hull,True),True)
            if not 4<=len(poly)<=14:continue
            box=cv.minAreaRect(hull)
            l,s=sorted(box[1],reverse=True)
            if s<.26*l or area<.58*l*s:continue
            cx,cy=box[0]
            if face:
                u,v,m,n=[c*k for c,k in zip(face,[w,h,w,h])]
                if u+.08*m<cx<u+.92*m and v<cy<v+n:continue
                if cv.pointPolygonTest(hull,(u+m*.5,v+n*.55),False)>=0:continue
            contact=min((abs(cv.pointPolygonTest(hull,p,True)) for p in pts),default=999)
            if area<2600 and (contact>w*.055 or area<.68*l*s):continue
            pad=np.zeros_like(g)
            cv.drawContours(pad,[contour],-1,255,-1)
            ring=(cv.dilate(pad,np.ones((11,11),np.uint8))>0)&(pad==0)
            if not ring.any():continue
            core=g[pad>0]
            contrast=abs(float(np.median(core))-float(np.median(g[ring])))
            if idx==3:
                if contact>w*.06 or area<.66*l*s or area<.022*w*h:continue
                sat=hsv[:,:,1]
                contrast=max(contrast,.68*(float(np.median(sat[pad>0]))-float(np.median(sat[ring]))))
            if contrast<22 or core.std()<5:continue
            # Without a visible grip the region needs structural and motion confirmation.
            shape=area/max(1,l*s)
            if contact>w*.115 and (not face or shape<.71 or contrast<45 or np.mean(core)<118):continue
            path=cv.approxPolyDP(contour,max(1.0,.006*cv.arcLength(contour,True)),True)
            if len(path)>48:continue
            candidates.append(dict(cx=round(cx),cy=round(cy),area=int(area),grip=contact<w*.115,
               shape=round(shape,3),poly=path.reshape(-1,2).tolist(),tone=int(np.median(core)),
               strength=round(min(1,contrast/85)+shape+int(contact<w*.115)*.5+min(.6,area/(h*w)*8),3)))
    final=[]
    for item in sorted(candidates,key=lambda q:-q['strength']):
        if all(dist((item['cx'],item['cy']),(o['cx'],o['cy']))>.12*w for o in final):final.append(item)
    return final[:3]

def implement(im,row):
    """A narrow shaft supported near the grip and directed toward the subject."""
    h,w=im.shape[:2]
    pts=landmarks(row,w,h)
    face=(row.get('face') or {}).get('box')
    if not pts or not face:return
    a,b,c,d=[v*k for v,k in zip(face,[w,h,w,h])]
    g=cv.cvtColor(im,cv.COLOR_BGR2GRAY)
    seg=cv.createLineSegmentDetector(0).detect(g)[0]
    if seg is None:return
    best=0;tip=None
    for x,y,u,v in seg.reshape(-1,4).tolist():
        if y>v:x,y,u,v=u,v,x,y
        length=dist((x,y),(u,v))
        if not .115*h<length<.465*h or v-y<length*.54:continue
        if not (a+.06*c<x<a+.94*c and b+.25*d<y<b+1.12*d):continue
        near=min(dist(p,(u,v)) for p in pts)
        if near>.15*w or min(dist(p,(x,y)) for p in pts)<.055*h:continue
        # A pair of close edges distinguishes a thin handle from a cheek or hand edge.
        tx,ty=(u-x)/length,(v-y)/length
        s=np.linspace(0.15,.82,12)
        def strip(k):
            xx=np.clip(np.rint(x+s*(u-x)-ty*k).astype(int),0,w-1)
            yy=np.clip(np.rint(y+s*(v-y)+tx*k).astype(int),0,h-1)
            return g[yy,xx].astype(float)
        contrast=max(np.median(np.minimum(dir_*(strip(-sign*3)-strip(sign*2)),dir_*(strip(sign*11)-strip(sign*2)))) for sign in (1,-1) for dir_ in (1,-1))
        if contrast<16:continue
        score=length+min(60,contrast)-near
        if score>best:tip=[round(x),round(y)];best=score
    if tip:
        # Follow a collinear extension past a contrasting joint. Two visible
        # parallel edges must continue the shaft. Never extrapolate to the face.
        axis=None
        for x,y,u,v in seg.reshape(-1,4).tolist():
            if y>v:x,y,u,v=u,v,x,y
            if [round(x),round(y)]==tip:
                axis=(np.array([x-u,y-v])/max(1,dist((x,y),(u,v))))
                break
        if axis is not None:
            normal=np.array([-axis[1],axis[0]])
            edges=[]
            for x,y,u,v in seg.reshape(-1,4).tolist():
                if y>v:x,y,u,v=u,v,x,y
                q=np.array([x,y])-tip
                r=np.array([u,v])-tip
                z=q@axis
                if .05*h<z<.17*h and abs(r@axis)<14 and abs(q@normal)<19 and abs((q-r)@normal)<.12*z:
                    edges.append((q@normal,z))
            pairs=[(min(sz,tz),(s+t)*.5) for s,sz in edges for t,tz in edges if 4<t-s<17 and abs(sz-tz)<16]
            if pairs:
                z,dx=max(pairs)
                tip=np.rint(tip+z*axis+dx*normal).astype(int).tolist()
    return tip

def observe(im,row):
    if not row.get('face') and not row.get('hands'):return
    row['held214']=outlines(im,row)
    row['tip214']=implement(im,row)

def chains(rows,kind):
    groups=[]
    for row in rows:
        t=round(30*row['t'])
        if kind=='shape':values=row.get('held214',[])
        elif kind=='tool':values=[row['tip214']] if row.get('tip214') else []
        else:values=[[round(h['index'][0]*270),round(h['index'][1]*480)] for h in row.get('hands',[]) if h.get('index') and h.get('gesture') in ('pointing','face_touch_apply','pinching_detail','pointing_camera')]
        for v in values:
            pos=[v['cx'],v['cy']] if kind=='shape' else v
            if not 5<pos[0]<265 or not 15<pos[1]<452:continue
            links=[]
            for j,g in enumerate(groups):
                last,xy,z=g[-1]
                if not 0<t-last<=4:continue
                if kind=='shape' and (not .52<z['area']/v['area']<1.95 or abs(v['tone']-z['tone'])>41):continue
                delta=dist(xy,pos)
                if delta<min(59,12+9*(t-last)):links.append((delta,j))
            if links:groups[min(links)[1]].append((t,pos,v))
            else:groups.append([(t,pos,v)])
    return groups

def cropped(v):
    return any(x<=1 or x>=268 or y>=478 for x,y in v['poly'])

def select(rows,kind,frame,n,confirmed=False):
    options=[]
    for g in chains(rows,kind):
        g=[q for q in g if 0<=q[0]<n and abs(q[0]-frame)<=43]
        if len(g)<(4 if kind=='shape' else 6):continue
        duration=g[-1][0]-g[0][0]
        if duration<(8 if kind=='shape' else 12):continue
        gap=min(abs(f-frame) for f,_,_ in g)
        if gap>21:continue
        travel=max(dist(p,g[0][1]) for _,p,_ in g)
        if kind=='shape':
            if not any(v['grip'] for _,_,v in g):
                edge=confirmed and len(g)>=6 and all(cropped(v) and v['shape']>.71 and v['strength']>2 and v['tone']>140 for _,_,v in g)
                if travel<(6 if edge else 9) or len(g)<5:continue
                if not any(r.get('hands') for r in rows if g[0][0]-21<=round(30*r['t'])<=g[-1][0]+(40 if edge else 21)):continue
            if np.median([v['area'] for _,_,v in g])<3200:continue
        elif travel<5:continue
        score=min(duration,36)+min(travel,20)-gap
        if kind=='shape':score+=np.mean([v['strength']*10 for _,_,v in g])
        options.append((score,g))
    options.sort(key=lambda p:-p[0])
    if not options:return
    if len(options)>1 and kind=='shape' and options[0][0]-options[1][0]<4:return
    return options[0][1]


