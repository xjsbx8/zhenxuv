"""M19.1 typography on a 12-column portrait grid, planned once per shot."""
from pathlib import Path
from functools import lru_cache
import json, hashlib, re, subprocess as sp
import cv2 as cv
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter
import font_audit
import design_refs19 as refs

FONT=refs.ROOT/'fonts/NotoSansSC-VF.ttf'
IDENTITY='763146584cf0710223441356b4395e279021b0806c196614377a7a0174ae074a'
FAMILY='Noto Sans SC'
INK='#171919'
WHITE='#FFFDF8'
# 72 px margins, 12 columns of 56, 11 gutters of 24.
GRID=dict(margin=72,column=56,gap=24,baseline=8,caption_y=1424)

def check_font(path):
    info=font_audit.probe(Path(path),FAMILY)
    if not info.get('commercial_safe') or info.get('sha256')!=IDENTITY:
        raise ValueError('M19 需要随包的开源 Noto Sans SC，已禁止未知字体回退')
    for name,digest in [('OFL.txt','1c05c68c34f9708415aada51f17e1b0092d2cea709bf4a94cd38114f9e73d7d9'),
                        ('glyphs.txt','4d6eb1313de720a8f02d19159e63591b5386792152ad2e68fcf562d5f6654459')]:
        if hashlib.sha256(FONT.with_name(name).read_bytes()).hexdigest()!=digest:
            raise ValueError('请恢复随包字体授权及字符清单')
    return info

@lru_cache(1)
def coverage():
    return frozenset(FONT.with_name('glyphs.txt').read_text('utf8'))

def covered(text):
    missing=set(text)-coverage()
    if missing:raise ValueError('Noto Sans SC 缺字，停止导出，请替换 '+''.join(sorted(missing)))

@lru_cache(32)
def face(size,weight):
    f=ImageFont.truetype(str(FONT),size)
    f.set_variation_by_axes([weight])
    return f

def measure(text,role,limit):
    covered(text)
    size,weight={'caption':(48,520),'lead':(80,620),'accent':(64,570)}[role]
    while size>=36:
        x0,y0,x1,y1=face(size,weight).getbbox(text)
        if x1-x0<=limit:return size,weight,x1-x0,y1-y0
        size-=2
    raise ValueError('文字超宽，请在语义停顿处用 | 分页')

def tile(spec):
    if spec.get('runs207'):
        import director207
        return director207.typeset(spec)
    text=spec['text']
    covered(text)
    import presenter11
    f=(presenter11.serif if spec.get('serif11') else face)(spec['size'],spec['weight'])
    x,y,r,b=f.getbbox(text)
    img=Image.new('RGBA',(r-x+32,b-y+32))
    draw=ImageDraw.Draw(img)
    design=spec.get('design25')
    white=design['polarity']=='light' if design else spec['color']==WHITE
    color=tuple(reversed(design['ink'])) if design else spec['color']
    opacity='%02X'%round(78+202*design['backing']) if design else ('BB' if white else 'aa')
    shade=('#000000' if white else '#ffffff')+opacity
    draw.text((16-x,19-y),text,font=f,fill=shade,stroke_width=2+round(4*design['backing']) if design else 2)
    img=img.filter(ImageFilter.GaussianBlur(4))
    ImageDraw.Draw(img).text((16-x,16-y),text,font=f,fill=color,
        stroke_width=1,stroke_fill='#1010128C' if white else '#FFFFFFA0')
    bitmap=cv.cvtColor(np.array(img),cv.COLOR_RGBA2BGRA)
    return presenter11.smoke(bitmap) if spec.get("smoke11") else bitmap

def samples(cfg,e):
    if '_raw207' in e:
        import frames207
        n=e['end']-e['start']
        return np.stack([cv.resize(im,(270,480),interpolation=cv.INTER_AREA) for _,im in frames207.read(e,[int(n*q/6) for q in (1,3,5)])])
    key=e.get('picture_take',e['take'])
    start=e.get('picture_start',e['start'])
    n=e['end']-e['start']
    chain=cfg.get('chains',{}).get(key) or 'null'
    cmd=['ffmpeg','-nostdin','-v','error','-threads','2','-ss',str(start/30),'-i',cfg['files'][key],
         '-t',str(n/30),'-an','-vf',f'fps={90/n},scale=1080:1920,{chain},scale=270:480:flags=area',
         '-frames:v','3','-pix_fmt','bgr24','-f','rawvideo','-']
    buf=sp.check_output(cmd,timeout=60)
    if not buf:raise ValueError('无法测量镜头留白 '+key)
    return np.frombuffer(buf,np.uint8).reshape(-1,480,270,3)

def obstacles(e,sc,visible=None):
    boxes=[]
    for ob in sc.get('objects',[]):
        life=ob.get('lifecycle',{})
        base=e.get('picture_start',e['start'])/30
        if life.get('first_seen_t',0)>=base+(e['end']-e['start'])/30 or life.get('handoff_or_exit_t',1e9)<base:continue
        if visible and not any(life.get('first_seen_t',0)<base+stop and life.get('handoff_or_exit_t',1e9)>=base+start for start,stop in visible):continue
        # A hand-adjacent patch of fabric is only a proposal. For speaking shots
        # protect measured fingers and supported props, rather than the entire torso.
        if (visible is not None and e.get('_tracking_rows') and ob.get('category')=='handheld_product'
            and not ob.get('ocr_labels') and e.get('intent') in ('introduce','explain','hold','reaction','pause')
            and not e.get('picture_take')):continue
        if ob.get('best_box'):boxes.append(ob['best_box'])
    if sc.get('person',{}).get('primary_face_box'):boxes.append(sc['person']['primary_face_box'])
    for row in e.get('_tracking_rows') or []:
        if visible and not any(a-.04<=row['t']<=b+.04 for a,b in visible):continue
        f=row.get('face') or {}
        boxes.extend(f.get('all_boxes') or [])
        for name in ('box','eyes_box','mouth_box'):
            if f.get(name):boxes.append(f[name])
        for hand in row.get('hands',[]):
            if hand.get('index'):
                x,y=hand['index'][:2]
                boxes.append([x-.05,y-.05,.1,.1])
    for l in e['layers']:
        if l['op'] in ('ring','privacy'):boxes.append(l['rect'])
        if l['op']=='crop':
            w=l.get('width',.5)
            for _,x,y,z,*_ in l.get('keys') or [[0,l.get('x',.5),l.get('y',.5),1]]:
                width=w*z
                height=min(.8,width*l['rect'][3]/l['rect'][2])
                boxes.append([x-width/2,y-height/2,width,height])
    return [[x*1080,y*1920,w*1080,h*1920] for x,y,w,h in boxes]

def place(grays,boxes,ref,text,role,previous=None,allow_shift=False):
    size,weight,w,h=measure(text,role,936 if role=='caption' else 776)
    choices=[]
    if role=='caption':
        positions=[(540,y,0) for y in (1424,1352,1488,1280,1200)]
        for dx in ((48,96,144,192) if allow_shift else ()):
            for cx in (540-dx,540+dx):
                if min(cx,1080-cx)>=w/2+64:
                    positions.extend((cx,y,dx) for y in (1424,1352,1488))
    else:
        positions=[(72+w/2 if side==0 else 1008-w/2,y,2*j+side)
                   for j,y in enumerate((224,632,1088)) for side in range(2)]
    for rank,(cx,cy,zone) in enumerate(positions):
        x,y=round(cx-w/2),round(cy-h/2)
        blocked=sum(max(0,min(x+w,u+a+20)-max(x,u-20))*max(0,min(y+h,v+b+20)-max(y,v-20))
                    for u,v,a,b in boxes)
        if blocked and role!='caption':continue
        patches=grays[:,y//4:(y+h)//4,x//4:(x+w)//4]
        bright=np.mean(patches>155)
        black=bright>.68
        contrast=bright if black else 1-bright
        noise=float(np.mean([cv.Canny(a,50,120).mean()/255 for a in patches]))
        if role!='caption' and (noise>.15 or contrast<.70):continue
        if role=='caption':
            penalty=(.18*rank if not zone else .6+zone/400+abs(cy-1424)/450)+.13*(previous is not None and previous!=cy)
        else:
            penalty=.05*(zone//2)+ref['space'][zone]*.65
        score=penalty+noise*1.6+(1-contrast)*.5+min(3,blocked/max(w*h,1)*10)
        choices.append((score,dict(text=text,size=size,weight=weight,color=INK if black else WHITE,
                 cx=round(cx),cy=cy,box=[x,y,w,h],conflict=bool(blocked))))
    return min(choices,key=lambda x:(x[1]['conflict'],x[0]))[1] if choices else None

def plan(e,sc,frames,library,previous=None):
    target=refs.fingerprint(cv.resize(frames[len(frames)//2],(108,176)))
    intent=e.get('intent','explain')
    crops=any(l['op']=='crop' for l in e['layers'])
    kind=('compare' if intent=='contrast' else 'evidence' if crops or e.get('picture_take') or intent=='demonstrate'
          else 'lead' if intent in ('introduce','product','result') else 'quiet')
    kind={'detail':'evidence','pair':'compare','split':'compare'}.get(e.get('evidence19',{}).get('kind'),kind)
    ref=refs.select(library,kind,e.get('demo'),target)
    grays=np.stack([cv.cvtColor(a,cv.COLOR_BGR2GRAY) for a in frames])
    boxes=obstacles(e,sc) if not e.get('proof19') else []
    if e.get('evidence19',{}).get('kind')=='detail':boxes.append([72,384,936,960])
    manual=e.get('auto_direct') is False or e.get('_manual19')
    keep=[]
    notes=[]
    dur=(e['end']-e['start'])/30
    used=[]
    layers=list(e['layers'])
    word=e.get('keyword','')
    details=ref['panel_share']>.5 or ref['noise']>.08
    if e.get('proof19') and e.get('heading19'):
        kind19=e['evidence19']['kind']
        headings=e['heading19']
        if not isinstance(headings,list) or not 1<=len(headings)<=2 or any(
                not isinstance(t,str) or not 1<=len(t)<=12 or '\n' in t for t in headings):
            raise ValueError('heading19 只允许 1–2 行短标题')
        if kind19 in ('split','pair') and len(headings)!=2:raise ValueError('对比需要两个标签')
        for j,text in enumerate(headings):
            covered(text)
            pair=kind19 in ('split','pair')
            limit=392 if pair else 936
            size=42 if pair or j<len(headings)-1 else (72 if details else 80)
            weight=500 if size==42 else 620
            while size>36 and face(size,weight).getlength(text)>limit:size-=2
            x,y,r,b=face(size,weight).getbbox(text)
            w,h=r-x,b-y
            if w>limit:raise ValueError('请缩短标题')
            left=1008-w if pair and j else 72
            cy=160 if pair else ((448 if j==0 else 544) if kind19=='detail' else (152 if j==0 else 248))
            if len(headings)==1 and not pair:cy+=48
            top=round(cy-h/2)
            patch=grays[:,top//4:(top+h)//4,left//4:(left+w)//4]
            if not patch.size or np.std(patch)>65:
                notes.append('标题区域纹理密集，取消 '+text)
                continue
            keep.append(dict(op='type',style='editorial19',a=0,b=dur*(.64 if kind19=='split' else 1),text=text,size=size,
                        color=INK if np.median(patch)>155 else WHITE,weight=weight,
                        x=(left+w/2)/1080,y=cy/1920,design_box=[left,top,w,h]))
    if not e.get('declined20') and not e.get('_narrative20',{}).get('hold') and not e.get('proof19') and not keep and not manual and not layers and kind in ('lead','compare','evidence') and 2<=len(word)<=8:
        for a,b,text in e['lines']:
            if word in text and len(text)>len(word):
                start=max(0,a-e['start']/30)
                layers.append(dict(op='type',text=word,a=start,b=min(start+1.8,b-e['start']/30)))
                break
    for layer in layers:
        if layer['op']!='type' or manual or layer.get('behind') or layer.get('interaction') or layer.get('follow'):
            keep.append(layer)
            continue
        txt=layer['text']
        a,b=layer['a'],min(layer['b'],dur)
        if (kind=='quiet' or (crops and kind=='evidence') or b-a<.42 or
            any(a<end+.2 and b>start-.2 for start,end in used) or
            any(txt==s for _,_,s in e['lines'])):
            notes.append('原声、字幕或实物已表达，移除重复强调 '+txt)
            continue
        if face(36,570).getlength(txt)>776:
            notes.append('强调文字过长，保留口播字幕')
            continue
        spec=place(grays,boxes,ref,txt,'lead' if kind=='lead' else 'accent')
        if not spec:
            notes.append('缺少干净留白，放弃强调 '+txt)
            continue
        keep.append(dict(op='type',style='editorial19',a=a,b=b,text=txt,size=spec['size'],
                         color=spec['color'],weight=spec['weight'],x=spec['cx']/1080,y=spec['cy']/1920,
                         design_box=spec['box']))
        used.append((a,b))
    if not manual or e.get('proof19'):
        e['layers']=keep
        e['layers_json']=json.dumps(keep,ensure_ascii=False)
    # Freeze baseline and ink across each shot, including page turns.
    lines=e['lines']
    widest=max((s for _,_,s in lines),key=lambda t:face(48,520).getlength(t))
    if not e.get('proof19'):
        boxes=obstacles(e,sc,[(a-e['start']/30,b-e['start']/30) for a,b,_ in lines])
    base=place(grays,boxes,ref,widest,'caption',previous,
               allow_shift=bool(not manual and e.get('_tracking_rows') and not e.get('proof19') and not e.get('picture_take')))
    caps=[]
    for a,b,text in lines:
        size,weight,w,h=measure(text,'caption',936)
        caps.append(dict(text=text,size=size,weight=weight,cx=base['cx'],cy=base['cy'],color=base['color'],
                         box=[round(base['cx']-w/2),round(base['cy']-h/2),w,h]))
    if base['conflict']:notes.append('字幕候选位置均有遮挡风险，请人工复核')
    e['layout19']=dict(reference_signals={k:ref[k] for k in ('dark','noise','panel_share','multi_share')},
                       mode=kind,reference=ref['id'],origin=ref['origin'],grid=GRID,
                       font=FAMILY,captions=caps,notes=notes,manual=bool(manual))
    return base['cy']

def prepare(cfg,index,events):
    import presenter11,design25
    check_font(cfg['font'])
    if any(e.get('focus')=='compose' and presenter11.enabled(e) for e in events):presenter11.fonts()
    library=index.get('design19') or refs.candidates([],folder=None)
    import narrative20
    import continuity20
    continuity20.register(cfg,events)
    narrative20.context(events)
    previous=None
    for ix,e in enumerate(events):
        e.pop('choice25',None)
        e.pop('_field25',None)
        if e['focus']!='compose':continue
        if 'visual_span' in e:
            e['layout19']=dict(captions=[],notes=['无对白原景，需复核可见信息和隐私'],manual=False)
            continue
        for field in ('_proof19','evidence19','layout19','_compare19','_line11','_bottom11','_step11','_gallery20','_settled20','_geometry20','_approved_caption20','_states20','space20','objects20','relation20','decision20'):
            e.pop(field,None)
        if e.get('proof19') and e.get('_manual19'):raise ValueError('证据不能替代手工图层')
        if 'proof19' in e and not e['proof19']:raise ValueError('证据列表不能为空')
        if e.get('heading19') and not e.get('proof19'):raise ValueError('heading19 需要真实证据图片')
        for l in e['layers']:
            if l['op']=='type':
                covered(l['text'])
                if any(l.get(k) not in (None,FAMILY) for k in ('font','fontFamily','font_path')):
                    raise ValueError('仅允许已核验的 Noto Sans SC')
        for _,_,text in e['lines']:covered(text)
        sc=cfg.get('scenes',{}).get(e.get('picture_take',e['take']),{})
        if e.get('proof19'):
            import proof19
            frames=proof19.prepare(cfg,e,events[ix-1] if ix else None)
        else:
            frames=samples(cfg,e)
        if e.get('direction207') or e.get('direction208'):
            # Derive an ivory tint from the actual upper midtones of the scene.
            pixels=frames[len(frames)//2].reshape(-1,3)[:,::-1]
            sel=pixels[(pixels.mean(1)>105)&(pixels.mean(1)<235)]
            if len(sel)>300:
                rgb=np.percentile(sel,65,axis=0)
                tint=np.clip(255-(rgb.max()-rgb)*.95,[215,204,160],255)
                e['_tint207']='#%02X%02X%02X'%tuple(map(int,tint))
        previous=plan(e,sc,frames,library,previous)
        if not (e.get('proof19') or e.get('_manual19') or e.get('picture_take') or e.get('auto_direct') is False):
            e['_field25']=design25.analyze(frames)
        presenter11.plan(e,sc)
        previous=e["layout19"]["captions"][0]["cy"]
    import director207
    if any(e.get('visual_span') for e in events):
        import steady223
        if not steady223.prepare(cfg,events):raise ValueError('切点对应已改变，请重新观察')
    director207.fit(events)
    import director208
    director208.fit(events)
    import acting209
    acting209.fit(events,cfg)
    import ensemble212
    ensemble212.plan(cfg,index,events)
    import rhythm217
    rhythm217.arrange(events)
    for e in events:
        design25.spoken(e,e.pop('_field25',None))
    narrative20.finish(events)

def captions(e):
    return [(max(0,round(a*30)-e['start']),min(e['end']-e['start'],round(b*30)-e['start']),tile(spec),spec)
            for (a,b,_),spec in zip(e['lines'],e['layout19']['captions']) if not spec.get('headline_only') and not spec.get('embedded22')]

