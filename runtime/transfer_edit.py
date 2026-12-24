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
  if p.poll() is None:p.kill();p.wait()
  p.stdout.close()

def view(v,cfg):
 a,b=v['span'];s,t=v['sample'];src=cfg['screens'][v['source']]
 n=max(1,round((b-a)*30))
 rect=np.array(v['rect']);end=np.array(v.get('to',rect))
 x,y=np.minimum(rect,end)[:2]
 w,h=np.maximum(rect[:2]+rect[2:],end[:2]+end[2:])-[x,y]
 filt=f'format=yuv444p,crop={w}:{h}:{x}:{y}'
 desk=v.get('mode')=='desk'
 full=v.get('mode','card')!='card'
 scale=min(1080/rect[2],1920/rect[3]) if full else min(954/rect[2],(494 if v.get('action166') else 348)/rect[3])
 W,H=map(round,rect[2:]*scale)
 if t==s:seq=frames(src,s,1,filt,w,h)
 else:seq=frames(src,s,n,f'fps={min(90,n/(t-s))},'+filt,w,h)
 if desk:
  l0,r0=v['gap']
  scale=min(982/(w-r0+l0),1050/h)
  W,H=round((w-r0+l0)*scale),round(h*scale)
 if v.get('mode')=='wipe':
  original=cv.resize(next(frames(src,v['before'],1,filt,w,h)),(W,H),interpolation=cv.INTER_CUBIC)
 last=None;stable=None;last_raw=None;cached_tile=None
 static=not full and not v.get("box") and np.array_equal(rect,end)
 for i in range(n):
  last=next(seq,last)
  if last is None:raise ValueError('录屏无有效帧')
  if static and last_raw is not None and np.array_equal(last,last_raw):
   yield cached_tile
   continue
  k=smooth((i/max(n-1,1)-.12)/.59)
  l,u,r,d=np.round(rect+(end-rect)*k).astype(int)
  crop=np.hstack([last[:,:l0],last[:,r0:]]) if desk else last[u-y:u-y+d,l-x:l-x+r]
  tile=cv.resize(crop,(W,H),interpolation=cv.INTER_CUBIC)
  if cfg.get('library') and not full:
   # A dialogue can clear the card for a few frames after the click.
   mini=cv.cvtColor(cv.resize(tile,(120,54),interpolation=cv.INTER_AREA),cv.COLOR_BGR2GRAY)
   if int(mini.max())-int(mini.min())<16 or mini.std()<1.65:
    if stable is None:raise ValueError('录屏卡片起始为空白，请换图号或缩短窗口')
    tile=stable.copy()
   else:stable=tile.copy()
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
  if static:last_raw=last;cached_tile=tile
  yield tile
def audio(cfg,edits,out):
 def read(p,*args):
  return np.frombuffer(sp.check_output(['ffmpeg','-v','error',*args,'-i',p,'-af','highpass=f=78,equalizer=f=3200:t=q:w=1:g=1.7,acompressor=threshold=0.066:ratio=2.2:attack=8:release=115','-vn','-ar','48000','-ac','1','-f','f32le','-']),'<f4')
 def track(e):
  n=e['n']*1600
  a=read(cfg['takes'][e['take']],'-ss',str(e['span'][0]),'-t',str(n/48000))[:n].copy()
  if len(a)<n-3200:raise ValueError('原声不完整')
  a=np.pad(a,(0,n-len(a)))
  a*=min(7,.102/(np.sqrt(np.mean(a*a))+.00001))
  a[:400]*=np.linspace(0,1,400);a[-550:]*=np.linspace(1,0,550)
  return a
 from concurrent.futures import ThreadPoolExecutor
 with ThreadPoolExecutor(3) as pool:tracks=list(pool.map(track,edits))
 voice=np.concatenate(tracks)
 mapping=None
 if cfg['plan'].get('arc') is True:
  import film_arc
  curve,mapping,voice=film_arc.plan(edits,tracks)
  film_arc.emit(out,curve,mapping)
  cfg['_arc']=curve
 if mapping and len(mapping)+24<=cfg.get('limit',14400)*30 and edits[-1].get('views') and edits[-1]['views'][-1].get('mode')=='wipe':
  voice=np.pad(voice,(0,24*1600))
  mapping.extend([mapping[-1]]*24)
  curve[-1]['hold_frames']=24
  curve[-1]['frames'][1]+=24
  edits[-1]['output_n']+=24
  film_arc.emit(out,curve,mapping)
 if cfg.get('library'):
  voice.astype('<f4').tofile(out/'voice.f32')
 if cfg.get('music') and len(tracks)>1:
  bed=read(cfg['music']);start=int(cfg['plan'].get('music_in',len(tracks[0])/48000)*48000);size=len(voice)-start
  if not 0<=start<len(voice):raise ValueError('音乐入点超出成片')
  if cfg.get('library'):bed.astype('<f4').tofile(out/'music.f32')
  bed=np.resize(bed,size);u=np.arange(size)/48000
  if mapping is not None:bed=bed*film_arc.envelope(curve,len(voice))[start:]
  voice[start:]+=bed*(.009/(np.sqrt(np.mean(bed*bed))+.00001))*np.minimum(1,np.minimum(u/.38,(size/48000-u)/.78))
 (.94*np.tanh(voice*1.13)).astype('<f4').tofile(out/'sound.raw')
 return mapping

MASTER=['-vf','scale=out_color_matrix=bt709:out_range=tv,setsar=1','-c:v','libx264','-threads','6','-preset','veryfast','-crf','16','-pix_fmt','yuv420p','-colorspace','bt709','-color_primaries','bt709','-color_trc','bt709','-color_range','tv']
def compose(e,cfg,indices=None,window=None):
 start=e['span'][0];n=e['n'];take=e['take']
 rows=[]
 for at,s in e['captions']:
  rows.append((round((at-start)*30),label(s,cfg['font'],min(61,int(935/len(s))),'#fffdf9',3)))
 views=e.get('views',[])
 if any(v.get('mode')=='desk' for v in views):desk_title=label('操作实录' if cfg.get('library') else '修图过程示例',cfg['font'],43,'#efefef',1)
 sources=[view(v,cfg) for v in views]
 # One bounded frame of lookahead per upcoming overlay.
 pending={}
 def schedule(j):
  if cfg.get('_pool') and j<len(sources) and j not in pending:
   pending[j]=cfg['_pool'].submit(next,sources[j],None)
 schedule(0)
 chain=cfg['chains'][take]
 vf='fps=30,scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos,crop=1080:1920'+(','+chain if chain else '')
 def actor():
  if window is not None:
   left,right,kept=window
   if all(any(v.get('mode') in ('wipe','full') and v['span'][0]<=start+i/30<v['span'][1] for v in views) for i in kept):
    for i in kept:yield np.zeros((1920,1080,3),np.uint8)
    return
   spans=[]
   for i in kept:
    if spans and i==spans[-1][1]+1:spans[-1][1]=i
    else:spans.append([i,i])
   select='+'.join(f'between(n,{a-left},{b-left})' for a,b in spans)
   vf_local=vf.replace('fps=30,',f"fps=30,trim=start_frame={left}:end_frame={right},select='{select}',setpts=N/(30*TB),",1)
   yield from frames(cfg['takes'][take],start,len(kept),vf_local,1080,1920)
  elif indices is None:
   import hdr1610
   stats={'take':take}
   if '_decode_stats' in cfg:cfg['_decode_stats'].append(stats)
   raw=hdr1610.decode(cfg['takes'][take],start,n,vf,1080,1920,frames,stats)
   if cfg.get('_decode_pool'):yield from hdr1610.pipeline(raw,cfg['_decode_pool'])
   else:yield from raw
  else:
   for i in indices:yield next(frames(cfg['takes'][take],start+i/30,1,vf,1080,1920))
 prev=[-1]*len(views);tiles=[None]*len(views)
 masks={}
 has_card=e.get('_lift',False) or any(v.get('mode','card')=='card' for v in views)
 if has_card:
  shade=np.linspace(.86,.38,480,dtype='f')[:,None,None]
  gainmask=np.broadcast_to(np.linspace(0,1,256,dtype='f')[:,None,None],(256,1080,3)).copy()
  inverse=1-gainmask
  buf=np.empty_like(gainmask);buf2=np.empty_like(buf)
 alpha={}
 for index,base in zip(window[2] if window is not None else range(n) if indices is None else indices,actor()):
  t=start+index/30
  im=np.empty_like(base) if has_card else base.copy()
  if has_card:
   shift=165
   im[:-shift]=base[shift:]
   tail=cv.resize(cv.GaussianBlur(cv.resize(base[-480:],(54,24)),(15,15),4),(1080,480))
   tail=(tail*shade).astype('uint8')
   im[-shift:]=tail[-shift:]
   region=im[-shift-256:-shift]
   cv.multiply(region,inverse,buf,dtype=cv.CV_32F)
   cv.multiply(tail[-shift-256:-shift],gainmask,buf2,dtype=cv.CV_32F)
   cv.add(buf,buf2,buf)
   region[:]=buf
  for j,v in enumerate(views):
   lo,hi=v['span']
   if not lo<=t<hi:continue
   while prev[j]<round((t-lo)*30):
    if j in pending:
     tiles[j]=pending.pop(j).result()
     schedule(j+1)
    else:tiles[j]=next(sources[j],tiles[j])
    prev[j]+=1
   tile=tiles[j];h,w=tile.shape[:2]
   if v.get('mode','card')!='card':
    im_actor=im
    im=cv.resize(cv.GaussianBlur(cv.resize(tile,(54,96)),(17,17),6),(1080,1920))
    y=(1920-h)//2;x=(1080-w)//2
    if v.get('mode')=='desk':
     im=cv.convertScaleAbs(im,alpha=.48)
     if cfg.get('_arc'):
      # Progressively favour the control panel without losing the image.
      phase=smooth((t-lo-.95)/2.8)*(1-smooth((t-lo-4.9)/1.58))
      sw=int(w*(1+.19*phase));sh=int(h*(1+.19*phase))
      tile=cv.resize(tile,(sw,sh),interpolation=cv.INTER_CUBIC)[(sh-h)//3:(sh-h)//3+h,sw-w:]
      tile=cv.LUT(tile,np.uint8(255*(np.arange(256)/255)**.83))
      bar=int(w*(t-lo)/(hi-lo))
      cv.line(im,(x,1340),(x+w,1340),(86,86,86),3)
      cv.line(im,(x,1340),(x+bar,1340),(213,225,226),3)
     y=1328-h
     im[y:y+h,x:x+w]=tile
     paste(im,desk_title,540,y-67)
     im=cv.addWeighted(im_actor,1-min(smooth((t-lo)/.2),smooth((hi-t)/.22)),im,min(smooth((t-lo)/.2),smooth((hi-t)/.22)),0)
    else:im[y:y+h,x:x+w]=tile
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
   if index>=a:
    gain=1
    if cfg.get('_arc') and views and views[-1].get('mode')=='wipe':
     gain=smooth((n-index-6)/5)
    if gain!=1:paste(im,tile,540,1415,gain)
    else:
     th,tw=tile.shape[:2];tx=int(540-tw/2);ty=int(1415-th/2)
     part=im[ty:ty+th,tx:tx+tw]
     if part.shape[:2]==(th,tw):
      if a not in alpha:
       k=tile[:,:,3:].astype('f')*(1/255)
       alpha.clear()
       alpha[a]=(np.repeat(1-k,3,axis=2),tile[:,:,:3]*k,np.empty(part.shape,'f'))
      inv,ink,tmp=alpha[a]
      cv.multiply(part,inv,tmp,dtype=cv.CV_32F)
      cv.add(tmp,ink,tmp)
      part[:]=tmp
    break
  yield im
 for stream in sources:stream.close()

def render(cfg,out):
 t=time.time()
 data=json.loads((out/'index.json').read_text('utf8'))
 cuts=build(data,cfg['plan'],cfg.get('limit',14400),cfg.get('library',False))
 mapping=audio(cfg,cuts,out)
 total=len(mapping) if mapping is not None else sum(e['n'] for e in cuts)
 keep=set(mapping) if mapping is not None else None
 dest=out/'口播精剪.mp4';tmp=out/'writing.mp4'
 scheduler=None
 if cfg.get('library'):
  import schedule16
  scheduler=schedule16.partition(cfg,out,cuts,mapping,total,MASTER,tmp)
 else:
  force=[]
  if cfg.get('library'):
   import splice15
   force=splice15.flags(splice15.idrs(cuts,mapping or list(range(total))))
  p=sp.Popen(['ffmpeg','-v','error','-y','-f','rawvideo','-pix_fmt','bgr24','-s','1080x1920','-r','30','-i','-','-f','f32le','-ar','48000','-ac','1','-i',out/'sound.raw',*MASTER,*force,'-c:a','aac','-b:a','192k','-movflags','+faststart',tmp],stdin=sp.PIPE)
  from concurrent.futures import ThreadPoolExecutor
  pool=ThreadPoolExecutor(1)
  if cfg.get('library'):cfg['_pool']=pool
  try:
   for e in cuts:
    count=0
    for im in compose(e,cfg):
     if keep is None or e['at']+count in keep:p.stdin.write(im)
     count+=1
    if e is cuts[-1] and mapping:
     for _ in range(cfg['_arc'][-1].get('hold_frames',0)):p.stdin.write(im)
    if count!=e['n']:raise ValueError('口播帧数不足')
  finally:
   pool.shutdown(wait=True)
   cfg.pop('_pool',None)
   p.stdin.close();p.wait()
  if p.returncode:raise ValueError('编码失败')
 import live_media as lm
 lm.stamp_sdr(tmp)
 r=[]
 streams=json.loads(sp.check_output(['ffprobe','-v','error','-show_entries','stream=codec_type,duration,nb_frames,width,height','-of','json',tmp]))['streams']
 if len(streams)!=2 or any(abs(float(v['duration'])-total/30)>.05 for v in streams):raise ValueError('音画时长校验失败')
 for i,im in enumerate(frames(tmp,0,total+1,'scale=144:256',144,256)):
  if im.std()<3:raise ValueError('检测到纯色帧')
  if i%15==0:r.append(im)
 if i+1!=total:raise ValueError('校验失败')
 while len(r)%8:r.append(r[0]*0)
 (out/'check.jpg').write_bytes(cv.imencode('.jpg',np.vstack([np.hstack(r[j:j+8]) for j in range(0,len(r),8)]),[1,93])[1])
 tmp.replace(dest)
 return dict(scheduler=scheduler,arc=cfg.get('_arc'),file=str(dest),frames=i+1,seconds=(i+1)/30,cuts=cuts,render_check=time.time()-t)


