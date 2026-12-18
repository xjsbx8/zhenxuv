"""Per-project elapsed spans. Only local phase labels, counts, time, success and revision."""
import json,threading,time,uuid
from pathlib import Path
from contextlib import contextmanager

LOCK=threading.RLock()
EXTERNAL=('agent_plan','human_review','client_export')
FILE='workflow.jsonl'

def append(p,entry):
    with LOCK,(p.folder/FILE).open('a',encoding='utf8') as log:
        print(json.dumps(dict(entry,revision=p.version),separators=(',',':')),file=log)

def record(p,name,start,ok=True,**fields):
    if p is None:return
    end=time.time()
    try:append(p,dict(kind='span',name=name,start=start,end=end,ok=ok,**fields))
    except OSError:pass

@contextmanager
def measured(p,name):
    start=time.time()
    try:yield
    except Exception:
        record(p,name,start,False)
        raise
    else:record(p,name,start)

def union(spans):
    end=None
    total=0
    for a,b in sorted(spans):
        total+=max(0,b-max(a,end if end is not None else a))
        end=max(end if end is not None else a,b)
    return total

def entries(p):
    path=p.folder/FILE
    if not path.exists():return []
    result=[]
    with LOCK,path.open(encoding='utf8') as f:
        for line in f:
            try:
                item=json.loads(line)
                if item.get('kind')=='begin':result=[]
                result.append(item)
            except (ValueError,AttributeError):continue
    return result

def summary(events,now=None):
    if not events:return dict(status='empty')
    start=events[0]['start'] if events[0]['kind']=='begin' else min(e['start'] for e in events)
    end=next((e['end'] for e in events if e['kind']=='finish'),now or time.time())
    spans=[];totals={};external=[];pending={};errors=0;calls=0
    for e in events:
        kind=e['kind']
        if kind=='finish':break
        if kind=='start':pending[e['name']]=e['start']
        if kind=='stop':
            left=pending.pop(e['name'],None)
            if left is None:continue
            window=(max(left,start),min(e['end'],end))
            external.append(window)
        elif kind=='span':
            window=(max(e['start'],start),min(e['end'],end))
            if not e.get('ok',True):errors+=1
            if e.get('tool'):calls+=1
            if not e.get('poll'):spans.append(window)
        else:continue
        key=e['name']
        totals[key]=totals.get(key,0)+max(0,window[1]-window[0])
    elapsed=max(0,end-start)
    covered=union(spans+external)
    operations=[e for e in events if e.get('tool') and e['start']<=end]
    gap=start
    silence=[]
    for e in sorted(operations,key=lambda x:x['start']):
        silence.append(max(0,e['start']-gap))
        gap=max(gap,e['end'])
    return dict(status='finished' if any(e['kind']=='finish' for e in events) else 'running',
                observed_processes=len({e['process'] for e in operations if e.get('process')}),
                frame_open_calls=sum(e['name']=='frame_open' for e in operations),
                longest_between_calls_s=round(max(silence,default=0),3),
                elapsed_s=round(elapsed,3),frame_busy_s=round(union(spans),3),
                external_s=round(union(external),3),unattributed_s=round(max(0,elapsed-covered),3),
                by_stage_s={k:round(v,3) for k,v in totals.items()},pending=list(pending),
                missing_external=[k for k in EXTERNAL if k not in totals],errors=errors,calls=calls,
                note='分项可能重叠。外部区间需宿主显式标记，未归因时间不能推定为模型耗时。结束标记不代表审片通过。')

def command(p,action,phase=None):
    with LOCK:
        events=entries(p)
        now=time.time()
        before=summary(events,now)
        if action not in ('begin','start','stop','report','finish'):raise ValueError('无效计时动作')
        if action=='report':return before
        if action=='begin':
            if before['status']=='running' and (events[0]['kind']=='begin' or before['pending']):raise ValueError('计时已开始')
            entry=dict(kind='begin',start=now)
        else:
            if before['status']!='running':raise ValueError('请先开始计时')
            if action=='finish':
                if before['pending']:raise ValueError('还有未结束的外部环节')
                entry=dict(kind='finish',start=now,end=now)
            else:
                if phase not in EXTERNAL:raise ValueError('请选择计时环节')
                if (phase in before['pending'])!=(action=='stop'):raise ValueError('计时起止不匹配')
                entry=dict(kind=action,name=phase,start=now,end=now)
        append(p,entry)
        return summary(entries(p),now)
