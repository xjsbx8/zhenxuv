"""Photographed displays. Infer the light plane and line runs in oriented coordinates."""
from functools import lru_cache
import math
import cv2 as cv
import numpy as np
from panel212 import Pane,_smooth, _over

def plane(im):
    h,w=im.shape[:2]
    g=cv.cvtColor(im,cv.COLOR_BGR2GRAY)
    white=(g>151)&(im.max(2).astype('i2')-im.min(2)<53)
    idx=np.flatnonzero(white.mean(1)>.60)
    if not len(idx):return
    a=max(np.split(idx,np.where(np.diff(idx)>h*.014)[0]+1),key=len)
    t,b=int(a[0]),int(a[-1]+1)
    if not .23*h<b-t<.82*h or t<.035*h or b>.97*h:return
    xs=np.flatnonzero(white[t:b].mean(0)>.64)
    if not len(xs) or xs[-1]-xs[0]<.72*w:return
    if (g[t:b].mean()-g[max(0,t-h//16):t].mean())<50:return
    return [int(xs[0]),t,int(xs[-1]+1),b]

def lines(g):
    h,w=g.shape
    scale=max(1,w/730)
    contrast=cv.subtract(cv.GaussianBlur(g,(0,0),2.2*scale),g)
    mask=np.uint8(contrast>max(12,float(np.percentile(contrast,93))*.62))*255
    joined=cv.morphologyEx(mask,cv.MORPH_CLOSE,np.ones((max(1,int(scale*1.8)),int(13*scale)),np.uint8))
    stats=cv.connectedComponentsWithStats(joined,8)[2][1:]
    return [[int(x),int(y),int(a),int(b)] for x,y,a,b,area in stats
            if .045*w<a<.51*w and 3*scale<=b<=26*scale and a>3*b and area>a*scale]

def inspect(im):
    rect=plane(im)
    if not rect:return
    h,w=im.shape[:2]
    l,t,r,b=rect
    g=cv.cvtColor(im,cv.COLOR_BGR2GRAY)
    y0,y1=t+int((b-t)*.16),b-int((b-t)*.10)
    x0,x1=l+int((r-l)*.01),r-int((r-l)*.01)
    roi=g[y0:y1,x0:x1]
    if min(roi.shape)<110:return
    # Locate a central low-ink gutter, separating two substantial readable blocks.
    width=x1-x0
    ink=cv.subtract(cv.GaussianBlur(roi,(0,0),3),roi)
    mid=width//2
    lo,hi=int(.40*width),int(.60*width)
    gaps=cv.blur((ink>22).mean(0).astype('f')[None],(max(5,width//24),1))[0]
    mid=lo+int(np.argmin(gaps[lo:hi]+np.abs(np.arange(lo,hi)/width-.5)*.14))
    if gaps[mid]>.048:return
    cols=[[],[]]
    for x,y,a,bh in lines(roi):
        if x<mid<x+a:continue
        cols[int(x>=mid)].append([x+x0,y+y0,a,bh])
    if min(map(len,cols))<3:return
    # A reflected or copied page is not independent evidence.
    sig=[cv.resize(q,(60,80),interpolation=cv.INTER_AREA) for q in (ink[:,:mid],ink[:,mid:])]
    if float(cv.matchTemplate(*sig,cv.TM_CCORR_NORMED)[0,0])>.963:return
    detail=float(np.mean(np.clip(ink,0,80)))
    coords=[round(float(v)/d,5) for v,d in zip((l,t,r,b),(w,h,w,h))]
    return coords,cols,min(1.,detail/4)+min(1.,sum(map(len,cols))/30)

# The arrows are parallel reading guides. No pointer performs a click, changes
# the document, or implies a toolbar operation which was not filmed.
INK=[(244,99,56),(117,68,230),(132,149,0),(26,119,243),(223,79,146),(87,62,237),(32,171,133),(234,117,77)]
@lru_cache(24)
def arrow(idx):
    s=3
    a=np.zeros((52*s,48*s,4),np.uint8)
    shape=np.int32([(6,5),(39,20),(25,24),(33,38),(26,42),(18,28),(10,39)])*s
    cv.fillPoly(a,[shape+(0,5)],(35,23,10,120),lineType=cv.LINE_AA)
    a=cv.GaussianBlur(a,(11,11),2.6)
    cv.fillPoly(a,[shape],(*INK[idx%len(INK)],255),lineType=cv.LINE_AA)
    cv.polylines(a,[shape],True,(255,255,255,255),6,cv.LINE_AA)
    return cv.resize(a,(48,52),interpolation=cv.INTER_AREA)

def paste(im,stamp,x,y,amount):
    if amount<.005:return
    x,y=round(x)-6,round(y)-5
    x0,y0=max(x,0),max(y,0)
    x1,y1=min(x+stamp.shape[1],im.shape[1]),min(y+stamp.shape[0],im.shape[0])
    if x1<=x0 or y1<=y0:return
    part=stamp[y0-y:y1-y,x0-x:x1-x].copy()
    part[:,:,3]=cv.convertScaleAbs(part[:,:,3],alpha=amount)
    im[y0:y1,x0:x1]=_over(im[y0:y1,x0:x1],part)

def project(quad,side,phase,lift):
    """Project two planar paper surfaces with a pinhole camera and depth falloff."""
    base=np.float32(quad)
    center=base.mean(axis=0)
    w,h=np.ptp(base,axis=0)
    # the nearer sheet moves through focus, then yields to its neighbour
    turn=side*(.27+.11*math.sin(phase*math.pi))*lift
    pitch=-.09*lift
    roll=side*.057*lift
    x,y=(base-center).T
    z=-x*math.sin(turn)+y*math.sin(pitch)
    x=x*math.cos(turn);y=y*math.cos(pitch)
    x,y=x*math.cos(roll)-y*math.sin(roll),x*math.sin(roll)+y*math.cos(roll)
    f=1680.
    lead=side*math.cos(phase*math.pi)
    z+=(-78+150*lead)*lift
    xy=np.stack((x,y),1)*(f/(f+z))[:,None]
    xy+=center+np.float32([(-side*.12*w-54*math.cos(phase*math.pi))*lift,
                           (side*112-62+36*lead)*lift])
    return xy.astype('f'),float(z.mean())

def spread(img,rect,t,track=None):
    x,y,r,b=rect
    # True source paper rectangles inside the detected display, excluding chrome.
    y0,y1=y+round((b-y)*.155),b-round((b-y)*.102)
    h,w=img.shape[:2]
    g=cv.cvtColor(img[y0:y1,x:r],cv.COLOR_BGR2GRAY)
    mid=(r-x)//2
    # dark gutter between the two sheets
    p=g.mean(0)
    strip=max(2,len(p)//130)
    signal=cv.blur(p.astype('f')[None],(strip,1))[0]
    lo,hi=round(.458*len(p)),round(.542*len(p))
    mid=int(np.argmin(signal[lo:hi]+np.abs(np.arange(lo,hi)-mid)*.12))+lo
    centre=x+mid
    if track is not None:
        previous=getattr(track,'centre',centre)
        centre=track.centre=round(previous+max(-2,min(2,(centre-previous)*.26)))
    amt=_smooth(t/.22)*_smooth((1-t)/.21)
    if amt<.001:return img,False
    blur=cv.resize(cv.GaussianBlur(cv.resize(img,(108,192)),(9,9),2.2),(w,h))
    result=cv.addWeighted(img,1-amt,blur,.53*amt,0)
    cards=[]
    for side,xa,xb in [(-1,x+9,centre-strip),(1,centre+strip,r-9)]:
        box=np.float32([[xa,y0],[xb,y0],[xb,y1],[xa,y1]])
        pos,z=project(box,side,t,amt)
        cards.append((z,box,pos,side))
    for z,box,pos,side in sorted(cards,key=lambda k:-k[0]):
        shadow=np.zeros((h//4,w//4),np.uint8)
        cv.fillConvexPoly(shadow,np.int32((pos+[6,22])/4),int(96*amt),cv.LINE_AA)
        shadow=cv.resize(cv.GaussianBlur(shadow,(21,21),5),(w,h))
        result=cv.multiply(result,cv.cvtColor(255-shadow,cv.COLOR_GRAY2BGR),scale=1/255)
        xa,xb=int(box[0,0]),int(box[1,0])
        tile=img[y0:y1,xa:xb]
        if z>22:tile=cv.GaussianBlur(tile,(5,5),min(1.36,z/56))
        cv.warpPerspective(tile,cv.getPerspectiveTransform(box-box[0],pos),(w,h),dst=result,
                           flags=cv.INTER_LINEAR,borderMode=cv.BORDER_TRANSPARENT)
        cv.polylines(result,[np.int32(pos)],True,(238,238,239),1,cv.LINE_AA)
    return result,True


class Guides:
    def __init__(self):
        self.targets={}
        self.prev=None
        self.count=0

    def render(self,img,rect,i,n):
        x,t,r,b=rect
        y0=t+round((b-t)*.155)
        y1=b-round((b-t)*.107)
        g=cv.cvtColor(img,cv.COLOR_BGR2GRAY)
        roi=g[y0:y1,x:r]
        boxes=lines(roi)
        pool=[]
        for a,v,w,h in boxes:
            if w<65 or h<4 or v<16 or v+h>=y1-y0-25:continue
            px=x+a
            if px<(r+x)//2<px+w:continue
            pool.append((px,y0+v,w,h))
        # Sparse optical flow follows real rows during scroll. Reacquire only on ink.
        old=list(self.targets)
        if self.prev is not None and old:
            pts=np.float32([self.targets[k][:2] for k in old]).reshape(-1,1,2)
            dst,st,err=cv.calcOpticalFlowPyrLK(self.prev,g,pts,None,winSize=(37,25),maxLevel=3)
            for key,(u,v),ok,loss in zip(old,dst.reshape(-1,2),st.ravel(),err.ravel()):
                ox,oy,age,count=self.targets[key]
                if not ok or loss>28 or abs(u-ox)>35 or abs(v-oy)>155:
                    del self.targets[key]
                else:self.targets[key]=(float(u),float(v),age,count)
        self.prev=g
        assigned=[]
        ready=[]
        for k in range(10):
            side=k%2
            ox,oy,age,life=self.targets.get(k,(0,0,0,0))
            fresh=not age or age>=life
            fx=x+(r-x)*(.105+side*.488+.255*((k*17+i//23*3)%11)/10)
            fy=y0+(y1-y0)*(.105+(k//2)*.189+.026*side)
            choices=[]
            for a,v,w,h in pool:
                if int(a>(r+x)//2)!=side:continue
                ux=max(a+8,min(a+w-10,fx if fresh else ox))
                uy=v+h
                if any(abs(uy-y)<36 and abs(ux-u)<200 for u,y in assigned):continue
                cost=abs(uy-(fy if fresh else oy))+abs(ux-(fx if fresh else ox))*.22
                choices.append((cost,ux,uy,a,v,w,h))
            if not choices:
                self.targets.pop(k,None);continue
            cost,ux,uy,a,v,w,h=min(choices)
            if not fresh and cost>24:
                self.targets.pop(k,None);continue
            if fresh:age=0;life=21+(7*k)%16
            age+=1
            self.targets[k]=(ux,uy,age,life)
            assigned.append((ux,uy))
            delay=(k*7)%8
            if i<delay:continue
            lift=_smooth(min(age/5,(life-age+1)/6,(i-delay)/5,(n-1-i)/6))
            if lift<.02:continue
            # Each point approaches its own line, sweeps part of it, then releases.
            phase=_smooth((age-3)/(life*.68))
            run=min(112,w*.54)
            left=max(a,min(ux-run*.62,a+w-run))
            u=left+phase*run
            scale=1-_smooth(age/10)
            u+=(-1 if side else 1)*63*scale
            y=uy+5+(-1 if k%3 else 1)*44*scale
            if not (x+4<=u<=r-38 and y0-9<=y<=y1+1):continue
            ready.append((k,u,y,lift,left,uy,phase*run))
        if len(ready)<2:return img,0
        for k,u,y,opacity,a,v,w in ready:
            color=INK[k%len(INK)]
            if w>3:
                x0=max(0,int(a));x1=min(img.shape[1],round(a+w))
                sel=img[v-15:v+4,x0:x1]
                cv.addWeighted(sel,1-.18*opacity,np.full_like(sel,color),.18*opacity,0,dst=sel)
                cv.line(img,(x0,v+3),(x1,v+3),color,2,cv.LINE_AA)
            paste(img,arrow(k),u,y,opacity)
        return img,len(ready)

class Document(Pane):
    def __init__(self,e,cfg):
        super().__init__(e,cfg)
        self.guides=Guides()
        self.lastrect=None
        self.ramp=np.uint8(np.clip((np.arange(1920)-1100)*.42,0,140))
    def make(self,j):
        p=self.p
        n=p['end']-p['start']
        f=self._frame(j)
        # Fill portrait output without distortion. Supported aspect ratios were
        # checked before binding, with the photographed monitor fully in view.
        k=min(1080/self.w,1920/self.h)
        w,h=round(self.w*k),round(self.h*k)
        if w==1080 and h==1920:
            im=cv.resize(f,(1080,1920),interpolation=cv.INTER_AREA)
        else:
            im=cv.resize(cv.GaussianBlur(cv.resize(f,(36,64)),(13,13),3),(1080,1920))
            x,y=(1080-w)//2,(1920-h)//2
            im[y:y+h,x:x+w]=cv.resize(f,(w,h))
        fallback=[round(q*d*k)+pad for q,d,pad in zip(p['plane'],[self.w,self.h]*2,[(1080-w)//2,(1920-h)//2]*2)]
        cur=plane(cv.resize(im,(540,960)))
        cur=[v*2 for v in cur] if cur else fallback
        if max(abs(v-q) for v,q in zip(cur,fallback))>95:cur=fallback
        rect=cur if not self.lastrect else [round(.38*v+.62*q) for v,q in zip(cur,self.lastrect)]
        self.lastrect=rect
        count=0
        if p['kind']=='cluster':
            im,count=self.guides.render(im,rect,j,n)
        else:
            im,count=spread(im,rect,j/(n-1),self)
        im[1100:]=cv.multiply(im[1100:],cv.cvtColor(cv.repeat(255-self.ramp[1100:,None],1,1080),cv.COLOR_GRAY2BGR),scale=1/255)
        return im,count

    def draw(self,im,i,mark,sink):
        p=self.p
        if not p['start']<=i<p['end']:
            if sink:sink(im,None)
            return im
        # Advance through skipped preview frames too, keeping tracking deterministic.
        j=i-p['start']
        if j<=self.last:raise ValueError('文档镜头需按顺序审片')
        while self.last<j:out,visible=self.make(self.last+1)
        mark('document_live212')
        if visible:
            mark(('cursor_group' if p['kind']=='cluster' else 'page_space')+'212')
            if p['kind']=='cluster':
                self.e['_used21']['cursor_peak213']=max(visible,self.e['_used21'].get('cursor_peak213',0))
        if sink:
            sink(im,None)
            self.e['_page213']=out
        return out

