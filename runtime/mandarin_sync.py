"""Offline Mandarin phone alignment. Timings are estimates, never ASR confidence.
10 ms constrained acoustic alignment, then coarticulation on the edited clock.
Dictionary data from pypinyin 0.55.0 (see docs/pypinyin-LICENSE.txt).
"""
import gzip,json,re,unicodedata
from functools import lru_cache
from pathlib import Path
from difflib import SequenceMatcher
import numpy as np

@lru_cache(1)
def lexicon():
    def read(name):
        with gzip.open(Path(__file__).with_name(name+'_dict.json.gz'),'rt',encoding='utf8') as f:return json.load(f)
    return read('pinyin'),read('phrases')

def tone_free(py):
    return ''.join(c for c in unicodedata.normalize('NFD',py.lower()).replace('u\u0308','v')
                   if not unicodedata.combining(c))

def syllables(text):
    single,phrases=lexicon()
    out=[]
    while text:
        for k in range(min(len(text),9),1,-1):
            entry=phrases.get(text[:k])
            if entry and len(entry)==k:
                out.extend(tone_free(x[0]) for x in entry)
                text=text[k:]
                break
        else:
            out.append(tone_free(single.get(str(ord(text[0])),'?').split(',')[0]))
            text=text[1:]
    return out

def split(py):
    if py=='?':return ['UNK']
    if py in ('zhi','chi','shi','ri','zi','ci','si'):return [py[:-1],'ih']
    if py=='er':return ['er']
    if py.startswith('y'):
        py=py[1:]
        if py.startswith('u'):py='v'+py[1:]
        elif not py.startswith('i'):py='i'+py
    elif py.startswith('w'):
        py=py[1:]
        if not py.startswith('u'):py='u'+py
    match=re.match('zh|sh|ch|[bpmfdtnlgkhjqxrzcs]',py)
    onset=match[0] if match else ''
    rest=py[len(onset):]
    if onset in ('j','q','x') and rest.startswith('u'):rest='v'+rest[1:]
    rest={'iu':'iou','ui':'uei','un':'uen','iong':'vong','ong':'ung'}.get(rest,rest)
    tail=''
    if rest.endswith('ng'):tail='ng';rest=rest[:-2]
    elif rest.endswith('n'):tail='n';rest=rest[:-1]
    elif rest.endswith('r'):tail='r';rest=rest[:-1]
    return [x for x in [onset,*rest,tail] if x] or ['UNK']

def units(marks,script):
    # Preserve word anchors through a host's transcript corrections.
    text=''.join(re.findall(r'\w',''.join(r['text'] for r in script)))
    raw=''.join(c for _,_,c in marks)
    if not marks or not text:return []
    times=[]
    for tag,a,b,i,j in SequenceMatcher(None,raw,text,autojunk=False).get_opcodes():
        if tag=='equal':
            times.extend((lo,hi) for lo,hi,_ in marks[a:b])
        elif j>i:
            lo=marks[a][0] if a<len(marks) else marks[-1][1]
            hi=marks[b-1][1] if b>a else lo
            times.extend((lo+(hi-lo)*k/(j-i),lo+(hi-lo)*(k+1)/(j-i)) for k in range(j-i))
    return [(max(0,round(lo*100/30)),round(hi*100/30),ch,py) for (lo,hi),ch,py in zip(times,text,syllables(text))]

def features(wav):
    signal=np.asarray(wav,dtype=np.float32)
    blocks=np.lib.stride_tricks.sliding_window_view(np.pad(signal,(120,240)),360)[::120]
    blocks=blocks-blocks.mean(axis=1,keepdims=True)
    db=10*np.log10(1e-10+np.mean(blocks**2,axis=1))
    gate=max(-60.,min(-27.,float(np.percentile(db,8)+4),float(np.percentile(db,93)-27)))
    level=np.clip((db-gate)/max(12,float(np.percentile(db,93))-gate),0,1)
    spectrum=np.abs(np.fft.rfft(blocks*np.hanning(360),n=512))
    power=spectrum**2
    corr=np.fft.irfft(power,n=512)
    periodic=np.clip(corr[:,36:158].max(axis=1)/(corr[:,0]+1e-8)*1.6,0,1)
    norm=spectrum/(spectrum.sum(axis=1,keepdims=True)+1.e-7)
    high=np.clip(norm[:,100:].sum(axis=1)*2.5,0,1)
    low=np.clip(norm[:,:19].sum(axis=1)*1.5,0,1)
    front=np.clip(norm[:,69:132].sum(axis=1)*2,0,1)
    flux=np.minimum(1,np.abs(np.diff(norm,axis=0,prepend=norm[:1])).sum(axis=1))
    return level,periodic,high,low,front,flux,db,gate

def target(label,role):
    # jaw aperture, spread, rounding, upper teeth, visible tongue
    if label in ('sil','m','b','p'):return (0,.20,0,0,0)
    if label=='f':return (.18,.47,0,1,0)
    if label in ('u','o','v'):return (.32 if label!='o' else .60,.06,.98,.04,.07)
    if label in ('a','e','er'):return (.95 if label=='a' else .64,.37,.05,.19,.60)
    if label=='i':return (.33,.96,.02,.61,.08)
    if role=='coda':return (.22,.41,.03,.28,.1)
    if label in ('l','t','d','n'):return (.38,.55,0,.35,.95)
    if label in ('s','z','c','x','j','q','ih'):return (.22,.80,0,.95,.02)
    if label in ('ch','sh','zh','r'):return (.32,.25,.63,.64,.04)
    return (.44,.37,.04,.15,.25)

def phone_cost(label,role,f):
    level,v,h,low,front,flux,db,gate=f
    if label=='sil':return .10+level*2.7+v*.5
    if label=='m' or label in ('n','ng'):
        return .26+.62*(1-low)+.46*h+.36*(1-v)+.23*level
    if label in ('p','b','d','t','k','g'):
        return .13+level*1.14+.45*v-.21*flux
    if label in ('f','s','x','sh','h','zh','z','j','ch','c','q'):
        return .25+.75*(1-h)+.43*v+.31*(level<.07)-.15*flux
    if label=='UNK':return .7-.25*level
    mismatch=.45*(1-front) if label=='i' else .36*(1-low) if label in ('u','o','v') else 0
    return .12+1.25*(1-level)+.52*(1-v)+.27*h+mismatch

def align(f,sylls):
    # Semi-Markov search. Silence can have zero duration. No gap or vowel is split by frame count.
    size=len(f[0])
    if not sylls:return []
    states=[]
    def add(code,role,beg,end,ch='',py=''):
        states.append((code,role,beg,end,ch,py))
    previous=0
    for first,last,ch,py in sylls:
        first=min(size,first);last=min(size,max(first,last))
        add('sil','gap',previous,max(previous,first))
        ph=split(py)
        spans=[]
        for j,code in enumerate(ph):
            role='onset' if j==0 and code not in ('a','o','e','i','u','v','ih','er','UNK') else 'coda' if j and code in ('n','ng','r') else 'nucleus'
            spans.append((role,.62 if role=='onset' else .48 if role=='coda' else .49 if code in ('i','u','v') and j+1<len(ph) and ph[j+1] in 'aoe' else 1.))
        den=sum(x[1] for x in spans)
        pos=first
        for code,(role,weight) in zip(ph,spans):
            nxt=pos+(last-first)*weight/den
            add(code,role,pos,nxt,ch,py)
            pos=nxt
        previous=last
    add('sil','gap',previous,size)
    if sum(s[0]!='sil' for s in states)>size:raise ValueError('语速或转写时标异常，音素密度超出原声可用范围')
    cost=np.full(size+1,np.inf);cost[0]=0
    back=[];acc={}
    for code,role,beg,end,ch,py in states:
        gap=code=='sil'
        nominal=end-beg
        expected=nominal if gap else min(19,max(3,nominal))
        minlen=0 if gap else 1
        maxlen=min(size,round(nominal)+ (55 if gap else 22))
        if (code,role) not in acc:acc[code,role]=np.r_[0,np.cumsum(phone_cost(code,role,f))]
        cum=acc[code,role]
        lo=max(0,int(end)-55);hi=min(size,int(end)+55)
        stop=np.arange(lo,hi+1)[:,None]
        dur=np.arange(minlen,maxlen+1)
        origin=stop-dur
        valid=np.maximum(0,origin)
        local=cum[stop]-cum[valid]
        dist=(dur-expected)/(max(3,expected*.60) if not gap else max(7,nominal*.65))
        penalty=.94*dist**2 if not gap else .28*dist**2+.55*(dur>0)
        scores=cost[valid]+local+penalty+.85*((stop-end)/10)**2
        scores[origin<0]=np.inf
        which=scores.argmin(axis=1)
        cost=np.full(size+1,np.inf)
        cost[lo:hi+1]=scores[np.arange(len(which)),which]
        back.append((lo,dur[which]))
    if not np.isfinite(cost[-1]):raise ValueError('转写时间与音频不符，无法可靠对齐')
    spans=[];t=size
    for (lo,step),(code,role,_,_,ch,py) in zip(reversed(back),reversed(states)):
        a=t-int(step[t-lo])
        if a<t:spans.append(dict(phone=code,role=role,char=ch,pinyin=py,start_ms=a*10,end_ms=t*10))
        t=a
    return spans[::-1]

def track(wav,frames,marks,script):
    wav=np.pad(wav,(0,max(0,frames*400-len(wav))))[:frames*400]
    f=features(wav)
    spans=align(f,units(marks,script))
    if not spans:raise ValueError('没有可对齐的口播原文')
    samples=len(f[0])
    pose=np.zeros((samples,5))
    closed=np.zeros(frames,bool);events={}
    for s in spans:
        code=s['phone'];a=s['start_ms']//10;b=s['end_ms']//10
        pose[a:b]=target(code,s['role'])
        frame=max(0,min(frames-1,int((a+b)*.15)))
        if code in ('b','p','m'):
            closed[frame]=True
            s['closure_frame']=frame
            events[frame]='seal'
        elif code=='f':events.setdefault(frame,'teeth')
        if code=='sil' and b-a>=6:
            lo,hi=int(np.ceil(a*.3)),int(b*.3)
            closed[lo:hi]=True
    pose[:,0]*=.50+.56*f[0]
    pose[f[6]<=f[7],0]=0
    # Vowels anticipate lip rounding; short closures survive interpolation at 30 fps.
    smoothed=[]
    for j in range(5):
        k=np.arange(-6,7);kernel=np.exp(-.5*(k/(2.7 if j in (1,2) else 1.45))**2)
        smoothed.append(np.convolve(np.pad(pose[:,j],(6,6),'edge'),kernel/kernel.sum(),'valid'))
    times=(np.arange(frames)+.5)*100/30
    out=np.array([np.interp(times+(1.7 if j==2 else .65),np.arange(samples)+.5,s) for j,s in enumerate(smoothed)]).T
    for i,tag in events.items():
        if tag=='teeth':out[i]=[.19,.48,.05,.98,0]
    for i in np.where(closed)[0]:out[i]=[0,.24,0,0,0]
    return np.round(np.clip(out,0,1),4).tolist(),spans


def refine_video(raw,poses,phones,layers,intervals):
    """Bounded lookahead only around visible bilabials. Never move audio or a shot."""
    from collections import deque
    import cv2 as cv
    from performance_probe import detector
    faces=detector()
    cuts=np.cumsum([b-a for a,b in intervals])
    cues={}
    for s in phones:
        k=s.get('closure_frame')
        if k is None or any(k-3<c<=k+4 for c in cuts):continue
        if any(l['kind']=='actor' and l.get('speaks') and l['start']<=k-3 and k+4<l['end'] for l in layers):
            cues[k-3]=s
    if faces is None or not cues:
        yield from raw
        return
    def check(buf,s,k):
        images=[cv.cvtColor(cv.resize(a,(288,512)),cv.COLOR_BGR2GRAY) for a in buf]
        found=faces.detectMultiScale(images[3],1.08,4,minSize=(110,110))
        if len(found)!=1:return
        x,y,w,h=map(int,found[0])
        area=np.stack([im[y+int(.65*h):y+int(.89*h),x+int(.33*w):x+int(.67*w)] for im in images])
        # Darkest region inside the mouth relative to nearby skin. Require both a
        # bright closed-lip trough and clear neighbouring contrast before using it.
        dark,light=np.percentile(area,[1.5,79],axis=(1,2))
        contrast=(light-dark)/np.maximum(1,light)
        if min(light)<60 or np.ptp(light)>26 or np.ptp(contrast)<.17 or min(contrast)>.47:return
        seal=contrast<=min(contrast)+np.ptp(contrast)*.34
        runs=np.split(np.flatnonzero(seal),np.where(np.diff(np.flatnonzero(seal))>1)[0]+1)
        group=min(runs,key=lambda r:abs(r.mean()-3))
        if not 1<=len(group)<=4 or abs(group.mean()-3)>2.1:return
        first,last=k+int(group[0]),k+int(group[-1])
        s['visual_seal']=[first,last+1]
        for j in range(first,last+1):poses[j]=[0,.24,0,0,0]
        # Retain the acoustic anchor and ease into the visible release.
        for j in (first-1,last+1):
            if k<=j<k+8:poses[j][0]=round(poses[j][0]*.68,4)
    buf=deque()
    try:
        for n in range(len(poses)):
            if not buf:buf.append(next(raw))
            if n in cues:
                while len(buf)<8:buf.append(next(raw))
                check(buf,cues[n],n)
            yield buf.popleft()
    except StopIteration:
        return
    finally:
        raw.close()

