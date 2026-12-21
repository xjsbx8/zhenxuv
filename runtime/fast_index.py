"""Content-addressed source observations. Decisions and private Skill data stay outside the cache."""
import cv2 as cv,numpy as np,subprocess as sp, json,time,os,re,hashlib,tempfile
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import render_book as book,media_color as mc
cv.setNumThreads(1)
def probe(p):
 raw=json.loads(sp.check_output(['ffprobe','-v','error','-select_streams','v:0','-show_entries','stream=width,height:format=duration','-of','json',p]))
 v=raw['streams'][0];dur=float(raw['format']['duration'])
 if not .4<=dur<=900:raise ValueError('请提供 0.4 到 900 秒素材')
 return dict(w=v['width'],h=v['height'],duration=dur)

def picture(f,im):
 f.write_bytes(cv.imencode('.jpg',im,[1,90])[1]);book.seal(f)
def load(f):
 return cv.imdecode(np.frombuffer(f.read_bytes(),np.uint8),1)
def montage(images,n):
 rows=list(images)
 while len(rows)%n:rows.append(np.zeros_like(rows[0]))
 return np.vstack([np.hstack(rows[i:i+n]) for i in range(0,len(rows),n)])
def numbered(im,key):
 tile=cv.copyMakeBorder(im,21,0,0,0,cv.BORDER_CONSTANT,value=(19,20,25))
 cv.putText(tile,key,(4,16),0,.53,(133,235,230),1,cv.LINE_AA)
 return tile
def observe_screen(p,root,info):
 # Half-second samples even in long takes. Preserve endpoints and small changes.
 w=288;h=round(w*info['h']/info['w']/2)*2
 if not 80<=h<=560:raise ValueError('不支持该录屏比例')
 raw=sp.check_output(['ffmpeg','-v','error','-threads','3','-i',p,'-an','-vf',f'fps=2,scale={w}:{h}:flags=fast_bilinear','-pix_fmt','bgr24','-f','rawvideo','-'])
 frames=np.frombuffer(raw,'u1').reshape(-1,h,w,3)
 delta=[0.];motion=[0.]
 for a,b in zip(frames,frames[1:]):
  diff=cv.cvtColor(cv.absdiff(a,b),cv.COLOR_BGR2GRAY)
  delta.append(float(diff.mean()))
  motion.append(float(cv.resize(diff,(14,10),interpolation=cv.INTER_AREA).max()))
 scores=np.array(delta)+np.array(motion)*.09
 ids={0,len(frames)-1}
 for i in np.argsort(-scores):
  if len(ids)>=26 or scores[i]<1.1:break
  if i-1 not in ids and i+1 not in ids:ids.add(int(i))
 for i in np.argsort(-scores):
  if len(ids)>=30 or scores[i]<1.4:break
  ids.add(int(i))
 # Short gestures near the start and the stable side of large transitions
 for i in range(0,min(41,len(frames)),2):ids.add(i)
 for i in np.argsort(-scores)[:12]:
  if scores[i]>5:ids.add(min(len(frames)-1,int(i)+3))
 ids=sorted(ids)
 info['windows']=[dict(t=round(min(info['duration']-.04,.25+i*.5),3),delta=round(delta[i],2),change=round(motion[i],2)) for i in ids]
 info['page_count']=(len(ids)+19)//20
 for j in range(0,len(ids),20):
  picture(root/f'sheet{j//20}.jpg',montage([numbered(frames[ix],str(k+1)) for k,ix in enumerate(ids[j:j+20],j)],4))
 return info
def stabilize(groups,speech):
 # Keep original audio bounds. Only share a caption clock for continuous lines in a long pause.
 import speech165
 for i in range(1,len(groups)):
  left,right=groups[i-1],groups[i]
  if abs(left[1]-right[0])>.001:continue
  at=right[0]
  for a,b in speech['gaps']:
   if b-a<.40 or not a<=at<=b:continue
   # A second independent decode must confirm the opening word inside the same gap.
   marks=[w[0] for w in speech['words'] if a<=w[0]<=b and w[3]>=.5 and speech165.norm(right[2]).startswith(speech165.norm(w[2]))]
   if len(marks)!=1:continue
   t=round(a+.15,3)
   if max(abs(t-at),abs(t-marks[0]))>.24 or min(t-left[0],right[1]-t)<.4:continue
   left[1]=right[0]=t
   break
def observe_voice(p,root,info):
 from auto_asr import _get_model
 import teach
 audio=np.frombuffer(sp.check_output(['ffmpeg','-v','error','-i',p,'-vn','-ac','1','-ar','16000','-f','f32le','-']),'<f4')
 power=np.sqrt(np.mean(audio[:len(audio)//320*320].reshape(-1,320)**2,axis=1))
 active=np.flatnonzero(power>np.clip(np.percentile(power,88)*.075,.002,.016))
 if len(active)<5:raise ValueError('口播音量不足')
 breaks=np.flatnonzero(np.diff(active)>30)
 cuts=[0]+[int((active[i]+active[i+1])*160) for i in breaks]+[len(audio)]
 groups=[]
 for left,right in zip(cuts,cuts[1:]):
  if right-left<6000:continue
  segs,_=speech_model().transcribe(audio[left:right].copy(),language='zh',beam_size=2,word_timestamps=True,condition_on_previous_text=False)
  for seg in segs:
   unit=[]
   for w in seg.words:
    word=teach.simplified(w.word).strip()
    if not word:continue
    x=left/16000+w.start;y=left/16000+w.end
    gap=x-unit[-1][1] if unit else 0
    if not unit or gap>=.32 or (gap>=.16 and len(unit[-1][2])>=7) or len(unit[-1][2])+len(word)>17 or re.search('[。！？]$',unit[-1][2]):
     unit.append([x,y,word])
    else:
     unit[-1][1]=y;unit[-1][2]+=word
   groups.extend(unit)
 for i,g in enumerate(groups):
  if i and g[0]-groups[i-1][1]>.04:continue
  if i and any(abs(g[0]-v/16000)<.04 for v in cuts[1:-1]):
   near=active[active*.02>=g[0]]
   if near.size:g[0]=min(g[1]-.1,float(near[0])*.02)
 if not groups:raise ValueError('未识别到口播 '+Path(p).name)
 for i,g in enumerate(groups):
  g[0]=round(g[0],3);g[1]=round(min(info['duration'],max(g[0]+.04,g[1])),3)
 for i,g in enumerate(groups):
  if i and any(abs(g[0]-v/16000)<.4 for v in cuts[1:-1]):
   near=active[active*.02>=g[0]]
   if near.size:g[0]=max(g[0],min(g[1]-.1,round(float(near[0])*.02,3)))
 import speech165
 info['speech']=speech165.inspect(audio,speech_model(),teach.simplified,groups)
 stabilize(groups,info['speech'])
 info['lines']=groups
 b=sp.check_output(['ffmpeg','-v','error','-ss',str(min(1,info['duration']/3)),'-threads','2','-i',p,'-frames:v','1','-vf','scale=128:228:force_original_aspect_ratio=decrease,pad=128:228:(ow-iw)/2:(oh-ih)/2','-pix_fmt','bgr24','-f','rawvideo','-'])
 picture(root/'sheet0.jpg',np.frombuffer(b,'u1').reshape(228,128,3))
 info['page_count']=1
 return info

import schedule16,threading
_init=threading.Lock()
def speech_model():
 import auto_asr
 with _init:
  auto_asr._parallel=schedule16.lanes()
  return auto_asr._get_model('small')
def cached(base,p,role):
 import flash
 digest=mc.sha256(p)
 base.mkdir(exist_ok=True,parents=True)
 for _ in range(3600):
  with flash.lock(base/(role+digest+'.lock')) as locked:
   if locked:return build_cached(base,p,role,digest)
  time.sleep(.25)
 raise ValueError('同一素材索引超时')
def build_cached(base,p,role,digest):
 t=time.monotonic()
 versions=[mc.sha256(Path(__file__)),cv.__version__,role,digest]
 if role=='takes':
  from importlib.metadata import version
  versions+=[mc.sha256(Path(__file__).with_name('speech165.py')),version('faster-whisper'),mc.sha256(Path(__file__).with_name('auto_asr.py')),mc.sha256(Path(__file__).with_name('teach.py'))]
  models=Path.home()/'.cache/huggingface/hub/models--Systran--faster-whisper-small/snapshots'
  versions.append(sorted((f.parent.name,f.stat().st_mtime_ns) for f in models.glob('*/model.bin')))
 root=base/book.key(versions);root.mkdir(exist_ok=True,parents=True)
 f=root/'info.json';data=book.read(f) if book.valid(f) else {}
 hit=bool(data and all(book.valid(root/f'sheet{i}.jpg') for i in range(data['page_count'])))
 if not hit:
  data=(observe_voice if role=='takes' else observe_screen)(p,root,probe(p))
  data['digest']=digest
  book.store(f,data)
 return data,root,hit,round(time.monotonic()-t,3)
def run(cfg,out):
 t=time.monotonic()
 base=Path(__file__).resolve().parents[1]/'MediaIntelligence'/'fast15'
 jobs={};data=dict(takes={},screens={});stats={};faces=[];pages=[]
 with ThreadPoolExecutor(schedule16.lanes()) as speech,ThreadPoolExecutor(2) as video:
  for role,executor in [('takes',speech),('screens',video)]:
   for k,p in cfg[role].items():jobs[role,k]=executor.submit(cached,base,p,role)
  for (role,k),future in jobs.items():
   row,root,hit,elapsed=future.result()
   data[role][k]=row;stats[k]=dict(hit=hit,seconds=elapsed)
   if role=='takes':faces.append(numbered(load(root/'sheet0.jpg'),k))
   else:
    for i in range(row['page_count']):
     pages.append([k,i]);target=out/f'{k}-{i}.jpg'
     target.write_bytes((root/f'sheet{i}.jpg').read_bytes());book.seal(target)
 import action166
 text=''.join(line[2] for v in data['takes'].values() for line in v['lines'])
 if action166.needs(text):
  def inspect(k):
   meta=data['screens'][k]
   if meta['duration']>90 or meta['duration']<1.5:return []
   f=base/(book.key([meta['digest'],mc.sha256(Path(action166.__file__)),mc.sha256(Path(auto164.__file__))])+'.json')
   if book.valid(f) and 'actions' in book.read(f):return book.read(f)['actions']
   actions=action166.detect(cfg['screens'][k],meta)
   book.store(f,dict(actions=actions))
   return actions
  import auto164
  with ThreadPoolExecutor(2) as pool:
   for k,actions in zip(data['screens'],pool.map(inspect,data['screens'])):data['screens'][k]['actions']=actions
  data['action_check']='found' if action166.coverage(data) else 'need_capture'
 import interaction167 as ui
 def events(k):
  meta=data['screens'][k]
  cache=base/(book.key(['ui167',meta['digest'],mc.sha256(Path(ui.__file__)),mc.sha256(Path(ui.qa.__file__))])+'.json')
  if book.valid(cache):return book.read(cache)['events']
  found=ui.inspect(cfg['screens'][k],meta)
  book.store(cache,dict(events=found));return found
 with ThreadPoolExecutor(2) as pool:
  for k,events1 in zip(data['screens'],pool.map(events,data['screens'])):data['screens'][k]['events']=events1
 import history168
 for k,m in data['screens'].items():
  proof=history168.proof(cfg['screens'][k])
  if proof:m['history']=proof
 data['gaps']=ui.gaps(data)
 picture(out/'takes.jpg',montage(faces,min(6,len(faces))))
 data.update(lanes=schedule16.lanes(),stats=stats,pages=pages,seconds=round(time.monotonic()-t,2))
 book.store(out/'index.json',data)
def supplement(cfg,out,key):
 import history168,interaction167
 if not book.valid(out/'index.json'):raise ValueError('缺少已校验主索引')
 data=book.read(out/'index.json')
 path=cfg['screens'][key]
 proof=history168.proof(path)
 if not proof or key in data['screens'] or key in data['takes']:raise ValueError('补录来源错误')
 item,folder,hit,elapsed=cached(Path(__file__).resolve().parents[1]/'MediaIntelligence'/'fast15',path,'screens')
 if item['digest']!=proof['digest']:raise ValueError('录屏有变化')
 item['history']=proof
 data['screens'][key]=item
 for i in range(item['page_count']):
  f=out/f'{key}-{i}.jpg'
  f.write_bytes((folder/f'sheet{i}.jpg').read_bytes());book.seal(f)
  data['pages'].append([key,i])
 data['stats'][key]=dict(hit=hit,seconds=elapsed)
 data['gaps']=interaction167.gaps(data)
 book.store(out/'index.json',data)
if __name__=='__main__':
 import sys
 root=Path(sys.argv[1])
 if len(sys.argv)==3:supplement(book.read(root/'inputs.json'),root,sys.argv[2])
 else:run(book.read(root/'inputs.json'),root)

