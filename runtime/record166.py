"""Explicit, bounded local desktop recording. No input injection."""
import subprocess as sp, time, uuid, json, ctypes, sys
from pathlib import Path
def _mac_capture(base,a):
 import ctypes, shutil
 if a.get('approved') is not True:raise ValueError('需先获得本次录屏区域授权')
 r=a.get('capture_rect')
 if not isinstance(r,list) or len(r)!=4 or any(type(i)!=int for i in r):raise ValueError('指定左上角及宽高')
 seconds=a.get('capture_seconds',8)
 if type(seconds)!=int or not 4<=seconds<=20:raise ValueError('录制时长须为4至20秒')
 x,y,w,h=r
 if min(x,y)<0 or not(160<=w<=1920 and 160<=h<=1440) or w%2 or h%2:raise ValueError('区域无效，宽高须为偶数')
 title=a.get('capture_window','')
 if title and (not isinstance(title,str) or not title.strip() or len(title)>256 or any(ord(c)<32 for c in title)):
  raise ValueError('窗口名无效')
 cg=ctypes.cdll.LoadLibrary('/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics')
 cg.CGPreflightScreenCaptureAccess.restype=ctypes.c_bool
 cg.CGRequestScreenCaptureAccess.restype=ctypes.c_bool
 if not cg.CGPreflightScreenCaptureAccess() and not cg.CGRequestScreenCaptureAccess():
  raise ValueError('缺少屏幕录制权限，未开始录制')
 cg.CGMainDisplayID.restype=ctypes.c_uint32
 display=cg.CGMainDisplayID()
 cg.CGDisplayPixelsWide.argtypes=[ctypes.c_uint32]; cg.CGDisplayPixelsWide.restype=ctypes.c_size_t
 cg.CGDisplayPixelsHigh.argtypes=[ctypes.c_uint32]; cg.CGDisplayPixelsHigh.restype=ctypes.c_size_t
 sw,sh=int(cg.CGDisplayPixelsWide(display)),int(cg.CGDisplayPixelsHigh(display))
 count=ctypes.c_uint32()
 if cg.CGGetActiveDisplayList(0,None,ctypes.byref(count)) or count.value!=1:
  raise ValueError('无法唯一确认授权的显示器，请使用单屏或提供已有录屏')
 if title:
  try:import Quartz as q
  except ImportError:raise ValueError('按标题录制需先运行 zsh Run.sh sdk 并重新生成 MCP 配置')
  def pos():
   windows=q.CGWindowListCopyWindowInfo(q.kCGWindowListOptionOnScreenOnly | q.kCGWindowListExcludeDesktopElements,q.kCGNullWindowID)
   front=next((v for v in windows if v.get(q.kCGWindowLayer)==0 and v.get(q.kCGWindowAlpha,1)>0),None)
   if not front or front.get(q.kCGWindowName)!=title:raise ValueError('授权窗口不在前台或标题已变')
   b=front[q.kCGWindowBounds]
   mode=q.CGDisplayCopyDisplayMode(display)
   sx=q.CGDisplayModeGetPixelWidth(mode)/q.CGDisplayModeGetWidth(mode)
   sy=q.CGDisplayModeGetPixelHeight(mode)/q.CGDisplayModeGetHeight(mode)
   return (front[q.kCGWindowNumber],round(b['X']*sx),round(b['Y']*sy),round(b['Width']*sx),round(b['Height']*sy),q.CGDisplayModeGetPixelWidth(mode),q.CGDisplayModeGetPixelHeight(mode))
  geom=pos()
  if x+w>geom[3] or y+h>geom[4]:raise ValueError('超出授权窗口')
  x+=geom[1];y+=geom[2]
  sw,sh=geom[5:]
 if min(x,y)<0 or x+w>sw or y+h>sh:raise ValueError('超出主屏像素范围')
 import live_media as lm
 folder=base.parent/'Captures';folder.mkdir(exist_ok=True)
 p=folder/(uuid.uuid4().hex+'.mp4')
 ff=shutil.which('ffmpeg') or 'ffmpeg'
 # avfoundation captures display pixels. The crop uses the same pixel grid, not AppKit points.
 cmd=[ff,'-nostdin','-v','error','-n','-f','avfoundation','-framerate','30','-capture_cursor','1','-i','Capture screen 0:none','-t',str(seconds),'-an','-vf',f'crop={w}:{h}:{x}:{y}:exact=1,fps=30,scale=out_color_matrix=bt709:out_range=tv,format=yuv420p','-colorspace','bt709','-color_range','tv','-color_trc','bt709','-color_primaries','bt709','-c:v','libx264','-preset','ultrafast','-crf','13',str(p)]
 if title and pos()!=geom:raise ValueError('窗口位置变化')
 child=sp.Popen(cmd,stdout=sp.DEVNULL,stderr=sp.PIPE)
 try:
  until=time.monotonic()+seconds+15
  while True:
   if title and pos()!=geom:raise ValueError('授权窗口变化，已终止')
   if time.monotonic()>until:raise ValueError('录制超时')
   try:
    _,err=child.communicate(timeout=.08)
    break
   except sp.TimeoutExpired:pass
  if title and pos()!=geom:raise ValueError('窗口位置变化')
  if child.returncode:raise ValueError('录制失败 '+(err or b'').decode('utf-8','replace')[-180:])
 except BaseException:
  if child.poll() is None:child.kill();child.wait()
  p.unlink(missing_ok=True);raise
 try:events=json.loads(sp.check_output([lm.ai_python(),'-B',__file__,p],stdin=sp.DEVNULL,timeout=45))
 except (ValueError,sp.SubprocessError,OSError):return dict(file=str(p),status='review',next='录制完成，自动核对失败，需复查')
 return dict(file=str(p),**events,status='recorded' if any(events.values()) else 'need_capture',next='加入 screens 重新 scan' if any(events.values()) else '核对是否展示操作前后状态，不自动重录')

def capture(base,a):
 if sys.platform=='darwin':
  return _mac_capture(base,a)
 if a.get('approved') is not True:raise ValueError('需先获得本次录屏区域授权')
 r=a.get('capture_rect')
 if not isinstance(r,list) or len(r)!=4 or any(type(i)!=int for i in r):raise ValueError('指定左上角及宽高')
 seconds=a.get('capture_seconds',8)
 if type(seconds)!=int or not 4<=seconds<=20:raise ValueError('录制时长须为4至20秒')
 x,y,w,h=r
 if min(x,y)<0 or not(160<=w<=1920 and 160<=h<=1440) or w%2 or h%2:raise ValueError('区域无效，宽高须为偶数')
 ui=ctypes.windll.user32
 ui.SetThreadDpiAwarenessContext.restype=ctypes.c_void_p
 old=ui.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
 if not old:raise ValueError('无法核对屏幕比例')
 try:
  if x+w>ui.GetSystemMetrics(0) or y+h>ui.GetSystemMetrics(1):raise ValueError('超出主屏')
 finally:ui.SetThreadDpiAwarenessContext(ctypes.c_void_p(old))
 import live_media as lm
 folder=base.parent/'Captures';folder.mkdir(exist_ok=True)
 p=folder/(uuid.uuid4().hex+'.mp4')
 title=a.get('capture_window','')
 if title and (not isinstance(title,str) or not title.strip() or len(title)>256 or any(ord(c)<32 for c in title)):raise ValueError('窗口名无效')
 source='desktop'
 from ctypes import wintypes as wt
 ui.GetForegroundWindow.restype=wt.HWND
 def pos():
  old=ui.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
  try:
   handle=ui.GetForegroundWindow()
   rc=wt.RECT()
   if not handle or not ui.GetWindowRect(wt.HWND(handle),ctypes.byref(rc)):raise ValueError('前台窗口不可用')
   return handle,rc.left,rc.top,rc.right,rc.bottom
  finally:ui.SetThreadDpiAwarenessContext(ctypes.c_void_p(old))
 if title:
  geom=pos()
  name=ctypes.create_unicode_buffer(512)
  ui.GetWindowTextW(wt.HWND(geom[0]),name,512)
  if name.value!=title:raise ValueError('请先将指定窗口置于前台')
  x+=geom[1];y+=geom[2]
  if min(x,y)<0 or x+w>geom[3] or y+h>geom[4]:raise ValueError('超出授权区域')
 time.sleep(3)
 if title and geom!=pos():raise ValueError('窗口位置变化')
 child=sp.Popen(['ffmpeg','-nostdin','-v','error','-n','-f','gdigrab','-framerate','30','-offset_x',str(x),'-offset_y',str(y),'-video_size',f'{w}x{h}','-draw_mouse','1','-i',source,'-t',str(seconds),'-an','-vf','fps=30,scale=out_color_matrix=bt709:out_range=tv,format=yuv420p','-colorspace','bt709','-color_range','tv','-color_trc','bt709','-color_primaries','bt709','-c:v','libx264','-preset','ultrafast','-crf','13',str(p)],stdout=sp.DEVNULL,stderr=sp.DEVNULL)
 try:
  until=time.monotonic()+seconds+15
  while child.poll() is None:
   if title and geom!=pos():raise ValueError('前台窗口变化，停止录制')
   if time.monotonic()>until:raise ValueError('录制超时')
   time.sleep(.08)
  if child.returncode:raise ValueError('录制失败')
 except BaseException:
  child.kill();child.wait();p.unlink(missing_ok=True);raise
 try:events=json.loads(sp.check_output([lm.ai_python(),'-B',__file__,p],stdin=sp.DEVNULL,timeout=45))
 except (ValueError,sp.SubprocessError,OSError):return dict(file=str(p),status='review',next='录制完成，自动核对失败，需复查')
 return dict(file=str(p),**events,status='recorded' if any(events.values()) else 'need_capture',next='加入 screens 重新 scan' if any(events.values()) else '核对是否展示操作前后状态，不自动重录')
if __name__=='__main__':
 import action166,fast_index
 import interaction167
 p=sys.argv[1];meta=fast_index.probe(p)
 print(json.dumps(dict(actions=action166.detect(p,meta),events=[{k:v for k,v in e.items() if k in ('sample','kinds','state','roi')} for e in interaction167.inspect(p,meta)])))


