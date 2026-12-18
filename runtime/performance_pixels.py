"""Motion from tracked points on visible subjects; never animate an unmarked face."""
import cv2 as cv,numpy as np,math

def ramp(t):
    t=max(0.,min(1.,t))
    return t*t*(3.-2.*t)
def warp(im,z,x,y):
    h,w=im.shape[:2]
    return cv.warpAffine(im,np.float32([[z,0,(1-z)*w*x],[0,z,(1-z)*h*y]]),(w,h),flags=cv.INTER_LINEAR,borderMode=cv.BORDER_REFLECT_101)

def outline(small,b):
    h,w=small.shape[:2];x,y,r,d=[int(v) for v in b]
    x=max(2,x);y=max(2,y);r=min(w-2,r);d=min(h-2,d)
    if min(r-x,d-y)<14:return
    mask=np.zeros((h,w),np.uint8)
    mask[y:d,x:r]=cv.GC_PR_FGD
    mask[int(y+.3*(d-y)):int(y+.7*(d-y)),int(x+.28*(r-x)):int(x+.72*(r-x))]=cv.GC_FGD
    cv.setRNGSeed(7)
    cv.grabCut(small,mask,None,None,None,4,cv.GC_INIT_WITH_MASK)
    fg=cv.morphologyEx(mask%2,cv.MORPH_CLOSE,np.ones((5,5),np.uint8))
    contours=cv.findContours(fg,cv.RETR_EXTERNAL,cv.CHAIN_APPROX_NONE)[0]
    if not contours:return
    c=max(contours,key=cv.contourArea)
    if not .25<cv.contourArea(c)/((r-x)*(d-y))<.93:return
    # Do not draw the sides of a clipped rectangle.
    xy=c[:,0,:]
    if np.mean((xy[:,0]<=x)|(xy[:,0]>=r-1)|(xy[:,1]<=y)|(xy[:,1]>=d-1))>.38:return
    fg[:]=0;cv.drawContours(fg,[c],-1,255,-1)
    fg=cv.GaussianBlur(cv.dilate(fg,cv.getStructuringElement(cv.MORPH_ELLIPSE,(5,5))),(7,7),1.6)
    return max(cv.findContours((fg>120).astype('uint8'),cv.RETR_EXTERNAL,cv.CHAIN_APPROX_NONE)[0],key=cv.contourArea).astype('float32')

class Performance:
    def __init__(self,cfg):
        self.events=cfg['performance'];self.energy=cfg['style']['energy'];self.active=None
        self.evidence=[];self.session=None
    def start(self,e,img,gray):
        self.active=e;self.old=gray;self.lost=False;self.st=None
        self.stat=dict(line=e['line'],mode=e['mode'],frames=0,tracked=0,outline=0,peak=1.)
        self.evidence.append(self.stat)
        if e['mode']!='target':return
        b=e['box'];x,y,w,h=b['x'],b['y'],b['w'],b['h']
        self.center=np.float32([x+w/2,y+h/2]);self.smooth=self.center.copy()
        self.rect=np.float32([x,y,x+w,y+h])*[270,480,270,480]
        self.points=self.acquire(gray)
        self.c=outline(img,self.rect) if e.get('edge') else None
    def acquire(self,g):
        mask=np.zeros_like(g)
        x,y,r,b=self.rect.astype(int)
        mask[max(y,0):max(b,0),max(x,0):max(r,0)]=255
        return cv.goodFeaturesToTrack(g,70,.012,4,mask=mask,blockSize=5)
    def move(self,g):
        p=self.points
        if p is None or len(p)<5:return False
        args=dict(winSize=(17,17),maxLevel=2)
        q,ok,err=cv.calcOpticalFlowPyrLK(self.old,g,p,None,**args)
        back,ok2,_=cv.calcOpticalFlowPyrLK(g,self.old,q,None,**args)
        good=(ok[:,0]>0)&(ok2[:,0]>0)&(err[:,0]<31)&(np.linalg.norm(back-p,axis=2)[:,0]<1.8)
        if good.sum()<max(5,len(p)*.30):return False
        a,keep=cv.estimateAffinePartial2D(p[good],q[good],method=cv.RANSAC,ransacReprojThreshold=3)
        if a is None or keep.sum()<4:return False
        scale=np.linalg.norm(a[0,:2])
        if not .86<scale<1.15 or abs(a[1,0])>.22:return False
        cur=self.center*[270,480]
        after=a[:,:2]@cur+a[:,2]
        if np.linalg.norm(after-cur)>40:return False
        self.center=after/[270,480]
        self.smooth=.66*self.smooth+.34*self.center
        if self.c is not None:self.c=cv.transform(self.c,a)
        self.rect=np.tile(after,2)+(self.rect-np.tile(cur,2))*scale
        self.old=g
        self.points=q[good][keep[:,0]>0]
        if len(self.points)<14:self.points=self.acquire(g)
        return True
    def depth(self,im,mix):
        if self.session is None:
            try:
                import portrait
                _,self.session=portrait._load_rvm()
            except (ImportError,ValueError,OSError,RuntimeError):
                self.stat['skip']='本机抠像模型不可用，保留原景';self.lost=True;return im
        if self.st is None:self.st=[np.zeros((1,c,1,1),'float32') for c in (16,20,40,64)]
        tiny=cv.resize(im,(270,480))
        rgb=np.ascontiguousarray(tiny[:,:,::-1].transpose(2,0,1)[None],dtype=np.float32)/255
        res=self.session.run(None,dict(src=rgb,downsample_ratio=np.array([.75],'float32'),**dict(zip(['r1i','r2i','r3i','r4i'],self.st))))
        self.st=res[2:6]
        alpha=res[1][0,0]
        if not .08<alpha.mean()<.86:
            self.stat['skip']='人像蒙版不稳定';self.lost=True;return im
        back=cv.resize(tiny,(90,160))
        mask=cv.dilate((cv.resize(alpha,(90,160))>.12).astype('uint8'),np.ones((5,5),'uint8'))
        back=cv.inpaint(back,mask,4,cv.INPAINT_TELEA)
        back=warp(cv.GaussianBlur(back,(7,7),2),1+.22*(1-mix),.5,.5)
        wh=(im.shape[1],im.shape[0])
        a=cv.resize(alpha,wh)[:,:,None]
        self.stat['matte']=True
        return np.clip(im.astype('float32')+(cv.resize(back,wh).astype('float32')-im)*(1-a)*mix,0,255).astype('uint8')
    def draw(self,n,im):
        e=next((r for r in self.events if r['at']<=n<r['stop'] and r['mode']!='hold'),None)
        if not e:return im
        g=cv.resize(im,(270,480),interpolation=cv.INTER_AREA)
        gray=cv.cvtColor(g,cv.COLOR_BGR2GRAY)
        if self.active is not e:self.start(e,g,gray)
        if self.lost:return im
        t=n-e['at'];length=e['stop']-e['at']
        self.stat['frames']+=1
        mix=ramp(t/min(8,.34*length))*ramp((length-1-t)/min(10,.4*length))
        amount={'lively':1.0,'natural':.72,'calm':.32}[self.energy]
        if e['mode']=='parallax':return self.depth(im,mix*amount)
        if e['mode']=='target':
            if t and not self.move(gray):
                self.stat['skip']='切镜或目标不可靠';self.lost=True;return im
            self.stat['tracked']+=1
            if self.c is not None and mix>0:
                h,w=im.shape[:2]
                pts=(self.c*[w/270,h/480]).round().astype('int32')
                layer=im.copy()
                cv.polylines(layer,[pts],True,(228,248,255),max(2,round(w/208)),cv.LINE_AA)
                im=cv.addWeighted(layer,.86*mix,im,1-.86*mix,0)
                self.stat['outline']+=1
            if not e['follow']:return im
            # Ease toward the object rather than uniformly enlarging the speaker.
            x,y=np.clip((self.smooth-.5)*1.85+.5,.03,.97)
            zoom=1+amount*mix*(.09 if e['role']=='close' else .175)
        else:
            x,y=.5,.41
            zoom=1+amount*mix*(.11 if e['mode']=='arc' else .06)
            if e['mode']=='urge':
                x+=.06*math.sin(t*1.64)
                y+=.04*math.cos(t*1.39)
        self.stat['peak']=round(max(self.stat['peak'],zoom),4)
        return warp(im,zoom,x,y) if zoom>1 else im
