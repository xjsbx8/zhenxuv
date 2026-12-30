"""Windows: bind a single local STDIO entry to a verified installation. No client writes."""
import sys, os, json, subprocess, tempfile, argparse
from pathlib import Path
ROOT=Path(__file__).resolve().parent
NAME='zhenxuv-connector'

def paths(entry):
    root=Path(entry['root'])
    runtime=Path(entry['runtime'])
    if not all(p.is_absolute() and not str(p).startswith(('\\\\','//')) for p in (root,runtime)):
        raise ValueError('仅支持本机绝对路径')
    api=root/'doubao_stdio.py'
    exe=runtime/'.venv/Scripts/python.exe'
    ai=runtime/'.ai/Scripts/python.exe'
    for f in (exe,api,ai,root/'agent.py',root/'VERSION'):
        if not f.is_file():raise FileNotFoundError(f)
    return exe,api,ai

def launch(entry):
    exe,api,ai=paths(entry)
    return subprocess.call([str(exe),'-B','-u',str(api)],cwd=api.parent,
        stdin=sys.stdin,stdout=sys.stdout,stderr=sys.stderr,
        env=dict(os.environ,FRAME_AI_PYTHON=str(ai),PYTHONUTF8='1',PYTHONDONTWRITEBYTECODE='1'))

def atomic(path,data):
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        temp=Path(f.name)
        f.write(data)
    try:os.replace(temp,path)
    finally:temp.unlink(missing_ok=True)

def read(path):
    return json.loads(path.read_text('utf8'))

def write(path,value):
    atomic(path,json.dumps(value,indent=2,ensure_ascii=False).encode())

def verify(server,entry):
    from setup_doubao import probe
    summary=probe(server)
    messages=[('initialize',dict(protocolVersion='2025-06-18',clientInfo=dict(name='Doubao',version='1'),capabilities={})),
              ('tools/call',dict(name='frame_flow',arguments=dict(action='capabilities')))]
    packet=''.join(json.dumps(dict(jsonrpc='2.0',id=i+1,method=k,params=v))+'\n' for i,(k,v) in enumerate(messages))
    p=subprocess.run([server['command'],*server['args']],input=packet.encode(),capture_output=True,timeout=40,check=True,cwd=tempfile.gettempdir())
    init,result=[json.loads(line)['result'] for line in p.stdout.splitlines()]
    cap=json.loads(result['content'][0]['text'])
    version=(Path(entry['root'])/'VERSION').read_text('utf-8-sig').strip()
    if init['serverInfo']['version']!=version or cap.get('software_version')!=version or 'script' not in cap['vlog23']['phases']:
        raise RuntimeError('版本或定稿入口未通过核对')
    return summary+' · '+cap['version']

def configure(folder,target,runtime,rollback=False):
    from setup_doubao import format_page, check_media
    check_media()
    folder=folder.resolve()
    pointer=folder/'selected.json'
    old=read(pointer) if pointer.exists() else {}
    selected=old.get('previous') if rollback else dict(root=str(target.resolve()),runtime=str(runtime.resolve()))
    if not selected:raise ValueError('没有可用的上一版本')
    exe,api,ai=paths(selected)
    subprocess.run([ai,'-B','-c','import cv2,numpy,PIL'],check=True,timeout=35)
    boot=Path(sys._base_executable).resolve()
    if not boot.is_file():raise FileNotFoundError(boot)
    folder.mkdir(parents=True,exist_ok=True)
    launcher=folder/'stdio.py'
    code=Path(__file__).read_bytes()
    if launcher.exists() and launcher.read_bytes()!=code:
        raise ValueError('已有不同的启动器，请先核对目录')
    if old.get('python') and old['python']!=str(boot):
        if Path(old['python']).is_file():boot=Path(old['python'])
        else:raise ValueError('固定入口的基础 Python 已移除，请重新配置')
    server=dict(command=str(boot),args=[str(launcher)])
    prev=old.get('current') if old.get('current')!=selected else old.get('previous')
    # Check a candidate through exactly the same launcher before committing the pointer.
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        trial=Path(tmp)/'stdio.py'
        trial.write_bytes(code)
        write(trial.with_name('selected.json'),dict(current=selected))
        summary=verify(dict(server,args=[str(trial)]),selected)
    if not launcher.exists():atomic(launcher,code)
    if (read(pointer) if pointer.exists() else {})!=old:raise RuntimeError('连接目标已被更新，请重新核对')
    write(pointer,dict(current=selected,previous=prev,python=str(boot)))
    try:
        if verify(server,selected)!=summary:raise RuntimeError('切换前后核对不一致')
    except BaseException:
        if old:write(pointer,old)
        else:pointer.unlink(missing_ok=True)
        raise
    write(folder/'zhenxuv.doubao.mcp.json',dict(mcpServers=dict(zhenxuv=server)))
    atomic(folder/'zhenxuv.doubao.html',format_page(server,summary).encode())
    print(summary,api.parent,folder,sep='\n')

if __name__=='__main__':
    if Path(__file__).name=='stdio.py':
        sys.exit(launch(read(ROOT/'selected.json')['current']))
    parser=argparse.ArgumentParser()
    parser.add_argument('--target',type=Path,default=ROOT)
    parser.add_argument('--runtime',type=Path)
    parser.add_argument('--folder',type=Path,default=ROOT.parent/NAME)
    parser.add_argument('--rollback',action='store_true')
    args=parser.parse_args()
    configure(args.folder,args.target,args.runtime or args.target,args.rollback)
