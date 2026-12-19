"""On-device chorus/fragment search. The reference directory is opt-in."""
from pathlib import Path
import subprocess as sp,os,json
import numpy as np

def signature(x):
 x=np.asarray(x,dtype='f')
 if len(x)<64000:raise ValueError('need at least 4 seconds')
 w=np.lib.stride_tricks.sliding_window_view(x,2048)[::1600]
 power=np.abs(np.fft.rfft(w*np.hanning(2048),axis=1))
 edges=np.unique(np.geomspace(8,800,49).astype(int))
 z=np.log1p(np.stack([power[:,i:j].mean(1) for i,j in zip(edges,edges[1:])],1)*10)
 z=z-z.mean(1,keepdims=True);z-=z.mean(0)
 return (z/np.maximum(np.linalg.norm(z,axis=1,keepdims=True),.0001)).astype('f')

def compare(q,r):
 if len(q)>len(r):q,r=r,q
 dur=min(len(q),240);q=q[:dur]
 values=np.zeros(len(r)-dur+1)
 for i,x in enumerate(q):values+=r[i:i+len(values)]@x
 k=int(values.argmax())
 return float(values[k]/dur),k*.1

def search(samples):
 folder=os.environ.get('ZHENXUV_SONG_LIBRARY')
 if not folder:return None
 q=signature(samples);hits=[]
 for p in Path(folder).iterdir():
  if p.is_symlink() or not p.is_file() or p.suffix.lower() not in ('.flac','.mp3','.wav','.m4a','.ogg'):continue
  x=np.frombuffer(sp.check_output(['ffmpeg','-v','error','-i',p,'-t','600','-vn','-ar','16000','-ac','1','-f','f32le','-']),'<f4')
  if len(x)<64000:continue
  score,offset=compare(q,signature(x))
  hits.append((score,p.stem,offset))
 hits.sort(reverse=True)
 if hits and hits[0][0]>.67 and (len(hits)==1 or hits[0][0]-hits[1][0]>.07):
  score,title,offset=hits[0]
  return dict(title=title,offset=offset,similarity=score,source='local-library')
 return None
