"""Bounded CPU/GPU decode for long HDR takes. Keep the same CPU color transform."""
import os,sys,subprocess as sp,threading,time
from concurrent.futures import ThreadPoolExecutor,TimeoutError
import numpy as np
_slot=threading.BoundedSemaphore(1)
def eligible(n,vf):
 hw=os.name=='nt' or sys.platform=='darwin'
 return hw and os.getenv('FRAME_HDR_DECODE','auto')!='cpu' and n>=120 and 'tonemap=tonemap=hable' in vf and 'select=' not in vf

def guarded(cpu,device,n,stats):
 # Start output only after the comparison. If decoding breaks, replay up to the next exact index.
 emitted=0
 try:
  for _ in range(3):
   a=next(cpu,None);b=next(device,None)
   if a is None:raise ValueError('参考帧不足')
   if b is None or not np.array_equal(a,b):
    stats['fallback']='prefix'
    yield a
    yield from cpu
    return
   emitted+=1
   yield a
  cpu.close()
  stats['verified_prefix']=emitted
  while emitted<n:
   frame=next(device,None)
   if frame is None:break
   emitted+=1
   yield frame
  if emitted<n:stats['fallback']='short'
  else:stats['device_frames']=emitted-3
 finally:
  cpu.close();device.close()

def decode(f,start,n,vf,w,h,reference,stats):
 if not eligible(n,vf) or not _slot.acquire(blocking=False):
  stats['mode']='cpu'
  yield from reference(f,start,n,vf,w,h)
  return
 stats['mode']='videotoolbox_probe' if sys.platform=='darwin' else 'd3d11va_probe'
 sent=0
 try:
  def hardware():
   accel='videotoolbox' if sys.platform=='darwin' else 'd3d11va'
   args=['ffmpeg','-nostdin','-xerror','-v','error','-hwaccel',accel,'-threads','1','-ss',str(start),'-i',str(f),'-an','-vf',vf,'-frames:v',str(n),'-pix_fmt','bgr24','-f','rawvideo','-']
   p=sp.Popen(args,stdout=sp.PIPE,stderr=sp.DEVNULL)
   try:
    with ThreadPoolExecutor(1) as reader:
     for _ in range(n):
      try:b=reader.submit(p.stdout.read,w*h*3).result(timeout=10)
      except TimeoutError:
       p.kill();return
      if len(b)!=w*h*3:return
      yield np.frombuffer(b,'u1').reshape(h,w,3)
   finally:
    if p.poll() is None:p.kill()
    p.stdout.close();p.wait()
  try:
   for frame in guarded(reference(f,start,n,vf,w,h),hardware(),n,stats):
    sent+=1
    yield frame
  except OSError:stats['fallback']='unavailable'
 finally:_slot.release()
 if sent<n:
  stats['fallback']='interrupted'
  for i,x in enumerate(reference(f,start,n,vf,w,h)):
   if i>=sent:yield x

def pipeline(stream,executor):
 # One frame in flight while Python composites the preceding frame.
 pending=executor.submit(next,stream,None)
 try:
  while True:
   item=pending.result()
   if item is None:return
   pending=executor.submit(next,stream,None)
   yield item
 finally:
  if not pending.cancel():pending.result()
  stream.close()

