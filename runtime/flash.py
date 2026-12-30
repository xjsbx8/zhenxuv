"""Small host contract for stdio clients. Heavy work stays in a local Python worker."""
import base64,contextlib,json,os,re,subprocess,sys,time,hashlib
from pathlib import Path
import taste,editorial_arc
import commerce_skill as commerce
import kimi_flash, decisions175
import render_book as book
from media_color import write as _atomic_write, sha256

GUIDE=('用户一句话剪辑优先 frame_flow auto，本轮附件由宿主传递。指定快剪或历史补录用 scan → direct。电商创作 scan 传 user_request 自动选内置 Skill，后续省略 skill_path。其余任务 scan 传用户上传的 skill_path、speakers 和可选 screens。仅在用户明确授权本次捕风历史检索和补录时，scan 可同时传 auto_history=true、approved=true 和 history_root 安装目录。按缺镜自动取证，无需另外 history 或重扫。'
       'indexed 先看图、lines、gaps 与 Skill，再 direct 传 job、原 skill_path、approved=true、citations、rationale、brief_json。禁止猜测证据，缺画面保留真人。review 直接检查审片图、auto_review、corrections 并交付，不再渲染。'
       'running 只 wait 同一 job，勿新建、写脚本、开网页。历史改动用 correction_job，局部返修 patch。手动补录 record 须明确授权区域。兼容旧 prepare → finish，prepared 需先看图。')
if sys.platform=='darwin':
    GUIDE=GUIDE.split('仅在用户')[0]+'捕风历史源不可用，缺镜请使用已有录屏或经明确授权后 record。'+GUIDE[GUIDE.index('indexed 先看图'):]
def install(e):
    S,arr=e.S,e.array_of
    match=e.obj(dict(line=e.I,window=S,seen=S,before=S,after=S,subject=S,purpose=e.enum('action','context','detail','result'),
                     caption=S,heard_original=S),['line'])
    object20=e.obj(dict(id=S,source=S,digest=S,subject=S,aspect=S,role=S,quote=S,outcome=e.enum('success','failure','unknown'),seen=S,privacy=S,visible=e.B,occluded=e.B,
        rect=arr(e.N),chain20=S,origin=S,source_ms=e.I,label=S,context=S),['id','source','digest','subject','aspect','role','seen','privacy','visible'])
    proof=e.obj(dict(source=S,object_id=S,rect=arr(e.N),highlight=arr(e.N)),['source','object_id'])
    m18_shot=e.obj(dict(focus20=S,question20=S,action20=e.obj(dict(take=S,kind=S,source_ms=e.I),['take','kind','source_ms']),presentation=e.enum("auto","classic"),proof19=arr(proof),heading19=arr(S),take=S,first=e.I,last=e.I,demo=e.I,reason=e.I,seen=S,why=S,captions=arr(S),actions=arr(S),keyword=S,sub_keyword=S,group_keyword=S,emotion=S,anchor=S,intent=S,evidence_take=S,auto_direct=e.B,enable_sfx=e.B,easing=S,outline_style=e.enum('solid','glow','dashed'),layers_json=S,focus=e.enum('still','action','isolate','compose')),['take','first','last','demo','reason','seen','why','captions'])
    e.tool('flash','M20 先核对来源，预审将图片事实登记在 objects20，可选 quote 绑定唯一原话，由系统根据关系选画面，proof19 用 source 与 object_id 引用，跨镜过程按不同原话共用 chain20，严禁按导入顺序猜测。m18_preview 的 brief 可传 presentation=classic 回旧版，evidence 数组用 quote 唯一原话绑定 proof19，可选 heading19；三图按原图、过程、结果，先看图再绑定。m18_observe 可同时传入 screens 内的操作录屏与 JPG/PNG，录屏仅展示有证据的变化，须核对前中后帧。shots 可选 proof19 数组，每项 source 为 P01 等编号，rect 原图归一化 xywh，highlight 相对 rect，双图按顺序对比。heading19 为证据镜头的一至两行短标题。自动编导，m18_preview 省略 shots 即可，brief.corrections 可选校字，核准后 m18_perform 也省略 shots。手动模式支持自动跟手和分层。只交 intent、anchor、keyword 时自动编排，demonstrate 可用 evidence_take 关联同组无口播实拍，自动选择画面入点。reaction 保留原景，不加音效。M18 场景化多图层创作流：m18_observe(传 speakers、可选 reference、电商 user_request 或 skill_path) → m18_preview(传 job、shots 语义动作组合，免手算坐标生成局部关键帧与遮挡审美校验) → m18_perform(传 job、shots、approved=true 唯一正式渲染并生成 1.3.10 多图层独立工程)。专业剪辑用 editor + 成片 job，用户要求打开时 show=true，editor_diff 读取手工变更。'+decisions175.GUIDE+GUIDE+' 自定义编导返修和续接都要原附件。重测传 fresh=true。scan、direct、wait 默认最多等 24 秒。',dict(
        objects20=arr(object20),shots=arr(m18_shot),remember=e.B,brief={'type':'object','description':'直接提交分镜对象，和 brief_json 二选一。order 为口播ID数组，picks 为候选ID和事实对数组，views 为精细画面。'},correction_job=S,brief_json=S,patch_json=S,approved=e.B,music_path=S,auto_history=e.B,history_root=S,capture_window=S,capture_seconds=e.I,capture_rect=arr(e.I),show=e.B,action=e.enum('m18_observe','m18_preview','m18_perform','editor','editor_diff','history','record','scan','direct','patch','prepare','wait','finish','revise','status','resume'),job=S,speakers=arr(S),screens=arr(S),
        skill_path=S,reference=S,actor_mode=e.enum('auto','off'),quality=e.enum('final','preview'),
        matches=arr(match),citations=arr(S),rationale=S,preserve_opening=e.B,drop_lines=arr(e.I),
        style=taste.schema(e,taste.TUTORIAL),wait_seconds=e.I,fresh=e.B),['action'])

def active(client):
    profile=os.getenv('FRAME_TOOL_PROFILE','auto').strip().lower()
    return kimi_flash.enabled or profile=='flash' or (profile=='auto' and re.search('doubao|豆包',client,re.I) is not None)

def normalize(a):
    a=decisions175.normalize(a)
    # Only repair unambiguous serialization mistakes, never infer a match or permission.
    a=dict(a)
    for k in ('speakers','screens','citations','matches','drop_lines'):
        v=a.get(k)
        if isinstance(v,str) and v.strip().startswith('['):
            try:a[k]=json.loads(v)
            except ValueError:pass
    if type(a.get('matches')) is list:
        for row in a['matches']:
            if not isinstance(row,dict):continue
            for key in ('caption','window','seen','purpose','heard_original','before','after','subject'):
                if type(row.get(key)) is str:row[key]=row[key].strip()
            if str(row.get('line','')).isdigit() and type(row.get('line')) is str:row['line']=int(row['line'])
            if type(row.get('window')) is str:row['window']=row['window'].upper()
    return a

def receipt(job,status,**info):
    return dict(job=job,status=status,**info)

def read_result(root):
    f=root/'result.json'
    if not book.valid(f):raise ValueError('任务结果未完成或损坏，请核对状态')
    return book.read(f)

def clean_id(job):
    if not re.fullmatch('[0-9a-f]{32}',job):raise ValueError('请原样传回上一步的 job')
    return job

@contextlib.contextmanager
def lock(path):
    import host
    with path.open('a+b') as f:
        f.seek(0)
        try:host.lock_nb(f)
        except OSError:
            yield False
            return
        try:yield True
        finally:
            host.unlock(f)

# A polling reader and an atomic replacement can overlap on Windows.
# An unreadable status must never turn an existing request into a new job.
_STATE_BACKOFF = (0., .015, .035, .07, .14, .22)


def _read_state(root, *, allow_new=False):
    path=root/'state.json'
    for delay in _STATE_BACKOFF:
        if delay:time.sleep(delay)
        data=book.read(path)
        if data:
            if data.get('job')!=root.name or not data.get('status') or type(data.get('start')) not in (int,float):
                raise ValueError('任务状态与 job 不一致，请核对任务目录')
            return data
        if not root.exists():break
        if allow_new and not path.exists() and not (root/'request.json').exists():
            return {}
    if path.exists() or (root/'request.json').exists():
        raise ValueError('已有任务的状态暂不可读，请稍后用相同 job 查询，勿重复创建')
    raise ValueError('无此任务，请核对 job')


def write(path,data):
    for delay in _STATE_BACKOFF:
        if delay:time.sleep(delay)
        try:
            return _atomic_write(path,data)
        except PermissionError as exc:
            if delay==_STATE_BACKOFF[-1] or getattr(exc,'winerror',None) not in (5,32,33):
                raise


def state(root):
    data=_read_state(root)
    if data['status']=='running' and time.time()-data['start']>12:
        with lock(root/'worker.lock') as idle:
            if idle:
                data=_read_state(root)
                if data['status']=='running':data.update(status='interrupted',next='原任务异常结束，传原 Skill 和 job 调用 resume')
    return data

def wait(root,seconds):
    deadline=time.monotonic()+seconds
    while True:
        d=state(root)
        if d['status']!='running' or time.monotonic()>=deadline:break
        time.sleep(min(.2,max(0,deadline-time.monotonic())))
    d['elapsed']=round(d.get('end',time.time())-d['start'],2)
    if d['status']=='running':
        d['next']='调用 frame_flash(action="wait",job="'+root.name+'")，勿重开工程'
        return d
    if d['status']!='ready':return d
    payload=read_result(root)
    if payload.get('taste',{}).get('profile',taste.owner())!=taste.owner():raise ValueError('任务来自另一个偏好配置')
    if payload.get('lane') in ('15','18'):
        import tutorial
        if payload.get('lane')=='15' and payload.get('file') and not book.valid(root/'口播精剪.mp4'):raise ValueError('成片校验失败')
        pictures=[]
        for i in range(payload.pop('pictures')):
            f=root/(str(i)+'.jpg')
            if not book.valid(f):raise ValueError('图片已变化')
            pictures.append(f.read_bytes())
        return tutorial.message(dict(payload,job=root.name,elapsed=d['elapsed']),pictures)
    current=book.read(root.parent.parent/payload['project']/'session.json')
    if current.get('version')!=payload['revision']:
        return receipt(root.name,'stale',project=payload['project'],next='工程已有更新，请核对最新任务和版本')
    if payload.get('file'):
        out=root.parent.parent/payload['project']/current.get('video','')
        if not out.is_file() or str(out)!=payload['file'] or sha256(out)!=payload['output_sha']:
            return receipt(root.name,'stale',project=payload['project'],next='影片已变化，请核对工程重新渲染')
    images=[]
    for i in range(payload.pop('pictures')):
        f=root/(str(i)+'.jpg')
        if not book.valid(f):raise ValueError('证据图校验失败，不能继续编导')
        images.append(f.read_bytes())
    payload['job']=root.name
    payload['elapsed']=d['elapsed']
    payload.pop('token',None);payload.pop('output_sha',None)
    import tutorial
    return tutorial.message(payload,images)

def request(env,a,root):
    op=a['action']
    if not a.get('skill_path'):raise ValueError('请附用户上传并授权的编导 Skill 原文件')
    skill=Path(a['skill_path'])
    if not skill.is_absolute() or str(skill).startswith('\\\\') or not skill.is_file():raise ValueError('需要本机 Skill 文件')
    if op in ('m18_observe','m18_preview','m18_perform'):
        import flash18
        return flash18.validate_request(env,a,root)
    if op=='scan':
        if not a.get('speakers'):raise ValueError('需要口播素材')
        paths=[env.media(x) for x in a['speakers']+a.get('screens',[])]
        if set(a)-{'action','speakers','screens','skill_path','wait_seconds','fresh','auto_history','history_root','approved'}:raise ValueError('scan 参数无效')
        args=dict(action=op,speakers=a['speakers'],screens=a.get('screens',[]))
        if a.get('auto_history') is True and sys.platform=='darwin':
            args['history_unavailable']=True
        elif a.get('auto_history') is True:
            path=Path(a.get('history_root',''))
            if a.get('approved') is not True or not path.is_absolute() or str(path).startswith(chr(92)) or not (path/'windrecorder/query_service.py').is_file():
                raise ValueError('自动补录须明确授权并提供本机已信任的捕风安装目录')
            args.update(auto_history=True,approved=True,history_root=str(path.resolve()))
        return args,[(str(p),p.stat().st_size,p.stat().st_mtime_ns) for p in paths]
    if op=='patch':
        if set(a)-{'action','job','skill_path','approved','patch_json','wait_seconds'} or a.get('approved') is not True:
            raise ValueError('patch 只接受 job、原 Skill、approved=true、patch_json 和等待时间')
        parent=root/clean_id(a.get('job',''))
        prior=read_result(parent)
        if prior.get('lane')!='15' or prior['status']!='review':raise ValueError('使用 direct 或 patch 返回的 review 任务')
        patch=json.loads(a['patch_json'])
        if not isinstance(patch,dict) or not patch:raise ValueError('需要字幕或录屏变更')
        return dict(action=op,job=parent.name,patch=patch,approved=True),[sha256(parent/'result.json')]
    if op=='direct':
        parent=root/clean_id(a.get('job',''))
        prior=read_result(parent)
        if prior['status']!='indexed' or a.get('approved') is not True or not a.get('citations') or not a.get('rationale'):raise ValueError('先核对 scan 图片及 Skill')
        if set(a)-{'action','job','brief_json','citations','rationale','approved','music_path','skill_path','wait_seconds','correction_job'}:raise ValueError('direct 存在多余参数，详见 M15.4 文档')
        if not set(a['citations'])<={r[0] for r in prior['skill']}:raise ValueError('请使用本轮 scan 提供的 Skill 引用编号')
        if not a.get('brief_json'):raise ValueError('缺少编导 brief_json')
        args={k:a[k] for k in ('action','job','brief_json','citations','rationale','approved')}
        def unique(pairs):
            obj=dict(pairs)
            if len(obj)!=len(pairs):raise ValueError('brief_json 含重复字段')
            return obj
        raw=args['brief_json'].strip()
        fenced=re.fullmatch(r'```(?:json)?\s*(\{.*\})\s*```',raw,re.I|re.S)
        brief=json.loads(fenced.group(1) if fenced else raw,object_pairs_hook=unique)
        if not isinstance(brief,dict):raise ValueError('需要 JSON 对象')
        index=parent/'index.json'
        if not book.valid(index):raise ValueError('索引已损坏，请重新扫描')
        brief=decisions175.canonical(brief,prior,book.read(index))
        args['citations']=sorted(set(args['citations']))
        args['brief_json']=json.dumps(brief,ensure_ascii=False,sort_keys=True,allow_nan=False,separators=(',',':'))
        inputs=[]
        if a.get('correction_job'):
            import review163
            args['correction_job']=clean_id(a['correction_job'])
            args['history_key']=book.key(review163.history(root,args['correction_job'],sha256(skill)))
        if a.get('music_path'):
            f=env.media(a['music_path']);args['music_path']=str(f);inputs.append((str(f),f.stat().st_size,f.stat().st_mtime_ns))
        return args,inputs
    if op=='prepare':
        if not a.get('speakers') or not a.get('screens'):raise ValueError('按叙事顺序传口播 speakers 与录屏 screens')
        assets=[env.media(x) for x in a['speakers']+a['screens']]
        if a.get('reference'):assets.append(Path(a['reference']))
        sig=[(str(p),p.stat().st_size,p.stat().st_mtime_ns) for p in assets]
        params={k:a[k] for k in ('action','speakers','screens','reference','actor_mode','style') if k in a}
        return params,sig
    prior=read_result(root/clean_id(a.get('job','')))
    if op=='finish' and prior['status']!='prepared':raise ValueError('finish 使用 prepared 的 job')
    if op=='revise' and prior['status']!='review_required':raise ValueError('revise 使用最新审片版 job')
    params=dict(action=op,project=prior['project'],token=prior['token'])
    if op=='finish':
        if not a.get('matches') or not a.get('citations') or not a.get('rationale'):
            raise ValueError('finish 需要引用 Skill 编号、选镜理由和匹配')
        ids={x['id'] for x in prior['skill']}
        if not set(a['citations'])<=ids:raise ValueError('请引用返回的 Skill 编号 '+','.join(sorted(ids)))
        taken=set()
        for item in sorted(a['matches'],key=lambda r:r['line']):
            i=item['line']
            if i in taken or i<1 or i>len(prior['lines']):raise ValueError('分句编号不存在或重复 '+str(i))
            taken.add(i)
            if item.get('window'):
                wid=item['window']
                if wid not in prior['capacity']:raise ValueError('第%d句请改用可见行号，如 A03.1'%i)
                if len(item.get('seen',''))<2:raise ValueError('第%d句请填画面实际可见的 seen'%i)
            elif not item.get('caption'):raise ValueError('第%d句缺少匹配或校字，保留真人时请省略整行'%i)
        params.update(matches=a['matches'],citations=a['citations'],rationale=a['rationale'])
    else:
        params.update(revision=prior['revision'],drop_lines=a.get('drop_lines',[]))
        plan=book.read(root.parent/prior['project']/'tutorial.json')
        params.update(citations=plan.get('flash_citations',[]),rationale=plan.get('flash_reason',''))
    for k in ('preserve_opening','quality','actor_mode','style'):
        if k in a:params[k]=a[k]
    return params,[]

import creative21

def annotate(data):
    if commerce.worker_template:
        data['commerce']=dict(origin=commerce.SOURCE,template=commerce.worker_template,brief=commerce.RULE)
        if data.get('lines') and isinstance(data['lines'],list):
            data['commerce']['review']=commerce.audit([dict(id=r.get('line',i+1),caption=r.get('text','')) for i,r in enumerate(data['lines']) if isinstance(r,dict)])
        if 'next' in data:
            data['next']='内置电商编导，省略附件路径。'+data['next'].replace('原 skill_path、','').replace('skill_path、','')


def _check_replay(req, revision):
    if req.get('version')!=revision:
        raise ValueError('引擎已变化，请重新观察或预审，原任务将保持不变')
    stage=req['params']['action']
    if stage=='m18_observe':
        sig=req['inputs'][:-1]
    elif stage=='m18_perform':
        sig=req['inputs'][1:]
    else:
        return
    for path,size,mtime in sig:
        st=Path(path).stat()
        if (size,mtime)!=(st.st_size,st.st_mtime_ns):
            raise ValueError('原片、参考或音乐已变化，需要重新观察或预审')


def command(env,a,template=None,policy26=None):
    import secrets
    base=env.PROJECTS/'Flash'
    base.mkdir(exist_ok=True)
    op=a['action']
    seconds=max(0,min(24,a.get('wait_seconds',24 if op in ('scan','direct','wait','m18_observe','m18_preview','m18_perform') else 18)))
    if op=='history':
        import history168
        return history168.request(base,a)
    if op=='record':
        import record166
        return record166.capture(base,a)
    if op in ('wait','status','resume'):
        root=base/clean_id(a.get('job',''))
        if op=='wait':
            result=wait(root,seconds)
            if result.get('status')!='interrupted':return result
            # Only a local job created with this instance's original attachment is replayable.
            auth=root/'restart16.json'
            if not book.valid(auth):return result
            saved=book.read(auth)
            if saved.get('attempts') or not book.valid(root/'request.json') or saved['request']!=sha256(root/'request.json'):return result
            if book.read(root/'request.json').get('params',{}).get('action') not in ('scan','direct'):return result
            a=dict(a,skill_path=saved['skill_path'])
            op='resume'
        d=state(root)
        if op=='status':return d
        if d['status'] not in ('interrupted','error'):return wait(root,seconds)
        if not book.valid(root/'request.json'):raise ValueError('恢复信息校验失败')
        req=book.read(root/'request.json')
        _check_replay(req,env.RENDER_REV)
        if not a.get('skill_path') or sha256(a['skill_path'])!=req['skill']:raise ValueError('恢复需要原 Skill')
    else:
        params,inputs=request(env,a,base)
        req=dict(params=params,inputs=inputs,skill=sha256(a['skill_path']),version=env.RENDER_REV)
        if policy26 and op.startswith('m18_'):
            req['intent26']=policy26
        if template:
            if req['skill']!=commerce.DIGEST:raise ValueError('内置电商包校验失败')
            req['commerce']=template
        if op=='prepare':req['taste']=taste.snapshot(taste.TUTORIAL)
        ident=book.key(req)[:32] if not (a.get('fresh') and op in ('prepare','scan','m18_observe')) else secrets.token_hex(16)
        root=base/ident
    root.mkdir(exist_ok=True)
    with lock(root/'submit.lock') as acquired:
        if not acquired:return receipt(root.name,'running',next='wait')
        previous=_read_state(root,allow_new=True)
        if not previous or (op=='resume' and state(root)['status'] in ('error','interrupted')):
            if req['params']['action'] in ('scan','direct'):
                if req['version']!=env.RENDER_REV:raise ValueError('版本已变，需新任务')
                if req['params']['action']=='direct' and op=='resume':
                    parent=base/clean_id(req['params']['job'])
                    if not book.valid(parent/'result.json') or book.read(parent/'request.json').get('skill')!=req['skill']:raise ValueError('原工程或 Skill 不匹配')
                    for path,size,mtime in req['inputs']:
                        stat=Path(path).stat()
                        if (stat.st_size,stat.st_mtime_ns)!=(size,mtime):raise ValueError('音乐已变化')
                if req['params']['action']=='scan':
                    for path,size,mtime in req['inputs']:
                        stat=Path(path).stat()
                        if (stat.st_size,stat.st_mtime_ns)!=(size,mtime):raise ValueError('源文件已变化，需重新扫描')
                book.store(root/'request.json',req)
                book.store(root/'restart16.json',dict(skill_path=str(a['skill_path']),attempts=int(op=='resume'),request=sha256(root/'request.json')))
            else:book.store(root/'request.json',req)
            info=receipt(root.name,'running',start=time.time(),stage='启动本机任务',project=previous.get('project'))
            write(root/'state.json',info)
            try:
                proc=subprocess.Popen([sys.executable,'-B',str(Path(__file__).resolve()),root.name],
                        cwd=env.ROOT,stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                        creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
                proc.stdin.write(json.dumps(dict(skill_path=a['skill_path'],resume=op=='resume')).encode())
                proc.stdin.close()
            except OSError as exc:
                # Return the durable job id even if the worker could not start.
                # The host can recover that exact request without a second create.
                failed=dict(info,status='error',end=time.time(),issues=['本机工作进程未启动或未收到任务，'+type(exc).__name__],
                    next='检查本机 Python 环境后，使用同一 job 和原编导授权，调用 resume')
                write(root/'state.json',failed)
                return failed
    return wait(root,seconds)

def compact(env,res):
    items=res['content']
    data=json.loads(items[0]['text'])
    p=env.STORE
    if data.get('status')=='prepared':
        j=book.read(p.folder/'tutorial.json')
        cap={r['id']:r['last']-r['first'] for r in j['rows']}
        data['capacity']=cap
        data['revision']=p.version
        for row,(a,b) in zip(data['lines'],env.frames_at(j['lines'])):
            row['frames']=b-a
            row['hints']=[k for k in row['hints'] if cap[k]>=max(18,(b-a)*.55)]
        data['privacy']={k:v['kinds'] for k,v in data['privacy'].items()}
        ref=data.pop('reference',None) or {}
        if ref.get('lessons'):data['lessons']=[r['use'] for r in ref['lessons'] if r['mode'] in ('plan','camera','rest','emotion','music')]
        data['next']=editorial_arc.GUIDE+'真人开场时首句不填 window。图按 sheets 排列，每行三帧。capacity 是可用帧数，hints 仅供参考。用 finish 传 job、skill_path、citations、rationale、matches=[{line,window,seen,purpose}]。无证据保留真人，勿猜测。'
    else:
        data['lines']=[dict(line=i+1,text=c['caption']) for i,c in enumerate(p.seq)]
        data['output_sha']=sha256(data['file'])
        data.pop('clock',None)
        d=data.pop('decisions',{}) or {}
        data['opening']=d.get('opening')
        data['omitted']=[r for r in d.get('arc',[]) if r.get('skip')]
        data['evidence']=[[r['line'],r['window']] for r in data['evidence']]
    return data,[base64.b64decode(x['data']) for x in items[1:] if x['type']=='image']

def worker(root,options):
    import agent as env
    info=_read_state(root)
    def progress(i,n,text):
        if env.STORE:info['project']=env.STORE.key
        info.update(stage=str(text)[:100],progress=[i,n])
        write(root/'state.json',info)
    env.stage=progress
    try:
        if not book.valid(root/'request.json'):raise ValueError('任务记录损坏')
        req=book.read(root/'request.json')
        if req['version']!=env.RENDER_REV:raise ValueError('引擎已变化，请新建任务')
        if sha256(options['skill_path'])!=req['skill']:raise ValueError('附件已变化')
        commerce.worker_template=req.get('commerce')
        if commerce.worker_template and (req['skill']!=commerce.DIGEST or options['skill_path']!=str(commerce.BUNDLE)):
            raise ValueError('电商任务和内置文件不匹配')
        params=dict(req['params'],skill_path=options['skill_path'])
        if params['action'] in ('m18_observe','m18_preview','m18_perform'):
            import flash18
            if req.get('intent26'):params['intent26']=req['intent26']
            data,pictures=flash18.execute(env,params,root,progress)
            annotate(data)
            creative21.record(data,params,root)
            for i,image in enumerate(pictures):
                dest=root/(str(i)+'.jpg')
                dest.write_bytes(image);book.seal(dest)
            book.store(root/'result.json',dict(data,pictures=len(pictures)))
            write(root/'state.json',dict(info,status='ready',project=data['project'],end=time.time(),stage='完成'))
            return
        if params['action'] in ('scan','direct','patch'):
            import fast_direct
            data,pictures=fast_direct.task(env,params,root,progress)
            annotate(data)
            creative21.record(data,params,root)
            for i,image in enumerate(pictures):
                dest=root/(str(i)+'.jpg')
                dest.write_bytes(image);book.seal(dest)
            if params['action']=='direct':
                scan_state=book.read(root.parent/params['job']/'state.json')
                if 'start' in scan_state and 'end' in scan_state:
                    data['flow_seconds']=dict(scan=round(scan_state['end']-scan_state['start'],3),
                        between_jobs=round(info['start']-scan_state['end'],3),direct=round(time.time()-info['start'],3),
                        total=round(time.time()-scan_state['start'],3))
            book.store(root/'result.json',dict(data,pictures=len(pictures)))
            write(root/'state.json',dict(info,status='ready',project=data['project'],end=time.time(),stage='完成'))
            return
        if options['resume'] and info.get('project'):
            folder=env.PROJECTS/info['project']
            if params['action']=='prepare' and book.valid(folder/'tutorial-preparing.json'):
                params=dict(project=info['project'],action='resume',skill_path=options['skill_path'])
            elif params['action'] in ('finish','revise'):
                j=book.read(folder/'tutorial.json')
                if j.get('status') in ('committed','rendered') and j.get('flash_job')==root.name:
                    params=dict(action='finish',project=info['project'],token=j['token'],skill_path=options['skill_path'],
                                citations=params['citations'],rationale=params['rationale'])
        env.validate(params,env.tools['frame_tutorial']['inputSchema'])
        env.FLASH_JOB=root.name
        env.FLASH_TASTE=req.get('taste')
        res=env.call('frame_tutorial',params)
        if not res.get('content'):
            write(root/'state.json',dict(info,status='error',issues=res.get('issues',[res.get('status')]),end=time.time(),
                next='请按提示修正后重交，保留原 prepared job。忙碌时稍后 resume。'))
            return
        data,pictures=compact(env,res)
        annotate(data)
        creative21.record(data,params,root)
        for i,image in enumerate(pictures):
            dest=root/(str(i)+'.jpg')
            dest.write_bytes(image);book.seal(dest)
        book.store(root/'result.json',dict(data,pictures=len(pictures)))
        write(root/'state.json',dict(info,status='ready',project=data['project'],end=time.time(),stage='完成'))
    except Exception as exc:
        write(root/'state.json',dict(info,status='error',end=time.time(),issues=[str(exc)[-480:]],
              next='核对问题后再提交。任务异常中断可传原附件 resume。'))

if __name__=='__main__':
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    root=Path(__file__).resolve().parents[1]/'Projects'/'Flash'/clean_id(sys.argv[1])
    with lock(root/'worker.lock') as acquired:
        if acquired:worker(root,json.load(sys.stdin.buffer))
