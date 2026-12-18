"""Minimal local stdio MCP client to demonstrate the actual server without an LLM."""
import sys,subprocess,json
from pathlib import Path
root=Path(__file__).resolve().parents[1]
p=subprocess.Popen([sys.executable,'-B','-u',str(root/'agent.py')],stdin=subprocess.PIPE,stdout=subprocess.PIPE,encoding='utf-8')
def send(method,params,idx=None):
    msg={'jsonrpc':'2.0','method':method,'params':params}
    if idx is not None:msg['id']=idx
    p.stdin.write(json.dumps(msg)+'\n');p.stdin.flush()
    if idx is None:return
    for line in p.stdout:
        data=json.loads(line)
        if data.get('method')=='notifications/progress':print(' ·',data['params']['message'])
        if data.get('id')==idx:
            if 'error' in data:raise RuntimeError(data['error'])
            return data['result']
    raise RuntimeError('服务已退出')
try:
    send('initialize',dict(protocolVersion='2025-06-18',capabilities={},clientInfo=dict(name='zhenxuv Demo Client',version='1.0')),1)
    send('notifications/initialized',{})
    tools=send('tools/list',{},2)['tools']
    print('已连接本机 MCP，共',len(tools),'个工具。正在运行固定演示。')
    show='--show' in sys.argv
    result=send('tools/call',{'name':'frame_text_demo','arguments':{'show':show},'_meta':{'progressToken':'demo'}},3)
    text=result['content'][0]['text']
    if result.get('isError'):raise RuntimeError(text)
    data=json.loads(text)
    print('预览',data['file'],'\n监看',data['viewer'])
    if show:input('按 Enter 结束监看。\n')
    elif '--test' in sys.argv:
        assert not data['viewer']
        assert Path(data['file']).is_file()
        print('PASS')
finally:
    p.stdin.close();p.wait(timeout=10)

