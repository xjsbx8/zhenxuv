"""Small host contract for stdio clients. Heavy work stays in a local Python worker."""
import base64,contextlib,json,os,re,subprocess,sys,time,hashlib
from pathlib import Path
import taste,editorial_arc
import render_book as book
from media_color import write,sha256

GUIDE=('局部改字、换录屏用 patch，传上次 review 的 job、同一 skill_path、approved=true 和 patch_json 字符串。字幕与录屏各从 1 编号，rect 为原图像素，sample 为源秒。'
       '多条真人口播优先 scan 传 speakers、可选 screens、用户 skill_path，按编号看图后 direct 传 brief_json。running 仅 wait。旧流程口播+录屏用 frame_flash。用户上传编导 Skill 后 prepare 一次，传 speakers、screens 绝对路径和 skill_path。'
       'running 只用 wait 和 job，不重复开工程，不写脚本，不打开网页。prepared 必须看图后用 finish，'
       '带上 job、原 skill_path、citations、rationale、matches，勿猜时间码。看不到图就报告。'
       '只按明确要求用 revise 删句或全屏原开头。proof_only 只能审片。')
def install(e):
    S,arr=e.S,e.array_of
    match=e.obj(dict(line=e.I,window=S,seen=S,before=S,after=S,subject=S,purpose=e.enum('action','context','detail','result'),
                     caption=S,heard_original=S),['line'])
    e.tool('flash',GUIDE+' 返修和续接都要原附件。重测传 fresh=true。wait 默认等 18 秒。',dict(
        brief_json=S,patch_json=S,approved=e.B,music_path=S,action=e.enum('scan','direct','patch','prepare','wait','finish','revise','status','resume'),job=S,speakers=arr(S),screens=arr(S),
        skill_path=S,reference=S,actor_mode=e.enum('auto','off'),quality=e.enum('final','preview'),
        matches=arr(match),citations=arr(S),rationale=S,preserve_opening=e.B,drop_lines=arr(e.I),
        style=taste.schema(e,taste.TUTORIAL),wait_seconds=e.I,fresh=e.B),['action'])

def active(client):
    profile=os.getenv('FRAME_TOOL_PROFILE','auto').strip().lower()
    return profile=='flash' or (profile=='auto' and re.search('doubao|豆包',client,re.I) is not None)

def normalize(a):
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
    import msvcrt
    with path.open('a+b') as f:
        f.seek(0)
        try:msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:
            yield False
            return
        try:yield True
        finally:
            f.seek(0)
            msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)

def state(root):
    data=book.read(root/'state.json')
    if not data:raise ValueError('无此任务，请核对 job')
    if data['status']=='running' and time.time()-data['start']>12:
        with lock(root/'worker.lock') as idle:
            if idle:
                data=book.read(root/'state.json')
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
    if payload.get('lane')=='15':
        import tutorial
        if payload.get('file') and not book.valid(root/'口播精剪.mp4'):raise ValueError('成片校验失败')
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
    if op=='scan':
        if not a.get('speakers'):raise ValueError('需要口播素材')
        paths=[env.media(x) for x in a['speakers']+a.get('screens',[])]
        if set(a)-{'action','speakers','screens','skill_path','wait_seconds','fresh'}:raise ValueError('scan 只接收原片与本次 Skill')
        return dict(action=op,speakers=a['speakers'],screens=a.get('screens',[])),[(str(p),p.stat().st_size,p.stat().st_mtime_ns) for p in paths]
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
        if prior['status']!='indexed' or not a.get('approved') or not a.get('citations') or not a.get('rationale'):raise ValueError('先核对 scan 图片及 Skill')
        if set(a)-{'action','job','brief_json','citations','rationale','approved','music_path','skill_path','wait_seconds'}:raise ValueError('direct 存在多余参数，详见 M15.4 文档')
        if not set(a['citations'])<={r[0] for r in prior['skill']}:raise ValueError('请使用本轮 scan 提供的 Skill 引用编号')
        if not a.get('brief_json'):raise ValueError('缺少编导 brief_json')
        args={k:a[k] for k in ('action','job','brief_json','citations','rationale','approved')}
        inputs=[]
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

def command(env,a):
    import secrets
    base=env.PROJECTS/'Flash'
    base.mkdir(exist_ok=True)
    op=a['action']
    seconds=max(0,min(24,a.get('wait_seconds',18)))
    if op in ('wait','status','resume'):
        root=base/clean_id(a.get('job',''))
        if op=='wait':return wait(root,seconds)
        d=state(root)
        if op=='status':return d
        if d['status'] not in ('interrupted','error'):return wait(root,seconds)
        if not book.valid(root/'request.json'):raise ValueError('恢复信息校验失败')
        req=book.read(root/'request.json')
        if not a.get('skill_path') or sha256(a['skill_path'])!=req['skill']:raise ValueError('恢复需要原 Skill')
    else:
        params,inputs=request(env,a,base)
        req=dict(params=params,inputs=inputs,skill=sha256(a['skill_path']),version=env.RENDER_REV)
        if op=='prepare':req['taste']=taste.snapshot(taste.TUTORIAL)
        ident=book.key(req)[:32] if not (a.get('fresh') and op in ('prepare','scan')) else secrets.token_hex(16)
        root=base/ident
    root.mkdir(exist_ok=True)
    with lock(root/'submit.lock') as acquired:
        if not acquired:return receipt(root.name,'running',next='wait')
        previous=book.read(root/'state.json')
        if not previous or (op=='resume' and state(root)['status'] in ('error','interrupted')):
            book.store(root/'request.json',req)
            info=receipt(root.name,'running',start=time.time(),stage='启动本机任务',project=previous.get('project'))
            write(root/'state.json',info)
            try:
                proc=subprocess.Popen([sys.executable,'-B',str(Path(__file__).resolve()),root.name],
                        cwd=env.ROOT,stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                        creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
                proc.stdin.write(json.dumps(dict(skill_path=a['skill_path'],resume=op=='resume')).encode())
                proc.stdin.close()
            except OSError:
                write(root/'state.json',dict(info,status='error',end=time.time(),next='检查本机 Python 路径，再 resume'))
                raise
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
    info=book.read(root/'state.json')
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
        params=dict(req['params'],skill_path=options['skill_path'])
        if params['action'] in ('scan','direct','patch'):
            import fast_direct
            data,pictures=fast_direct.task(env,params,root,progress)
            for i,image in enumerate(pictures):
                dest=root/(str(i)+'.jpg')
                dest.write_bytes(image);book.seal(dest)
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
        for i,image in enumerate(pictures):
            dest=root/(str(i)+'.jpg')
            dest.write_bytes(image);book.seal(dest)
        book.store(root/'result.json',dict(data,pictures=len(pictures)))
        write(root/'state.json',dict(info,status='ready',project=data['project'],end=time.time(),stage='完成'))
    except Exception as exc:
        write(root/'state.json',dict(info,status='error',end=time.time(),issues=[str(exc)[:480]],
              next='核对问题后再提交。任务异常中断可传原附件 resume。'))

if __name__=='__main__':
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    root=Path(__file__).resolve().parents[1]/'Projects'/'Flash'/clean_id(sys.argv[1])
    with lock(root/'worker.lock') as acquired:
        if acquired:worker(root,json.load(sys.stdin.buffer))
