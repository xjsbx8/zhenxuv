"""Keyframe-only travel index. Source paths stay local and out of normal timeline state."""
import subprocess as sp,json,hashlib,time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

def stamp(p):
 s=p.stat()
 with p.open('rb') as f:
  h=hashlib.sha256(str((s.st_size,s.st_mtime_ns)).encode())
  for k in (0,.5,1):
   f.seek(int(k*max(0,s.st_size-65536)));h.update(f.read(65536))
 return h.hexdigest()

def prepare(paths):
 import media_color as mc,live_media as lm
 if not 1<=len(paths)<=64:raise ValueError('1–64 local clips required')
 def load(name):
  p=lm.media(name);m=mc.probe(p);color=mc.determine(m['stream'])
  if not m['h'] or abs(m['w']/m['h']-9/16)>.003 or color['state']!='ready' or color['route']!='passthrough' or m['duration']<3:return
  return str(p),stamp(p),mc.filter_for(color),m['duration']
 with ThreadPoolExecutor(4) as pool:rows=[v for v in pool.map(load,paths) if v]
 if not rows:raise ValueError('没有合格的竖屏 SDR 素材')
 return [{f'A{i+1:02}':r[c] for i,r in enumerate(rows)} for c in range(4)]

def survey(cfg):
 import cv2 as cv,numpy as np
 from landmark import Vision,labels,unit
 out=Path(cfg['out']);v=Vision()
 def read(key):
  f=cfg['files'][key];d=cfg['fast'][key]
  tags=sp.check_output(['ffprobe','-v','error','-show_entries','format_tags','-of','json',f])
  if b'aigc' in tags.lower():return []
  rows=[]
  for point in ([.21,.54,.81] if d>30 else [.5]):
   t=max(0,min(d-4,d*point))
   buf=sp.check_output(['ffmpeg','-v','error','-ss',str(t),'-threads','2','-skip_frame','nokey','-i',f,'-an','-frames:v','3','-vf','scale=144:256','-fps_mode','passthrough','-pix_fmt','bgr24','-f','rawvideo','-'])
   a=np.frombuffer(buf,'u1').reshape(-1,256,144,3)
   if len(a)>=2:rows.append((t,a))
  return rows
 pool=[];index={};pictures=[]
 with ThreadPoolExecutor(3) as ex:
  for key,rows in zip(cfg['files'],ex.map(read,cfg['files'])):
   for t,a in rows:
    emb,s=v.read(a);avg=s.mean(0);idx=int(np.argmax(avg));_,name,role=labels[idx]
    gray=[cv.cvtColor(x,cv.COLOR_BGR2GRAY) for x in a]
    lum=[int(x.mean()) for x in gray];motion=float(np.median([cv.absdiff(x,y).mean() for x,y in zip(gray,gray[1:])]))
    if role=='skip' or not 24<np.mean(lum)<223:continue
    vec=unit(emb.mean(0));sharp=float(np.mean([cv.Laplacian(x,cv.CV_32F).var() for x in gray]))
    score=float(avg[idx])+.05*min(1,sharp/170)-.08*max(0,motion-35)/35
    pool.append((score,key,t,name,role,vec,lum,motion,a))
 subjects=[];vectors={}
 for score,k,t,name,role,vec,lum,motion,a in sorted(pool,key=lambda r:-r[0]):
  if k in index or any(vec@x>.96 for x in vectors.values()):continue
  vectors[k]=vec
  index[k]=dict(duration=cfg['fast'][k],peak=t+1.6,category=name,luma=lum,motion=round(motion,2),saturation=int(cv.cvtColor(a[0],cv.COLOR_BGR2HSV)[:,:,1].mean()),quality=round(score,3))
  subjects.append(dict(take=k,role=role,subject=name,setting=('夜色' if np.mean(lum)<68 else '')+name,mood='quiet' if motion<18 else 'lively'))
  pictures.append(np.hstack([a[0],a[1],a[-1]]))
 for k,row in index.items():row['related']={j:round(float(vectors[k]@x),3) for j,x in vectors.items()}
 if pictures:(out/'contact.jpg').write_bytes(cv.imencode('.jpg',np.vstack(pictures))[1])
 (out/'subjects.json').write_text(json.dumps(subjects,ensure_ascii=False),'utf8')
 return index
