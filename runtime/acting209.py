"""Automatic edit design based on actual body motion, language and measurable picture evidence."""
import re,math,statistics as st, hashlib
import numpy as np
import cv2 as cv
from functools import lru_cache
from PIL import Image,ImageDraw
from layout19 import face,covered,WHITE

def safe(e):
    import brief11
    return bool(e.get('intent209') and e.get('direction208') and brief11.enabled(e)
        and not any(e.get(k) for k in ('proof19','declined20','layers','picture_take','visual_span','motion20','document_context','evidence_take','_manual19'))
        and not e['_narrative20']['hold'] and not e['layout19'].get('presenter11',{}).get('title'))

def emphasis(c,core,accent,maximum):
    if not core or c['text'].count(core)!=1:return False
    a,b=c['text'].split(core)
    for size in range(maximum,63,-4):
        runs=[(t,z,w) for t,z,w in [(a,51,620),(core,size,870),(b,51,620)] if t]
        width=sum(round(face(z,w).getlength(t)) for t,z,w in runs)+10*(len(runs)-1)
        if width<=864:break
    if width>864:return False
    c.update(runs207=runs,emphasis207=core,accent207=accent,smoke11=False,size=size,weight=870,cx=540,
             box=[540-width//2,c['cy']-size//2,width,size],color=WHITE)
    return True

def feature(e,area):
    if area not in ('eyes','mouth'):return
    rows=e.get('_tracking_rows',[])
    pts=[];wids=[]
    for r in rows:
        f=r.get('face') or {}
        if f.get('face_count',1)>1 or len(f.get('all_boxes',[]))>1:return
        if not f.get(area+'_box'):continue
        x,y,w,h=f[area+'_box']
        if w<.12 or w>.94 or y<.04 or y+h>.83:continue
        pts.append([round(r['t']*30),round((x+w/2)*1080),round((y+h*(.91 if area=='eyes' else .5))*1920)])
        wids.append(w)
    if len(pts)<max(8,.88*len(rows)) or pts[0][0]>4 or pts[-1][0]<e['end']-e['start']-6:return
    if any(b[0]-a[0]>6 or math.dist(a[1:],b[1:])>105 for a,b in zip(pts,pts[1:])):return
    smooth=[]
    for i,x,y in pts:
        seq=[p for p in pts if abs(i-p[0])<=7]
        smooth.append([i]+[round(st.median(p[j] for p in seq)) for j in (1,2)])
    w=round(min(1080,max(640,st.median(wids)*1410)))
    return dict(points=smooth,width=w,area=area)

def at(track,i):
    arr=np.asarray(track['points'])
    return [round(np.interp(i,arr[:,0],arr[:,j])) for j in (1,2)]

def crop(track,i,height=590):
    x,y=at(track,i)
    w=track['width'];h=round(w*height/1080)
    return [int(np.clip(x-w//2,0,1080-w)),int(np.clip(y-h//2,0,1920-h)),w,h]

def plane(img,rect,height):
    x,y,w,h=rect
    return cv.resize(img[y:y+h,x:x+w],(1080,height),interpolation=cv.INTER_CUBIC)

def snapshot(prev,cur,cfg,track):
    if not safe(prev) or prev['take']!=cur['take'] or cur['start']<=prev['end'] or prev['direction208']['role']!='action':return
    tr=feature(prev,track['area'])
    if not tr:return
    marker=prev['layout19'].get('interaction208') or {}
    samples=marker.get('track',[])
    candidates=[]
    for j,x,y in samples:
        cx,cy=at(tr,j)
        if abs(y-cy)>215 or abs(x-cx)>tr['width']*.48:continue
        candidates.append((abs(y-cy)+abs(j-(marker['start']+marker['end'])/2)*1.5,j))
    if len(candidates)<4:return
    i=min(candidates)[1]
    if i<0 or i>=prev['end']-prev['start']:return
    if '_raw207' in prev:
        import frames207
        im=next(frames207.read(prev,[i]))[1]
    else:
        import cut20,studio
        k=prev['take']
        chain=','.join(x for x in (studio.picture_scale(prev),cfg['chains'][k]) if x)
        im=next(cut20.decode(cfg['files'][k],prev['start'],[i],chain))[1]
    rect=crop(tr,i)
    before=plane(im,rect,590)
    if before.std()<8 or min(before.shape[:2])<400:return
    cur['_prior209']=before
    return dict(take=prev['take'],frame=prev['start']+i,rect=rect,sha=hashlib.sha256(before.tobytes()).hexdigest())

def fit(events,cfg):
    last=None
    for k,e in enumerate(events):
        if not safe(e):continue
        n=e['end']-e['start']
        if n<22:continue
        m=e['layout19'];story=e['intent209'];role=e['direction208']['role']
        caps=m['captions'];col=e.get('_tint207','#FFE2B6')
        for c in caps:
            if c.get('runs207'):continue
            sz=55 if len(c['text'])<=14 else 51
            width=round(face(sz,690).getlength(c['text']))
            if width>875:continue
            c.update(size=sz,weight=690,color=WHITE,smoke11=False,cx=540,
                     box=[540-width//2,c['cy']-sz//2,width,sz])
        g=dict(mode='natural',start=0,end=n-1)
        fx=m.get('interaction208') or {}
        if role=='question' and story['keyword']:
            for c in caps:
                if emphasis(c,story['keyword'],col,89):
                    g.update(mode='question',topic=story['keyword'])
                    break
        if role=='action' and fx.get('track') and not fx.get('spot'):
            g.update(mode='contact',start=fx['start'],end=fx['end'])
        if role=='result':
            tr=feature(e,story['detail'])
            if story['irony'] and e.get('lesson207') and last!='aside':
                for (a,b,txt),c in zip(e['lines'],caps):
                    key=story['turn']
                    if key not in txt or b-a<.56:continue
                    phrase=e.get('_phrase',[])
                    offset=''.join(z[0] for z in phrase).find(key)
                    if offset<0 or not all(z[2] for z in phrase[offset:offset+len(key)]):continue
                    cue=max(0,round(phrase[offset][1]*30)-e['start'])
                    if cue>=n-12:continue
                    if emphasis(c,key,col,104):
                        g.update(mode='aside',cue=cue,start=max(0,cue-11),end=min(n-1,cue+29),word=key)
                        break
            if g['mode']=='natural' and tr and k and n>=28:
                snap=snapshot(events[k-1],e,cfg,tr)
                if snap and last!='pair':
                    g.update(mode='pair',earlier=snap,track=tr)
                elif n>=54 and last!='detail' and re.search('明[显顯]|[区區][别別]|看起来|变化|区别|淡了|效果|改善|清楚|对比|看一下|看得', ''.join(c['text'] for c in caps)):
                    # Frame the real feature, not a manufactured "after". Keep native colour.
                    g.update(mode='detail',track=tr)
        if g['mode'] in ('detail','pair'):
            for c in caps:
                w,h=c['box'][2:]
                c.update(cx=540,cy=1470,box=[540-w//2,1470-h//2,w,h])
        g['label']=dict(question='提问重心',contact='接触点描线',aside='反预期停顿',pair='同源动作回看',detail='动态细节特写',natural='原景')[g['mode']]
        if g['mode']!='natural':m['acting209']=g
        last=g['mode']

def guard(e):
    """Exact extents for alternate layouts. Prior frame and live sample both precede any graphics."""
    m=e.get('layout19',{})
    g=m.get('acting209',{})
    if g.get('mode') not in ('pair','detail','contain'):return
    if not safe(e) or e.get('layers') or m.get('rise208'):raise ValueError('构图与保护图层冲突')
    if g.get('mode')=='pair':
        a=g['earlier']
        if a['take']!=e['take'] or a['frame']>=e['start'] or a['sha']!=hashlib.sha256(e['_prior209'].tobytes()).hexdigest():
            raise ValueError('回看镜头缺少原片证据')
    for i in range(e['end']-e['start'] if g['mode']!='contain' else 0):
        x,y,w,h=crop(g['track'],i,590 if g['mode']=='pair' else 800)
        if min(x,y)<0 or x+w>1080 or y+h>1920:raise ValueError('追踪超界')
    import layout19
    for c in m['captions']:
        h,w=layout19.tile(c).shape[:2]
        if c['cy']-h/2<1390 or c['cy']+h/2>1550 or min(c['cx'],1080-c['cx'])<w/2+50:raise ValueError('细节与字幕重叠')
    return dict(verified=True,action='实拍细节与字幕分区，逐帧检查裁切范围及时间方向')

@lru_cache(12)
def badge(text):
    covered(text)
    font=face(36,660)
    w=round(font.getlength(text))+48
    label=Image.new('RGBA',(w,66))
    draw=ImageDraw.Draw(label)
    draw.rounded_rectangle((0,0,w-1,65),radius=32,fill=(24,20,18,179),outline=(255,253,246,105),width=2)
    draw.text((w/2,30),text,fill='#fff7e9',font=font,anchor='mm')
    return cv.cvtColor(np.array(label),cv.COLOR_RGBA2BGRA)

def addtag(im,y,t):
    art=badge(t);h,w=art.shape[:2]
    dst=im[y:y+h,48:48+w]
    a=art[:,:,3:].astype('f')/255.
    dst[:]=dst*(1-a)+art[:,:,:3]*a

def stroke(im,points,thick=5):
    xy=np.round(points).astype('int32')
    cv.polylines(im,[xy+[1,3]],False,(59,46,36),thick+2,cv.LINE_AA)
    cv.polylines(im,[xy],False,(197,237,255),thick,cv.LINE_AA)

def draw(im,e,g,i):
    mode=g['mode']
    if mode=='contain':
        bg=cv.resize(cv.resize(im,(22,38),interpolation=cv.INTER_AREA),(1080,1920))
        out=cv.convertScaleAbs(bg,alpha=.27)
        out[34:1362,166:913]=cv.resize(im,(747,1328),interpolation=cv.INTER_AREA)
        return out
    if mode=='pair':
        # Top holds the action, bottom remains live. Contact never implies an improvement.
        bg=cv.resize(cv.resize(im,(22,38),interpolation=cv.INTER_AREA),(1080,1920))
        out=cv.convertScaleAbs(bg,alpha=.19)
        out[128:718]=e['_prior209']
        out[729:1319]=plane(im,crop(g['track'],i),590)
        addtag(out,155,'刚才');addtag(out,756,'现在')
        return out
    if mode=='detail':
        # A full-width moving crop over the live shot, retaining the original face above.
        cx,cy=at(g['track'],i)
        # Keep the detail at a deliberately different scale from the upper moving portrait.
        # Only a measured framing change. No skin filter or fabricated side-by-side.
        top=max(0,min(1920-858,round(st.median(p[2] for p in g['track']['points']))-354))
        out=cv.convertScaleAbs(cv.resize(cv.resize(im,(18,32)),(1080,1920)),alpha=.19)
        out[:858]=im[top:top+858]
        rect=crop(dict(g['track'],width=max(594,round(g['track']['width']*.79))),i,484)
        out[870:1354]=plane(im,rect,484)
        # reticle ticks distinguish detail from a temporal comparison
        for u,sign in [(38,1),(1042,-1)]:
            for v,dy in [(905,1),(1319,-1)]:
                stroke(out,[(u+sign*34,v),(u,v),(u,v+dy*31)],3)
        return out
    if mode=='aside' and g['start']<=i<=g['end']:
        c=e['layout19']['captions'][-1]
        # Three hand-drawn beats below the line. The actual punch word stays in the dialogue.
        cue=g['cue'];rel=i-cue
        pos=c['cy']+c['size']//2+44
        if c['cy']<1000:pos=c['cy']+c['size']//2+48
        for j in range(3):
            if -10+j*4<=rel<12+j*3:
                x=c['cx']-37+37*j
                cv.circle(im,(x,pos+2),10,(44,24,21),-1,cv.LINE_AA)
                cv.circle(im,(x,pos),9,(197,237,255),-1,cv.LINE_AA)
    return im

