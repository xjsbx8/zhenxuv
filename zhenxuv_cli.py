"""One-shot local bridge for file-backed frame_flow jobs. No client registration."""
from pathlib import Path
import sys, os, subprocess as sp, json, base64, tempfile

ROOT=Path(__file__).resolve().parent

def loads(s):
    def unique(items):
        obj={}
        for k,v in items:
            if k in obj:raise ValueError('重复字段 '+k)
            obj[k]=v
        return obj
    return json.loads(s,object_pairs_hook=unique)

def request(arg):
    if arg=='check':return dict(action='capabilities',scene='vlog')
    if arg=='help':return dict(action='catalog',tool='frame_flow')
    if arg=='catalog':return dict(action='capabilities')
    path=Path(arg)
    if path.suffix.lower()!='.json' or not path.is_file() or path.stat().st_size>2_000_000:
        raise ValueError('请指定本机任务 JSON 文件，或使用 check、help、catalog')
    a=loads(path.read_text('utf-8-sig'))
    if isinstance(a,dict) and 'action' not in a and 'user_request' in a:
        a['action']='auto'
    if not isinstance(a,dict) or a.get('action') not in ('auto','vlog','route','create','audit','capabilities','catalog'):
        raise ValueError('仅支持 frame_flow 的 auto、vlog、route、create、audit、capabilities、catalog')
    if 'tool' in a and a['action']!='catalog':
        raise ValueError('本地入口只调度标准流程，不支持自定义 tool')
    if isinstance(a.get('args_json'),dict):
        a['args_json']=json.dumps(a['args_json'],ensure_ascii=False,allow_nan=False)
    return a

def call(a):
    ai=ROOT/'.ai'/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
    env=dict(os.environ,PYTHONUTF8='1',PYTHONNOUSERSITE='1',PYTHONDONTWRITEBYTECODE='1')
    env.setdefault('FRAME_AI_PYTHON',str(ai) if ai.is_file() else sys.executable)
    messages=[dict(id=1,method='initialize',params=dict(protocolVersion='2025-06-18',capabilities={},clientInfo=dict(name='zhenxuv-local',version='1'))),
              dict(method='notifications/initialized',params={}),
              dict(id=2,method='tools/call',params=dict(name='frame_flow',arguments=a))]
    wire=''.join(json.dumps(dict(m,jsonrpc='2.0'),allow_nan=False)+'\n' for m in messages)
    proc=sp.run([sys.executable,'-B','-u',str(ROOT/'doubao_stdio.py')],input=wire.encode(),stdout=sp.PIPE,
                env=env,cwd=ROOT,check=True)
    replies={r['id']:r for r in map(json.loads,proc.stdout.splitlines()) if 'id' in r}
    if 2 not in replies:raise RuntimeError('未收到帧序答复')
    if 'error' in replies[2]:raise RuntimeError(replies[2]['error']['message'])
    result=replies[2]['result']
    if result.get('isError'):raise RuntimeError(result['content'][0]['text'][:600])
    return result['content']

def unpack(content,base):
    images=[];data=[];folder=None
    for b in content:
        if b['type']=='image':
            if folder is None:
                base.mkdir(exist_ok=True,parents=True)
                folder=Path(tempfile.mkdtemp(prefix='review-',dir=base))
            path=folder/(str(len(images)+1)+('.png' if b.get('mimeType')=='image/png' else '.jpg'))
            path.write_bytes(base64.b64decode(b['data'],validate=True))
            images.append(str(path))
        elif b['type']=='text':
            try:data.append(json.loads(b['text']))
            except ValueError:data.append(b['text'])
    if not data:raise RuntimeError('帧序没有返回任务状态')
    out=dict(data[0]) if isinstance(data[0],dict) else dict(message=data[0])
    if len(data)>1:out['extra']=data[1:]
    if images:out['review_files']=images
    return out

def main(arg):
    import time
    began=time.monotonic()
    os.environ['ZHENXUV_CLI_START27']=str(time.time())
    sys.path.insert(0,str(ROOT/'runtime'))
    import bridge27
    params=request(arg)
    def send(a):return unpack(call(a),ROOT/'Projects'/'LocalReviews')
    out=send(params)
    if params.get('wait_seconds')!=0:
        out=bridge27.until_decision(out,ROOT/'Projects'/'Vlog23',send,max(0,110-(time.monotonic()-began)))
    out=bridge27.compact_result(out)
    if arg=='check':
        if (out.get('software_version')!=(ROOT/'VERSION').read_text('utf8').strip()
            or 'script' not in out.get('vlog23',{}).get('phases',[])):raise RuntimeError('帧序版本或定稿能力未通过验证')
        out.update(mode='local_cli',connector_verified=False,entry=str(ROOT/'zhenxuv.cmd'))
    print(json.dumps(out,ensure_ascii=False))
    return int(out.get('status') in ('failed','error','blocked'))

if __name__=='__main__':
    try:
        if len(sys.argv)>2:raise ValueError('每次只接收一个 JSON 文件路径')
        sys.exit(main(sys.argv[1] if len(sys.argv)>1 else 'check'))
    except Exception as exc:
        print(json.dumps(dict(status='error',message=str(exc)[:650]),ensure_ascii=False))
        sys.exit(1)
