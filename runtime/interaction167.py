"""Evidence candidates, never an assertion of physical input or business success."""
import re, subprocess as sp
import auto164 as qa
RULES=dict(search='找不到|忘记.{0,5}在哪|找到|搜一下|搜一搜|查找|搜索|检索|查询|搜个|关键词',submit='发送|提交|发给',open='打开|点开|双击|进入',switch='切换|切到|换成',export='导出|另存|保存|下载',edit='编辑|改成|调整|滑动|拖动|修改|输入|粘贴|添加|导入|上传',play='回放|播放|暂停|预览',select='选择|点击|勾选|选中|点一下')
def asks(s):
 return [k for k,v in RULES.items() if re.search(v,s)]
def inspect(path,meta):
 import numpy as np,cv2 as cv
 qa.vision()
 w=min(1200,meta['w']);h=round(meta['h']*w/meta['w'])
 if h>1300:w=round(w*1300/h);h=1300
 if min(w,h)<24:return []
 fps=4
 proc=sp.Popen(['ffmpeg','-v','error','-threads','2','-i',str(path),'-t','90','-vf',f'fps={fps},scale={w}:{h}','-an','-pix_fmt','bgr24','-f','rawvideo','-'],stdout=sp.PIPE)
 frames=[];keys=[];last=None
 try:
  while True:
   raw=proc.stdout.read(w*h*3)
   if not raw:break
   im=np.frombuffer(raw,np.uint8).reshape(h,w,3)
   g=cv.cvtColor(cv.resize(im,(240,136),interpolation=cv.INTER_AREA),cv.COLOR_BGR2GRAY)
   n=len(frames);frames.append(g)
   if last is None or n-keys[-1][0]>=fps*2 or np.mean(cv.absdiff(g,last)>24)>.0015 and n-keys[-1][0]>=2:
    keys.append((n,im));last=g
  if len(frames)>1 and keys[-1][0]!=n:keys.append((n,im))
 finally:
  proc.stdout.close()
  if proc.wait():raise ValueError('录屏无法解码')
 rows=[]
 for i in range(0,len(keys),20):rows.extend(qa.ocr([img for _,img in keys[i:i+20]]))
 def words(block):
  return {qa.clean(v['text']) for v in block if len(qa.clean(v['text']))>=2}
 changes=[];out=[]
 for i in range(1,len(frames)):
  d=cv.absdiff(frames[i],frames[i-1])
  if (d>24).mean()>.001:changes.append(i)
 groups=[]
 for t in changes:
  if not groups or t-groups[-1][-1]>3 or t-groups[-1][0]>=fps*4:groups.append([])
  groups[-1].append(t)
 for group in groups:
  a,b=group[0],group[-1]
  left=max(i for i,(t,_) in enumerate(keys) if t<a)
  right=next((i for i,(t,_) in enumerate(keys) if t>=b+1),len(keys)-1)
  before,after=words(rows[left]),words(rows[right])
  added=sorted(after-before);lost=sorted(before-after)
  context=' '.join(sorted(before|after))
  if any(qa.risk(' '.join(v['text'] for v in row)) for row in rows[left:right+1]) or qa.waiting(''.join(after)) or qa.failed(''.join(after)):continue
  delta=cv.absdiff(frames[keys[left][0]],frames[keys[right][0]])
  y,x=np.where(delta>28)
  if len(x)<35:continue
  if not added and not lost and len(group)<2:continue
  evidence=''.join(added)
  tags=asks(evidence)
  if re.search('搜索结果|找到.*项|检索结果|匹配项',evidence):tags.append('search')
  if before and after and (added or lost):tags+=['switch','open']
  if len(group)>=2 and len(x)<.25*delta.size:tags+=['edit','select']
  out.append(dict(sample=[max(0,(a-3)/fps),round(min(meta['duration']-.02,(b+5)/fps),3)],change=a/fps,
   roi=[round(float(v),3) for v in (x.min()/240,y.min()/136,(x.max()+1)/240,(y.max()+1)/136)],
   kinds=sorted(set(tags)),added=added[:14],removed=lost[:10],context=context[:320],changes=len(group),state='candidate' if added else 'visual_only'))
 return out
def choose(s,index):
 hits=[]
 for k,meta in index['screens'].items():
  for e in meta.get('events',[]):
   common=set(asks(s))&set(e['kinds'])
   if not common or not e['added']:continue
   overlap=qa.grams(s)&qa.grams(''.join(e['added']))
   if not overlap and not ('search' in common and '搜索结果' in ''.join(e['added'])):continue
   hits.append((len(overlap)+int('search' in common),k,e))
 hits.sort(key=lambda z:-z[0])
 if not hits:return dict(status='need_capture',next='展示起始状态、真实操作和稳定结果')
 if len(hits)>1 and hits[0][0]==hits[1][0]:return dict(status='review')
 _,k,e=hits[0]
 return dict(status='candidate',source=k,sample=e['sample'])
def gaps(index):
 out=[]
 for k,v in index['takes'].items():
  for i,(_,_,s) in enumerate(v['lines']):
   import history168
   if history168.wanted(''.join(t[2] for t in v['lines'])) and ('search' in asks(s) or history168.wanted(s)):
    sources=[key for key,m in index['screens'].items() if m.get('history')]
    out.append(dict(line=f'{k}.{i+1}',speech=s,intent=['ocr_history'],status='candidate' if len(sources)==1 else 'review' if sources else 'need_capture',sources=sources))
   elif asks(s):
    query=''.join(t[2] for t in v['lines'][max(i-1,0):i+2])
    out.append(dict(line=f'{k}.{i+1}',speech=s,intent=asks(s),**choose(query,index)))
 return out

