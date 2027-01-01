"""Local observation and interaction accents. All spatial data in 270 x 480 proxy units."""
from collections import Counter
import math
import cv2 as cv
import numpy as np
import performance214 as perf

def source_text(frames,local=False):
    # Look for a recurring baseline of outlined, high-contrast glyphs with changing widths.
    if len(frames)<8:return
    hits=[]
    for i in np.linspace(0,len(frames)-1,min(56,len(frames)),dtype=int):
        im=cv.resize(frames[i],(360,640),interpolation=cv.INTER_AREA)[320:575]
        b,g,r=cv.split(im)
        light=((r>170)&(g>138)&((b<136)|(b>158))).astype(np.uint8)
        dark=cv.dilate((np.maximum(g,r)<100).astype(np.uint8),np.ones((5,5),np.uint8))
        mask=(light&dark)*255
        rows=cv.morphologyEx(mask,cv.MORPH_CLOSE,np.ones((3,8),np.uint8))
        for x,y,w,h,area in cv.connectedComponentsWithStats(rows)[2][1:]:
            if not (9<=h<=42 and 55<w<340 and w>3*h and abs(x+w*.5-180)<38):continue
            z=mask[y:y+h,x:x+w]>0
            if .14<z.mean()<.77 and np.count_nonzero(z[:,1:]!=z[:,:-1])>w*h*.12:
                hits.append((int(i),int(y+320+h/2),int(h),int(w)))
    if not hits:return
    best=max(hits,key=lambda a:len({i for i,y,_,_ in hits if abs(y-a[1])<6}))
    cluster=[r for r in hits if abs(r[1]-best[1])<6]
    support=len({r[0] for r in cluster})/min(len(frames),56)
    # A single phrase may hold exactly the same subtitle over the whole shot.
    # Require a long centered line for this exception and confirm it across shots.
    stable=local and support>=.64 and np.median([r[3] for r in cluster])>=105
    varying=np.ptp([r[3] for r in cluster])>=28
    if support>=.34 and (varying or stable):
        return dict(y=best[1]*3,h=max(r[2] for r in cluster)*3+42,support=round(support,3))

def text_bands(events,index):
    # Share only a corroborated band between adjacent sentences on the same take.
    local=[(e.get('_tracking_rows') or [{}])[0].get('source_text22') for e in events]
    for i,e in enumerate(events):
        prior=None if e.get('insert284') else index['takes'][e['take']].get('source_text22')
        near=[local[j] for j,q in enumerate(events) if local[j] and q['take']==e['take']
              and abs(q['first']-e['first'])<=2 and q.get('performance215')]
        band=local[i] or prior
        matches=[v for v in near if abs(v['y']-(band or near[0])['y'])<=36]
        if len(matches)>=2:
            yield dict(y=round(np.median([v['y'] for v in matches])),h=max(v['h'] for v in matches),
                       samples=len(matches),support=min(v['support'] for v in matches))
        else:yield prior

def bake(e,source):
    if (not source or not e.get('performance215') or e.get('focus')!='compose'
        or e.get('auto_direct') is False or e.get('_manual19') or e.get('actions')
        or e.get('picture_take') or e.get('proof19') or e.get('screen212') or e.get('document_context')
        or e.get('visual_span') or any(l.get('op')=='privacy' for l in e.get('layers',[]))):return
    m=e.get('layout19') or {}
    if m.get('presentation')!='auto' or m.get('manual'):return
    # Never remove burned-in text. Suppress only the redundant generated track.
    m['source_text22']=source
    for k in ('presenter11','direction207','interaction208','acting209','rise208'):m.pop(k,None)
    for c in m['captions']:
        for k in ('headline_only','runs207','emphasis207','accent207','serif11'):c.pop(k,None)
        c['embedded22']=True
    if all(l['op'] in ('type','ring','zoom','crop') for l in e.get('layers',[])):
        e.update(layers=[],layers_json='[]')

def split(rows):
    runs=[]
    for row in rows:
        if not runs or row.get('cut22'):runs.append([])
        runs[-1].append(row)
    return runs

def groups(rows,kind,frame,n,confirmed,text=None):
    """Rank a true fingertip or a supported, steadily held contour. No bridging cuts."""
    opts=[]
    for run in split(rows):
        if min(abs(round(r['t']*30)-frame) for r in run)>10:continue
        for g in perf.chains(run,kind):
            seg=[]
            for t,xy,v in g:
                visible=0<=t<n and abs(t-frame)<=49 and 14<xy[0]<256 and 28<xy[1]<378
                if kind=='shape':
                    visible=visible and 850<=v['area']<=32600 and v['shape']>.58
                    ymin,ymax=min(y for x,y in v['poly']),max(y for x,y in v['poly'])
                    row=next((r for r in run if round(30*r['t'])==t),{})
                    face=(row.get('face') or {}).get('box')
                    if face:
                        fx,fy,fw,fh=np.array(face)*[270,480,270,480]
                        if cv.pointPolygonTest(np.int32(v['poly']),(fx+fw*.5,fy+fh*.6),True)>-9:visible=False
                else:ymin,ymax=xy[1]-12,xy[1]+12
                if text and ymin*4-30<text['y']+text['h']/2 and ymax*4+30>text['y']-text['h']/2:
                    # A clipped item can still be traced above embedded text. No scaling.
                    if not (kind=='shape' and perf.cropped(v) and v['grip'] and
                            (ymin+.7*(ymax-ymin))*4 < text['y']-text['h']/2-22):visible=False
                if not visible or (seg and (t-seg[-1][0]>4 or perf.dist(seg[-1][1],xy)>23)):
                    if seg:opts.append(seg)
                    seg=[]
                if visible:seg.append((t,xy,v))
            if seg:opts.append(seg)
    valid=[]
    for g in opts:
        duration=g[-1][0]-g[0][0]+1
        if len(g)<5 or duration<11:continue
        gap=min(abs(t-frame) for t,_,_ in g)
        if gap>min(31,n*.55):continue
        travel=max(perf.dist(pos,g[0][1]) for _,pos,_ in g)
        score=min(36,duration)*.6+min(19,travel)*.4-.52*gap
        if kind=='shape':
            grip=sum(v['grip'] for _,_,v in g)/len(g)
            area=[v['area'] for _,_,v in g]
            if grip<.45 or min(area)<.52*max(area):continue
            strength=float(np.mean([v['strength'] for _,_,v in g]))
            if travel<4 and (grip<.73 or duration<15 or strength<1.75):continue
            if np.median(area)<3200 and (grip<.66 or duration<13 or strength<1.65):continue
            score+=6*strength+9*grip
        elif travel<5:continue
        valid.append((score,g))
    valid.sort(key=lambda x:-x[0])
    if not valid:return
    if len(valid)>1 and valid[0][0]-valid[1][0]<3 and kind=='shape':return
    return valid[0][1]

def hand_tracks(rows):
    """Keep a single hand on screen. No hand ID transfer during a crossing."""
    tracks={}
    for row in rows:
        hands=row.get('hands',[])
        for h in hands:
            if not h.get('index') or not h.get('thumb'):continue
            if h.get('gesture') not in ('holding_or_presenting','pinching_detail','open_gesture'):continue
            side=h.get('side')
            if sum(k.get('side')==side for k in hands)!=1:continue
            xy=np.array(h['index'])*.62+np.array(h['thumb'])*.38
            if h['gesture']=='open_gesture' and h.get('spread_ratio',0)>1.9:continue
            face=(row.get('face') or {}).get('box')
            if face and face[0]<xy[0]<face[0]+face[2] and face[1]<xy[1]<face[1]+face[3]:continue
            tracks.setdefault(side,[]).append(dict(t=row['t'],hands=[dict(index=xy.tolist(),gesture='pointing')]))
    return tracks.values()

def supported(rows,g):
    """A gesture during a product noun must touch a persistent region, not just move."""
    contacts=[]
    for r in rows:
        t=round(r['t']*30)
        pos=next((xy for f,xy,_ in g if t==f),None)
        if pos is None:continue
        for v in r.get('held214',[]):
            if not v['grip'] or v['area']<1000:continue
            if abs(cv.pointPolygonTest(np.int32(v['poly']),tuple(map(float,pos)),True))<=19:
                contacts.append(dict(t=r['t'],held214=[v]))
    return any(len(c)>=max(4,len(g)*.42) for c in perf.chains(contacts,'shape'))

def pick(rows,kind,anchor,n,confirmed,text,show=False):
    candidates=[]
    for run in split(rows):
        if not run or min(abs(round(30*r['t'])-anchor) for r in run)>10:continue
        g=groups(run,kind,anchor,n,confirmed,text)
        if g and not (show and kind=='hand' and not supported(run,g)):candidates.append(g)
        if kind=='hand' and not g:
            for track in hand_tracks(run):
                v=groups(track,kind,anchor,n,confirmed,text)
                if (v and len(v)>=7 and max(perf.dist(x,v[0][1]) for _,x,_ in v)>10
                    and (not show or supported(run,v))):candidates.append(v)
        if not g and not text and kind=='shape':
            old=perf.select(run,kind,anchor,n,confirmed)
            if old and len(old)>5 and not any(v['grip'] for _,_,v in old) and confirmed and all(perf.cropped(v) for _,_,v in old):
                candidates.append(old)
    if candidates:
        return max(candidates,key=lambda g:g[-1][0]-g[0][0]-min(abs(t-anchor) for t,_,_ in g))

def draw_contact(line,pos,side,phase,boost):
    # The prongs converge beside the fingers. Keep the actual contact point clear.
    r=round((26+10*math.exp(-6*phase))*boost)
    width=round(5*boost)
    for sign in (-1,1):
        ang=0 if side>0 else 180
        cv.ellipse(line,tuple(pos),(r,r),ang,sign*18-15,sign*18+15,255,width,cv.LINE_AA)
        a=np.array([side*.76,.65*sign])
        cv.line(line,tuple(pos+np.int32(a*(r+7))),tuple(pos+np.int32(a*(r+18))),255,width,cv.LINE_AA)
