"""Render ordered story layers into the existing portrait audio and delivery pipeline."""
import json,sys,subprocess,math,os
import bear_stage
from pathlib import Path
from functools import lru_cache
from PIL import Image,ImageDraw,ImageFont
import numpy as np,cv2 as cv
cv.setNumThreads(2)
from math import sin,cos,exp,pi
W=1080;H=1920
def clip(x):return min(1.,max(0.,x))
def ease(x):
 x=clip(x);return x*x*(3-2*x)
def q(n,a,b):return ease((n-a)/(b-a))
def rise(n,a,b):return 1-(1-clip((n-a)/(b-a)))**3
def pulse(n,a,sd):return exp(-((n-a)/sd)**2)
def mix(base,over,k):
 if k<=0:return base
 if k>=1:return over
 return cv.addWeighted(base,1-k,over,k,0)
def paste(im,a,x,y,op=1):
 x,y=round(x),round(y)
 h,w=a.shape[:2]
 i=max(0,-x);j=max(0,-y);u=min(w,W-x);v=min(h,H-y)
 if i>=u or j>=v or op<=0:return
 part=a[j:v,i:u];roi=im[y+j:y+v,x+i:x+u]
 if a.shape[2]==3:roi[:]=mix(roi,part,op);return
 mask=cv.cvtColor(part[:,:,3],cv.COLOR_GRAY2BGR)
 if op<1:mask=cv.convertScaleAbs(mask,alpha=op)
 roi[:]=cv.add(cv.multiply(roi,cv.bitwise_not(mask),scale=1/255),cv.multiply(part[:,:,:3],mask,scale=1/255))
def center(im,a,x,y,scale=1,deg=0,op=1):
 if scale<=.01 or op<=0:return
 h,w=a.shape[:2]
 if abs(deg)>.04:
  m=cv.getRotationMatrix2D((w/2,h/2),deg,scale)
  w,h=int(abs(m[0,0])*w+abs(m[0,1])*h+2),int(abs(m[0,1])*w+abs(m[0,0])*h+2)
  m[:,2]+=[(w-a.shape[1])*.5,(h-a.shape[0])*.5]
  a=cv.warpAffine(a,m,(w,h),flags=cv.INTER_LINEAR)
 elif abs(scale-1)>.0001:
  w,h=round(w*scale),round(h*scale);a=cv.resize(a,(w,h),interpolation=cv.INTER_AREA if scale<.8 else cv.INTER_LINEAR)
 paste(im,a,x-w/2,y-h/2,op)
def crop(a,z=1,x=.5,y=.4,xb=0,yb=0):
 return cv.warpAffine(a,np.float32([[z,0,W*(1-z)*x+xb],[0,z,H*(1-z)*y+yb]]),(W,H),flags=cv.INTER_LINEAR,borderMode=cv.BORDER_REPLICATE)
def fill(a,bl=10):
 small=cv.resize(a,(90,160),interpolation=cv.INTER_AREA)
 return cv.resize(cv.GaussianBlur(small,(0,0),bl),(W,H),interpolation=cv.INTER_LINEAR)
def rgb(a):return cv.cvtColor(np.asarray(a),cv.COLOR_RGBA2BGRA)
@lru_cache(32)
def font(sz,wt=900):
 path=Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts/NotoSansSC-VF.ttf'
 f=ImageFont.truetype(str(path) if path.exists() else job['font'],sz)
 if path.exists():f.set_variation_by_axes([wt])
 return f
@lru_cache(32)
def label(txt,sz,color='#FFFDF1',wt=900,stroke=0,ink='#131627',depth=0):
 f=font(sz,wt);l,t,r,b=f.getbbox(txt);m=stroke+6
 a=Image.new('RGBA',(r-l+2*m,b-t+2*m+depth))
 d=ImageDraw.Draw(a)
 for i in range(depth,-1,-max(1,depth//12)):
  d.text((m-l,m-t+i),txt,font=f,fill=ink,stroke_width=stroke,stroke_fill=ink)
 d.text((m-l,m-t),txt,font=f,fill=color,stroke_width=stroke,stroke_fill=ink)
 return rgb(a)
def line(im,pts,color,width):
 cv.polylines(im,[np.int32(pts)],False,color,width,cv.LINE_AA)
def arc(im,cx,cy,w,h,tilt,frac,col,width):
 if frac<.01:return
 points=[]
 for t in np.linspace(-1.47,-1.47+frac*6.75,150):
  x=cos(t)*w*(1+.03*sin(t*2));y=sin(t)*h
  points.append((cx+x,cy+y+x*tilt))
 line(im,points,col,width)
def star(im,x,y,s,k=1):
 if k<.05:return
 a=np.linspace(0,2*pi,96)
 pts=np.array([x+s*k*np.cos(a)**3,y+1.32*s*k*np.sin(a)**3]).T
 cv.fillPoly(im,[np.int32(pts)],(65,231,255),cv.LINE_AA)
@lru_cache(32)
def pan():
 im=np.zeros((750,1000,4),np.uint8)
 def oval(x,y,w,h,c):cv.ellipse(im,(x,y),(w,h),0,0,360,c+(255,),-1,cv.LINE_AA)
 for size,c in [(109,(25,23,25)),(96,(56,57,59)),(89,(40,39,38))]:
  cv.line(im,(478,375),(922,375),c+(255,),size,cv.LINE_AA)
 cv.line(im,(585,343),(916,343),(103,105,113,255),6,cv.LINE_AA)
 cv.circle(im,(922,375),20,(0,0,0,0),-1,cv.LINE_AA)
 for radius,c in [(302,(29,21,21)),(293,(143,137,125)),(288,(64,61,59)),(274,(22,20,23)),(253,(49,43,37))]:oval(319,375,radius,radius,c)
 for i in [341,409]:oval(560,i,13,13,(194,191,183))
 yy,xx=np.mgrid[:750,:1000]
 rng=np.random.default_rng(124);m=(xx-319)**2+(yy-375)**2<253**2
 im[m,:3]=np.clip(im[m,:3].astype(float)+rng.normal(size=(m.sum(),1))*10,0,255)
 t=np.linspace(0,pi*2,250);d=182+13*np.sin(4*t+.1)+9*np.cos(6*t)+11*np.cos(3*t+.2)
 for dy,c in [(9,(48,119,181,255)),(0,(217,246,255,255))]:
  pts=np.int32(np.array([305+np.cos(t)*d,375+np.sin(t)*d*1.07+dy]).T)
  cv.fillPoly(im,[pts],c,cv.LINE_AA)
 oval(312,380,84,83,(55,150,255))
 for r in range(81,0,-1):oval(int(302+.1*r),int(353+.26*r),r,r,(6,224-int(.56*r),255))
 oval(267,337,19,11,(183,252,255));oval(288,323,6,5,(205,255,255))
 return im
@lru_cache(32)
def grad(top,bottom):
 return np.repeat(np.linspace(top,bottom,H,dtype=np.uint8)[:,None,:],W,axis=1)
def stamp(im,text,y=1410):
 size=min(61,round(895/len(text)))
 center(im,label(text,size,'#FFFFFF',740,4,'#14161F',3),W/2,y)
def cut(im,src,mat,x0,y0,s,stroke=0,feather=False):
 w,h=round(W*s),round(H*s)
 rgb1=cv.resize(src,(w,h),interpolation=cv.INTER_AREA if s<.8 else cv.INTER_LINEAR)
 ma=cv.resize(mat,(w,h),interpolation=cv.INTER_LINEAR)
 if feather:
  yy=np.arange(h);ma=(ma*np.clip((h-yy[:,None])/(h*.22),0,1)).astype(np.uint8)
 if stroke:
  ext=cv.dilate(ma,cv.getStructuringElement(cv.MORPH_ELLIPSE,(stroke*2+1,stroke*2+1)))
  b=np.full((h,w,4),250,np.uint8);b[:,:,3]=ext
  paste(im,b,x0,y0)
 paste(im,np.dstack([rgb1,ma]),x0,y0)
@lru_cache(18)
def puppet(pose,mouth,blink):
 path=Path(__file__).resolve().parents[1]/'art'/'actor'/f'{pose}-{mouth}-{blink}.webp'
 return cv.imdecode(np.fromfile(path,np.uint8),cv.IMREAD_UNCHANGED)
def bgr(value):
 return tuple(bytes.fromhex(value[1:])[::-1])
def backdrop(pic,color):
 top=bgr(color)
 lower=tuple(round(v*.60+92)for v in top)
 return mix(fill(pic),grad(top,lower),.79)
def decode(opts,shape):
 with subprocess.Popen(['ffmpeg','-v','error','-nostdin','-threads','3',*opts,'-an','-f','rawvideo','pipe:1'],stdout=subprocess.PIPE) as proc:
  try:
   length=math.prod(shape)
   while buf:=proc.stdout.read(length):
    if len(buf)!=length:raise ValueError('视频帧损坏')
    yield np.frombuffer(buf,np.uint8).reshape(shape)
   if proc.wait():raise ValueError('素材解码失败')
  finally:
   if proc.poll() is None:proc.kill()
def selected(intervals):
 return "select='"+'+'.join(f'between(n,{a},{b-1})'for a,b in intervals)+"',setpts=N/(30*TB)"
def screen(layer):
 a=layer['asset'];x,y,w,h=a['crop']
 dec=decode(['-ss',str(a['start']),'-i',a['file'],'-t',str(a['seconds']),'-vf',f'fps=30,format=bgr24,crop={w}:{h}:{x}:{y}','-pix_fmt','bgr24'],(h,w,3))
 try:
  for pic in dec:yield pic
 finally:dec.close()
def evidence(im,pic,l,n):
 meta=l['asset'];h,w=pic.shape[:2]
 tx,ty,tw,th=meta['time_box']
 age=n-l['start'];span=l['end']-l['start']
 # Keep the replay control. Protect thumbnails, nearby window titles and suggestions.
 safe=cv.resize(cv.GaussianBlur(cv.resize(pic,(21,16)),(5,5),1.4),(w,h))
 row,rh=meta['row'],meta['row_height']
 upper=min(ty-2*th,row+round(rh*2.8))
 # Expose only the verified time or numeric summary.
 if meta['match']=='window_only':
  safe[ty-4:ty+th+4,tx:tx+tw]=pic[ty-4:ty+th+4,tx:tx+tw]
  msg='窗口时间';detail='仅为窗口记录'
 else:
  msg='搜索「'+meta['term']+'」';detail='实际检索界面'
  # Show only the verified portion of the summary, never the contact column.
  right=min(w,round(w*.244))
  safe[row-3:row+rh+4,:right]=pic[row-3:row+rh+4,:right]
 z=q(age,.27*span,.69*span)
 x0,y0=(tx+tw*.5,ty+th*.5) if meta['match']=='window_only' else (.116*w,row+rh*.5)
 ratio=W/w*(1+(1.18 if meta['match']=='window_only' else 2.10)*z)
 mat=np.float32([[ratio,0,W*.5-ratio*(w*.5*(1-z)+x0*z)],[0,ratio,267-ratio*(h*.44*(1-z)+y0*z)]])
 view=cv.warpAffine(safe,mat,(W,534),flags=cv.INTER_CUBIC,borderMode=cv.BORDER_REPLICATE)
 paste(im,view,0,280)
 center(im,label(msg,min(110,830//len(msg)),job['plan']['palette']['paper'],900),540,154)
 if z>.95:
  u=q(age,.65*span,.86*span)
  line(im,[(98,642),(round(98+880*u),630)],bgr(job['plan']['palette']['accent']),10)
 if meta['match']=='window_only':center(im,label(detail,42,'#FFFFFF',650,2),540,751)
def perform(src,mask,active,n,feed):
 palette=job['plan']['palette'];accent=palette['accent'];dark=palette['ground'];im=src.copy()
 isdual=any(l['kind']=='screen'for l in active)
 for l in active:
  kind=l['kind'];age=n-l['start'];length=l['end']-l['start'];t=age/30
  u=rise(age,0,min(length*.38,10))
  if kind=='camera':
   r=q(n,l['start'],l['peak']) if n<l['peak'] else 1-q(n,l['peak'],l['end'])
   im=crop(im,1+r*l['gain'],l['x'],l['y'])
  elif kind=='screen':
   im=backdrop(src,dark)
   if feed.get('owner') is not l:
    if 'dec' in feed:feed['dec'].close()
    feed.update(owner=l,dec=screen(l),pic=None)
   feed['pic']=next(feed['dec'],feed.get('pic'))
   if feed['pic'] is None:raise ValueError('录屏没有有效帧')
   evidence(im,feed['pic'],l,n)
  elif kind=='presenter' and l.get('layout')=='opening':
   if l['cutout']:
    im=backdrop(src,dark)
    hh,ww=mask.shape
    yy,xx=np.ogrid[:hh,:ww]
    ma=(mask*np.clip((yy-.012*hh-.20*hh*(xx/ww-.5)**2)/6,0,1)).astype('uint8')
    cut(im,src,ma,0,206+27*u,1)
  elif kind=='presenter':
   if l['cutout']:
    h,w=mask.shape;yy,xx=np.ogrid[:h,:w]
    alpha=cv.convertScaleAbs(np.maximum(mask,38)-38,alpha=1.17)
    keep=np.clip((yy-h*.012-.22*h*(xx/w-.5)**2)/5,0,1)
    keep*=np.where(yy>h*.56,np.clip((xx-w*.16+(yy-h*.65)*.46)/4,0,1),1)
    cut(im,src,(alpha*keep).astype('uint8'),386,1022+88*(1-u),.659,7)
   else:
    paste(im,src[70:1020],0,1010)
   center(im,label('录屏示例',38,'#FFFFFF',650,2),169,1134)
  elif kind=='actor':
   if l.get('accent_only'):
    import accent_render
    pic=accent_render.sprite(l,n)
    alpha=np.zeros((208,208),np.uint8)
    cv.circle(alpha,(104,104),102,255,-1,lineType=cv.LINE_AA)
    center(im,np.dstack([pic,alpha]),158,1195,.97,0,min(1,(age+1)/5,(length-age)/5))
    continue
   if l['full']:
    if l['pose']!='story':im=backdrop(src,accent)
    bear_stage.draw(im,l,n,voice[n])
   else:
    canvas=np.zeros((1620,1080,3),np.uint8)
    bear_stage.draw(canvas,l,n,voice[n],False)
    alpha=cv.inRange(canvas,(1,1,1),(255,255,255))
    alpha[1470:]=(alpha[1470:]*np.linspace(1,0,150)[:,None]).astype(np.uint8)
    char=np.dstack([canvas[325:],alpha[325:]])
    cb=l.get('callback',False)
    scale=.394 if cb else .425
    center(im,char,214-470*(1-u),1594 if cb else 1100,scale,0)
    if l.get('role'):center(im,label(l['role'],47,'#fffdf4',760,3),208,783,1,0,u)
   if not isdual:center(im,label('情景演示',32,'#FFFFFF',650,2),914,139)
  elif kind=='prop':
   center(im,pan(),1350-430*rise(age,length*.21,length*.5),1170+34*sin(t*6),.44,179-140*rise(age,length*.21,length*.5))
  elif kind=='title':
   text=l['text'];slot=l['slot']
   if slot=='hero' and any(x.get('layout')=='opening' and x.get('cutout') for x in active):
    size=min(294,897//len(text))
    center(im,label(text,size,palette['paper'],900,6,'#142039',14),540,247,1,4)
    star(im,941,452,40,q(age,9,17))
   elif slot=='top':
    size=min(285,897//len(text))
    center(im,label(text,size,palette['paper'],900,6,dark,12),540,301,1,4)
   elif slot in ('side','hero'):
    size=min(109,456//len(text))
    center(im,label(text,size,accent,900,5,'#191B25',4),300,1205,1,3)
   else:
    size=min(113,672//len(text))
    center(im,label(text,size,palette['paper'],890,5,'#211B19',4),540,211,1,2)
    line(im,[(int(540-size*len(text)*.42),291),(int(540+size*len(text)*.42),274)],bgr(accent),8)
  elif kind=='caption':
   stamp(im,l['text'],917 if isdual else 1438)
 return im
def run(cfg):
 global voice,job
 job=cfg;plan=cfg['plan'];frames=plan['frames'];sel=selected(cfg['intervals']);w=cfg['width']
 raw=decode(['-i',cfg['path'],'-vf',f'fps=30,{sel},scale=1080:1920:force_original_aspect_ratio=increase:force_divisible_by=2,crop=1080:1920,setsar=1,'+cfg['chain']+',scale=in_color_matrix=bt709,format=bgr24','-pix_fmt','bgr24'],(H,W,3))
 mat=decode(['-i',cfg['mask'],'-vf',sel+',alphaextract,format=gray','-pix_fmt','gray'],(960,540)) if cfg['mask'] else None
 phones=[];feed={};voice=[(0.,0.,0.)]*frames
 if any(l['kind']=='actor' and l['speaks'] for l in plan['layers']):
  pcm=np.frombuffer(subprocess.check_output(['ffmpeg','-v','error','-nostdin','-i',cfg['path'],'-vn','-ac','1','-ar','12000','-f','f32le','-']),np.float32)
  wav=np.concatenate([pcm[a*400:b*400]for a,b in cfg['intervals']])
  import mandarin_sync
  voice,phones=mandarin_sync.track(wav,frames,plan['speech_clock'],plan['script'])
  raw=mandarin_sync.refine_video(raw,voice,phones,plan['layers'],cfg['intervals'])
  for actor in plan['layers']:
   if actor['kind']=='actor':
    triggers={'deny':'没不别','send':'发给','lose':'没忘丢删','find':'找搜查','seek':'搜检查','scroll':'刷翻滑打发'}
    accents=[s for s in phones if s['char'] and s['char'] in triggers.get(actor['action'],'') and actor['start']<=s['start_ms']*.03<actor['end']]
    if actor['action']=='send':accents.sort(key=lambda s:s['char']!='发')
    if accents:actor['beat']=round(accents[0]['start_ms']*.03)
  Path('beats.json').write_text(json.dumps([a['beat'] for a in plan['layers'] if a['kind']=='actor']),'utf8')
 try:
  with subprocess.Popen(cfg['cmd'],stdin=subprocess.PIPE)as proc:
   for n in range(frames):
    pic=next(raw,None);mask=next(mat,None) if mat else None
    if pic is None or mat and mask is None:raise ValueError('素材或透明层不足，请复核时长')
    active=[l for l in plan['layers']if l['start']<=n<l['end']]
    out=perform(pic,mask,active,n,feed)
    if w!=W:out=cv.resize(out,(w,w*16//9),interpolation=cv.INTER_AREA)
    proc.stdin.write(out.tobytes())
   proc.stdin.close()
   if proc.wait():raise ValueError('合成编码失败')
   if phones:
    Path('phones.json').write_text(json.dumps(phones,ensure_ascii=False),'utf8')
    Path('mouth.json').write_text(json.dumps(voice),'utf8')
 finally:
  for dec in [raw,mat,feed.get('dec')]:
   if dec:dec.close()
if __name__=='__main__':run(json.loads(Path(sys.argv[1]).read_text('utf8')))
