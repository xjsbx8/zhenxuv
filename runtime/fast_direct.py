"""ID-only host contract for the production lane."""
from pathlib import Path
import schedule16,review163,auto164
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
  from concurrent.futures import ThreadPoolExecutor
  started=time.monotonic()
  paths=[str(env.media(v)) for v in files]
  if len(set(paths))!=len(files):raise ValueError('重复素材路径')
  split=len(params['speakers'])
  groups={'takes':{},'screens':{}}
  for i,path in enumerate(paths):
   groups['takes' if i<split else 'screens'][f'A{i+1:02d}']=path
  book.store(root/'inputs.json',groups)
  with ThreadPoolExecutor(1) as pool:
   index_task=pool.submit(schedule16.supervised,root,'index',[lm.ai_python(),'-B',Path(__file__).with_name('fast_index.py'),root],timeout=1800)
   env.call('frame_open',dict(files=files,fresh=True,show=False))
   p=env.STORE
   intro=attach(p,skill)
   actual={k:str(lm.verified(m)) for k,m in p.pool.items()}
   if actual!={**groups['takes'],**groups['screens']}:raise ValueError('素材顺序已变更')
   opened=time.monotonic()-started
   progress(1,3,'并行转写与录屏索引')
   r=index_task.result()
  if r.returncode:raise ValueError(r.stderr.decode('utf8','replace')[-450:])
  data=book.read(root/'index.json')
  for role in groups:
   if data[role].keys()!=groups[role].keys() or any(data[role][k]['digest']!=p.pool[k]['sha256'] for k in groups[role]):raise ValueError('并行索引期间素材发生变化')
  capture=None
  if params.get('auto_history') is True and params.get('approved') is True and any(g.get('intent')==['ocr_history'] and g['status']=='need_capture' for g in data.get('gaps',[])):
   import history168
   if len(files)>=36 or len(data['pages'])>=13:raise ValueError('不足以容纳补录，请减少本批素材')
   progress(2,3,'授权范围内补录 OCR 检索')
   checkpoint=root/'recorded1610.json'
   saved=book.read(checkpoint) if book.valid(checkpoint) else {}
   if saved and history168.proof(saved['file']):
    source=saved['file']
   else:
    if (root/'capture-started').exists():raise ValueError('补录曾中断，避免重复检索。核实后用 fresh 新建任务')
    (root/'capture-started').touch(exist_ok=False)
    saved=history168.request(root.parent,dict(job=root.name,approved=True,history_root=params['history_root']))
    source=saved['file']
    if not history168.proof(source):raise ValueError('补录校验失败')
    book.store(checkpoint,saved)
   key=p.add([source])[0]
   if key in groups['screens'] or key in groups['takes']:raise ValueError('补录编号冲突')
   groups['screens'][key]=str(lm.verified(p.pool[key]))
   book.store(root/'inputs.json',groups)
   extra=schedule16.supervised(root,'supplement',[lm.ai_python(),'-B',Path(__file__).with_name('fast_index.py'),root,key],timeout=180)
   if extra.returncode:raise ValueError('补录索引失败，原任务可恢复')
   data=book.read(root/'index.json')
   if data['screens'][key]['digest']!=p.pool[key]['sha256'] or not data['screens'][key].get('history'):raise ValueError('补录来源发生变化')
   capture=dict(source=key,status='verified')
  lines,dupes=outline(data)
  pages=data['pages']
  pics=[root/'takes.jpg']+[root/f'{k}-{i}.jpg' for k,i in pages]
  if len(pics)>14:raise ValueError('请将此次录屏拆为两批以减少宿主上下文')
  excerpts=[(x['id'],x.get('heading',''),x['text'][:112]) for x in intro['excerpts'][:4]]
  result=dict(lane='15',status='indexed',timings=dict(open=round(opened,3),index=data['seconds'],parallel=round(time.monotonic()-started,3)),project=p.key,skill=excerpts,gaps=data.get('gaps',[]),events={k:[dict(id=f'{k}.e{i}',**{a:b for a,b in e.items() if a not in ('context','removed','labels','transfer')}) for i,e in enumerate(v.get('events',[])[:16],1)] for k,v in data['screens'].items()},action_check=data.get('action_check'),actions={k:v['actions'] for k,v in data['screens'].items() if v.get('actions')},speech={k:{x:v['speech'][x] for x in ('differences','restarts','echoes')} for k,v in data['takes'].items() if 'speech' in v},lines=lines,similar=dupes,pages=pages,seconds=data['seconds'],hits=sum(v['hit'] for v in data['stats'].values()),next='若 action_check 为 need_capture，核对是否需要补录，提示图不能代替操作。转换拖动由引擎自动匹配，无需指定该句 views。同稿一至两条用 speech_auto=true 和 order 自动复核重说、漏字并拼接。不要手工 trim，views 绑定原句。先核对图片。口播每条从1数，录屏编号按pages顺序。direct 传 job、skill_path、citations、rationale、approved=true、brief_json 字符串。order 是口播编号数组，fix 为句号到校对文字，views 每项为 [口播编号.句号,录屏编号.图号,观察,千分比xywh]。可选 trim={口播编号:[首句,末句]}，keep 为必留句号数组，phrases={口播编号:选段校对分行数组}。每条 views 可加第5项对象，until 同源末句，end 同录屏结束图号，tight=true 用于短动作，part=[0,1] 为句内占比，box 为取景内千分比框，gap=[左,右] 折叠中间空白，before 同录屏原图号作对比。无证据保留真人。卡片不会自动脱敏，避开隐私区域。')
  # Keep the same evidence, omit repeated ASR strings and irrelevant instructions.
  import decisions175
  result['decision']=decisions175.propose(result,data)
  if __import__('os').getenv('FRAME_TOOL_PROFILE')=='flash':
   for gap in result['gaps']:gap.pop('speech',None)
   if not groups['screens'] or all(v.get('history') for v in data['screens'].values()):
    result['next']='核对图、lines 和 Skill。direct 传 job、skill_path、approved=true、citations、rationale、brief_json。用 order 编号数组，fix 按句号校字，不猜时间。历史回溯缺证据时按授权补录，已核验历史由引擎匹配。'
  if capture:
   result['capture']=capture
   result['next']='已核实历史补录，核对证据、口播和 Skill 后直接 direct，保留自主选镜，不手填历史入点。需 job、skill_path、approved=true、citations、rationale、brief_json。'
  if __import__('sys').platform=='darwin':
   result['next']=result['next'].replace('历史回溯缺证据时按授权补录，已核验历史由引擎匹配。','缺历史画面请提供录屏。')
  if params.get('history_unavailable'):
   result['capture']=dict(status='unavailable',reason='当前平台无捕风历史源，未搜索或录制')
   result['next']+=' 缺证据时保留真人或请用户提供录屏。'
  result['next']+=' 核对 decision 后可用 brief 对象代替 brief_json，picks=[[候选ID,核实所见]]。' 
  result['timings']['wall']=round(time.monotonic()-started,3)
  return result,[f.read_bytes() for f in pics]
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
 for k,path in groups['takes'].items():data['takes'][k]['audio_probe']=path
 plan=fast_plan.compile_plan(data,json.loads(params['brief_json']),params['rationale'])
 for k in groups['takes']:data['takes'][k].pop('audio_probe',None)
 book.store(root/'index.json',data)
 links=[]
 if params.get('correction_job'):
  rules=review163.history(root.parent,params['correction_job'],mc.sha256(params['skill_path']))
  if params['history_key']!=book.key(rules):raise ValueError('历史记录已变化')
  progress(1,4,'比对历史画面与当前口播')
  bound=review163.invoke(root,'bind',rules=rules,plan=plan,files=groups['screens'])
  plan,links=bound['plan'],bound['links']
 progress(1,4,'跨素材取证和全分镜预检')
 qa=auto164.run(root,'prepare',plan=plan,files=groups['screens'],protected=bool(links))
 plan=qa['plan']
 book.store(root/'plan.json',plan)
 progress(1,3,'预读录屏并合成 1080p，逐帧检测')
 teach_bridge.run(root,op='production',plan=plan,font=lm.font_info()['path'],limit=limit,library=True,chains=chains,music=music,**groups)
 progress(2,3,'核实成片和审片图')
 r=book.read(root/'report.json')
 dest=root/'口播精剪.mp4'
 if not dest.is_file() or r.get('file')!=str(dest) or r['seconds']>limit+.001:raise ValueError('成片校验失败')
 book.store(root/'source15.json',dict(scan=parent.name,font_digest=mc.sha256(lm.font_info()['path']),chains=chains))
 for f in (dest,root/'report.json',root/'check.jpg',root/'voice.f32',root/'sound.raw',root/'job.json'):book.seal(f)
 if (root/'music.f32').exists():book.seal(root/'music.f32')
 progress(3,4,'全片解码与画中画内容复核')
 inspection=auto164.run(root,'audit',files=groups['screens'])
 if inspection['blocked']:raise ValueError('成片检查拦截，核对帧 '+str(inspection['blocked'][:10]))
 audit=[]
 if links:
  audit=review163.invoke(root,'audit',links=links,files=groups['screens'])['results']
  book.store(root/'active163.json',dict(links=links))
 import decisions175
 return dict(decision_review=decisions175.report(plan,data),actions=qa.get('actions'),speech_review=plan.get('speech_review'),auto_review=inspection,corrections=[row for row in qa['decisions'] if row['issue']],semantic_review=audit,lane='15',status='review',project=p.key,file=str(dest),seconds=r['seconds'],frames=r['frames'],scheduler=r.get('scheduler'),render_check=round(r['render_check'],2),worker=round(time.monotonic()-start,2),report=str(root/'report.json'),next='局部返修用 patch，编号按 report 中各镜头 captions、views 分别顺序累加，从 1 开始。请检查审片图与原声。检查 auto_review 和 corrections，抽检不能替代最终语义和隐私复审。'),[(root/'check.jpg').read_bytes()]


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
 progress(1,3,'重排音画时钟并复用独立视频段')
 book.store(root/'repair.json',dict(parent=parent.name,patch=params['patch'],font=font,chains=info['chains'],library=True,**groups))
 r=sp.run([lm.ai_python(),'-B',Path(__file__).with_name('splice15.py'),root],capture_output=True,timeout=1500)
 if r.returncode:raise ValueError(r.stderr.decode('utf8','replace')[-440:])
 progress(2,3,'核对时间戳、音轨与保留片段')
 report=book.read(root/'report.json')
 book.store(root/'source15.json',info)
 dest=root/'口播精剪.mp4'
 for f in (dest,root/'check.jpg'):book.seal(f)
 progress(3,4,'全片解码与画中画内容复核')
 inspection=auto164.run(root,'audit',files=groups['screens'])
 if inspection['blocked']:raise ValueError('成片检查拦截，核对帧 '+str(inspection['blocked'][:10]))
 audit=[]
 if (parent/'active163.json').exists():
  links=review163.checked(parent,'active163.json')['links']
  audit=review163.invoke(root,'audit',links=links,files=groups['screens'])['results']
  book.store(root/'active163.json',dict(links=links))
 return dict(auto_review=inspection,semantic_review=audit,subtitles=str(root/'result.srt') if (root/'result.srt').exists() else None,lane='15',status='review',project=prior['project'],file=str(dest),seconds=report['seconds'],frames=report['frames'],worker=round(time.monotonic()-start,3),incremental=report['incremental'],report=str(root/'report.json'),next='核对改动和接缝。继续返修请使用当前 job。'),[(root/'check.jpg').read_bytes()]

