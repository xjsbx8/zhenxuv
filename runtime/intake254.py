"""Sparse, source-local evidence cache. Never enumerate neighbouring media or jobs."""
import json, os, uuid, subprocess as sp
from pathlib import Path
from fractions import Fraction
import render_book as book

def filter_for(crop):
    if not crop:return ''
    x,y,w,h=crop
    if any(type(v)!=int or v<0 or v%2 for v in crop) or min(w,h)<2:
        raise ValueError('竖屏取景参数无效')
    return f'crop={w}:{h}:{x}:{y},'

def framing(w,h):
    if abs(w/h-9/16)<=.004:return
    a=min(w,h*9/16);b=a*16/9
    return [int((w-a)/4)*2,int((h-b)/4)*2,int(a//2)*2,int(b//2)*2]

def sample(src,lo,hi,w,h,filters,sparse=False):
    import numpy as np
    def fetch(at,vf,n):
        return sp.check_output(['ffmpeg','-nostdin','-v','error','-threads','2','-ss',str(at),
            '-protocol_whitelist','file','-format_whitelist','mov','-i',src,'-map','0:v:0','-an',
            '-filter_threads','1','-vf',vf,'-frames:v',str(n),
            '-pix_fmt','bgr24','-f','rawvideo','-'],timeout=90)
    if sparse:
        # Accurate seek decodes from the preceding keyframe, not keyframes only.
        raw=b''.join(fetch(lo+(hi-lo)*q/6,filters,1) for q in (1,3,5))
    else:
        raw=fetch(lo,f'fps={3/(hi-lo)},{filters}',3)
    if len(raw)==3*w*h*3:return np.frombuffer(raw,np.uint8).reshape(3,h,w,3)

def frames(root,req,k,windows,stats):
    import numpy as np,media_color as mc
    study=req.get('study_only',False)
    w,h=(320,224) if study else (126,224)
    src=req['provided'][k]
    stamp=req['stamps'][k]
    limit=min(12,96//len(req['provided']))
    folder=root.parent/'_observations254'
    folder.mkdir(exist_ok=True)
    key=book.key(['sparse254.3',os.path.normcase(src),stamp,study,limit])
    f=folder/(key+'.npz')
    # Reuse only observations of the identical, currently submitted local file.
    if book.valid(f):
        try:
            with np.load(f,allow_pickle=False) as z:
                p=z['pixels'];info=json.loads(str(z['info']))
            if (info['key']==key and p.shape==(len(info['spans']),3,h,w,3)
                    and p.dtype==np.uint8 and len(p)<=limit):
                stats[k]='hit'
                return [(lo,hi,info['fps'],info['crop'],im) for (lo,hi),im in zip(info['spans'],p)]
        except Exception:pass
    m=mc.probe(Path(src))
    fps=float(Fraction(m['stream'].get('avg_frame_rate') or '0'))
    if not m['h'] or m['duration']<1.6 or (not study and fps<23):
        stats[k]='时长、帧率或尺寸不足'
        return []
    if mc.determine(m['stream'])['route']!='passthrough':
        stats[k]='色彩需单独确认或转换'
        return []
    crop=None if study else framing(m['w'],m['h'])
    filters=(f'scale={w}:{h}:flags=area:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2'
             if study else filter_for(crop)+f'scale={w}:{h}:flags=area')
    rows=[]
    for lo,hi in windows(m['duration'],limit):
        jump=m['w']*m['h']>=7000000 and (hi-lo)*fps>=200
        a=sample(src,lo,hi,w,h,filters,jump)
        if a is not None:rows.append((lo,hi,fps,crop,a))
    if not rows:
        stats[k]='抽样不足'
        return []
    stats[k]='decoded'
    info=dict(key=key,fps=fps,crop=crop,spans=[list(r[:2]) for r in rows])
    tmp=folder/(uuid.uuid4().hex+'.tmp')
    try:
        with tmp.open('xb') as fh:
            np.savez(fh,pixels=np.stack([r[-1] for r in rows]),info=json.dumps(info))
        tmp.replace(f)
        book.seal(f)
    except OSError:
        try:tmp.unlink(missing_ok=True)
        except OSError:pass
    return rows

def stats_for(stats,cards,skipped):
    return dict(reused=sum(v=='hit' for v in stats.values()),decoded=sum(v=='decoded' for v in stats.values()),
                center_crop=sorted({c['take']+1 for c in cards.values() if c.get('crop')}),
                skipped={str(i):stats[i-1] if stats[i-1] not in ('hit','decoded') else '画面缺乏细节' for i in skipped})

class Replay:
    """Share read-only proxy pixels between direction and proof. Bounded to 128 MiB."""
    def __init__(self,read,limit=128<<20):
        from collections import OrderedDict
        self.read=read;self.cache=OrderedDict();self.limit=limit;self.size=0;self.hits=0
    def __call__(self,src,shot,proxy=False):
        if not proxy:return self.read(src,shot,proxy)
        key=(str(src),shot.get('id') if getattr(self.read,'rotations27',False) else None,shot['start'],shot['speed'],shot['n'],tuple(shot.get('crop') or []))
        if key in self.cache:
            self.hits+=1
            self.cache.move_to_end(key)
            return iter(self.cache[key])
        frames=list(self.read(src,shot,True))
        size=sum(f.nbytes for f in frames)
        if size<=self.limit and len(frames)==shot['n']:
            while self.size+size>self.limit:
                _,old=self.cache.popitem(last=False)
                self.size-=sum(f.nbytes for f in old)
            for f in frames:f.flags.writeable=False
            self.cache[key]=tuple(frames);self.size+=size
        return iter(frames)
