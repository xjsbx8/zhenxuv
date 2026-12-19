"""Render validated, reference-grounded portrait edits in one pass."""
import subprocess as sp,time,json,math
from pathlib import Path
import cv2 as cv,numpy as np
from studio import label,paste,smooth
from reverse_cut import build
cv.setNumThreads(3)
def frames(f,start,n,vf,w,h):
 p=sp.Popen(['ffmpeg','-nostdin','-v','error','-threads','4','-ss',str(start),'-i',f,'-an','-vf',vf,'-frames:v',str(n),'-pix_fmt','bgr24','-f','rawvideo','-'],stdout=sp.PIPE)
 try:
  for i in range(n):
   b=p.stdout.read(w*h*3)
   if not b:break
   yield np.frombuffer(b,'u1').reshape(h,w,3)
  if p.wait():raise ValueError('解码失败')
 finally:
  p.stdout.close()
  if p.poll() is None:p.kill();p.wait()

def view(v,cfg):
 a,b=v['span'];s,t=v['sample'];src=cfg['screens'][v['source']]
 n=max(1,round((b-a)*30))
 rect=np.array(v['rect']);end=np.array(v.get('to',rect))
 x,y=np.minimum(rect,end)[:2]
 w,h=np.maximum(rect[:2]+rect[2:],end[:2]+end[2:])-[x,y]
 filt=f'format=yuv444p,crop={w}:{h}:{x}:{y}'
 full=v.get('mode','card')!='card'
 scale=min(1080/rect[2],1920/rect[3]) if full else min(954/rect[2],348/rect[3])
 W,H=map(round,rect[2:]*scale)
 if t==s:seq=frames(src,s,1,filt,w,h)
 else:seq=frames(src,s,n,f'fps={min(90,n/(t-s))},'+filt,w,h)
 if v.get('mode')=='wipe':
  original=cv.resize(next(frames(src,v['before'],1,filt,w,h)),(W,H),interpolation=cv.INTER_CUBIC)
 last=None
 for i in range(n):
  last=next(seq,last)
  if last is None:raise ValueError('录屏无有效帧')
  k=smooth((i/max(n-1,1)-.12)/.59)
  l,u,r,d=np.round(rect+(end-rect)*k).astype(int)
  tile=cv.resize(last[u-y:u-y+d,l-x:l-x+r],(W,H),interpolation=cv.INTER_CUBIC)
  if v.get('mode')=='wipe':
   edge=int(W*smooth((i/30-.65)/.84))
   tile[:,edge:]=original[:,edge:]
   if 0<edge<W:cv.line(tile,(edge,0),(edge,H),(240,240,240),3)
  if 'box' in v:
   q=smooth((i/30-v.get('delay',.12))/.18)
   if q:
    l,u,r,d=np.round(np.array(v['box'])*[W,H,W,H]).astype(int)
    tmp=tile.copy()
    color=(218,130,35)
    R=min(21,r//3,d//3)
    for X,Y,angle in [(l+R,u+R,180),(l+r-R,u+R,270),(l+r-R,u+d-R,0),(l+R,u+d-R,90)]:
     cv.ellipse(tmp,(X,Y),(R,R),0,angle,angle+90,color,4,cv.LINE_AA)
    for Y in (u,u+d):cv.line(tmp,(l+R,Y),(l+r-R,Y),color,4,cv.LINE_AA)
    for X in (l,l+r):cv.line(tmp,(X,u+R),(X,u+d-R),color,4,cv.LINE_AA)
    tile=cv.addWeighted(tmp,q,tile,1-q,0)
  yield tile
def audio(cfg,edits,out):
 def read(p,*args):
  return np.frombuffer(sp.check_output(['ffmpeg','-v','error',*args,'-i',p,'-af','highpass=f=78,equalizer=f=3200:t=q:w=1:g=1.7,acompressor=threshold=0.066:ratio=2.2:attack=8:release=115','-vn','-ar','48000','-ac','1','-f','f32le','-']),'<f4')
 tracks=[]
 for e in edits:
  n=e['n']*1600
  a=read(cfg['takes'][e['take']],'-ss',str(e['span'][0]),'-t',str(n/48000))[:n].copy()
  if len(a)<n-3200:raise ValueError('原声不完整')
  a=np.pad(a,(0,n-len(a)))
  a*=min(7,.102/(np.sqrt(np.mean(a*a))+.00001))
  a[:400]*=np.linspace(0,1,400);a[-550:]*=np.linspace(1,0,550)
  tracks.append(a)
 voice=np.concatenate(tracks)
 if cfg.get('music') and len(tracks)>1:
  bed=read(cfg['music']);start=len(tracks[0]);size=len(voice)-start
  bed=np.resize(bed,size);u=np.arange(size)/48000
  voice[start:]+=bed*(.009/(np.sqrt(np.mean(bed*bed))+.00001))*np.minimum(1,np.minimum(u/.38,(size/48000-u)/.78))
 (.94*np.tanh(voice*1.13)).astype('<f4').tofile(out/'sound.raw')

def compose(e,cfg,indices=None):
 start=e['span'][0];n=e['n'];take=e['take']
 rows=[]
 for at,s in e['captions']:
  rows.append((round((at-start)*30),label(s,cfg['font'],min(61,int(935/len(s))),'#fffdf9',3)))
 views=e.get('views',[])
 sources=[view(v,cfg) for v in views]
 chain=cfg['chains'][take]
 vf='fps=30,scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos,crop=1080:1920'+(','+chain if chain else '')
 def actor():
  if indices is None:yield from frames(cfg['takes'][take],start,n,vf,1080,1920)
  else:
   for i in indices:yield next(frames(cfg['takes'][take],start+i/30,1,vf,1080,1920))
 prev=[-1]*len(views);tiles=[None]*len(views)
 masks={}
 for index,base in zip(range(n) if indices is None else indices,actor()):
  t=start+index/30
  im=base.copy()
  # Reserve space for the entire take, so the face stays still between overlays.
  if any(v.get('mode','card')=='card' for v in views):
   shift=176
   im[:-shift]=base[shift:]
   tail=cv.resize(cv.GaussianBlur(cv.resize(base[-480:],(54,24)),(15,15),4),(1080,480))
   tail=(tail*np.linspace(.86,.38,480,dtype="f")[:,None,None]).astype("uint8")
   im[-shift:]=tail[-shift:]
   g=np.linspace(0,1,256,dtype='f')[:,None,None]
   im[-shift-256:-shift]=im[-shift-256:-shift]*(1-g)+tail[-shift-256:-shift]*g
  for j,v in enumerate(views):
   lo,hi=v['span']
   if not lo<=t<hi:continue
   while prev[j]<round((t-lo)*30):
    tiles[j]=next(sources[j],tiles[j]);prev[j]+=1
   tile=tiles[j];h,w=tile.shape[:2]
   if v.get('mode','card')!='card':
    im=cv.resize(cv.GaussianBlur(cv.resize(tile,(54,96)),(17,17),6),(1080,1920))
    y=(1920-h)//2;x=(1080-w)//2
    im[y:y+h,x:x+w]=tile
   else:
    fade=min(smooth((t-lo+.035)/.19) if not j or views[j-1]['span'][1]<lo else 1,smooth((hi-t)/.16) if j+1==len(views) or views[j+1]['span'][0]>hi else 1)
    y=int(1342-h+26*(1-fade));x=(1080-w)//2
    if (h,w) not in masks:
     mask=np.zeros((h,w),'u1')
     cv.rectangle(mask,(24,0),(w-25,h-1),255,-1);cv.rectangle(mask,(0,24),(w-1,h-25),255,-1)
     for cx in (24,w-25):
      for cy in (24,h-25):cv.circle(mask,(cx,cy),24,255,-1,cv.LINE_AA)
     masks[h,w]=mask
    dst=im[y:y+h,x:x+w];m=masks[h,w]
    cv.copyTo(tile if fade>=1 else cv.addWeighted(tile,fade,dst,1-fade,0),m,dst)
  for a,tile in reversed(rows):
   if index>=a:paste(im,tile,540,1415);break
  yield im

def render(cfg,out):
 t=time.time()
 data=json.loads((out/'index.json').read_text('utf8'))
 cuts=build(data,cfg['plan'],cfg.get('limit',14400))
 audio(cfg,cuts,out)
 dest=out/'口播精剪.mp4';tmp=out/'writing.mp4'
 p=sp.Popen(['ffmpeg','-v','error','-y','-f','rawvideo','-pix_fmt','bgr24','-s','1080x1920','-r','30','-i','-','-f','f32le','-ar','48000','-ac','1','-i',out/'sound.raw','-vf','scale=out_color_matrix=bt709:out_range=tv,setsar=1','-c:v','libx264','-threads','6','-preset','veryfast','-crf','16','-pix_fmt','yuv420p','-colorspace','bt709','-color_primaries','bt709','-color_trc','bt709','-color_range','tv','-c:a','aac','-b:a','192k','-movflags','+faststart',tmp],stdin=sp.PIPE)
 try:
  for e in cuts:
   count=0
   for im in compose(e,cfg):
    p.stdin.write(im);count+=1
   if count!=e['n']:raise ValueError('口播帧数不足')
 finally:p.stdin.close();p.wait()
 if p.returncode:raise ValueError('编码失败')
 r=[]
 for i,im in enumerate(frames(tmp,0,sum(e['n'] for e in cuts)+1,'scale=144:256',144,256)):
  if im.std()<3:raise ValueError('检测到纯色帧')
  if i%15==0:r.append(im)
 if i+1!=sum(e['n'] for e in cuts):raise ValueError('校验失败')
 while len(r)%8:r.append(r[0]*0)
 (out/'check.jpg').write_bytes(cv.imencode('.jpg',np.vstack([np.hstack(r[j:j+8]) for j in range(0,len(r),8)]),[1,93])[1])
 tmp.replace(dest)
 return dict(file=str(dest),frames=i+1,seconds=(i+1)/30,cuts=cuts,render_check=time.time()-t)

