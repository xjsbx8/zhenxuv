"""Bounded, serial MCP workflows. A job never persists request bodies or images."""
import time,json,uuid,base64
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import creative21,finish16,render_book as book

def install(e):
    box=e.obj(dict.fromkeys(('x','y','w','h','start','end'),e.N),['x','y','w','h','start','end'])
    e.tool('dedup','默认关闭。仅本轮用户明确要求视频去重才传 enabled=true 和原话 user_request。source 绝对路径，image 指定图片默认叠加 1%，sample=true 低运动随机抽帧补帧。pip 为归一化矩形及起止秒。仅导出副本。',
           dict(source=e.S,image=e.S,enabled=e.B,user_request=e.S,opacity=e.N,sample=e.B,seed=e.I,pip=box),['enabled','user_request','source'])
    e.tool('flow','M27 Vlog 直接 auto 传原话和附件，按 submit27 批量核图，等待用原 job，不查源码、不另装。'+creative21.GUIDE+' capabilities 查原生动作与条件，audit 加正式 job 核对成片哈希、逐镜变化帧和复审。catalog 查看分组或传 tool 查参数。plan 预检，run 连续单帧取证与只读查询并行，写操作按序执行 steps（args_json 是参数对象的 JSON 字符串），status 用 job 查进度。看图/阻断即停。去重仅用户本次明确要求时作为末步，source 可用 @render 取紧邻的 frame_render 结果。',
           dict(action=e.enum('auto','catalog','plan','run','status','route','create','capabilities','audit','vlog'),tool=e.S,job=e.S,phase=e.S,args_json=e.S,speakers=e.array_of(e.S),screens=e.array_of(e.S),skill_path=e.S,reference=e.S,scene=e.enum('auto','off','ecommerce','vlog'),user_request=e.S,approved=e.B,wait_seconds=e.I,steps=e.array_of(e.obj(dict(tool=e.S,args_json=e.S),['tool']))),['action'])

def check(e,steps):
    if not 1<=len(steps)<=12:raise ValueError('一次 1–12 步')
    plan=[]
    for i,s in enumerate(steps):
        k=s['tool']
        if k not in e.tools or k in ('frame_flow','frame_tools','frame_monitor','frame_playback'):
            raise ValueError('不可调度 '+k)
        p=json.loads(s.get('args_json','{}'))
        if not isinstance(p,dict) or p.get('background') or p.get('show') or p.get('action')=='preview' and k=='frame_timeline':
            raise ValueError('批次仅支持同步、无窗口调用')
        if k=='frame_flash':p=e.flash.normalize(p)
        if k=='frame_variants':
            import audience
            p=audience.canonical(p)
        e.validate(p,e.tools[k]['inputSchema'])
        if k=='frame_dedup':
            if i!=len(steps)-1:raise ValueError('去重只能作为最后一步')
            q=p.copy()
            if q['source']=='@render':
                if not plan or plan[-1][0]!='frame_render':raise ValueError('需紧跟同步 frame_render')
                del q['source']
            finish16.consent(q)
        plan.append((k,p))
    return plan

def stop(x):
    if not isinstance(x,dict):return False
    if (x.get('blocked') or x.get('isError') or x.get('needs_confirmation') or x.get('ok') is False
        or x.get('pass') is False or x.get('error') or x.get('state') in ('failed','blocked','running','pending')
        or x.get('status') in ('failed','blocked','running','pending','challenge','needs_review')):return True
    return any(stop(v) for v in x.values() if isinstance(v,dict))

def independent(k,p):
    return k in ('frame_projects','frame_layouts','frame_inspect') and not ('resume_project' in p or 'frames' in p)

def session(e):
    return [e.STORE.key,e.STORE.version] if e.STORE else None

def command(e,a):
    import intent26
    op=a['action']
    if op=='auto' or intent26.initial(a):
        return intent26.route(e,a)
    if a.get('scene')=='vlog':
        if op=='capabilities' and set(a)=={'action','scene'}:
            import host255
            return host255.compact(creative21.capabilities(e))
        if op=='route':
            return dict(executed=False,workflow21=dict(version=creative21.choice25.VERSION,tool='frame_flow',action='vlog',
                phase=a.get('phase','observe'),skill='定稿多句字幕可省略，开放创作可直接传原话',scope='explicit_files_only',sfx=False,
                next='直接提交本次指定原片，帧序按旋转标记取景，无需预先转码。多句字幕定稿看图后用 script，无附件用 auto 看图后 compose，有编导附件再用 discover。'))
        if op not in ('create','vlog'):raise ValueError('本模式请用 action=vlog')
        a=dict(a);a.pop('scene');a['action']=op='vlog'
    if op=='vlog':
        import vlog23
        return vlog23.command(e,a)
    if op in ('route','create'):return creative21.dispatch(e,a)
    if set(a)-{'action','tool','job','steps'}:raise ValueError('请使用 route 或 create 传递单项任务')
    if op=='capabilities':return creative21.capabilities(e)
    if op=='audit':return creative21.audit(e,a.get('job',''))
    if op=='catalog':
        if 'tool' in a:return e.tools[a['tool']]
        groups={k:list(v) for k,v in e.TOOL_GROUPS.items()}
        groups['other']=sorted(set(e.tools).difference(*groups.values()))
        return dict(groups=groups,total=len(e.tools),gateway21=sorted(set(e.tools)-creative21.BLOCKED),guide=creative21.GUIDE)
    root=e.PROJECTS/'Flow16'
    job=a.get('job',uuid.uuid4().hex)
    if not job or len(job)>64 or not job.isascii() or not job.replace('-','').replace('_','').isalnum():raise ValueError('job 格式错误')
    folder=root/('job-'+job)
    file=folder/'state.json'
    if op=='status':
        if not file.exists():raise ValueError('找不到任务')
        info=book.read(file)
        if info.get('state')=='waiting' and info.get('flash_job'):
            # Waiting continues an already submitted job. Never submit remaining edits.
            res=e._call_serial('frame_flash',dict(action='wait',job=info['flash_job'],wait_seconds=1))
            row=json.loads(res['content'][0]['text'])
            if row.get('status')=='running':return info
            info.update(state='review' if row.get('status') in ('indexed','prepared','review','review_required','m18_indexed','m18_preview_ready') else 'blocked',updated=time.time())
            book.mc.write(file,info)
            return dict(content=[dict(type='text',text=json.dumps(info,ensure_ascii=False))]+res['content'])
        if info.get('state')!='running':return info
        with e.flash.lock(folder/'active.lock') as free:
            if not free:return info
            planfile=folder/'reads.json'
            if not book.valid(planfile) or info.get('recovered'):
                return dict(info,state='interrupted',next='核对工程，禁止自动重复写操作')
            saved=book.read(planfile)
            if saved.get('session')!=session(e) or saved.get('engine')!=e.RENDER_REV:
                return dict(info,state='interrupted',next='工程已切换或版本已变化')
            plan=check(e,saved['steps'])
            if not all(independent(k,p) for k,p in plan):raise ValueError('不可重放写操作')
            info.update(done=[],recovered=True)
            return run_steps(e,folder,file,info,plan,{0:list(range(len(plan)))})
    plan=check(e,a.get('steps',[]))
    info=dict(job=job,state='planned',tools=[k for k,p in plan],done=[],dedup=plan[-1][0]=='frame_dedup')
    groups={}
    for i,(k,p) in enumerate(plan):
        if independent(k,p):
            first=i if not i or not independent(*plan[i-1]) else first
            groups.setdefault(first,[]).append(i)
    info['parallel']=[[j+1 for j in g] for g in groups.values() if len(g)>1]
    if op=='plan':return info
    try:folder.mkdir(parents=True)
    except FileExistsError:raise ValueError('job 已使用，请查 status，避免重复执行')
    with e.flash.lock(folder/'active.lock') as free:
        if not free:raise ValueError('任务正在运行')
        if all(independent(k,p) for k,p in plan):
            book.store(folder/'reads.json',dict(session=session(e),engine=e.RENDER_REV,steps=a['steps']))
        return run_steps(e,folder,file,info,plan,groups)

def run_steps(e,folder,file,info,plan,groups):
    def save(state):
        info.update(state=state,updated=time.time())
        tmp=file.with_suffix('.tmp')
        tmp.write_text(json.dumps(info,ensure_ascii=False),'utf8')
        tmp.replace(file)
    def read(j):
        k,p=plan[j]
        t=time.monotonic()
        x=e.execute(k,p)
        if isinstance(x,bytes):
            if not x:raise ValueError('读取帧失败')
            content=[dict(type='image',mimeType='image/jpeg',data=base64.b64encode(x).decode())]
        else:content=[dict(type='text',text=json.dumps(x,ensure_ascii=False))]
        return dict(content=content),round(time.monotonic()-t,3)
    ready={}
    content=[]
    for i,(k,p) in enumerate(plan):
        info.update(step=i+1,current=k)
        save('running')
        start=time.monotonic()
        try:
            if k=='frame_dedup' and p['source']=='@render':
                if not e.STORE or not e.STORE.video:raise ValueError('没有当前渲染输出')
                p['source']=str((e.STORE.folder/e.STORE.video).resolve())
            group=groups.get(i,[])
            if len(group)>1:
                with ThreadPoolExecutor(min(3,len(group))) as pool:
                    ready.update(zip(group,pool.map(read,group)))
            r,elapsed=ready.pop(i) if i in ready else (e._call_serial(k,p),None)
            blocks=r['content']
            wait=bool(r.get('isError'))
            visual=False
            for b in blocks:
                if b['type']!='text':visual=True;continue
                try:x=json.loads(b['text'])
                except ValueError:wait=True;continue
                wait=wait or stop(x)
                if k=='frame_dedup':info['output']=x['output']
            content.extend(blocks)
            if k=='frame_flash' and blocks and blocks[0].get('type')=='text':
                response=json.loads(blocks[0]['text'])
                if response.get('status')=='running':
                    info.update(flash_job=response['job'],next='用 frame_flash wait 继续，勿重发')
                    save('waiting');break
            if wait:
                save('blocked');break
            info['done'].append(dict(tool=k,seconds=elapsed if elapsed is not None else round(time.monotonic()-start,3)))
            if (visual or info.get('saw_image')) and i+1<len(plan) and i+1 not in ready:
                save('review');break
            if visual:info['saw_image']=True
            save('done' if i+1==len(plan) else 'running')
        except Exception as exc:
            save('failed')
            content.append(dict(type='text',text=str(exc)))
            break
    return dict(isError=info['state'] in ('blocked','failed'),content=[dict(type='text',text=json.dumps(info,ensure_ascii=False))]+content)
