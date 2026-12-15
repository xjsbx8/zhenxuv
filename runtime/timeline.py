"""M13. Manual, frame-based track operations. No material lookup or creative decisions."""
import copy
import json
import threading

# Serialise browser mutations with MCP. The separate UI lock remains free for GET /state.
SERIAL=threading.RLock()
LANES=('caption','voice','screen')
KEYS=tuple(x+'_window' for x in LANES)

def validate_ranges(c,frames,pool):
    for lane,key in zip(LANES,KEYS):
        if key not in c:continue
        values=c[key]
        if type(values)!=list or len(values)!=(3 if lane=='voice' else 2) or any(type(x)!=int for x in values):
            raise ValueError('轨道范围须为整数帧')
        a,b=values[:2]
        if not 0<=a<b<=frames:raise ValueError('轨道超出镜头边界，请先重设该轨道')
        if lane=='voice':
            if not pool[c['source']]['audio'] or not 0<=values[2]<=frames-(b-a):
                raise ValueError('原声超出镜头范围或素材没有声音')
        if lane=='screen':
            if not c.get('overlay') or not pool[c['source']]['w'] or not c.get('motion'):
                raise ValueError('调整录屏展示区间需要人物主画面和录屏')
            if c['layout'] not in ('pip','split','cover','focus','product','floating'):
                raise ValueError('复合构图请先改为画中画或分屏')
            runs=c['motion'].get('_screen_runs')
            if runs and b-a>sum(y-x for x,y in runs):raise ValueError('录屏超过可用的已验证片段')
        if lane=='caption' and not c.get('caption'):raise ValueError('该镜头没有字幕')

def voice_filter(window,n):
    if not window:return ''
    a,b,offset=window
    length=(b-a)*1600
    start=offset*1600
    return (f',atrim=start_sample={start}:end_sample={start+length},asetpts=PTS-STARTPTS'
            f',afade=t=in:ss=0:ns=144,afade=t=out:ss={length-144}:ns=144'
            f',adelay={a*1600}S:all=1,apad,atrim=end_sample={n}')

def describe(p):
    from live_media import frames_at
    return dict(fps=30,bounds=list(frames_at(p.seq)),undo=len(p.history),redo=len(p.redo))

def install(env):
    E,I,S,N,B=env.enum,env.I,env.S,env.N,env.B
    change=env.obj(dict(action=E('range','reset','gain','text','slip','move','split','trim','delete'),
                        id=S,lane=E(*LANES),first=I,last=I,offset=I,value=N,text=S,position=I,frame=I),
                   ['action','id'])
    env.tool('timeline','Manual editing of existing shots. status returns global 30fps boundaries. '
             'Use plan then confirm with apply, identical changes, project, revision and token. '
             'Ranges are local half-open frames. voice offset selects original in-frame. '
             'slip frame is the absolute recording source in-frame. trim keeps [first,last) and ripples. '
             'gain is linear 0 to 2. move position is one-based. Use preview to render. '
             'No autonomous choices. For undo or redo request a plan with history instead of changes.',
             dict(action=E('status','plan','apply','preview'),changes=env.array_of(change),
                  project=S,revision=I,history=E('undo','redo'),token=S),['action'])

def edit(env,p,changes):
    from live_media import frames_at,normalize,number,label
    seq=copy.deepcopy(p.seq)
    if not changes:raise ValueError('请提供编辑内容')
    structural={'move','trim','split','delete'}
    if len(changes)>1 and any(o['action'] in structural for o in changes):
        raise ValueError('每次提交一项主轨结构修改，其他轨道可以批量调整')
    labels=[]
    for op in changes:
        kind=op['action']
        i=next((i for i,c in enumerate(seq) if c['id']==op['id']),None)
        if i is None:raise ValueError('镜头不存在')
        c=seq[i]
        left,right=list(frames_at(seq))[i]
        n=right-left
        if kind in ('move','delete','split'):
            row=dict(action=kind,id=c['id'])
            if kind=='move':row['position']=op['position']
            if kind=='split':
                t=op['frame']
                if not 3<=t<=n-3:raise ValueError('切点距镜头边界至少 3 帧')
                if any(k in c for k in KEYS) or c.get('motion',{}).get('_screen_runs'):
                    raise ValueError('请先重置轨道范围。多段跳剪录屏请在分镜中拆分')
                row['at']=round(t/30,4)
            seq=env.update(p,dict(changes=[row],revision=p.version))
            if kind=='split' and c.get('caption') and not c.get('lex'):
                text=c['caption']
                x=round(len(text)*t/n)
                seq[i]['caption'],seq[i+1]['caption']=text[:x],text[x:]
            note={'delete':'删除并联动后续镜头','move':'移至第 '+str(op.get('position'))+' 镜','split':'从第 '+str(op.get('frame'))+' 帧切开'}[kind]
        elif kind=='trim':
            a,b=op['first'],op['last']
            if not 0<=a<b<=n or b-a<3:raise ValueError('裁切范围无效，至少保留 3 帧')
            if c.get('motion',{}).get('_screen_runs'):
                raise ValueError('多段跳剪录屏请在分镜中裁切')
            # Trim the existing source interval. Discarded pieces never become timeline clips.
            # Preserve fractional source end when the user did not move the right edge.
            if b<n:
                seq=env.update(p,dict(changes=[dict(id=c['id'],action='split',at=b/30)]),trim=True)[:i+1]+seq[i+1:]
            if a:
                temp=copy.copy(p);temp.seq=seq
                seq=env.update(temp,dict(changes=[dict(id=c['id'],action='split',at=a/30)]),trim=True)
                seq.pop(i)
            kept=seq[i]
            for key in KEYS:
                if key not in c:continue
                lo,hi=c[key][:2]
                start,end=max(a,lo),min(b,hi)
                if start>=end:raise ValueError('裁切会完全移除已设置的轨道，请先调整区间或复位')
                kept[key]=[start-a,end-a]
                if key=='voice_window':
                    offset=c[key][2]+start-lo-a
                    if offset<0 or offset+end-start>b-a:
                        raise ValueError('裁切后原声音源越界，请先调整原声区间')
                    kept[key].append(offset)
                if key=='screen_window':
                    import continuity
                    kept['overlay_start']=continuity.advance(c,(start-lo)/30,p.pool)
            note=f'主轨保留 {a} 至 {b} 帧，后续镜头前移 {n-b+a} 帧'
        elif kind=='gain':
            if not p.pool[c['source']]['audio']:raise ValueError('原片无音轨')
            c['volume']=number(op['value'],0,2)
            note=f"原声增益 {round(100*c['volume'])}%"
        elif kind=='text':
            if '\n' in op['text'] or '\r' in op['text']:raise ValueError('请使用单行字幕')
            c['caption']=label(op['text'],180)
            if not c['caption']:c.pop('caption_window',None)
            note='字幕改为「'+c['caption']+'」' if c['caption'] else '移除字幕'
        elif kind=='slip':
            ref=c.get('overlay')
            if not ref:raise ValueError('当前镜头没有录屏')
            if c.get('motion',{}).get('_screen_runs'):raise ValueError('已验证的跳剪区间不能整体换源入点')
            f=op['frame']
            a,b=c.get('screen_window',[0,n])
            if f<0 or not c.get('loop') and f+b-a>round(p.pool[ref]['duration']*30):
                raise ValueError('录屏剩余素材不足')
            c['overlay_start']=round(f/30,4)
            note=f'录屏源入点 {f} 帧'
        else:
            lane=op['lane']
            key=lane+'_window'
            title={'caption':'字幕','voice':'原声','screen':'录屏'}[lane]
            if kind=='reset':
                c.pop(key,None)
                if lane=='screen' and c.pop('manual_motion',False):c.pop('motion',None)
                note=title+'恢复默认时间'
            else:
                a,b=op['first'],op['last']
                if lane=='screen' and not c.get('motion'):
                    c['motion']=dict(enabled=True,transition=0,scale=1)
                    c['manual_motion']=True
                c[key]=[a,b]+([op.get('offset',a)] if lane=='voice' else [])
                validate_ranges(c,n,p.pool)
                note=f'{title} {a} 至 {b} 帧'
                if lane=='voice':note+=f"，原声从镜内 {c[key][2]} 帧开始"
        labels.append(c['id']+' · '+note)
    return normalize(seq,p.pool,p.ratio),labels

def command(env,p,args):
    import continuity,editorial
    from live_media import digest,subtitles
    action=args['action']
    if not p:raise ValueError('请先打开工程')
    if action=='status':
        return dict(project=p.key,revision=p.version,tracks=describe(p),timeline=p.seq)
    if args.get('project')!=p.key or args.get('revision')!=p.version:
        raise ValueError('工程或版本已变化，请刷新后重新编辑')
    if not p.seq:raise ValueError('请先建立时间轴')
    if env.JOB.get('state')=='running':raise ValueError('正在渲染，请稍后再试')
    if action=='preview':
        return env.execute('frame_render',dict(quality='preview',background=True))
    if ((env.director.current(p) or {}).get('review') or {}).get('state')=='pending':
        raise ValueError('编导母版待审，请先在 Agent 中处理本轮审片')
    if any(x.get('severity')=='red' for x in p.host_issues.values()):
        raise ValueError('仍有红色审片问题，请先在 Agent 中复核')
    history=args.get('history')
    if history:
        if 'changes' in args:raise ValueError('撤销和编辑请分别提交')
        stack=p.history if history=='undo' else p.redo
        if not stack:raise ValueError('没有可恢复的版本')
        seq=copy.deepcopy(stack[-1])
        notes=['撤销上一步' if history=='undo' else '重做上一步']
    else:
        try:seq,notes=edit(env,p,args.get('changes'))
        except KeyError as e:raise ValueError('缺少编辑参数 '+str(e)) from e
    subtitles(seq)
    if seq==p.seq:raise ValueError('修改前后相同')
    token=digest(['M13',p.key,p.version,p.ratio,history,p.seq,seq,notes])
    if action=='plan':
        p._lane_token=token
        return dict(token=token,revision=p.version,notes=notes,duration=env.total(seq),count=len(seq),
                    diff=continuity.diff(p.seq,seq,p.pool,p.ratio),content_plan=editorial.plan(p.seq,seq))
    if token!=args.get('token') or token!=getattr(p,'_lane_token',None):
        raise ValueError('修改与已预览的差异不一致，请重新确认')
    if history:env.execute('frame_history',dict(direction=history,preview=False))
    else:p.commit(seq,'精剪 · '+notes[0])
    p._lane_token=None
    return dict(committed=True,revision=p.version,project=p.key,tracks=describe(p))

def post(handler,env):
    """Only the same-origin workbench can submit the whitelisted timeline RPC."""
    host='127.0.0.1:'+str(handler.server.server_port)
    # Consume small request bodies before closing, including on rejection (Windows TCP reset).
    lengths=handler.headers.get_all('Content-Length',[])
    if len(lengths)!=1 or not lengths[0].isascii() or not lengths[0].isdigit() or len(lengths[0])>5 or handler.headers.get('Transfer-Encoding'):
        return handler.send_error(400)
    n=int(lengths[0])
    if not 0<n<=65536:return handler.send_error(413)
    handler.connection.settimeout(10)
    body=handler.rfile.read(n)
    if (handler.headers.get('Host')!=host or handler.path!='/'+env.UID+'/timeline'
        or handler.headers.get('Origin')!='http://'+host
        or handler.headers.get_content_type()!='application/json'
        or handler.headers.get('X-Frame-Edit')!='1'):
        return handler.send_error(403)
    def reply(status,result):
        raw=json.dumps(result,ensure_ascii=False).encode()
        handler.send_response(status)
        handler.send_header('Content-Type','application/json; charset=utf-8')
        handler.send_header('Cache-Control','no-store')
        handler.send_header('Content-Length',str(len(raw)))
        handler.end_headers()
        handler.wfile.write(raw)
    try:
        args=json.loads(body)
        env.validate(args,env.tools['frame_timeline']['inputSchema'])
        if args['action']=='status':raise ValueError('请使用工作台状态')
        if not SERIAL.acquire(blocking=False):return reply(409,dict(error='正在处理其他编辑，请稍后重试'))
        try:result=command(env,env.STORE,args)
        finally:SERIAL.release()
    except (KeyError,IndexError,TypeError,ValueError,OSError,RuntimeError) as exc:
        return reply(409,dict(error=str(exc)[:300]))
    return reply(200,result)
