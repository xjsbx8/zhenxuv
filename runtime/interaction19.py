"""Evidence from people, animals and props in wide shots. No identity inference."""
from math import hypot
from statistics import median

def sample(suite, rgb):
    if not hasattr(suite,'get_detector'): return []
    det=suite.get_detector()
    if not det: return []
    h,w=rgb.shape[:2]
    out=[]
    for d in det.detect(suite.mp.Image(image_format=suite.mp.ImageFormat.SRGB,data=rgb)).detections:
        c=d.categories[0]
        b=d.bounding_box
        x,y=max(0,b.origin_x/w),max(0,b.origin_y/h)
        a,z=min(1-x,b.width/w),min(1-y,b.height/h)
        if c.score<.38 or a*z<.018 or a*z>.97: continue
        if c.category_name not in ('person','cat','dog','bird','horse','sheep','cow','bear','teddy bear','cup','bottle','cell phone','book','handbag','backpack','sports ball','laptop','bowl','banana','cake','sandwich','apple','orange','car','bicycle'):continue
        out.append(dict(label=c.category_name,box=[round(v,4) for v in (x,y,a,z)],confidence=round(c.score,3)))
    return out

def link(rows):
    tracks=[]
    for j,r in enumerate(rows):
        for hit in sorted(r.pop('_hits',[]),key=lambda o:-o['confidence']):
            x,y,w,h=hit['box']
            possible=[]
            for track in tracks:
                k,old=track[-1]
                if k==j or r['t']-rows[k]['t']>.44 or old['label']!=hit['label']:continue
                u,v,a,b=old['box']
                delta=hypot(x-u+(w-a)/2,y-v+(h-b)/2)
                if delta<min(.18,.06+min(w,h)*.32) and .48<w*h/(a*b)<2.08:
                    possible.append((delta,track))
            if not possible:tracks.append([(j,hit)])
            else:
                possible.sort(key=lambda p:p[0])
                if len(possible)>1 and possible[1][0]-possible[0][0]<.035:continue
                possible[0][1].append((j,hit))
    for idx,track in enumerate(tracks):
        if len(track)<3 or median(o['confidence'] for k,o in track)<.48:continue
        for (a,o),(b,p) in zip(track,track[1:]):
            for j in range(a,b+int(b==track[-1][0])):
                box=[round(x+(y-x)*(j-a)/(b-a),4) for x,y in zip(o['box'],p['box'])]
                rows[j].setdefault('subjects',[]).append(dict(id=idx,label=o['label'],box=box,measured=j in (a,b),confidence=min(o['confidence'],p['confidence'])))

def schedule(groups,events):
    # search whole sequences, retaining a skip branch even for high confidence accents
    length=sum((e['end']-e['start'])/30 for e in events)
    limit=max(1,round(length/3.65))
    beam=[(0.,[],{})]
    for e,group in zip(events,groups):
        nxt=list(beam)
        for score,seq,used in beam:
            if len(seq)>=limit:continue
            for o in group:
                key=o['archetype']
                gap=o['at']-seq[-1]['end'] if seq else 8
                if gap<.76 or (seq and seq[-1]['archetype']==key and gap<2.6):continue
                if e.get('intent') in ('pause','reaction') and o.get('beat_count',1)>1:continue
                benefit=min(4.5,float(o['weight']))-1.85-.55*used.get(key,0)-max(0,1.7-gap)*.6
                if e.get('arc') in ('turn','answer','hook','reveal'):benefit+=.42
                if benefit>0:nxt.append((score+benefit,seq+[o],{**used,key:used.get(key,0)+1}))
        beam=sorted(nxt,key=lambda x:-x[0])[:96]
    return beam[0][1]


def contact(rows,track):
    # screen-space contact only. Keep direction and reject single frame crossings.
    import math
    hits=[]
    for t,o in track:
        if not o['measured'] or o['label']=='person':continue
        row=min(rows,key=lambda row:abs(row['t']-t))
        x,y,w,h=o['box']
        for hand in row.get('hands',[]):
            tip=hand.get('pinch_anchor') or hand.get('index')
            if tip is None:continue
            u,v=tip[:2]
            distance=math.hypot(max(0,x-u,u-x-w),max(0,y-v,v-y-h))
            if distance<.04:
                hits.append((t,hand.get('side','unknown'),x+w/2,y+h/2))
                break
    for a,b in zip(hits,hits[1:]):
        if b[0]-a[0]>.32 or b[1]!=a[1]:continue
        return dict(start=a[0],confirmed=b[0],side=a[1],shift=round(hypot(a[2]-b[2],a[3]-b[3]),3))
    return None

def propose(e,rows,i,sc,cue):
    if not cue or not rows or e['arc'] in ('flow','question','payoff'):return []
    word,at,confidence=cue
    dur=(e['end']-e['start'])/30
    if confidence<.49 or dur<1.02 or not word or word!=e.get('anchor'):return []
    # Bind only to one sustained track visible at the utterance, never animate across an ID switch.
    a=max(0,at-.07)
    b=min(dur-.05,a+max(.96,min(1.58,e['reference_frames']/30)))
    if b-a<.62:return []
    window=[r for r in rows if a<=r['t']<=b]
    if len(window)<6:return []
    groups={}
    for row in window:
        for o in row.get('subjects',[]):
            groups.setdefault(o['id'],[]).append((row['t'],o))
    live=[tr for tr in groups.values() if len(tr)>=.68*len(window) and sum(o['measured'] for t,o in tr)>=2]
    if e['arc']=='detail':
        live=[tr for tr in live if tr[0][1]['label']!='person']
    if not live:return []
    ranked=sorted(live,key=lambda v:(v[0][1]['label']!='person',len(v),median(o['confidence'] for t,o in v)),reverse=True)
    if len(ranked)>1 and ranked[0][0][1]['label']==ranked[1][0][1]['label'] and len(ranked[1])>=.85*len(ranked[0]):
        return []
    tr=ranked[0]
    label=tr[0][1]['label']
    touch=contact(window,tr)
    if touch and touch['confirmed']-at<.37 and b-touch['confirmed']>.68:
        a=touch['confirmed']
    else:touch=None
    palette=sc.get('environment',{}).get('editorial_palette',{})
    # Use quiet negative space sampled against every body, face, hand and prop.
    size=min(132 if e['arc']=='reveal' else 112,int(790/len(word)))
    w,h=(size*len(word)+95)/1080,size*1.9/1920
    xs=[o['box'][0]+o['box'][2]*.5 for _,o in tr]
    center=median(xs)
    def clear(x,y):
        for r in window:
            boxes=[o['box'] for o in r.get('subjects',[])]
            if r.get('face'):boxes.append(r['face']['box'])
            boxes.extend(hand['box'] for hand in r.get('hands',[]) if hand.get('box'))
            for u,v,m,n in boxes:
                if abs(x-u-m/2)<(m+w)/2+.045 and abs(y-v-n/2)<(n+h)/2+.02:return False
        return True
    margin=w/2+.06
    if margin>.5:return []
    px=min(1-margin,max(margin,center))
    point=next(((x,y) for y in (.202,.15,.119,.256,.345,.55) for x in (px,.5,margin,1-margin) if clear(x,y)),None)
    if not point and e['arc']=='reveal':
        # Reduce typography only when the measured headroom can fit a single line.
        for smaller in (112,96,82):
            if smaller>=size:continue
            size=smaller
            w,h=(size*len(word)+95)/1080,size*1.9/1920
            point=next(((.5,y) for y in (.14,.12,.105) if clear(.5,y)),None)
            if point:break
    if not point:return []
    x,y=point
    span=b-a
    key=[[0,x,y+.012,.94,0,1],[.16,x,y,1,0,1]]
    for j in range(3,len(tr),3):
        dt=tr[j][0]-a
        if .18<dt<span-.10:
            shift=max(-.032,min(.032,(median(xs[j-2:j+1])-center)*.42))
            key.append([round(dt,3),round(x+shift,4),y,1,0,1])
    key.append([round(span,3),key[-1][1],y,1,0,1])
    style='figure' if e['arc']=='reveal' else 'inkline'
    layer=dict(op='type',style=style,text=word,size=size,a=round(a,4),b=round(b,4),color=palette.get('accent','#FFFDF7'),
               keys=key,track_ref=dict(id=tr[0][1]['id'],label=label,hits=sum(o['measured'] for t,o in tr)),interaction='subject_emphasis')
    archetype='spoken_figure' if style=='figure' else ('subject_echo' if label!='person' else 'speaker_echo')
    if style=='figure':
        layer['wipe_in']=dict(direction='left_to_right',duration=min(.30,span*.32))
    if touch:
        # reveal along the action only after the second confirming measurement
        layer['touch']=touch
        layer['wipe_in']=dict(direction='left_to_right' if center<.5 else 'right_to_left',duration=.21)
        archetype='contact_echo'
    offset=e['at']/30
    layers=[layer]
    gate=e.get('pulse',{}).get('camera_gate',{})
    if gate.get('allowed') and gate.get('motivation') and style=='figure' and span>.84:
        scale=min(1.095,float(gate.get('max_zoom',1)))
        if scale>1:
            layers.insert(0,dict(op='focus',motivation=gate['motivation'],a=0,b=dur,keys=[
                [0,.5,.47,1,0,1],[round(a*.6,4),.5,.47,1,0,1],[round(a+span*.5,4),.5,.47,scale,0,1],[dur,.5,.47,1,0,1]]))
    return [dict(i=i,archetype=archetype,style=archetype,weight=(.65 if touch else 0)+{'hook':4.9,'reveal':5.4,'turn':3.5,'detail':3.95}.get(e['arc'],3.8),
        l=a,r=b,at=offset+a,end=offset+b,beat_count=1,evidence_tier=2,beats=[label+' / '+word],layers=layers)]

def protect_paper(im):
    # Per-frame light, low-chroma paper surface in the lower field. Keep dark fur and hands intact.
    import cv2 as cv, numpy as np
    h,w=im.shape[:2]
    cut=round(h*.44)
    patch=im[cut:]
    mini=cv.resize(patch,(270,308),interpolation=cv.INTER_AREA)
    hsv=cv.cvtColor(mini,cv.COLOR_BGR2HSV)
    light=cv.inRange(hsv,(0,0,153),(179,63,255))
    # Warm skin, fabric and fur must not be swept into an adjacent sheet.
    light[mini[:,:,0].astype(np.int16)+4 < mini[:,:,2]]=0
    light=cv.morphologyEx(light,cv.MORPH_CLOSE,np.ones((5,5),np.uint8))
    keep=np.zeros_like(light)
    for c in cv.findContours(light,cv.RETR_EXTERNAL,cv.CHAIN_APPROX_SIMPLE)[0]:
        x,y,a,b=cv.boundingRect(c)
        if a>39 and b>24 and cv.contourArea(c)>max(970,.38*a*b) and y+b>88:cv.drawContours(keep,[c],-1,255,-1)
    if not keep.any():return
    keep=cv.GaussianBlur(cv.dilate(keep,np.ones((7,7),np.uint8)),(9,9),2)
    mask=cv.resize(keep,(w,h-cut))[:,:,None].astype(np.float32)/255
    soft=cv.resize(cv.resize(patch,(42,46),interpolation=cv.INTER_AREA),(w,h-cut),interpolation=cv.INTER_CUBIC)
    patch[:]=(soft*mask+patch*(1-mask)).astype(np.uint8)
