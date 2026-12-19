"""ID-only host contract for the production lane."""
from pathlib import Path
import json,time,subprocess as sp,re,difflib
import render_book as book,media_color as mc,live_media as lm,director_access as access
def attach(p,path):
 return access.manage(p,dict(action='upload',skill_path=path,query='情绪分镜 口播 画面感'))
def outline(data):
 lines={};dupes={};known={}
 for k,v in data['takes'].items():
  lines[k]=[s[2] for s in v['lines']]
  raw=''.join(lines[k])
  for other,txt in known.items():
   if difflib.SequenceMatcher(None,txt,raw).ratio()>.65:dupes[k]=other;break
  known[k]=raw
 return lines,dupes
def task(env,params,root,progress):
 if params['action']=='patch':return patch(env,params,root,progress)
 skill=params['skill_path']
 if params['action']=='scan':
  files=params['speakers']+params.get('screens',[])
  if not 1<=len(params['speakers'])<=24 or len(files)>36 or len(set(files))!=len(files):raise ValueError('检查口播或重复素材')
  progress(0,3,'建立本机工程')
  env.call('frame_open',dict(files=files,fresh=True,show=False))
  p=env.STORE
  intro=attach(p,skill)
  ids=list(p.pool)
  if len(ids)!=len(files):raise ValueError('素材导入不完整')
  split=len(params['speakers'])
  groups={g:{k:str(lm.verified(p.pool[k])) for k in keys} for g,keys in [('takes',ids[:split]),('screens',ids[split:])]}
  if [Path(f).resolve() for f in files]!=[Path(v) for group in groups.values() for v in group.values()]:raise ValueError('素材顺序已变更')
  book.store(root/'inputs.json',groups)
  progress(1,3,'并行转写与录屏索引')
  r=sp.run([lm.ai_python(),'-B',Path(__file__).with_name('fast_index.py'),root],capture_output=True,timeout=1800)
  if r.returncode:raise ValueError(r.stderr.decode('utf8','replace')[-450:])
  data=book.read(root/'index.json')
  lines,dupes=outline(data)
  pages=data['pages']
  pics=[root/'takes.jpg']+[root/f'{k}-{i}.jpg' for k,i in pages]
  if len(pics)>14:raise ValueError('请将此次录屏拆为两批以减少宿主上下文')
  excerpts=[(x['id'],x.get('heading',''),x['text'][:112]) for x in intro['excerpts'][:4]]
  return dict(lane='15',status='indexed',project=p.key,skill=excerpts,lines=lines,similar=dupes,pages=pages,seconds=data['seconds'],hits=sum(v['hit'] for v in data['stats'].values()),next='先核对图片。口播每条从1数，录屏编号按pages顺序。direct 传 job、skill_path、citations、rationale、approved=true、brief_json 字符串。order 是口播编号数组，fix 为句号到校对文字，views 每项为 [口播编号.句号,录屏编号.图号,观察,千分比xywh]。可选 trim={口播编号:[首句,末句]}，keep 为必留句号数组，phrases={口播编号:选段校对分行数组}。每条 views 可加第5项对象，until 同源末句，end 同录屏结束图号，tight=true 用于短动作，part=[0,1] 为句内占比，box 为取景内千分比框，gap=[左,右] 折叠中间空白，before 同录屏原图号作对比。无证据保留真人。卡片不会自动脱敏，避开隐私区域。'),[f.read_bytes() for f in pics]
 return direct(env,params,root,progress)



def direct(env,params,root,progress):
 import fast_plan,teach_bridge
 start=time.monotonic()
 parent=root.parent/params['job']
 if not all(book.valid(parent/f) for f in ('request.json','result.json','inputs.json','index.json')):raise ValueError('扫描记录损坏，请重新 scan')
 prior=book.read(parent/'result.json')
 p=env.bind_project(prior['project'])
 intro=attach(p,params['skill_path'])
 access.manage(p,dict(action='activate',upload_id=intro['upload_id'],opening='preserve',citations=params['citations'],rationale=params['rationale']))
 limit=access.active_profile(p)['profile'].get('max_seconds',14400)
 groups=book.read(parent/'inputs.json')
 data=book.read(parent/'index.json')
 progress(0,3,'复核素材、Skill 和时间轴')
 for role,group in groups.items():
  for k,path in group.items():
   if Path(lm.verified(p.pool[k]))!=Path(path) or mc.sha256(Path(path))!=data[role][k]['digest']:raise ValueError('原片发生变化 '+k)
   c=p.pool[k]['color']
   if role=='screens' and (c.get('state')=='blocked' or c.get('route') in ('audio','tone_map')):raise ValueError('补充录屏须为 SDR')
 chains={k:mc.filter_for(p.pool[k]['color']) for k in groups['takes']}
 music=str(lm.media(params['music_path'],{'.wav','.mp3','.m4a'})) if params.get('music_path') else None
 plan=fast_plan.compile_plan(data,json.loads(params['brief_json']),params['rationale'])
 book.store(root/'index.json',data)
 book.store(root/'plan.json',plan)
 progress(1,3,'预读录屏并合成 1080p，逐帧检测')
 teach_bridge.run(root,op='production',plan=plan,font=lm.font_info()['path'],limit=limit,library=True,chains=chains,music=music,**groups)
 progress(2,3,'核实成片和审片图')
 r=book.read(root/'report.json')
 dest=root/'口播精剪.mp4'
 if not dest.is_file() or r.get('file')!=str(dest) or r['seconds']>limit+.001:raise ValueError('成片校验失败')
 book.store(root/'source15.json',dict(scan=parent.name,font_digest=mc.sha256(lm.font_info()['path']),chains=chains))
 for f in (dest,root/'report.json',root/'check.jpg'):book.seal(f)
 return dict(lane='15',status='review',project=p.key,file=str(dest),seconds=r['seconds'],frames=r['frames'],render_check=round(r['render_check'],2),worker=round(time.monotonic()-start,2),report=str(root/'report.json'),next='局部返修用 patch，编号按 report 中各镜头 captions、views 分别顺序累加，从 1 开始。请检查审片图与原声。自动检测仅覆盖技术指标，语义和隐私仍需复审。'),[(root/'check.jpg').read_bytes()]


def patch(env,params,root,progress):
 import flash,splice15
 start=time.monotonic()
 parent=root.parent/flash.clean_id(params['job'])
 progress(0,3,'检查原片版本和编导授权')
 for name in ('request.json','result.json','index.json','report.json','口播精剪.mp4'):
  if not book.valid(parent/name):raise ValueError('原任务损坏 '+name)
 req=book.read(parent/'request.json')
 prior=book.read(parent/'result.json')
 if req['skill']!=mc.sha256(params['skill_path']) or prior.get('lane')!='15' or prior['status']!='review':
  raise ValueError('请提供原 Skill 与成片任务')
 font=lm.font_info()['path']
 if book.valid(parent/'source15.json'):
  info=book.read(parent/'source15.json')
  if info['font_digest']!=mc.sha256(font):raise ValueError('字体发生变化，需要重新合成')
 else:
  if (parent/'source15.json').exists() or req['params']['action']!='direct' or req['version']==env.RENDER_REV:
   raise ValueError('缺少有效来源凭据')
  # Legacy M15.4 jobs carried a sealed report, scan and project, but no font digest.
  project=env.bind_project(prior['project'])
  legacy=book.read(parent/'job.json')
  if legacy.get('font')!=font or not legacy.get('library'):raise ValueError('旧工程字体或配方不兼容')
  chains={k:mc.filter_for(project.pool[k]['color']) for k in book.read(parent/'index.json')['takes']}
  if legacy.get('chains')!=chains:raise ValueError('原片色彩转换已改变')
  info=dict(scan=req['params']['job'],font_digest=mc.sha256(font),chains=chains)
 scan=root.parent/flash.clean_id(info['scan'])
 if not all(book.valid(scan/f) for f in ('request.json','inputs.json','index.json','result.json')) or book.read(scan/'request.json')['skill']!=req['skill'] or book.read(scan/'result.json')['project']!=prior['project']:
  raise ValueError('缺少可验证的扫描和授权')
 groups=book.read(scan/'inputs.json')
 if book.read(scan/'index.json')!=book.read(parent/'index.json'):raise ValueError('索引不一致')
 progress(1,3,'从原素材重绘受影响的关键帧区间并复制音轨')
 book.store(root/'repair.json',dict(parent=parent.name,patch=params['patch'],font=font,chains=info['chains'],library=True,**groups))
 r=sp.run([lm.ai_python(),'-B',Path(__file__).with_name('splice15.py'),root],capture_output=True,timeout=1500)
 if r.returncode:raise ValueError(r.stderr.decode('utf8','replace')[-440:])
 progress(2,3,'核对时间戳、音轨与保留片段')
 report=book.read(root/'report.json')
 book.store(root/'source15.json',info)
 dest=root/'口播精剪.mp4'
 for f in (dest,root/'check.jpg'):book.seal(f)
 return dict(lane='15',status='review',project=prior['project'],file=str(dest),seconds=report['seconds'],frames=report['frames'],worker=round(time.monotonic()-start,3),incremental=report['incremental'],report=str(root/'report.json'),next='核对改动和接缝。继续返修请使用当前 job。'),[(root/'check.jpg').read_bytes()]

