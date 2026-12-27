"""Portrait evidence compositions from verified source frames. No generated UI."""
import subprocess as sp
from pathlib import Path
import numpy as np
import cv2 as cv
import math, hashlib


def frame(cfg,s):
    key=s['source']
    path=Path(cfg['files'][key])
    if path.suffix.lower() not in ('.png','.jpg','.jpeg'):raise ValueError('证据镜头请使用用户提供的真实图片或截图')
    t=float(s.get('time',0))
    if not math.isfinite(t) or t!=0:raise ValueError('证据时间越界')
    chain=cfg.get('chains',{}).get(key) or 'null'
    args=['ffmpeg','-v','error','-nostdin','-threads','2','-i',str(path),'-an',
          '-frames:v','1','-vf',chain+',scale=min(2560\\,iw):-1','-f','image2pipe','-vcodec','png','-']
    raw=sp.check_output(args,timeout=45)
    if not raw:raise ValueError('证据画面不存在，请重新检查时间')
    return cv.imdecode(np.frombuffer(raw,np.uint8),1)

def contact(files,out):
    from PIL import Image,ImageDraw,ImageOps
    from layout19 import check_font,FONT,face
    check_font(FONT)
    page=Image.new('RGB',(1080,((len(files)+3)//4)*250),'#1B1B1C')
    d=ImageDraw.Draw(page)
    for i,(key,path) in enumerate(files.items()):
        x,y=i%4*270,i//4*250
        with Image.open(path) as im:
            pic=ImageOps.exif_transpose(im)
            pic.thumbnail((254,202))
            page.paste(pic,(x+8,y+6))
        d.text((x+8,y+210),key,font=face(21,520),fill='#fafafa')
    page.save(out,quality=90)

def cover(pic):
    h,w=pic.shape[:2]
    z=max(1080/w,1920/h)
    out=cv.resize(pic,(round(w*z),round(h*z)),interpolation=cv.INTER_LANCZOS4)
    left=(out.shape[1]-1080)//2
    return out[-1920:,left:left+1080].copy()

def region(pic,box):
    x,y,w,h=map(float,box)
    if not (0<=x<x+w<=1 and 0<=y<y+h<=1 and w>=.01 and h>=.01):
        raise ValueError('证据取景必须在原图范围内')
    H,W=pic.shape[:2]
    return pic[round(y*H):round((y+h)*H),round(x*W):round((x+w)*W)]

def aligned(a,b):
    # A split is only meaningful for the same composition.
    x,y=[cv.Canny(cv.resize(cv.cvtColor(im,cv.COLOR_BGR2GRAY),(270,480)),35,85) for im in (a,b)]
    score=lambda p,q:np.count_nonzero(p & cv.dilate(q,np.ones((5,5),np.uint8)))/max(1,np.count_nonzero(p))
    return min(score(x,y),score(y,x))>.42

def prepare(cfg,e,previous=None):
    src=e.get('proof19')
    import presenter11
    styled=presenter11.enabled(e)
    if not isinstance(src,list) or not 1<=len(src)<=(24 if styled else 2):raise ValueError('自动模式最多 24 项，经典模式最多两张')
    if e.get('layers') or e.get('document_context'):raise ValueError('独立证据镜头不能覆盖打码或已有图层')
    for s in src:
        if not isinstance(s,dict) or not str(s.get('source','')).startswith('P'):raise ValueError('需要 P 编号')
        for name in ('rect','highlight'):
            if name in s and (not isinstance(s[name],list) or len(s[name])!=4 or not all(type(v) in (int,float) and math.isfinite(v) for v in s[name])):
                raise ValueError('证据范围需要四个有限数值')
        if 'highlight' in s and 'rect' not in s:raise ValueError('局部强调需要取景框')
        if len(src)>1 and 'highlight' in s:raise ValueError('对比镜头请省略局部强调')
        if set(s)-{'source','time','rect','highlight','object_id'} or s.get('source') not in cfg['files']:
            raise ValueError('仅允许使用工程内已核验的素材编号')
    import objects20,space20
    objects20.distinct([],src,cfg['files'])
    items=objects20.related(cfg,e,src)
    # A shared page with multiple crops must come from exactly the same decode.
    sources={}
    for s in src:
        if s['source'] not in sources:sources[s['source']]=frame(cfg,s)
    images=[sources[s['source']] for s in src]
    shape=images[0].shape[:2]
    for i,s in enumerate(src):
        if 'rect' in s:images[i]=region(images[i],s['rect']).copy()
    if any(min(pic.shape[:2])<2 or np.std(cv.cvtColor(pic,cv.COLOR_BGR2GRAY))<1 for pic in images):raise ValueError('证据图片空白或过小')
    relation=objects20.entry(cfg,e,src,images,items)
    kind='photo'
    reveal=None
    if (styled and relation=='single' and e.get('intent')=='return' and e['objects20'][0]['role']=='context'
            and not e.get('heading19') and 'highlight' not in src[0]):
        reveal=space20.reveal(e,previous,e['objects20'][0],images[0],shape)
    if reveal:
        e['space20']=reveal
        e['_gallery20']=images
        kind='collection'
        out=space20.render(reveal,images,0)
    elif relation=='set':
        if not styled:raise ValueError('集合需要自动模式')
        n=e['end']-e['start']
        plan=e['space20']=space20.decide(e,e['objects20'],n,images,previous)
        if plan['method']=='original':
            import layout19
            e['declined20']=plan['reason']
            e['objects20']=[]
            e.pop('relation20')
            e.pop('proof19')
            e['_narrative20']['emphasis']=False
            return layout19.samples(cfg,e)
        kind='collection'
        e['_gallery20']=images
        out=space20.render(plan,images,0)
    elif styled and (len(images)==3 or (len(images)==2 and (relation=='peers' or e.get('intent')!='result'))):
        kind='pair'
        out=presenter11.evidence(e,images)
    elif len(images)==2:
        a,b=map(cover,images)
        if relation=='change' and aligned(a,b):
            kind='split'
            out=a.copy()
            out[:,540:]=b[:,540:]
            out[:,539:541]=230
            e['_compare19']=(a,b)
        else:
            kind='pair'
            out=np.full_like(a,18)
            for x,pic in zip((72,552),images):
                h,w=pic.shape[:2]
                z=min(456/w,912/h)
                W,H=round(w*z),round(h*z)
                left=x+(456-W)//2
                out[880-H//2:880-H//2+H,left:left+W]=cv.resize(pic,(W,H),interpolation=cv.INTER_AREA)
    elif 'rect' in src[0] and ('highlight' in src[0] or images[0].shape[1]>=images[0].shape[0]):
        kind='detail'
        pic=images[0]
        h,w=pic.shape[:2]
        z=min(936/w,920/h)
        W,H=round(w*z),round(h*z)
        if min(W,H)<64:raise ValueError('证据裁切过窄')
        left,top=(1080-W)//2,864-H//2
        if styled:
            e['_bottom11']=top+H
            out=presenter11.background(pic)
        else:out=np.full((1920,1080,3),(21,20,19),np.uint8)
        out[top:top+H,left:left+W]=cv.resize(pic,(W,H),interpolation=cv.INTER_LANCZOS4)
        if 'highlight' in src[0]:
            box=src[0]['highlight']
            region(pic,box)
            x,y,w,h=box
            v=top+round((y+h)*H)+8
            if styled:e["_line11"]=[left+round(W*x),v,round(W*w)]
            else:cv.line(out,(left+round(W*x),v),(left+round(W*(x+w)),v),(48,52,181),4,cv.LINE_AA)
    else:out=cover(images[0])
    if kind=='detail' and e.get('heading19') and H>460:
        raise ValueError('截图过高，请省略标题或调整取景')
    if min(out.shape[:2])<10 or np.std(out)<1:raise ValueError('无有效证据内容')
    e['_proof19']=out
    digest=hashlib.sha256(out)
    for pic in images:digest.update(np.ascontiguousarray(pic))
    e['evidence19']=dict(kind=kind,sha256=digest.hexdigest())
    return np.array([cv.resize(out,(270,480),interpolation=cv.INTER_AREA)])



