"""Screen evidence for drag-to-convert. No per-project times or coordinates."""
import re,subprocess as sp
import numpy as np,cv2 as cv
import auto164
FMT=set('png jpg jpeg gif pdf webp svg mp3 wav mp4 docx txt xlsx bmp ico heic avif m4a zip tiff'.split())
def drag(s):return bool(re.search('拖动|拖入|拖放|一拖|拖进|拖到|拖拽|拖出|拖过',s))
def tokens(rows):
 return [(auto164.clean(r['text']),r['x']+r['w']/2,r['y']+r['h']/2) for r in rows]
def fmt(rows):return {s for s,x,y in rows if s in FMT}
def fit(x,y,w,h,W,H):
 x=max(0,int(x));y=max(0,int(y))
 return [x,y,min(W-x,int(w)),min(H-y,int(h))]
def check(frames,words,j,word,fps):
 label,cx,cy=word
 target=label[2:]
 if target not in FMT:return
 H,W=frames[j].shape[:2]
 center=np.array([cx*W,cy*H])
 def near(i):
  return [(s,x,y) for s,x,y in words[i] if np.linalg.norm([x*W-center[0],y*H-center[1]])<min(H,W)*.4]
 before=[i for i in range(max(0,j-4*fps),j) if len(fmt(near(i)))>=3 and any('取消' in s or '拖到' in s for s,x,y in near(i))]
 if not before:return
 start=before[0]; prev=before[-1]
 points=[(x*W,y*H) for s,x,y in near(prev) if s in FMT]
 radius=1.035*np.median(np.linalg.norm(np.array(points)-center,axis=1))*1.42
 if radius<50:return
 hits=[]
 for s,x,y in near(prev):
  if s!=target:continue
  x=int(x*W);y=int(y*H);d=int(radius*.15)
  def sat(i):return cv.cvtColor(frames[i][max(0,y-d):y+d,max(0,x-d):x+d],cv.COLOR_BGR2HSV)[:,:,1].mean()
  if sat(j)-sat(prev)>25:hits.append([x,y])
 if not hits:return
 # Require the source file to persist across the interaction, plus a new target.
 end=None
 for t in range(j+1,min(len(words),j+fps*4)):
  if len(fmt(words[t]))>=3:continue
  if not any(s.endswith(target) and np.linalg.norm([x*W-center[0],y*H-center[1]])<2*radius for s,x,y in words[t]):continue
  for k in range(start-1,max(-1,start-3*fps),-1):
   if any(s.endswith(target) and np.linalg.norm([x*W-center[0],y*H-center[1]])<2*radius for s,x,y in words[k]) or len(fmt(words[k]))>=3:continue
   files=[(s,x,y) for s,x,y in words[k] if any(s.endswith(f) and len(s)>len(f) for f in FMT-{target}) and any(s==z and abs(x-u)+abs(y-v)<.06 for z,u,v in words[t])]
   files=[f for f in files if np.linalg.norm([f[1]*W-center[0],f[2]*H-center[1]])<2.5*radius]
   if files:end=t;break
  if end:break
 if not end:return
 _,fx,fy=min(files,key=lambda f:np.linalg.norm([f[1]*W-center[0],f[2]*H-center[1]]))
 x,y=center
 l=min(x-radius,fx*W-radius*.42);top=min(y-radius,fy*H-radius*.74)
 rect=fit(l,top,x+radius-l,y+radius-top,W,H)
 left=max(0,k-fps);right=min(len(words)-1,end+fps)
 # Before the popup, demand real motion on the source-to-menu path.
 X,Y,w,h=rect
 def roi(i):return frames[i][Y:Y+h,X:X+w]
 movement=[]
 for i in range(left+1,start):
  if len(fmt(words[i]))>=3:continue
  delta=cv.absdiff(roi(i),roi(i-1)).max(2)
  yy,xx=np.where(delta>30)
  if len(xx)>radius**2*.015:movement.append([i,float(xx.mean()),float(yy.mean())])
 if len(movement)<2 or np.linalg.norm(center-[fx*W,fy*H])<radius*.22:return
 crops=[roi(i) for i in (left,prev,j,end,right)]
 for im,rows in zip(crops,auto164.ocr(crops)):
  raw=' '.join(r['text'] for r in rows)
  if auto164.risk(raw) or auto164.waiting(raw) or auto164.failed(raw):return
 return dict(target=target.upper(),rect=rect,drag=left/fps,menu=start/fps,select=j/fps,result=end/fps,hold=right/fps,motion=len(movement))

def detect(path,meta):
 auto164.vision()
 fps=4;W=meta['w'];H=meta['h'];w=max(1,round(W*min(1,1200/max(W,H))));h=max(1,round(H*w/W))
 # Sliding evidence buffer, process OCR only around a potential coloured selection.
 pipe=sp.Popen(['ffmpeg','-v','error','-threads','2','-i',str(path),'-an','-vf',f'fps={fps},scale={w}:{h}','-pix_fmt','bgr24','-f','rawvideo','-'],stdout=sp.PIPE)
 buf=[];base=0;found=[];pending=False
 def inspect():
  if len(buf)<5:return
  words=[tokens(b) for b in auto164.ocr(buf)]
  for j,block in enumerate(words):
   for word in block:
    if not word[0].startswith('松开'):continue
    if any(abs(z['select']-(base+j)/fps)<1.5 for z in found):continue
    v=check(buf,words,j,word,fps)
    if v:
     for key in ('drag','menu','select','result','hold'):v[key]+=(base+.5)/fps
     v['rect']=[round(a*b/c) for a,b,c in zip(v['rect'],[W,H]*2,[w,h]*2)]
     found.append(v)
 try:
  while True:
   raw=pipe.stdout.read(w*h*3)
   if not raw:break
   im=np.frombuffer(raw,np.uint8).reshape(h,w,3)
   buf.append(im)
   if len(buf)==fps*12:
    inspect();buf=buf[-fps*7:];base+=fps*5
  inspect()
 finally:
  pipe.stdout.close()
  if pipe.wait():raise ValueError('录屏解码失败')
 return found

def needs(text):
 return drag(text) and bool(re.search('格式|转换|转码|[pP][dD][fF]',text))

def coverage(index):
 return {k:v['actions'] for k,v in index['screens'].items() if v.get('actions')}

def bind(plan,index,protected):
 import techniques
 actions=coverage(index)
 report=[]
 used=set()
 for shot in plan['shots']:
  caps=shot['captions']
  for i,(t,s) in enumerate(caps):
   if not drag(s):continue
   context=''.join(c[1] for c in caps[max(0,i-2):i+3])
   if not needs(context):continue
   until=i+1
   if until<len(caps) and re.search('好了|完成|成功|生成|转好|转换好',caps[until][1]):until+=1
   mid=caps[i+1][0] if i+1<len(caps) else shot['span'][1]
   end=caps[until][0] if until<len(caps) else shot['span'][1]
   requested={f for f in FMT if re.search('(?:转为|转成|选择|选中|转|到|为) *'+f+r'(?![a-z])',context.lower())}
   options=[(k,v) for k,vs in actions.items() for v in vs if (k,v['select']) not in used and (not requested or v['target'].lower() in requested)]
   collision=[v for v in shot['views'] if v['span'][0]<end and v['span'][1]>t]
   entry=dict(take=shot['take'],speech=s,span=[t,end])
   report.append(entry)
   if protected or any(v['span'][0]<t-.01 or v['span'][1]>end+.01 or v.get('mode','card')!='card' or v.get('box') for v in collision):
    entry.update(status='protected');continue
   if len(options)!=1 or mid-t<1.2 or (mid<end and end-mid<.55):
    entry.update(status='review' if options else 'need_capture',next='需核实唯一匹配，保留真人' if options else '缺完整操作。补录原文件、拖动、菜单高亮、松手和同名结果。')
    if not options:
     for v in collision:shot['views'].remove(v)
    continue
   k,v=options[0]
   rect=v['rect'];split=min(v['result']-.15,v['select']+.55)
   if mid==end:mid=t+(end-t)*.72
   if split-v['drag']>3*(mid-t) or v['hold']-split>3*(end-mid):
    entry.update(status='review',next='动作过长，需核对节奏');continue
   for old in collision:shot['views'].remove(old)
   for lo,hi,a,b,why in [(t,mid,v['drag'],split,'拖动文件，弹出菜单并选中 '),(mid,end,split,v['hold'],'松开后出现转换结果 ')]:
    shot['views'].append(dict(source=k,span=[lo,hi],sample=[a,b],rect=rect,seen=why+v['target'],cut=next(j for j,x in enumerate(techniques.seed()) if x['name']=='动作跟焦'),action166=True))
   shot['views'].sort(key=lambda x:x['span'][0])
   entry.update(status='matched',source=k,evidence=v)
   used.add((k,v['select']))
 return report
