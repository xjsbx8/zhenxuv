"""Local read-only Windrecorder search and isolated capture of the live results pane."""
from pathlib import Path
import json,re,sys,time,uuid,subprocess as sp,datetime as dt
import render_book as book,media_color as mc
def wanted(s):
 return bool(re.search('捕风|windrecorder|历史检索|历史回溯|屏幕记录|之前.{0,25}(文件|文档).{0,20}(忘记|找不到)|ocr|欧西亚|欧西啊',s,re.I))
def request(base,a):
 import live_media as lm
 if sys.platform!='win32':
  raise ValueError('缺镜：没有兼容的历史画面源，未搜索本地文件')
 if a.get('approved') is not True:raise ValueError('需要授权本次本地历史检索及补录')
 path=Path(a.get('history_root','')).resolve()
 if not (path/'windrecorder/query_service.py').is_file():raise ValueError('核对已安装的 Windrecorder 路径')
 job=a.get('job','')
 if not re.fullmatch('[a-f0-9]{32}',job):raise ValueError('需要本次 scan job')
 idx=book.read(base/job/'index.json')
 if not any(wanted(''.join(x[2] for x in t['lines'])) for t in idx['takes'].values()):raise ValueError('口播未发现历史检索意图')
 folder=base.parent/'Captures';folder.mkdir(exist_ok=True)
 p=folder/(uuid.uuid4().hex+'.mp4')
 res=sp.run([lm.ai_python(),'-B',__file__,path,p],capture_output=True,stdin=sp.DEVNULL,timeout=65)
 if res.returncode:raise ValueError('历史补录未通过 '+res.stderr.decode('utf8','replace')[-280:])
 return json.loads(res.stdout)
def proof(path):
 p=Path(path);side=p.with_suffix('.history.json')
 if p.parent.resolve()!=Path(__file__).resolve().parents[1]/'Projects'/'Captures' or not book.valid(side):return None
 row=book.read(side)
 return row if row.get('digest')==mc.sha256(p) and row.get('type')=='screen_ocr' else None
def discover(root):
 import auto164 as qa
 qa.vision()
 script=Path.home()/'.agents/skills/windrecorder-memory/scripts/query.py'
 def query(*args):
  return json.loads(sp.check_output([sys.executable,'-B',script,'--root',root,*args],timeout=10))['result']
 info=query('status')
 dates=['--start',info['earliest'][:10],'--end',str(dt.date.fromisoformat(info['latest'][:10])+dt.timedelta(days=1))]
 for row in query('search',*dates,'--query','文档 WINWORD','--limit','30')['records']:
  if row['source_type']!='screen_ocr' or 'winword.exe' not in row['win_title'].lower():continue
  stem=Path(row['videofile_name']).stem
  if not re.fullmatch(r'[\d_-]+',stem):continue
  video=next((root/'userdata/videos').rglob(stem+'*.mp4'),None)
  if not video:continue
  data=sp.check_output(['ffmpeg','-v','error','-ss',str(row['video_offset_seconds']),'-i',video,'-frames:v','1','-vcodec','png','-f','image2pipe','-'],timeout=10)
  if not data:continue
  im=qa.cv.imdecode(qa.np.frombuffer(data,qa.np.uint8),1)
  H,W=im.shape[:2]
  for line in qa.ocr([im])[0]:
   label=qa.clean(line['text'])
   if not re.search(r'doc|d$',label) or qa.risk(label) or re.search('学号|姓名|密码|合同|电话|身份证|简历',label):continue
   words=re.findall('[一-鿿]{4,}',label)
   if not words:continue
   token=words[-1][-5:]
   if token not in qa.clean(row['ocr_text']) or token in qa.clean(row['win_title']):continue
   x,y,w,h=[int(line[k]*u) for k,u in zip('xywh',[W,H,W,H])]
   tile=im[max(0,y-4):y+h+4,max(0,x-6):min(W,x+w+94)]
   if tile.size==0:continue
   return token,row,tile,lambda:query('search',*dates,'--query',token,'--limit','100')
 raise ValueError('无可核对的 Word 文档历史，保留人物')
def capture(root,p):
 if sys.platform!='win32':
  raise ValueError('缺镜：没有兼容的历史画面源，未搜索本地文件')
 import tkinter as tk,ctypes
 from PIL import Image,ImageTk
 import auto164 as qa
 word,row,tile,search=discover(root)
 ctypes.windll.user32.SetProcessDPIAware()
 app=tk.Tk();app.title('zhenxuv-'+p.stem);app.geometry('1120x396+60+60');app.resizable(False,False)
 canvas=tk.Canvas(app,width=1120,height=396,bg='#101820',highlightthickness=0);canvas.pack()
 def text(x,y,s,size,color='#f5f8fa'):
  return canvas.create_text(x,y,text=s,anchor='w',fill=color,font=('Microsoft YaHei UI',-size))
 text(42,45,'捕风记录仪   /   OCR 历史检索',30)
 text(824,45,'帧序   ·   本地只读',24,'#9cb5cb')
 canvas.create_rectangle(42,89,1078,165,fill='#1e303e',outline='#345565')
 text(64,126,'搜索',29,'#7fe1c1')
 entry=tk.Entry(app,bg='#1e303e',fg='white',font=('Microsoft YaHei UI',-34),relief='flat',insertbackground='white')
 canvas.create_window(172,126,window=entry,anchor='w',width=870)
 status=text(44,224,'在历史屏幕文字中查找',30,'#9cb5cb')
 def paint(sec):
  end=time.monotonic()+sec
  while time.monotonic()<end:app.update();time.sleep(.016)
 paint(.35)
 cmd=['ffmpeg','-nostdin','-v','error','-f','gdigrab','-framerate','24','-draw_mouse','0','-i','title='+app.title(),'-an','-vf','scale=1120:396:out_color_matrix=bt709:out_range=tv,format=yuv420p','-color_range','tv','-colorspace','bt709','-color_trc','bt709','-color_primaries','bt709','-preset','ultrafast','-crf','12','-c:v','libx264','-t','6','-n',p]
 proc=sp.Popen(cmd,stdout=sp.DEVNULL,stderr=sp.PIPE)
 try:
  paint(.86)
  for c in word:entry.insert('end',c);paint(.125)
  canvas.itemconfigure(status,text='正在检索本机历史…');app.update()
  result=search()
  if not any(r['record_id']==row['record_id'] and word in qa.clean(r['ocr_text']) for r in result['records']):raise ValueError('历史记录未匹配')
  canvas.itemconfigure(status,text=row['recorded_at']+'     ·     Word     /     历史画面',fill='#7fe1c1')
  pic=Image.fromarray(tile[:,:,::-1]);pic.thumbnail((1000,98))
  scale=min(1000/pic.width,98/pic.height)
  photo=ImageTk.PhotoImage(pic.resize((round(pic.width*scale),round(pic.height*scale)),Image.Resampling.LANCZOS))
  canvas.create_image(44,312,image=photo,anchor='w')
  paint(4.8);proc.wait(timeout=6)
  if proc.returncode:raise ValueError(proc.stderr.read()[-180:])
 finally:
  if proc.poll() is None:proc.kill();proc.wait()
  app.destroy()
 cap=qa.cv.VideoCapture(str(p));frames=[]
 for x in (.35,3.2,5.2):
  cap.set(0,x*1000);ok,im=cap.read()
  if not ok:raise ValueError('录制缺帧')
  frames.append(im)
 cap.release()
 raw=[''.join(qa.clean(v['text']) for v in block) for block in qa.ocr(frames)]
 if word in raw[0] or any(word not in t or re.sub('[^0-9]','',row['recorded_at']) not in re.sub('[^0-9]','',t) for t in raw[1:]):raise ValueError('录制内容未核实')
 result=dict(type='screen_ocr',query=word,record_id=row['record_id'],time=row['recorded_at'],offset=row['video_offset_seconds'],digest=mc.sha256(p))
 book.store(p.with_suffix('.history.json'),result)
 return dict(status='recorded',file=str(p),**result)
if __name__=='__main__':print(json.dumps(capture(Path(sys.argv[1]),Path(sys.argv[2]))))


def bind(plan,index,files,protected):
 import interaction167 as ui
 out=[]
 for shot in plan['shots']:
  caps=shot['captions']
  if not wanted(''.join(t[1] for t in caps)):continue
  times=[t for t,s in caps if 'search' in ui.asks(s) or wanted(s)]
  if not times:continue
  start=times[0];end=shot['span'][1]
  hits=[(k,m) for k,m in index['screens'].items() if m.get('history') and proof(files[k])==m['history']]
  for v in shot['views']:
   if v['span'][1]>start and not any(k==v['source'] for k,m in hits):raise ValueError('OCR 历史段缺少来源证据，禁止替用文件搜索')
  if len(hits)!=1 or protected or end-start<2 or any(v['span'][1]>start for v in shot['views']):
   out.append(dict(status='review',take=shot['take']));continue
  k,m=hits[0]
  shot['views'].append(dict(source=k,span=[start,end],sample=[0,m['duration']-.05],rect=[0,0,m['w'],m['h']],seen='真实 OCR 历史检索和文档记录',cut=shot['cut'],history168=True))
  out.append(dict(status='matched',source=k,record_id=m['history']['record_id']))
 return out

