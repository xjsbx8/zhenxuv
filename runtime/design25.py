"""Scene-derived negative space, caption contrast and restrained emphasis. No media I/O."""
import numpy as np
import cv2 as cv


def analyze(frames):
    # Three small spatial summaries, discarded after layout. No frame stored in the plan.
    ims=np.stack([cv.resize(f,(180,320),interpolation=cv.INTER_AREA) for f in frames])
    y=np.stack([cv.cvtColor(f,cv.COLOR_BGR2GRAY) for f in ims])
    edges=np.stack([cv.Canny(f,52,110) for f in y])
    drift=y.max(0)-y.min(0)
    # Preserve the worst observed highlight, not just the median of a changing shot.
    return y,edges,drift,ims


def area(metrics,box):
    x,y,w,h=box
    sl=np.s_[max(0,int(y/6)):min(320,int((y+h)/6)+1),max(0,int(x/6)):min(180,int((x+w)/6)+1)]
    values=metrics[0][(slice(None),)+sl]
    if not values.size:return 0.,255.,1.
    lows,highs=np.percentile(values,(10,90),axis=(1,2))
    low,high=lows.min(),highs.max()
    busy=(metrics[1][(slice(None),)+sl].mean()/96+metrics[2][sl].mean()/155)
    return float(low),float(high),min(1.,float(busy))


def quiet_corner(metrics,box):
    lo,hi,busy=area(metrics,box)
    return busy+.25*(hi-lo)/255


def text_style(metrics,box,previous=None):
    lo,hi,busy=area(metrics,box)
    # Minimize changes of ink when both variants have comparable contrast.
    dark=(lo+hi)/2 > 154+(12 if previous=='light' else -12 if previous=='dark' else 0)
    weak=(147-lo if dark else hi-109)/125
    backing=round(min(.79,max(0.,.65*weak+.12*busy)),3)
    mid=metrics[3].reshape(-1,3).astype('float32')
    brightness=mid.mean(1)
    pixels=mid[(brightness>62)&(brightness<225)]
    neutral=28 if len(pixels)<12 else 0
    tone=(np.median(pixels,axis=0) if not neutral else np.ones(3)*128)
    # Derive the accent from the captured midtones. Keep the body nearly neutral.
    chroma=tone-tone.mean()
    base=21 if dark else 247
    ink=np.clip(np.rint(base+.12*chroma),12 if dark else 230,35 if dark else 255)
    accent=np.clip(np.rint((53 if dark else 208)+.94*chroma),13 if dark else 152,77 if dark else 255)
    return dict(polarity='dark' if dark else 'light',ink=ink.astype(int).tolist(),
                emphasis=accent.astype(int).tolist(),backing=backing,texture=round(busy,3))


def spoken(e,metrics):
    """Never displace previously checked words, a screen proof or a baked-in title."""
    layout=e.get('layout19',{})
    if metrics is None or layout.get('manual') or layout.get('source_text22') or layout.get('presentation')!='auto':return
    stack=e.get('stack212') or {}
    if stack.get('mode','native') not in ('native','object','extracted','performance','contact'):return
    if e.get('screen212') or e.get('actions') or e.get('choices212') or e.get('auto_direct') is False:return
    if any(e.get(k) for k in ('_manual19','proof19','evidence19','picture_take','visual_span','document_context')):return
    if any(l.get('op') in ('privacy','crop') for l in e.get('layers',[])):return
    if (layout.get('presenter11') or {}).get('kind','speaker')!='speaker':return
    caps=layout.get('captions',[])
    if not caps or any(c.get('headline_only') or c.get('embedded22') or
                       not c.get('box') for c in caps):return
    boxes=[c['box'] for c in caps]
    x=min(b[0] for b in boxes);y=min(b[1] for b in boxes)
    box=[x,y,max(b[0]+b[2] for b in boxes)-x,max(b[1]+b[3] for b in boxes)-y]
    style=text_style(metrics,box)
    for c in caps:c['design25']=style
    layout['design25']=style


def vlog(plan,shot,frames):
    """Measure the actual composite at multiple instants. Keep geometry of protected shots."""
    start=shot['at'];end=start+shot['n']
    pos=[j for j,cap in enumerate(plan['captions']) if start<=cap[0]<end]
    if not pos:return
    styles=plan.setdefault('design25',{})
    prev=list(styles.values())[-1] if styles else {}
    for idx in pos:
        a,b,cy,size,lines=plan['captions'][idx]
        u=max(0,a-start);v=min(len(frames)-1,b-start-1)
        if u>v:continue
        picks=set(np.linspace(u,v,min(5,v-u+1),dtype=int).tolist())
        # Catch flashes between samples at low cost in the caption band.
        def light(j):
            f=frames[j]
            h,w=f.shape[:2]
            band=f[max(0,int((cy-.10)*h)):int((cy+.10)*h):max(1,h//80),::max(1,w//48)]
            return float(band.mean()) if band.size else 0.
        brightness=[light(j) for j in range(u,v+1)]
        picks.update((u+int(np.argmin(brightness)),u+int(np.argmax(brightness))))
        for layer in shot.get('motion',{}).get('layers',[]):
            j=layer['offset']+layer['n']//2
            if u<=j<=v:picks.add(j)
        metrics=analyze([frames[j] for j in sorted(picks)])
        width=min(1050,max(len(t) for t in lines)*size+36)
        height=round(len(lines)*size*1.52+44)
        def region(center):return [(1080-width)/2,center*1920-height/2,width,height]
        # Only refine within the original safe band. Never switch sides of the subject.
        candidates=[cy]
        if not (shot.get('motion') or shot.get('visual') or shot.get('continuous_from')):
            candidates.extend(p for p in [cy-.04,cy+.04,prev.get('cy',-1)]
                              if .16<=p<=.79 and abs(p-cy)<.05)
        def evaluate(p):
            box=region(p)
            depth=abs(p-cy)*2
            if prev and abs(prev['cy']-p)<.10:depth+=min(.14,abs(prev['cy']-p)*3)
            return quiet_corner(metrics,box)+depth
        center=min(candidates,key=evaluate)
        style=text_style(metrics,region(center),prev.get('polarity'))
        style['cy']=round(center,5)
        styles[str(a)]=style
        plan['captions'][idx]=[a,b,style['cy'],size,lines]
        prev=style


def draw(roi,k,style,alpha,shadow,t,entry,i):
    """Back only the glyphs and their immediate surround. No rectangular panel or pulse."""
    dark=style['polarity']=='dark'
    back=255 if dark else 0
    opacity=style['backing']
    if opacity:
        local=cv.dilate(alpha,np.ones((13,13),np.uint8))
        local=cv.GaussianBlur(local,(23,23),6)
        strength=cv.convertScaleAbs(local,alpha=opacity*t)
        if dark:cv.bitwise_not(roi,roi)
        cv.multiply(roi,cv.cvtColor(255-strength,cv.COLOR_GRAY2BGR),dst=roi,scale=1/255)
        if dark:cv.bitwise_not(roi,roi)
    mask=cv.cvtColor(np.uint8(255-np.minimum(255.,alpha*t+shadow*t*1.15)),cv.COLOR_GRAY2BGR)
    cv.multiply(roi,mask,dst=roi,scale=1/255)
    if back:
        cv.add(roi,cv.cvtColor(np.uint8(np.minimum(255-alpha*t,shadow*t*1.15)),cv.COLOR_GRAY2BGR),dst=roi)
    ink=cv.multiply(k,tuple(v/255 for v in style['ink'])+(1.,))
    if entry:
        from camera20 import ease
        a,b,zone=entry
        q=ease((i-a)/7)*ease((b-i)/6)
        if q>0:
            values=[(x+(y-x)*q)/255 for x,y in zip(style['ink'],style['emphasis'])]
            ink[zone]=cv.multiply(k[zone],tuple(values)+(1.,))
    cv.add(roi,ink,dst=roi)
