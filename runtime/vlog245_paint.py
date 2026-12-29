"""Replay approved visual decisions for proof and export."""
import cv2 as cv
import numpy as np
from camera20 import ease
import vlog23_motion as dyn

def samples(s):
    v=s.get('visual',{})
    k=v.get('method')
    n=s['n']
    if k=='space':
        rig=v['rig']
        a,b=rig['shift'],rig['read'][0]
        return [a//2,a,(a+b)//2,b,n-1]
    if k=='isolate':
        a,b=v['first'],v['last']
        return [a-1,a+(b-a)//4,s['evidence_frame'],b-(b-a)//4,b]
    if k=='push':
        t=v['stop']
        return [0,t//2,t,s['evidence_frame'],n-1]
    if k=='accent':
        t=v['at']
        return [t-2,t,t+4,t+8,v['end']-4]
    return []

def collect(job):
    return {key:None for s in job['shots'] for key in s.get('visual',{}).get('rig',{}).get('ids',[])[:-1]}

def apply(frames,s,root,gallery):
    if s['id'] in gallery:
        gallery[s['id']]=frames[s['evidence_frame']].copy()
    v=s.get('visual')
    if not v:return
    method=v['method']
    if 'motion' in s or len(frames)!=s['n']:raise ValueError('画面层或时长与预审不一致')
    h,w=frames[0].shape[:2]
    if method=='accent':return
    if method=='push':
        x,y=v['point']
        for i,im in enumerate(frames):
            z=1+(v['zoom']-1)*ease(i/v['stop'])
            mat=cv.getRotationMatrix2D((x*w,y*h),0,z)
            frames[i]=cv.warpAffine(im,mat,(w,h),flags=cv.INTER_CUBIC,borderMode=cv.BORDER_REPLICATE)
    elif method=='space':
        import space20
        rig=v['rig']
        if rig['ids'][-1]!=s['id'] or any(gallery.get(k) is None for k in rig['ids'][:-1]):
            raise ValueError('回看镜头缺少已审核的前文画面')
        prev=[gallery[k] for k in rig['ids'][:-1]]
        for i,im in enumerate(frames):
            opacity=ease(i/8)*ease((len(frames)-1-i)/13)
            if not opacity:continue
            plane=space20.render(rig,prev+[im],i,w,h)
            frames[i]=cv.addWeighted(im,1-opacity,plane,opacity,0)
    elif method=='isolate':
        masks=dyn.load_masks(root,v)
        for j,alpha in enumerate(masks):
            t=ease(min(j,len(masks)-1-j)/min(9,len(masks)//3))
            if not t:continue
            i=v['first']+j
            im=frames[i]
            # Keep the subject sharp. Defocus only its original surroundings.
            small=cv.resize(im,(270,480),interpolation=cv.INTER_AREA)
            blur=cv.GaussianBlur(small,(0,0),2.1)
            soft=cv.convertScaleAbs(blur,alpha=.82)
            matte=cv.GaussianBlur(cv.dilate(alpha,np.ones((3,3),np.uint8)),(0,0),1.15)
            mix=cv.resize(cv.convertScaleAbs(255-matte,alpha=t),(w,h))
            mix=cv.cvtColor(mix,cv.COLOR_GRAY2BGR)
            frames[i]=cv.add(cv.multiply(im,255-mix,scale=1/255),cv.multiply(cv.resize(soft,(w,h)),mix,scale=1/255))
    else:raise ValueError('未知的视觉决策')

    if 'stabilizer' in v:
        import steady223
        for i,im in enumerate(frames):
            frames[i]=steady223.warp(im,v['stabilizer'],i)

def accent_table(job,font):
    from PIL import ImageFont
    entries={}
    for s in job['shots']:
        v=s.get('visual',{})
        if v.get('method')!='accent':continue
        start,end,cy,size,lines=next(c for c in job['captions'] if s['at']<=c[0]<s['at']+s['n'])
        word=v['word']
        ft=ImageFont.truetype(str(font),size*2)
        ft.set_variation_by_axes([580])
        j,line=next((j,l) for j,l in enumerate(lines) if word in l)
        x=(1080-ft.getlength(line)/2)/2+ft.getlength(line.split(word)[0])/2
        y=(round(len(lines)*size*1.52+100)+(j-(len(lines)-1)/2)*size*1.52)/2
        entries[start]=(s['at']+v['at'],end,(slice(round(y-.67*size),round(y+.67*size)),slice(round(x),round(x+ft.getlength(word)/2))))
    return entries

def tint(roi,alpha,i,entry):
    a,b,zone=entry
    t=ease((i-a)/7)*ease((b-i)/6)
    if not t:return
    # Alter existing glyph ink only, without delaying or replacing text.
    ink=alpha[zone]
    patch=roi[zone]
    patch[:]=cv.subtract(patch,cv.merge([cv.convertScaleAbs(ink,alpha=t*k) for k in (.39,.12,0)]))


