"""Timed layer stack in output coordinates; decoder inputs stay project-bound."""
def validate(index,guide):
    for j,s in enumerate(guide):
        items=s.get('layers',[])
        if len(items)>8:raise ValueError('单镜最多八个附加层')
        if s.get('title') and items:raise ValueError('请将标题写入图层列表')
        for item in items:
            a,b=item['begin'],item['end']
            if not 0<=a<b<=s['n'] or not 0<item.get('opacity',1)<=1:raise ValueError('图层区间或不透明度无效')
            if item['depth'] not in ('front','behind') or (item['depth']=='behind' and s['layer'] not in ('person','foliage')):raise ValueError('遮挡层需要主体遮罩')
            area=item.get('rect',[0,0,1,1])
            if len(area)!=4 or min(area)<0 or min(area[2:])<.04 or area[0]+area[2]>1 or area[1]+area[3]>1:raise ValueError('图层越界')
            if item['kind']=='words':
                if not 1<=len(item.get('text','').strip())<=9 or not .13<=item.get('y',.35)<=.75:raise ValueError('检查文字位置或长度')
            elif item['kind']=='view':
                k=item.get('take');start=item.get('offset',0)
                if k not in index or start<0 or start+(b-a)/30>index[k]['duration']+.005:raise ValueError('叠加素材区间无效')
            else:raise ValueError('图层类型无效')
        n=s.get('bridge',0)
        if n:
            if j+1==len(guide) or not 2<=n<=s['n']//2 or guide[j+1]['start']<n/30:raise ValueError('下一镜没有足够前置帧')
            if s.get('wipe','luma') not in ('luma','leaves','water'):raise ValueError('未知过渡')
            if s.get('wipe')=='leaves' and s['layer']!='foliage':raise ValueError('枝叶过渡需要环境遮罩')
            nxt=guide[j+1]
            s['handoff']=dict(take=nxt['take'],offset=round(nxt['start']-n/30,6),count=n)
    return guide

def refine(a):
    import cv2 as cv,numpy as np
    sm=cv.resize(a,(360,640),interpolation=cv.INTER_AREA)
    core=cv.morphologyEx(np.uint8(sm>.87),cv.MORPH_OPEN,cv.getStructuringElement(cv.MORPH_ELLIPSE,(5,5)))
    count,labels,stats,_=cv.connectedComponentsWithStats(core)
    if count<2:return None
    valid=np.r_[False,stats[1:,4]>max(200,stats[1:,4].max()*.04)]
    kept=valid[labels].astype('f')
    fringe=cv.GaussianBlur(cv.dilate(kept,np.ones((5,5),'u1')),(5,5),1)
    return cv.resize(fringe,(1080,1920))*np.clip((a-.22)/.68,0,1)

def blend(base,top,weight):
    import cv2 as cv,numpy as np
    w=np.clip(weight,0,1).astype('f')
    return cv.blendLinear(base,top,1-w,w)

def fit(im,w,h):
    import cv2 as cv
    ih,iw=im.shape[:2]
    z=min(iw/w,ih/h)
    x=int((iw-z*w)/2);y=int((ih-z*h)/2)
    return cv.resize(im[y:ih-y,x:iw-x],(w,h))

class Stack:
    def __init__(self,cfg,s,proof):
        import numpy as np
        from journey import footage,lettering
        self.s=s;self.items=[];self.proof=proof
        self.yy,self.xx=np.mgrid[0:480,0:270].astype('f');self.xx/=270;self.yy/=480
        def stream(k,t,n):return footage(cfg['files'][k],cfg['chains'][k],t,n)
        for l in s.get('layers',[]):
            if l.get('layout'):
                from verse import Verse
                data=Verse(l,s,cfg['bpm'],cfg['font'])
            elif l['kind']=='words':
                data=lettering(dict(layer=s['layer'],title=l['text'],height=l.get('y',.35)),cfg['font'])
            else:data=stream(l['take'],l.get('offset',0),l['end']-l['begin'])
            self.items.append((l,data))
        h=s.get('handoff')
        self.incoming=stream(h['take'],h['offset'],h['count']) if h else None

    def apply(self,im,i,mask):
        from journey import smooth
        import numpy as np,cv2 as cv
        s=self.s;n=s['n']
        for l,data in self.items:
            a,b=l['begin'],l['end']
            if not a<=i<b:continue
            back=l['depth']=='behind'
            if l.get('layout'):
                if not back or mask is not None:data.draw(im,i-a,mask if back else None)
                continue
            src=next(data) if l['kind']=='view' else None
            if back and mask is None:continue
            x,y,w,h=[round(z*v) for z,v in zip(l.get('rect',[0,0,1,1]),[1080,1920,1080,1920])]
            w=min(w,1080-x);h=min(h,1920-y)
            base=im[y:y+h,x:x+w]
            occlude=mask[y:y+h,x:x+w] if back else 0.
            if back and s['layer']=='foliage' and src is None:occlude=occlude*.58
            enter=smooth((i-a)/min(16,max(1,(b-a)*.34)))
            leave=smooth((b-1-i)/8) if b<n or src is None else 1.
            weight=l.get('opacity',1)*leave*(1-occlude)
            if src is not None:
                if l.get('reveal',False):
                    dx=self.xx-.5;dy=self.yy-.45
                    radius=np.sqrt(dx*dx*.6+dy*dy)
                    gate=cv.resize(np.clip((enter*.86-radius)/.13,0,1),(w,h))
                else:gate=np.full((h,w),enter,'f')
                view=fit(src,w,h)
                if back and l.get('foreground')=='plants':
                    # Restore near vegetation only below the horizon, above the person.
                    small=cv.resize(view,(270,480),interpolation=cv.INTER_AREA)
                    hue,sat,val=cv.split(cv.cvtColor(small,cv.COLOR_BGR2HSV))
                    green=np.uint8((hue>=29)&(hue<89)&(sat>57)&(self.yy>.585))
                    green=cv.morphologyEx(green,cv.MORPH_OPEN,np.ones((3,3),'u1'))
                    lip=np.maximum.accumulate(green,axis=0).astype('f')
                    near=cv.resize(cv.GaussianBlur(lip,(3,3),.6),(w,h))*smooth((enter-.78)/.22)
                    weight=l.get('opacity',1)*leave*(1-occlude*(1-near))
                base[:]=blend(base,view,gate*weight)
            else:
                ink,shade=data
                if w!=1080 or h!=1920:
                    ink,shade=(cv.resize(m,(w,h)) for m in data)
                shift=int((1-enter)*w*.21)
                if shift and back and s['layer']=='person':
                    center=w//2
                    def slide(f):
                        z=np.zeros_like(f)
                        z[:,shift:center]=f[:,:center-shift]
                        z[:,center:w-shift]=f[:,center+shift:]
                        return z
                    ink,shade=slide(ink),slide(shade)
                if l.get('reflect'):
                    horizon=l.get('y',.35)+.049
                    u=self.xx+(.002+.006*np.clip(self.yy-horizon,0,1))*np.sin(self.yy*171+i*.29+np.sin(self.yy*37)*5)
                    v=horizon-(self.yy-horizon)*.91+.008*np.sin(self.yy*117+i*.16)
                    refl=cv.remap(ink,u*w,v*h,cv.INTER_LINEAR)
                    refl*=np.clip(1-(self.yy-horizon)*6,0,1)*np.clip((self.yy-horizon)*70,0,1)*(.52+.16*np.sin(self.yy*590+i*.11))
                    ink=np.maximum(ink,cv.resize(refl,(w,h)))
                base[:]=blend(base,np.zeros_like(base),shade*weight*enter*.64)
                base[:]=blend(base,np.full_like(base,(218,247,255)),ink*weight*enter)
        if self.incoming and i>=n-s['bridge']:
            count=s['bridge'];idx=i-n+count
            p=smooth(idx/(count-1))
            incoming=next(self.incoming)
            small=cv.resize(im,(270,480),interpolation=cv.INTER_AREA)
            lum=cv.cvtColor(small,cv.COLOR_BGR2GRAY).astype('f')/255
            lum=cv.GaussianBlur(lum,(0,0),4)
            mode=s.get('wipe')
            if mode=='leaves':
                dist=.62*cv.resize(mask,(270,480))+.38*self.xx
            elif mode=='water':
                dist=.78*self.yy+.15*lum+.04+.024*np.sin(self.xx*13+self.yy*55+idx*.22)
            else:dist=.65*(1-lum)+.35*self.yy
            k=cv.resize(np.clip((p*1.32-dist)/.32,0,1),(1080,1920))
            im=blend(im,incoming,k)
        return im

    def close(self):
        # Finish each FFmpeg reader and check its exit status.
        for it in [d for l,d in self.items if l['kind']=='view']+[self.incoming]:
            if it is not None and next(it,None) is not None:raise ValueError('图层帧数异常')
