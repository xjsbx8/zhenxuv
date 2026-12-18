"""Local, redacted acceptance log. Never include media, paths, transcripts or submitted Skill text."""
import time,json,re,uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parent
BASE=ROOT/'Projects'/'Flash'
PROCESS=uuid.uuid4().hex[:12]

def log(op,res,started):
    try:
        payload=json.loads(res['content'][0]['text']) if 'content' in res else res
        job=payload.get('job','')
        if not re.fullmatch('[0-9a-f]{32}',job):return
        record=dict(op=op,process=PROCESS,start=started,end=time.time(),status=payload.get('status'))
        with (BASE/job/'calls.jsonl').open('a',encoding='ascii') as f:
            f.write(json.dumps(record)+'\n')
    except (OSError,ValueError,KeyError,TypeError):pass

def read(f):
    try:return json.loads(f.read_text('utf8'))
    except (OSError,ValueError):return {}

def quality(project,op,start):
    try:
        if not re.fullmatch('[0-9a-f]{12}',project):return
        f=ROOT/'Projects'/project/'flash-checks.jsonl'
        with f.open('a',encoding='ascii') as out:
            out.write(json.dumps(dict(op=op,process=PROCESS,start=start,end=time.time()))+'\n')
    except (TypeError,OSError):pass

def entries(f):
    if f.exists():
        for line in f.read_text('ascii',errors='ignore').splitlines():
            try:
                item=json.loads(line)
                if isinstance(item,dict) and all(k in item for k in ('process','op','start','end')):yield item
            except ValueError:pass

def summary(project):
    intervals=[]
    events=list(entries(ROOT/'Projects'/project/'flash-checks.jsonl'))
    for file in BASE.glob('*/state.json'):
        obj=read(file)
        if obj.get('project')!=project:continue
        root=file.parent
        action=read(root/'request.json').get('params',{}).get('action')
        result=read(root/'result.json')
        calls=list(entries(root/'calls.jsonl'))
        events.extend(calls)
        t0=obj['start'];end=obj.get('end')
        intervals.append(dict(start=t0,end=end,action=action,status=obj['status'],
            worker_s=round(end-t0,3) if end else None,
            render_s=result.get('speed',{}).get('seconds'),cached=result.get('speed',{}).get('cached'),
            remux=result.get('speed',{}).get('video_stream_copies'),proof_only=result.get('proof_only'),
            calls=len(calls),waits=sum(c['op']=='wait' for c in calls),processes=len({c['process'] for c in calls}),
            active_s=round(sum(c['end']-c['start'] for c in calls),3)))
    intervals.sort(key=lambda r:r['start'])
    if not intervals:return {}
    first=intervals[0]['start']
    for i,r in enumerate(intervals):
        if i and intervals[i-1]['end']:r['between_s']=round(max(0,r['start']-intervals[i-1]['end']),3)
    first_pass=next((i for i in intervals if i['action']=='finish' and i['status']=='ready'),None)
    start=min([first]+[e['start'] for e in events])
    last=max([i['end'] or i['start'] for i in intervals]+[e['end'] for e in events])
    return dict(project=project,through_last_call_s=round(last-start,3),
        mcp_processes=len({e['process'] for e in events}),logged_calls=len(events),
        first_to_review_s=round(first_pass['end']-first,3) if first_pass else None,
        stages=intervals,note='first_to_review_s 从首次任务启动到首版审片结果落盘。through_last_call_s 截止最近一次任务落盘或已记录调用，含返修、复核与闲置。日志统计成功返回的 frame_flash 和本工程 frame_quality，不含进程被强制结束时未返回的调用。between_s 含模型思考、排队及用户等待，不能当作纯推理。无人工审片与客户端导出。mcp_processes 为不同进程数，不能直接当作断线次数。')

if __name__=='__main__':
    recent={}
    for f in BASE.glob('*/state.json'):
        v=read(f);p=v.get('project')
        if p:recent[p]=max(recent.get(p,0),v['start'])
    if not recent:raise SystemExit('未找到 Flash 工程，请先运行 frame_flash。')
    doc=summary(max(recent,key=recent.get))
    out=ROOT/'Flash-results.json'
    out.write_text(json.dumps(doc,ensure_ascii=False,indent=2),'utf8')
    print('已生成',out)
    print('首次到审片版（秒）',doc['first_to_review_s'])
