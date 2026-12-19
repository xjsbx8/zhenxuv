"""Observed edits and nearby speech evidence. Intent remains a host hypothesis."""
import numpy as np,cv2 as cv,json,subprocess as sp,re
from pathlib import Path
def scan(path,out):
 out=Path(out);out.mkdir(exist_ok=True,parents=True)
 fps=30
 buf=sp.check_output(['ffmpeg','-v','error','-i',path,'-vf','fps=30,scale=72:128','-an','-pix_fmt','bgr24','-f','rawvideo','-'])
 x=np.frombuffer(buf,'u1').reshape(-1,128,72,3)
 y=np.frombuffer(sp.check_output(['ffmpeg','-v','error','-i',path,'-vn','-ar','12000','-ac','1','-f','f32le','-']),'<f4')
 db=10*np.log10(np.mean(y[:len(y)//400*400].reshape(-1,400)**2,axis=1)+1e-9)
 delta=np.zeros(len(x));cover=delta.copy();center=delta.copy()
 for i in range(1,len(x)):
  diff=cv.cvtColor(cv.absdiff(x[i],x[i-1]),cv.COLOR_BGR2GRAY)
  delta[i]=diff.mean();cover[i]=(diff>26).mean();center[i]=diff[20:103,12:60].mean()
 events=[]
 for i in range(7,len(x)-8):
  if delta[i]<6 or delta[i]!=delta[i-3:i+4].max():continue
  flank=np.r_[delta[i-6:i-1],delta[i+2:i+7]]
  prominence=delta[i]/(1+np.median(flank))
  if prominence<1.85 or cover[i]<.065:continue
  still=cv.absdiff(x[i-3],x[i+4]).mean()
  if still<delta[i]*.45:continue
  if events and i-events[-1]['frame']<6:continue
  kind='整幅变化' if cover[i]>.49 else ('主体区变化' if center[i]>delta[i]*1.25 else '局部变化')
  events.append(dict(id=len(events),frame=i,t=round(i/fps,3),kind=kind,coverage=round(cover[i],3),contrast=round(prominence,2),before_motion=round(float(np.mean(delta[i-7:i])),2),after_motion=round(float(np.mean(delta[i+1:i+8])),2),audio_db_change=round(float(np.mean(db[i:i+6])-np.mean(db[i-6:i])),1) if len(db)>i+6 else None))
 # Compare both sides, not just the common background of the teacher.
 features=[]
 for e in events:
  i=e['frame']
  f=np.stack([cv.resize(cv.cvtColor(x[i+j][12:112,6:66],cv.COLOR_BGR2GRAY),(12,16),interpolation=cv.INTER_AREA) for j in (-5,6)]).astype('f')
  if features:
   dist=np.abs(np.array(features)-f).mean(axis=(2,3)).max(axis=1)
   dist[np.array([q['frame'] for q in events[:len(features)]])>i-60]=999
   k=int(dist.argmin())
   if dist[k]<16:e.update(replay_candidate=k,replay_error=round(float(dist[k]),2))
  features.append(f)
 for j in range(0,len(events),48):
  tiles=[]
  for e in events[j:j+48]:
   i=e['frame'];tile=np.vstack([np.zeros((18,216,3),'u1'),np.hstack(x[[i-5,i,i+6]])])
   cv.putText(tile,f"{e['id']}   {e['t']:.2f}s",(2,14),0,.45,(99,230,251),1,cv.LINE_AA)
   tiles.append(tile)
  while len(tiles)%6:tiles.append(tiles[0]*0)
  (out/f'cuts{j//48:02}.jpg').write_bytes(cv.imencode('.jpg',np.vstack([np.hstack(tiles[k:k+6]) for k in range(0,len(tiles),6)]),[1,92])[1])
 (out/'changes.json').write_text(json.dumps(events,ensure_ascii=False),'utf8')
 return events

def link(events,lines):
 from teach import simplified
 cues=[i for i,(_,_,s) in enumerate(lines) if re.search('这里|画面|镜头|转场|作用|注意|为什么|剪辑|字幕|剪掉|技法|效果|为了|观众|运镜|音效|放大|情绪|节奏|停顿|开头|目的',simplified(s))]
 for j,e in enumerate(events):
  t=e['t']
  nearby=[i for i,(a,b,_) in enumerate(lines) if a<=t+.45 and b>=t-.45]
  e['speech']=nearby
  e['explanation_candidates']=sorted([i for i in cues if t-5<=lines[i][0]<=t+13],key=lambda i:abs(lines[i][0]-t-1.4))[:3]
  e['gap']=round(t-(events[j-1]['t'] if j else 0),3)
  e['pause_distance']=round(min([abs(t-v) for a,b,_ in lines for v in (a,b)] or [999]),3)
 return events

def ledger(events,lines):
 for e in link(events,lines):
  e['state']='未判定'
  j=e.get('replay_candidate')
  if j is not None:
   e['state']='疑似复现'
   prev=events[j]
   e['explanation_candidates']=list(dict.fromkeys(e['explanation_candidates']+prev['explanation_candidates']))
   prev['explanation_candidates']=list(dict.fromkeys(prev['explanation_candidates']+e['explanation_candidates']))[:6]
 return events

def build(data,plan,limit=14400,library=False):
 import difflib
 from teach import simplified
 events=data.get('events',[]);speech=data.get('teacher',[])
 def pick(xs,i):
  if type(i)!=int or not 0<=i<len(xs):raise ValueError('证据编号越界')
  return xs[i]
 def text(v):
  if not isinstance(v,str) or not 4<=len(v.strip())<=240:raise ValueError('缺少具体观察、原因、撤掉的影响或适用条件')
  return v
 rules={}
 if library:
  import techniques
  if plan['rules']:raise ValueError('仅支持已核对的库规则')
  rules=dict(enumerate(techniques.seed()))
 for r in plan['rules']:
  e=pick(events,r['cut']);line=pick(speech,r['reason'])
  if abs(e['t']-line[0])>45:raise ValueError('讲解距离示范过远，请核对回放')
  if r['cut'] in rules:raise ValueError('重复的示范')
  rules[r['cut']]=dict(r,at=e['t'],spoken=line)
  for k in ('seen','why','without','avoid'):text(r[k])
 pos=0;used={};edits=[]
 for shot in plan['shots']:
  k=shot['take'];src=data['takes'][k]
  lo,hi=shot['span']
  if not 0<=lo<hi<=src['duration'] or hi-lo<.25:raise ValueError('片段范围错误')
  if any(lo<b and a<hi for a,b in used.setdefault(k,[])):raise ValueError('重复剪入原话')
  used[k].append((lo,hi))
  text(shot['trigger'])
  n=round((hi-lo)*30)
  if (pos+n)/30>limit:raise ValueError('超过 Skill 时长')
  rule=rules[shot['cut']]
  captions=shot['captions'];last=lo-.01
  for start,s in captions:
   if not last<start<hi or start<lo or not 1<=len(s)<=18 or '\n' in s:raise ValueError('检查字幕时间与长度')
   last=start
  raw=''.join(s for a,b,s in src['lines'] if b>lo and a<hi)
  if not captions or difflib.SequenceMatcher(None,simplified(raw),simplified(''.join(s for _,s in captions))).ratio()<.28:raise ValueError('字幕偏离口播')
  stop=lo
  for v in shot.get('views',[]):
   a,b=v['span'];start,end=v['sample'];m=data['screens'][v['source']]
   if not stop<=a<b<=hi or not 0<=start<=end<=m['duration']:raise ValueError('检查录屏范围')
   if v.get('cut',shot['cut']) not in rules:raise ValueError('需引用已核对示范')
   text(v['seen'])
   for rect in [v['rect'],v.get('to',v['rect'])]:
    if len(rect)!=4 or any(type(q)!=int for q in rect):raise ValueError('像素坐标必须是四个整数')
    x,y,w,h=rect
    if not (0<=x<x+w<=m['w'] and 0<=y<y+h<=m['h'] and w>=60 and h>=60):raise ValueError('裁切超出画面')
   if 'to' in v and abs(v['rect'][2]/v['rect'][3]-v['to'][2]/v['to'][3])>.03:raise ValueError('运镜不能改变比例')
   if v.get('mode','card') not in ('card','full','wipe','desk'):raise ValueError('未知布局')
   if v.get('mode')=='wipe' and not 0<=v['before']<=m['duration']:raise ValueError('缺少前态')
   if v.get('mode')=='desk':
    left,right=v['gap']
    if not 60<=left<right<=v['rect'][2]-60 or 'to' in v:raise ValueError('请只去掉中间空白区域')
   if 'box' in v:
    x,y,w,h=v['box']
    if not (0<=x<x+w<=1 and 0<=y<y+h<=1):raise ValueError('轮廓超出画面')
   stop=b
  edits.append(dict(shot,at=pos,n=n,reference=rule))
  pos+=n
 if not edits:raise ValueError('需要选镜')
 return edits

def inspect(cfg,out):
 from teach import listen,board
 root=out/'teacher';root.mkdir(exist_ok=True)
 def meta(f):
  r=json.loads(sp.check_output(['ffprobe','-v','error','-select_streams','v:0','-show_entries','stream=width,height:format=duration','-of','json',f]))
  v=r['streams'][0]
  return dict(w=v['width'],h=v['height'],duration=float(r['format']['duration']))
 if meta(cfg['reference'])['duration']>900:raise ValueError('参考片最长15分钟')
 teacher=listen(cfg['reference'],root)
 data=dict(teacher=teacher,events=ledger(scan(cfg['reference'],root),teacher),takes={},screens={})
 for group in ('takes','screens'):
  for k,p in cfg[group].items():
   sub=out/k;sub.mkdir(exist_ok=True)
   info=meta(p);step=max(.4,info['duration']/60)
   board(p,sub,'src',step)
   info['step']=step
   if group=='takes':info['lines']=listen(p,sub)
   data[group][k]=info
 return data

