"""M18.4–7. Local motion evidence -> spatial typography -> sequence selection.
All time in the plan is relative to the final audio cut. No source IDs in policy.
"""
from pathlib import Path
import json, hashlib, subprocess, math, re, os
import numpy as np
from pulse18 import norm, profile

RATE = 12

def clamp(x,l,h):
    return max(l,min(x,h))

def dist(a,b):
    return math.hypot(a[0]-b[0],(a[1]-b[1])*16/9)

def track(path,e,cue,cache,suite):
    """Decode only a neighbourhood of the word. Reuse exact evidence on render."""
    import scene18
    a=max(0,cue-1.0)
    b=min((e['end']-e['start'])/30,cue+1.65)
    path=Path(path)
    st=path.stat()
    sig=['local18.7b',str(path.resolve()),st.st_size,st.st_mtime_ns,e['start'],a,b,RATE]
    dest=cache/(hashlib.sha256(json.dumps(sig).encode()).hexdigest()+'.json')
    if dest.exists():
        return json.loads(dest.read_text('utf8'))
    cmd=['ffmpeg','-nostdin','-v','error','-threads','2','-ss',str(e['start']/30+a),
         '-i',str(path),'-an','-t',str(b-a),'-vf',f'fps={RATE},scale=270:480:flags=area,format=rgb24',
         '-f','rawvideo','-']
    frames=np.frombuffer(subprocess.check_output(cmd,timeout=30),np.uint8).reshape(-1,480,270,3)
    rows=[]
    for j,im in enumerate(frames):
        face=scene18._analyze_face_frame(suite,im)
        hands=scene18._analyze_hands_frame(suite,im,face['box'] if face else None)
        rows.append(dict(t=round(a+j/RATE,4),face=face,hands=hands))
    cache.mkdir(parents=True,exist_ok=True)
    tmp=dest.with_suffix(f'.{os.getpid()}.tmp')
    tmp.write_text(json.dumps(rows,ensure_ascii=False),'utf8')
    tmp.replace(dest)
    return rows

def movement(rows,cue):
    # Each location needs detections on both sides. Reject identity jumps and
    # apparent drift caused by the whole head moving with the camera.
    picks=[]
    faces=[r['face'] for r in rows if r['face']]
    for i in range(1,len(rows)-1):
        r=rows[i]
        if abs(r['t']-cue)>1.12 or not r['face']:continue
        for h in r['hands']:
            chain=[]
            for j in (i-1,i,i+1):
                v=rows[j]
                if not v['face'] or not v['hands']:break
                k=min(v['hands'],key=lambda u:dist(h['wrist'],u['wrist'])+dist(h['index'],u['index']))
                if dist(k['index'],h['index'])>.24 or dist(k['wrist'],h['wrist'])>.22:break
                chain.append((k['index'],v['face']['center']))
            if len(chain)!=3:continue
            rel=[(x-u,y-v) for (x,y),(u,v) in chain]
            motion=dist(rel[0],rel[-1])
            if motion<.044 or dist(chain[0][0],chain[2][0])<.025:continue
            score=min(.24,motion)-.21*abs(r['t']-cue)+.035*(h['gesture']!='open_gesture')
            picks.append((score,i,h,motion))
    out={'samples':len(rows),'faces':len(faces),'hands':sum(bool(r['hands']) for r in rows)}
    if faces:
        face=min((r for r in rows if r['face']),key=lambda r:abs(r['t']-cue))['face']
        out.update(box=face['box'],expression=face['expression'],yaw_range=round(max(f['pose']['yaw'] for f in faces)-min(f['pose']['yaw'] for f in faces),1),
                   body_shift=round(dist(faces[0]['center'],faces[-1]['center']),3))
    if picks:
        _,i,h,m=max(picks,key=lambda p:p[0])
        tip=np.median([min(rows[j]['hands'],key=lambda u:dist(h['index'],u['index']))['index'] for j in (i-1,i,i+1)],axis=0)
        out.update(tip=tip.round(4).tolist(),gesture=h['gesture'],peak=rows[i]['t'],travel=round(m,4))
    return out

def focal(e):
    chars=e.get('_phrase') or []
    phrase=''.join(c[0] for c in chars)
    word=norm(e.get('anchor') or '')
    if not word:
        m=re.search(r'\d+分钟|没想到|结果|但是|居然|反复|竟然|终于|真的|原来',phrase)
        word=m[0] if m else ''
    i=phrase.find(word) if word else -1
    if i<0:return None
    reliable=[(j,c[1]) for j,c in enumerate(chars[i:i+len(word)]) if c[2]]
    at=reliable[0][1] if reliable else chars[i][1]
    # ASR can attach the leading silence to the first syllable. If and only if
    # the selected word straddles the actual edit, clamp it to the surviving onset.
    cut=e['start']/30
    if i==0 and at<cut and reliable:
        edge=chars[len(word)][1] if len(chars)>len(word) else e['end']/30
        if edge>cut:at=cut
    return word,round(at-e['start']/30,4),len(reliable)/len(word)

def blocked(x,y,w,h,boxes):
    return any(x+w/2>u and x-w/2<u+s and y+h/2>v and y-h/2<v+t for u,v,s,t in boxes)

def caption(text,x,y,sz,a,b,style,angle=0,behind=False):
    return dict(op='type',style=style,text=text,a=a,b=b,size=sz,
                color='#FFE9AC' if style in ('aside','emphasis') else '#FFFDF7',
                behind=behind,keys=[[0,round(x,4),round(y,4),1,angle,1]])

def layout(rows,ev,a,b,text,mode,boxes):
    # Check the whole visible interval, not the midpoint only.
    vis=[r for r in rows if a-.04<=r['t']<=b+.04]
    occupied=list(boxes)
    for r in vis:
        if r['face']:occupied.extend(r['face'].get('all_boxes',[r['face']['box']]))
        occupied.extend(h['box'] for h in r['hands'])
    x,y,w,h=ev['box']
    length=len(text)
    if not length or length>9:return []
    if mode=='verdict' and length==4 and text.isalnum():
        points=[(.14,.157),(.86,.157),(.14,.616),(.86,.616)]
        if all(not blocked(u,v,.163,.107,occupied) for u,v in points):
            return [caption(c,u,v,126,a,b,'corner') for c,(u,v) in zip(text,points)]
    # In a thought or punchline, a shallow arc sits above the subject.
    if mode in ('aside','verdict') and 2<=length<=6 and y>.255:
        size=min(118,int(800/length))
        cy=clamp(y-.156,.106,.20)
        pts=[]
        for i in range(length):
            u=(i-(length-1)/2)
            px=.5+u*(size*1.07/1080)
            py=cy+.045*(u/max(.5,(length-1)/2))**2
            if blocked(px,py,.13,.105,occupied):break
            pts.append(caption(text[i],px,py,size,a,b,'aside',-u*5))
        if len(pts)==length:return pts
    # Select a fixed landing spot at the gesture apex. Do not jitter with fingers.
    tx,ty=ev.get('target',ev.get('tip',[x+w/2,y+h/2]))
    side=-1 if tx<.5 else 1
    for sz in (102,90,78,65):
        tw=(length+.33)*sz/1080
        if tw>.84:continue
        locs=[(tx,ty-.11),(tx,ty+.11),(tx+side*(tw/2+.115),ty),
              (.5,y-.16),(.5,y+h+.095),(.5,.604),(.5,.102),(.5,.088)]
        if mode=='product' and ev.get('target'):locs.insert(0,(tx,ty+.13))
        for px,py in locs:
            px=clamp(px,.064+tw/2,.936-tw/2)
            if not .083<py<.635 or blocked(px,py,tw,(sz+32)/1920,occupied):continue
            if mode=='product' and 'target' in ev and dist((px,py),(tx,ty))>.42:continue
            if mode=='opening' and 5<=length<=9:
                # Two unboxed runs read as one line. No character animation.
                n=2 if length<8 else 3
                first=caption(text[:n],px-(length-n)*sz/2160,py,sz,a,b,'emphasis')
                rest=caption(text[n:],px+n*sz/2160,py,sz,a,b,'headline')
                return [first,rest]
            return [caption(text,px,py,sz,a,b,'emphasis' if mode!='product' else 'product')]
    return []


def proposals(e,sc,rows,word,cue,quality,index):
    duration=(e['end']-e['start'])/30
    p=e['pulse']
    sem=p['intent']
    ev=movement(rows,cue)
    p.update(evidence=ev,anchor=word,relative_s=cue,match=round(quality,2))
    if not ev.get('box') or ev['faces']<max(3,len(rows)*.55):
        p['note']='no sustained face evidence'
        return []
    if sem in ('reaction','pause') or quality<.5:
        p['note']='reserve reaction or uncertain word timing'
        return []
    onset=ev.get('peak',cue)
    base=e['start']/30
    boxes=[]
    for obj in sc.get('objects',[]):
        if obj.get('samples',0)<2:continue
        tr=[z for z in obj.get('trajectory',[]) if abs(z[0]-base-cue)<.67]
        for t,x,y,w,h,*_ in tr:
            boxes.append([x-w/2,y-h/2,w,h])
        if not tr or sem!='product' or 'target' in ev:continue
        t,x,y,w,h,*_=min(tr,key=lambda z:abs(z[0]-base-cue))
        if abs(t-base-cue)<.36 and ev.get('tip') and dist(ev['tip'],[x,y])<.42 and not blocked(x,y,w*.6,h*.6,[ev['box']]):
            ev.update(target=[x,y],object_track=obj['track_id'])
            onset=t-base
    txt=(e.get('keyword') or e.get('anchor') or word).strip()
    if norm(txt) not in norm(''.join(s[2] for s in e['lines'])):
        # Authored asides are allowed, but never manufacture new factual numbers.
        if any(n not in norm(''.join(s[2] for s in e['lines'])) for n in re.findall(r'\d+',txt)):
            txt=word
    tip=ev.get('tip')
    face=ev['box']
    x,y,w,h=face
    mid=[x+w/2,y+h/2]
    moving=ev['yaw_range']>8 or ev['body_shift']>.09 or ev['expression'] in ('smile_amused','squint_contrast','surprise_emphasis')
    p['source']='tracked_object' if 'target' in ev else 'gesture' if tip else 'word'
    # Allow for the gesture to start before the word without revealing it early.
    center=clamp(onset,cue-.11,cue+.20)
    a=max(0,round(center-.12,3))
    b=min(duration,round(center+min(1.42,.51+.138*len(txt)),3))
    if sem=='introduce' and index==0 and cue<.3:
        a=0.
        b=min(duration,1.95)
    if b-a<.5:return []
    options=[]
    def add(style,ls,weight):
        if not ls:return
        l=min(k['a'] for k in ls)
        r=max(k['b'] for k in ls)
        options.append(dict(i=index,style=style,l=l,r=r,at=e['at']/30+l,end=e['at']/30+r,
                            weight=weight+.48*p['energy']+.26*quality,layers=ls))
    def wordlayers(mode):
        return layout(rows,ev,a,b,txt,mode,boxes)
    if sem in ('contrast','introduce','result'):
        label=wordlayers({'result':'verdict','introduce':'opening'}.get(sem,'aside'))
        # With a very tight crop or a missing matte, keep a clean text-only beat.
        coverage=sc.get('person',{}).get('matte_coverage',0)
        if .12<coverage<.88 and w<.8 and (moving or tip or sem=='result') and b-a>=.76:
            d=dict(op='depth',a=a,b=b,room_retreat=.105,bg_blur=7,dim=.85,edge=False)
            add('separate',[d]+label,3.65 if sem=='result' or index==0 else 2.65)
        add('aside',label,2.98 if sem=='contrast' else 2.24)
    if sem=='product' and ev.get('target'):
        add('pair',wordlayers('product'),4.1)
    # Hand-directed pan/zoom requires verified motion, enough space and a complete ease.
    if tip and w<.79 and sem in ('demonstrate','product','introduce','explain'):
        l=max(0,round(onset-.23,3))
        r=min(duration,round(onset+1.07,3))
        if r-l>=.89 and .10<tip[0]<.90 and .10<tip[1]<.85:
            z=1+min(.145,.065+ev['travel']*.36,max(.055,(.83-w)*.68))
            tx=clamp(.58*tip[0]+.42*mid[0],.17,.83)
            ty=clamp(.58*tip[1]+.42*mid[1],.16,.77)
            def inside(u,v):
                return .034<=tx+(u-tx)*z<=.966 and .04<=ty+(v-ty)*z<=.95
            # Anchor the crop inward if the subject is close to an edge.
            tx=clamp(tx,max(.08,(x+w)*z/(z-1)-.976/(z-1)),min(.92,(x*z-.024)/(z-1)))
            if .02<tx<.98 and inside(x,y) and inside(x+w,y+h) and inside(*tip):
                span=r-l
                focus=dict(op='focus',a=l,b=r,easing='smooth_in_out',
                     keys=[[0,*mid,1,0,1],[span*.34,tx,ty,z,0,1],[span*.69,tx,ty,z,0,1],[span,*mid,1,0,1]])
                add('follow',[focus],3.55 if sem=='demonstrate' else 2.67)
    if sem in ('product','explain','demonstrate') and tip:
        add('gesture_note',wordlayers('detail'),2.1)
    return options

def select(groups,duration):
    """Global sequence budget. Preserve negative space, including the final reaction."""
    from functools import lru_cache
    candidates=[x for g in groups for x in g]
    cap=min(12,max(1,round(duration/3.7)))
    @lru_cache(None)
    def best(i,prev,left):
        if i>=len(groups) or not left:return (0,())
        score,plan=best(i+1,prev,left)
        for opt in groups[i]:
            extra=opt['weight']
            if prev>=0:
                last=candidates[prev]
                gap=opt['at']-last['end']
                if gap<.65 or (opt['style']==last['style'] and gap<4.0):continue
                if gap<1.25:extra-=.9
                if opt['style']==last['style']:extra-=1.15
            k=candidates.index(opt)
            val,path=best(i+1,k,left-1)
            if val+extra>score:score,plan=val+extra,(k,)+path
        return score,plan
    return [candidates[k] for k in best(0,-1,cap)[1]]

def direct(events,scenes,files,cache):
    import scene18
    groups=[]
    suite=scene18._VisionSuite()
    try:
        for i,e in enumerate(events):
            groups.append([])
            if e.get('focus')!='compose' or e.get('auto_direct') is False or e.get('actions') or e.get('layers') or e.get('layers_json') not in (None,'[]'):
                continue
            # Do not introduce audio cues in automatic edits.
            e.update(sound_cues=[],cue='none')
            sc=scenes.get(e['take'],{})
            p=e['pulse']=profile(sc,e['start']/30,e['end']/30)
            sem=e.get('intent') or ('demonstrate' if p['hand'] else 'explain')
            p.update(design='natural',intent=sem,version='M18.7',
                     level='release' if sem in ('reaction','pause') else 'accent' if sem in ('contrast','result','introduce') else 'flow',
                     bed=.25 if sem in ('reaction','pause') else .64)
            cutaway(e,scenes,files,cache,suite)
            if e.get('picture_take'):continue
            cue=focal(e)
            if not cue or not 0<=cue[1]<(e['end']-e['start'])/30:
                p['note']='no in-cut anchor'
                continue
            try:
                rows=track(files[e['take']],e,cue[1],cache,suite)
            except (ImportError,RuntimeError,OSError,ValueError,subprocess.SubprocessError) as exc:
                p['note']='tracking unavailable: '+str(exc)[:140]
                continue
            groups[-1]=proposals(e,sc,rows,*cue,i)
            p['choices']=[o['style'] for o in groups[-1]]
            if not p.get('note'):p['note']='sequence spacing' if groups[-1] else 'no safe visual emphasis'
    finally:
        suite.close()
    for opt in select(groups,sum(e['end']-e['start'] for e in events)/30):
        e=events[opt['i']]
        p=e['pulse']
        p.pop('note',None)
        p.update(design=opt['style'],window=[opt['l'],opt['r']],global_s=round(opt['at'],3))
        e['layers']=opt['layers']
        e['layers_json']=json.dumps(e['layers'],ensure_ascii=False)


def cutaway(e,scenes,files,cache,suite):
    """Select a stable moving interval from an observed, host-matched silent take."""
    take=e.get('evidence_take')
    if not take or take==e['take'] or e.get('intent')!='demonstrate':
        return
    sc=scenes.get(take,{})
    sig=sc.get('beat_features',{})
    fps=sig.get('fps',0)
    curve=sig.get('motion',[])
    if not fps or sc.get('creative_moments') or len(curve)<4:return
    n=e['end']-e['start']
    length=max(2,math.ceil(n*fps/30))
    try:
        active=activity(files[take],cache,suite,min(180,len(curve)/fps))
    except (OSError,RuntimeError,ValueError,subprocess.SubprocessError,ImportError):
        active=[]
    windows=[]
    for i in range(1,len(curve)-length):
        # Reject static, clipped, and hard-cut sections. Prefer natural motion
        # that settles rather than a big camera movement at either boundary.
        w=np.array(curve[i:i+length],float)
        if np.max(w)>40 or np.mean(w)<.55:continue
        score=float(np.percentile(w,35)-.33*np.std(w)-.12*(w[0]+w[-1]))
        k=round(i*4/fps)
        region=active[k:k+math.ceil(n*4/30)+1]
        if len(region)<math.ceil(n*4/30)+1 or not all(region):continue
        if max(dist(row[0],region[0][0]) for row in region)>.19:continue
        change=float(np.median([v[1] for v in region[1:]]))
        if change<1.5:continue
        windows.append((score+change*.76,i,change))
    if windows:
        _,i,change=max(windows)
        e['pulse']['local_change']=round(change,2)
        e['pulse']['verified_face_samples']=math.ceil(n*4/30)+1
        e['picture_take']=take
        e['picture_start']=round(i*30/fps)
        e['pulse']['design']='evidence'
        e['pulse']['note']='linked silent action; kept speech timing'
        e['pulse']['picture_source']=take
        e['pulse']['picture_start']=e['picture_start']
    else:
        e['pulse']['proof_rejected']=True


def activity(path,cache,suite,total):
    """Face-stabilised local change for silent portrait demonstrations."""
    import cv2 as cv
    import scene18
    path=Path(path)
    sig=('face-region-v2',str(path.resolve()),path.stat().st_size,path.stat().st_mtime_ns,total)
    fn=cache/(hashlib.sha256(repr(sig).encode()).hexdigest()+'.json')
    if fn.is_file():return json.loads(fn.read_text('utf8'))
    data=subprocess.check_output(['ffmpeg','-v','error','-nostdin','-threads','2','-i',str(path),
        '-t',str(total),'-vf','fps=4,scale=216:384:flags=area,format=rgb24','-an','-f','rawvideo','-'],timeout=90)
    rows=[]
    prev=None
    for frame in np.frombuffer(data,np.uint8).reshape(-1,384,216,3):
        face=scene18._analyze_face_frame(suite,frame)
        if not face or face['box'][2]<.23:
            rows.append(None)
            prev=None
            continue
        x,y,w,h=face['box']
        part=frame[int(y*384):int((y+h)*384),int(x*216):int((x+w)*216)]
        g=cv.cvtColor(cv.resize(part,(112,128)),cv.COLOR_RGB2GRAY)
        val=0.
        if prev is not None:
            diff=cv.absdiff(g,prev).astype(float)
            # Max local patch after subtracting overall face motion.
            grid=diff[24:104,8:104].reshape(5,16,6,16).mean(axis=(1,3))
            val=float(np.percentile(grid,94)-np.median(grid))
        rows.append([face['center'],round(val,3)])
        prev=g
    cache.mkdir(parents=True,exist_ok=True)
    temp=fn.with_suffix(f'.{os.getpid()}.tmp')
    temp.write_text(json.dumps(rows),'utf8')
    temp.replace(fn)
    return rows

