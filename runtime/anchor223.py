"""M22.3. Screen-space correspondences, not inferred object identities."""
import base64
import subprocess as sp
import cv2 as cv
import numpy as np


def signature(frame):
    gray=cv.cvtColor(frame,cv.COLOR_BGR2GRAY) if frame.ndim==3 else frame
    return cv.resize(gray,(72,72),interpolation=cv.INTER_AREA)


def token(gray):
    return base64.b64encode(signature(gray).tobytes()).decode('ascii')


def unpack(value):
    return np.frombuffer(base64.b64decode(value),np.uint8).reshape(72,72)


def correspondence(a,b):
    # Look for texture surviving a discontinuity in the surrounding scene.
    delta=cv.absdiff(a,b)
    surround=np.concatenate((delta[:12].ravel(),delta[-12:].ravel(),
                             delta[12:-12,:12].ravel(),delta[12:-12,-12:].ravel()))
    if np.mean(surround)<26 or np.mean(surround>22)<.34:return
    best=None
    for x in (24,36,48):
        for y in (24,36,48):
            patch=a[y-9:y+9,x-9:x+9]
            if patch.std()<26 or np.mean(cv.Canny(patch,45,105)>0)<.055:continue
            score=cv.matchTemplate(b[y-12:y+12,x-12:x+12],patch,cv.TM_CCOEFF_NORMED)
            _,v,_,(u,w)=cv.minMaxLoc(score)
            if v<.85:continue
            dx,dy=u-3,w-3
            target=b[y-9+dy:y+9+dy,x-9+dx:x+9+dx]
            if cv.absdiff(patch,target).mean()>23:continue
            if best is None or v>best['similarity']:
                best=dict(x=x,y=y,dx=dx,dy=dy,similarity=round(v,4))
    return best


def study(frames,fps):
    previous=None
    chains=[]
    for i,f in enumerate(frames):
        current=signature(f)
        match=None if previous is None else correspondence(previous,current)
        previous=current
        if not match:continue
        if (not chains or i-chains[-1][-1]['frame']>fps*.58 or
                (match['x'],match['y'])!=(chains[-1][0]['x'],chains[-1][0]['y'])):
            chains.append([])
        chains[-1].append(dict(frame=i,**match))
    # A single matching frame is not evidence of a repeating motif.
    hits=[c for c in chains if len(c)>=2 and c[-1]['frame']-c[0]['frame']>=fps*.10]
    if not hits:return dict(intent='hold',reason='未观察到多次同位置局部保留，保留原景')
    best=max(hits,key=lambda c:(len(c),sum(m['similarity'] for m in c)))
    return dict(intent='anchor_cut',reason='背景连续变化时保留同位置视觉细节，避免视线反复跳转',
                samples=[dict(time=round(m['frame']/fps,3),**m) for m in best[:10]])


def reference(path):
    # Visual only. No reference pixels are transferred into the project.
    if not path:return dict(intent='hold',reason='无参考片')
    fps=12
    cmd=['ffmpeg','-v','error','-nostdin','-threads','4','-i',str(path),'-an','-t','60',
         '-vf','fps=12,scale=144:144:flags=area','-pix_fmt','gray','-f','rawvideo','-']
    raw=sp.check_output(cmd,timeout=100)
    if not raw:raise ValueError('未取得参考片画面')
    frames=np.frombuffer(raw,np.uint8).reshape(-1,144,144)
    return dict(study(frames,fps),sample_fps=fps,analyzed_seconds=round(len(frames)/fps,3))


def edges(beats,frames,fps):
    for b in sorted(beats,key=lambda b:-b['score'])[:10]:
        for key,at in [('head',b['start']),('tail',b['end']-1)]:
            idx=min(len(frames)-1,round(at*fps/30))
            b[key+'223']=token(frames[idx])


def link(a,b):
    if not a.get('tail223') or not b.get('head223'):return
    return correspondence(unpack(a['tail223']),unpack(b['head223']))


def relay(data,limit):
    if data.get('reference223',{}).get('intent')!='anchor_cut':return []
    pool=[]
    for k,t in data['takes'].items():
        if t.get('lines') or t.get('audio206',{}).get('state') not in ('no_track','digital_silence','no_speech_detected'):continue
        for b in sorted(t.get('visual206',{}).get('beats',[]),key=lambda b:-b['score'])[:6]:
            if b['end']-b['start']>=30 and min(b['peak']-b['start'],b['end']-b['peak'])>=4:
                pool.append((k,b))
    # Keep only edges with local texture evidence. No claim about real chronology.
    ranked=[]
    for k,a in pool:
        for j,b in pool:
            if j==k or a['end']-a['start']+b['end']-b['start']>limit:continue
            m=link(a,b)
            if m:ranked.append((m['similarity'],k,a,j,b,m))
    if not ranked:return []
    _,k,a,j,b,m=max(ranked,key=lambda r:r[0])
    chain=[(k,a),(j,b)]
    used={k,j}
    left=limit-sum(q['end']-q['start'] for _,q in chain)
    for _ in range(4):
        extra=[r for r in ranked if r[1]==chain[-1][0] and r[2]['id']==chain[-1][1]['id']
            and r[3] not in used and r[4]['end']-r[4]['start']<=left
            and (r[5]['x'],r[5]['y'])==(m['x'],m['y'])]
        if not extra:break
        _,_,_,j,b,_=max(extra,key=lambda r:r[0])
        chain.append((j,b));used.add(j);left-=b['end']-b['start']
    return chain
