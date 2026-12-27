"""Lighting, mount edges and optical separation for authorised image planes."""
import math
import cv2 as cv
import numpy as np


def inspect(pic):
    """Text protection from local contrast and aligned connected components, not a category label."""
    h,w=pic.shape[:2]
    ratio=min(1.,900/max(w,h))
    g=cv.cvtColor(cv.resize(pic,(max(2,round(w*ratio)),max(2,round(h*ratio))),interpolation=cv.INTER_AREA),cv.COLOR_BGR2GRAY)
    detail=cv.absdiff(g,cv.GaussianBlur(g,(0,0),2))
    high=float(np.mean(detail>22))
    dominant=np.bincount((g//8).ravel(),minlength=32).max()/g.size
    labels=cv.connectedComponentsWithStats((detail>37).astype('uint8'))[2][1:]
    glyphs=[(y+h0/2,h0) for x,y,w0,h0,count in labels if 6<=h0<=min(80,len(g)*.6) and .12<=w0/h0<=2.2 and count>14]
    line=False
    if len(glyphs)>=4:
        y,h0=np.float32(glyphs).T
        step=max(4,float(np.median(h0)*.45))
        line=any(np.bincount(((y+delta)/step).astype(int)).max()>=4 for delta in (0.,.5*step))
    protect=bool(line or (dominant>.46 and high>.015) or high>.13 or w/h>=3.5)
    return dict(material='document' if protect else 'print',fine_detail=round(high,4),
                glyph_height=round(float(np.median([h0 for _,h0 in glyphs]))/ratio,2) if line else None)


def configure(images,previous=None):
    info=[inspect(im) for im in images]
    protect=any(r['material']=='document' for r in info)
    if previous and 'light' in previous:
        lighting=previous['light']
    else:
        # Soft key above the stage. Estimate lateral bias from the actual content.
        samples=[cv.resize(im,(12,12),interpolation=cv.INTER_AREA).astype('f') for im in images]
        lateral=np.median([float(p[:,6:].mean()-p[:,:6].mean()) for p in samples])
        lighting=[.55 if lateral>8 else -.55,-.835]
    return dict(planes=info,light=lighting,aperture=0. if protect else .014,
                yaw=0. if protect else 4.6,ramps=[.28,.46] if protect else [.33,.42],
                medium='document' if protect else 'print')


def texture(pic,obj,settled):
    h,w=pic.shape[:2]
    x,y,r,b=obj.get('uv',[0,0,w,h])
    if 'uv' in obj and settled:
        pic=pic[round(y):round(b),round(x):round(r)]
        x,y,r,b=0,0,pic.shape[1],pic.shape[0]
    return pic,np.float32([[x,y],[r-1,y],[r-1,b-1],[x,b-1]])


def backdrop(layers,rig,w,h):
    # At either join derive the background from exactly the visible pixels.
    # Never sample a hidden member or extend the authorised parent rectangle.
    W=72
    H=max(16,round(W*h/w))
    y,x=np.mgrid[0:H,0:W].astype(np.float32)
    x=(x+.5)/W-.5
    y=(y+.5)/H-.5
    lx,ly=rig['light']
    key=np.exp(-((x-.51*lx)**2+(y-.5*ly)**2)*2.5)
    field=np.zeros((H,W,3),'f')
    total=np.zeros((H,W),'f')
    for o,pic,src in layers:
        x0,y0=np.floor(src[0]).astype(int)
        x1,y1=np.ceil(src[2]).astype(int)+1
        sample=pic[y0:y1,x0:x1]
        thumb=cv.resize(sample,(9,12),interpolation=cv.INTER_AREA)
        blur=cv.GaussianBlur(thumb,(0,0),2.15)
        center=o['points'].mean(0)/np.float32([w,h])-.5
        a=np.exp(-((x-center[0])**2+(y-center[1])**2)*6)*o['alpha']
        field+=cv.resize(blur,(W,H),interpolation=cv.INTER_CUBIC)*a[:,:,None]
        total+=a
    field/=np.maximum(.00001,total[:,:,None])
    neutral=field.mean(axis=2,keepdims=True)
    tint=np.clip((field-neutral)*.45,-9,9)
    base=21.+38.*key+np.sqrt(neutral[:,:,0])*1.7-13.*(y+.5)
    bg=np.clip(base[:,:,None]+tint+np.float32([0.,.45,1.1]),8,108).astype('uint8')
    return cv.resize(bg,(w,h),interpolation=cv.INTER_LINEAR)


def blur_radius(rig,obj,w,h):
    # Inverse-depth difference from the target, in screen pixels.
    return min(w,h)*rig['aperture']*obj['defocus']


def shadow_pass(out,layers,rig):
    # Project shadows onto the backing surface only. Painting them in a
    # separate pass prevents a foreground shadow from dimming a text card.
    h,w=out.shape[:2]
    W,H=max(1,w//5),max(1,h//5)
    ambient=np.zeros((H,W),np.uint8)
    light=np.float32(rig['light'])
    for o,_,_ in layers:
        a=o['alpha']
        if a<.002:continue
        elevation=1.-min(1.,o['defocus'])
        pts=o['points']*np.float32([W/w,H/h])
        for dist,soft,amount in ((.005,.0055,74),(.021,.022,93)):
            layer=np.zeros_like(ambient)
            pts2=pts-light*(dist*min(W,H)*(.35+.65*elevation))
            cv.fillConvexPoly(layer,np.rint(pts2*16).astype('i'),round(amount*a),cv.LINE_AA,shift=4)
            layer=cv.GaussianBlur(layer,(0,0),max(.55,min(W,H)*soft*(.65+.35*elevation)))
            ambient=cv.add(ambient,layer)
    shaded=cv.resize(cv.min(ambient,183),(w,h),interpolation=cv.INTER_LINEAR)
    cv.multiply(out,cv.cvtColor(255-shaded,cv.COLOR_GRAY2BGR),dst=out,scale=1/255)


def mount(dst,quad,rig,obj,scale):
    # A shallow outer edge catches the key. No highlights on the picture itself.
    light=np.float32(rig['light'])
    width=max(1,round(scale*(2.7 if rig['medium']=='print' else 1.7)))
    for start,end in zip(quad,np.roll(quad,-1,axis=0)):
        v=end-start
        normal=np.array([v[1],-v[0]])/max(.01,np.linalg.norm(v))
        incident=max(0.,float(normal@light)*math.cos(obj['angle']))
        value=int(53+incident*(115 if rig['medium']=='print' else 89))
        cv.line(dst,tuple(np.rint(start*16).astype('i')),tuple(np.rint(end*16).astype('i')),
                (value-4,value,value+3),width,cv.LINE_AA,shift=4)


def paint(plan,images,i,w,h,objects):
    rig=plan['camera']
    settled=i<=plan['shift'] or i>=plan['read'][0]
    layers=[(o,*texture(images[o['index']],o,settled)) for o in sorted(objects,key=lambda j:-j['depth']) if o['alpha']>0.]
    out=backdrop(layers,rig,w,h)
    shadow_pass(out,layers,rig)
    for obj,pic,src in layers:
        quad=obj['points']
        radius=blur_radius(rig,obj,w,h)
        pad=round(4+radius*3.)
        left,top=np.maximum([0,0],np.floor(quad.min(axis=0)).astype(int)-pad)
        right,bot=np.minimum([w,h],np.ceil(quad.max(axis=0)).astype(int)+pad+1)
        bot=min(bot,round(rig['safe'][3]*h)+pad)
        if left>=right or top>=bot:continue
        dst=out[top:bot,left:right]
        quad=quad-np.float32([left,top])
        H,W=dst.shape[:2]
        alpha=obj['alpha']
        mask=np.zeros((H,W),np.uint8)
        cv.fillConvexPoly(mask,np.rint(quad*16).astype('i'),255,cv.LINE_AA,shift=4)
        # Pre-filter only minified textures. Use the full source at reading scale.
        if 'uv' not in obj or settled:
            width,height=np.ptp(quad,axis=0)
            scale=max(width/pic.shape[1],height/pic.shape[0])
            if scale<.65:
                size=tuple(max(2,round(v*scale*1.42)) for v in pic.shape[1::-1])
                pic=cv.resize(pic,size,interpolation=cv.INTER_AREA)
                src=np.float32([[0,0],[size[0]-1,0],[size[0]-1,size[1]-1],[0,size[1]-1]])
        M=cv.getPerspectiveTransform(src,quad)
        warp=cv.warpPerspective(pic,M,(W,H),flags=cv.INTER_CUBIC,borderMode=cv.BORDER_REPLICATE)
        if radius>.3:
            # Background only. The sharp foreground and its glyphs are untouched.
            # Pre-integrate a wide blur on the defocused plane only.
            if radius>2.5:
                reduced=(max(1,round(W*2.5/radius)),max(1,round(H*2.5/radius)))
                def soften(im):
                    small=cv.resize(im,reduced,interpolation=cv.INTER_AREA)
                    return cv.resize(cv.GaussianBlur(small,(0,0),2.45),(W,H),interpolation=cv.INTER_LINEAR)
                warp,mask=soften(warp),soften(mask)
            else:
                warp=cv.GaussianBlur(warp,(0,0),radius)
                mask=cv.GaussianBlur(mask,(0,0),radius)
        if radius<1.1:
            weight=alpha*max(0.,1.-radius/1.1)
            base=dst.copy() if weight<1. else None
            mount(dst,quad,rig,obj,min(w,h)/1080)
            if base is not None:cv.addWeighted(dst,weight,base,1.-weight,0,dst)
        a=mask.astype('f')*(alpha/255)
        cv.blendLinear(dst,warp,1-a,a,dst)
    return out

