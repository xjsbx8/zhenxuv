"""One local wait per decision. The CLI cannot supply evidence or grant export consent."""
import json, os, re, time, uuid

VERSION='M27.4'
GUIDE=('使用当前入口即可，不搜索源码、模型或其他版本。传本次原话和原片一次，'
       '观察图一次提交可见事实与备选。引擎负责选镜、跟踪、换景与返修。'
       '只续接原 job，状态为 proof 时看图核实，有 issues254 须先修订。获准后才能导出。')
def capabilities():
    return dict(version=VERSION,scope='vlog',entry={'action':'auto','user_request':'本次原话','speakers':['指定文件绝对路径']},
                guide=GUIDE,cli_wait_seconds=110,clock='首次任务入口起，不包含宿主调用前的耗时',sfx=False)

def until_decision(out,base,status,limit=110):
    # No repeated process creation for each status tick. Never consume unsigned state as a result.
    job=out.get('job','')
    if (out.get('status')!='running' or out.get('next255',{}).get('action')!='vlog'
        or not isinstance(job,str) or not re.fullmatch('[0-9a-f]{32}',job)):return out
    path=base/job/'state.json'
    end=time.monotonic()+limit
    while time.monotonic()<end:
        try:
            st=json.loads(path.read_text('utf8'))
            if isinstance(st,dict) and st.get('status')!='running':break
        except (OSError,ValueError):pass
        time.sleep(min(.35,max(0,end-time.monotonic())))
    result=status(dict(action='vlog',phase='status',job=job,wait_seconds=0))
    if result.get('status')=='running':
        result['waiting27']='等待预算已用完，后台继续。只传 next255 查询原任务。'
    return result

def mark(root,phase,entered=None):
    # Distinct event names avoid contention between polls and worker writes.
    if not (root/'request.json').is_file():return
    now=time.time()
    when=entered or now
    if phase=='observe':
        try:
            cli=float(os.environ.get('ZHENXUV_CLI_START27','0'))
            if cli>0 and 0<=when-cli<=120:when=cli
        except ValueError:pass
    record=dict(phase=phase,at=when,source='cli' if os.getenv('ZHENXUV_CLI_START27') else 'host',cli=os.getenv('ZHENXUV_CLI_START27'))
    folder=root/'events27'
    folder.mkdir(exist_ok=True)
    dest=folder/(uuid.uuid4().hex+'.json')
    tmp=dest.with_suffix('.tmp')
    tmp.write_text(json.dumps(record),encoding='utf8')
    tmp.replace(dest)

def clock(root,state,now=None):
    import render_book as book
    events=[]
    for p in (root/'events27').glob('*.json'):
        event=book.read(p)
        if type(event.get('at')) in (int,float):events.append(event)
    if not events:return
    starts=[e['at'] for e in events if e.get('phase')=='observe']
    if not starts:return
    origin=min(starts)
    path=root/'timing254.json'
    stages=book.read(path).get('stages',[]) if book.valid(path) else []
    running=state.get('status')=='running'
    end=(now or time.time()) if running or state.get('status')!='done' or not stages else stages[-1]['finished']
    cursor=origin
    for s in stages:
        start=s.get('started',s['finished']-s['seconds'])
        s['before_seconds']=round(max(0,start-cursor),2)
        cursor=s['finished']
    wall=round(max(0,end-origin),2)
    busy=round(sum(s['seconds'] for s in stages),2)
    polls=sum(e.get('phase')=='status' for e in events)
    return dict(started=origin,through=end,wall_seconds=wall,completed_worker_seconds=busy,
                outside_worker_seconds=None if running else round(max(0,wall-busy),2),
                flow_calls=len(events),status_calls=polls,stages=stages,
                cli_invocations=len({e["cli"] for e in events if e.get("cli")}),
                scope='首个观察请求至当前响应或导出完成。间隔含启动、宿主、等待和确认，不等于模型推理。')

def hint(state):
    state['engine27']=VERSION
    status=state.get('status')
    if status=='observed' and (state.get('lines') or state.get('format26')):
        phase='script' if state.get('lines') else 'compose'
        state['submit27']=dict(action='vlog',job=state['job'],phase=phase,
            args_json='按 format 填写' if phase=='script' else '按 format26 填写')
        state['help27']=GUIDE+' 按 submit27 填写，删除示例。可选在 args_json 顶层交 inverted27 数组，仅列三帧均明确上下颠倒的候选编号。检查 metrics254.relative_inversion27，观察点按原图。'
        if phase=='script':
            state['format27']={'observations':[dict(id='观察编号',slot=1,seen='画面事实',meaning='表达价值',feeling='感受',
                kind='person/held/object/scene/record',gesture='动作原词，空景省略',subject='主体原词',
                thread='共享经历',safe='布尔值，默认否',sample='first/middle/last')]}
            state['help27']+=' 定稿也可用 format27 的扁平行，slot=0 交备用空景。不需要坐标、压力、切点。'
            state['fields27']=dict(gesture='逐字摘自 seen',motion=dict(kind='held/person/object/scene',
                subject='seen 原词',thread='可关联的情绪线',safe='核实后用布尔值，未核实则省略 motion'))
    if status in ('failed','revise') and 'next255' not in state:
        state['next255']=dict(decision='stop',job=state['job'],reason=state.get('reason','检查返回的错误，不重建任务'))


def facts(req,args):
    """A single batch of visible facts. No guessed safety, gaze, point or object identity."""
    import work254
    if not isinstance(args.get('observations'),list):return args
    targets=work254.target_slots(req['topic']) if work254.exchange_requested(req['topic']) else set()
    rows=[]
    for original in args['observations']:
        if not isinstance(original,dict) or 'kind' not in original or 'motion' in original:
            rows.append(original)
            continue
        row=dict(original)
        kind=row.pop('kind')
        safe=row.pop('safe',False)
        subject=row.pop('subject',None)
        thread=row.pop('thread',None)
        if type(safe)!=bool or kind not in ('held','person','object','scene','record'):
            rows.append(original)
            continue
        if safe and kind!='record':
            row['motion']=dict(kind=kind,subject=subject,thread=thread,safe=True)
        if 'pressure' not in row:
            active=safe and kind in ('held','person','object') and row.get('gesture')
            emphasis=type(row.get('slot'))==int and row['slot'] in targets
            row['pressure']=(3 if emphasis else 2) if active else 0
        rows.append(row)
    return dict(args,observations=rows)


def compact_result(out):
    # CLI only. Keep approval, failure, evidence locations and QA visible.
    if not out.get('engine27') or out.get('status') not in ('proof','done'):return out
    paths=out.get('review_files',[])
    if not paths:return out
    from pathlib import Path
    details={key:out[key] for key in ('review258','visual_review','decision263','review','review28') if out.get(key)}
    if len(json.dumps(details,ensure_ascii=False))<1800:return out
    target=Path(paths[0]).parent/'evidence27.json'
    try:
        with target.open('x',encoding='utf8') as f:json.dump(details,f,ensure_ascii=False,indent=2)
    except OSError:return out
    summary={k:v for k,v in out.items() if k not in details}
    if 'review28' in details:
        import editorial28
        summary['review28']=editorial28.summary(details['review28'])
    summary['evidence27']=str(target)
    summary['decisions27']=[{k:v for k,v in r.items() if k in ('id','method','reason','declined')}
                            for r in details.get('visual_review',[])]
    summary['exchanges27']=[{k:v for k,v in r.items() if k in ('id','status','start','end','backgrounds','reason')}
                            for r in details.get('review258',[])]
    if 'review' in details:summary['qa27']=details['review'].get('qa')
    if 'decision263' in details:summary['selected27']=details['decision263'].get('selected',{})
    return summary
