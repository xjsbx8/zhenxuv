"""1.1 presenter treatment. Resolve once before review, replay the same plan at export."""
from pathlib import Path
from functools import lru_cache
import hashlib, re, json
import numpy as np
import cv2 as cv
from PIL import ImageFont
import font_audit

FONTS=Path(__file__).resolve().parents[1]/'fonts'
SERIF='NotoSerifSC-VF.ttf'
PINS={SERIF:'a4aed9985a5916fbf6690456f8732a9fccd517938e353165d4142b4f11a39280',
      'OFL-Serif.txt':'f079b805737e6009eb38815522148c25d463da4036f3c19bb96936651485608a',
      'glyphs-serif.txt':'a26ad0e2d34064876a05ccd1a0faabe679c7197bc3b78757a472dfb979f57f30'}

def fonts():
    for name,digest in PINS.items():
        if hashlib.sha256((FONTS/name).read_bytes()).hexdigest()!=digest:
            raise ValueError('请恢复随包开源宋体、授权和字符清单')
    if not font_audit.probe(FONTS/SERIF,'Noto Serif SC').get('commercial_safe'):
        raise ValueError('未通过开源字体核验')

@lru_cache(1)
def chars():
    return frozenset((FONTS/'glyphs-serif.txt').read_text('utf8'))

@lru_cache(24)
def serif(size,weight):
    f=ImageFont.truetype(str(FONTS/SERIF),size)
    f.set_variation_by_axes([weight])
    return f

from brief11 import enabled

def background(pic):
    small=cv.resize(pic,(100,180),interpolation=cv.INTER_AREA)
    return cv.resize(cv.convertScaleAbs(cv.GaussianBlur(small,(31,31),10),alpha=.29),(1080,1920))

def evidence(e,images):
    # Work only on the authorized crops. Never use the hidden surrounding image.
    out=background(images[0])
    panes=[]
    for pic in images:
        h,w=pic.shape[:2]
        z=min(510/w,990/h)
        W,H=round(w*z),round(h*z)
        if min(W,H)<60:raise ValueError('对照图片过窄，请换取景')
        plate=np.full((990,510,3),19,np.uint8)
        y,x=(990-H)//2,(510-W)//2
        plate[y:y+H,x:x+W]=cv.resize(pic,(W,H),interpolation=cv.INTER_AREA if z<1 else cv.INTER_LANCZOS4)
        panes.append(plate)
    out[216:1206,22:532]=panes[0]
    out[216:1206,548:1058]=panes[1]
    if len(panes)==3:e['_step11']=panes[2]
    return out

def facebox(e,sc):
    rows=e.get('_tracking_rows') or []
    boxes=[r['face']['box'] for r in rows if (r.get('face') or {}).get('box')]
    if rows:
        if len(boxes)<max(2,len(rows)*.65) or any(len((r.get('face') or {}).get('all_boxes',[]))>1 for r in rows):return
        if np.ptp(np.array(boxes)[:,:2],axis=0).max()>.18:return
        box=np.median(boxes,axis=0).tolist()
    else:box=sc.get('person',{}).get('primary_face_box')
    if box:
        x,y,w,h=box
        if .1<w<.69 and .13<y+h/2<.57 and .19<x+w/2<.81:return [round(float(v),4) for v in box]

def intro(e,face):
    context=e.get('_narrative20',{})
    if (not face or not context.get('emphasis') or e.get('picture_take') or e.get('document_context')
        or e['end']-e['start']<26 or any(l.get('op') not in ('focus','type') for l in e['layers'])):return
    anchor=e.get('anchor') or e.get('keyword') or ''
    a,b,line=next((row for row in e['lines'] if anchor and anchor in row[2]),e['lines'][0])
    if not anchor and context['position']!='opening' and e.get('intent')!='introduce':return
    if not (isinstance(anchor,str) and 2<=len(anchor)<=6 and anchor in line):
        anchor=re.split('[，。！？、,!? ]',line)[0]
    if not re.fullmatch(r'[\u4e00-\u9fffa-zA-Z0-9]{2,6}',anchor) or set(anchor)-chars():return
    if re.fullmatch('大家好|哈喽|首先|然后|就是说|朋友们|这个|今天|我们|接下来|你们好|大家',anchor):return
    if (context['position']=='opening' and line.index(anchor)>2) or any(l.get('op')=='type' and l['text']!=anchor for l in e['layers']):return
    x,y,w,h=face
    if y<.09 or h>.5:return
    if re.search(r'不|没|别|无|未',line) and not re.search(r'不|没|别|无|未',anchor):return
    cue=context['anchor']
    start=max(0,round(a*30)-e['start'],cue['frame'])
    opening=context['position']=='opening' and start<=3
    if opening:start=0
    end=min(e['end']-e['start'],start+55,round(b*30)-e['start']+(6 if opening else 1))
    if end-start<18:return
    size=min(232 if opening else (124 if context['position']=='closing' else 108),860//len(anchor))
    cy=246
    if not opening:
        rows=[r for r in e.get('_tracking_rows',[]) if start<=r['t']*30<=end]
        blocked=[face]+[r['face']['box'] for r in rows if (r.get('face') or {}).get('box')]
        for row in rows:
            for hand in row.get('hands',[]):
                for point in ('pinch_anchor','index'):
                    if hand.get(point):
                        px,py=hand[point][:2]
                        blocked.append([px-.055,py-.055,.11,.11])
        width=serif(size,800).getlength(anchor)
        # Avoid the lower caption band and every measured face/fingertip on the cue.
        def safe(v):
            return not any(abs((x+w/2)*1080-540)<width/2+540*w+26 and
                           abs((y+h/2)*1920-v)<size*.59+960*h+26 for x,y,w,h in blocked)
        cy=next((v for v in (1216,1140,1280,226,170) if safe(v)),None)
        if cy is None:return
    return dict(text=anchor,size=size,weight=800,color='#FFE199' if opening else '#FFFDF8',serif11=True,
        start=start,end=end,cy=cy,variant='open' if opening else 'settle' if context['position']=='closing' else 'accent')

def plan(e,sc):
    meta=e['layout19']
    if not enabled(e):
        meta['presentation']='classic'
        return
    meta['presentation']='auto'
    kind=e.get('evidence19',{}).get('kind')
    f=facebox(e,sc)
    fx=dict(kind=kind or 'speaker')
    if kind=='pair' and '_step11' in e:
        if e['end']-e['start']<36:raise ValueError('三图对照至少需要 1.2 秒')
        fx['step']=True
        for l in e['layers']:
            if l.get('x',0)>.5:l['a']=round((e['end']-e['start'])*.53/30,4)
    if kind=='detail':
        if '_line11' in e:
            cue=e['_narrative20']['anchor']
            fx.update(line=e['_line11'],line_start=cue['frame'])
        if f and e['_bottom11']<=1180 and not e.get('picture_take'):
            if max(c['box'][2] for c in meta['captions'])<=510:fx['inset']=f
    if not kind:
        title=None if sc.get('has_verified_object') or e.get('direction208') else intro(e,f)
        if title:
            fx.update(title=title,face=f)
            e['layers']=[]
            if e.get('pulse'):
                e['pulse'].update(design='presenter_'+title['variant'],window=[title['start']/30,title['end']/30],beat_count=1,choreography_beats=['spoken_open'])
            for line,cap in zip(e['lines'],meta['captions']):
                if (line[2]==title['text'] and round(line[0]*30)-e['start']>=title['start']
                     and round(line[1]*30)-e['start']<=title['end']):
                    cap['headline_only']=True
            meta['notes'].append('人物短词取自原话，避开表情和手势')
    for l in e['layers']:
        if l.get('style')!='editorial19' or l['size']<56 or set(l['text'])-chars():continue
        font=serif(l['size'],l['weight'])
        x,y,r,b=font.getbbox(l['text'])
        if r-x<=l['design_box'][2]+4 and b-y<=l['design_box'][3]+8:l['serif11']=True
    e['layers_json']=json.dumps(e['layers'],ensure_ascii=False)
    if kind in ('detail','pair') or fx.get('title'):
        for c in meta['captions']:
            c.update(color='#FFFDF8',smoke11=True)
            if kind in ('detail','pair'):
                c['cy']=1424
                c['box'][1]=1424-c['box'][3]//2
                if fx.get('inset'):
                    c['cx']=737
                    c['box'][0]=737-c['box'][2]//2
    else:
        for c in meta['captions']:
            if c['color']=='#FFFDF8':c['smoke11']=True
    meta['presenter11']=fx

def smoke(bitmap):
    a=bitmap[:,:,3:].astype('f')/255
    dark=np.zeros_like(a)
    dark[6:-6]=.45
    opacity=a+dark*(1-a)
    return np.dstack(((bitmap[:,:,:3]*a+np.array([30,25,21])*dark*(1-a))/np.maximum(opacity,.001),opacity*255)).astype('uint8')

def painter(e):
    from studio import Matte, smooth, paste
    from layout19 import tile
    fx=(e.get('layout19') or {}).get('presenter11') or {}
    title=fx.get('title')
    if not any(k in fx for k in ('title','inset','line','step')):return None
    if title:headline=tile(title)
    matte=Matte() if title or fx.get('inset') else None
    n=e['end']-e['start']
    def draw(im,raw,i):
        p=i/max(1,n-1)
        if fx.get('step'):
            v=round(990*smooth((p-.38)/.15))
            if v:im[216:216+v,548:1058]=e['_step11'][:v]
        if fx.get('line'):
            x,y,w=fx['line']
            u=smooth((i-fx['line_start']+1)/max(1,min(9,n-fx['line_start'])))
            if u:
                pts=np.array([(x+round(w*t),y-round(4*np.sin(t*np.pi))) for t in np.linspace(0,u,30)],np.int32)
                cv.polylines(im,[pts],False,(22,125,222),5,cv.LINE_AA)
        if title and title['start']<=i<title['end']:
            alpha=matte(raw)
            bg=background(raw)
            if title['variant']!='open':
                # Mid-sentence emphasis retains the original framing, including hands.
                u=min(1,(i-title['start']+1)/4,(title['end']-i)/4)
                amt=.68*smooth(u)
                bg=cv.addWeighted(raw,1-amt,bg,amt,0)
                result=cv.blendLinear(bg,raw,1-alpha,alpha)
                # The subject stays in focus, but cannot erase the only copy of a subtitle.
                paste(result,headline,540,title['cy'],1)
                e['matte_frames']+=1
                return result
            k=smooth((i-title['end']+9)/8)
            paste(bg,headline,540,246,1-k)
            shift=round(322*(1-k))
            if shift and k>0:
                # Only extend the leading edge. Never blend in a second, unshifted face.
                strip=cv.resize(raw[:1],(1080,shift))
                bg[:shift]=cv.addWeighted(bg[:shift],1-k,strip,k,0)
            h=1920-shift
            a=cv.GaussianBlur(alpha[:h],(7,7),1.8) if .05<alpha.mean()<.96 else np.ones((h,1080),'f')
            a[:56]*=np.linspace(0,1,56,dtype='f')[:,None]
            a+=k*(1-a)
            bg[shift:]=cv.blendLinear(bg[shift:],raw[:h],1-a,a)
            e['matte_frames']+=1
            return bg
        if fx.get('inset'):
            y=max(e['_bottom11']+8,1096)
            w=round((1920-y)*9/16)
            a=cv.resize(matte(raw),(w,1920-y),interpolation=cv.INTER_AREA)
            if .05<a.mean()<.96:
                e['matte_frames']+=1
                person=cv.resize(raw,(w,1920-y),interpolation=cv.INTER_AREA)
                edge=cv.dilate(a,cv.getStructuringElement(cv.MORPH_ELLIPSE,(9,9)))
                fade=np.minimum(np.linspace(0,1,28,dtype='f')[:,None],1)
                for mask in (a,edge):
                    mask[:28]*=fade
                    mask[:,-34:]*=np.linspace(1,0,34,dtype='f')
                target=im[y:,0:w]
                h=target.shape[0]
                v=cv.blendLinear(target,np.full_like(target,239),1-edge[:h],edge[:h])
                target[:]=cv.blendLinear(v,person[:h],1-a[:h],a[:h])
        return im
    return draw
