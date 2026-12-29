"""User-run installer. Writes only an isolated server block, never sends config anywhere."""
import json, os, re, shutil, sys, tempfile, tomllib, uuid
from pathlib import Path

root=Path(__file__).resolve().parent
if sys.platform=='darwin':
    sys.path.insert(0,str(root/'runtime'))
    import host
    host.media_path()
home=Path(os.environ.get('CODEX_HOME') or Path.home()/'.codex').expanduser()
cfg=home/'config.toml'
start='# >>> zhenxuv (managed)'
end='# <<< zhenxuv (managed)'
def quoted(s):return json.dumps(str(s),ensure_ascii=False)

def install(mode):
    if mode!='disconnect':
        for name in ('ffprobe','ffmpeg'):
            local=root/'bin'/(name+('.exe' if os.name=='nt' else ''))
            full=Path('/opt/homebrew/opt/ffmpeg-full/bin')/name
            if not shutil.which(name) and not local.is_file() and not full.is_file():
                raise RuntimeError(f'找不到 {name}，请安装 FFmpeg 并加入 PATH，或将这两个程序放在 bin 目录。')
        args=['-B','-u',str(root/'agent.py')]
        server={'command':sys.executable,'args':args}
        ai=os.getenv('FRAME_AI_PYTHON')
        if ai and Path(ai).is_absolute() and Path(ai).is_file():
            server['env']={'FRAME_AI_PYTHON':str(Path(ai))}
        block='\n'.join([start,'[mcp_servers.zhenxuv]','command = '+quoted(sys.executable),
            'args = '+json.dumps(args,ensure_ascii=False),'tool_timeout_sec = 1800',end])+'\n'
        if 'env' in server:
            block=block.replace('\n'+end+'\n','\nenv = { FRAME_AI_PYTHON = '+quoted(server['env']['FRAME_AI_PYTHON'])+' }\n'+end+'\n')
        if mode=='config':
            flash_server=dict(server,env=dict(server.get('env',{}),FRAME_TOOL_PROFILE='flash',PYTHONUTF8='1'))
            kimi_server=dict(server,env=dict(server.get('env',{}),FRAME_TOOL_PROFILE='kimi-flash',PYTHONUTF8='1'))
            for filename,content in [('zhenxuv.kimi-flash.mcp.json',json.dumps({'mcpServers':{'zhenxuv':kimi_server}},ensure_ascii=False,indent=2)),('zhenxuv.flash.mcp.json',json.dumps({'mcpServers':{'zhenxuv':flash_server}},ensure_ascii=False,indent=2)),('zhenxuv.mcp.json',json.dumps({'mcpServers':{'zhenxuv':server}},ensure_ascii=False,indent=2)),('zhenxuv.toml.example',block)]:
                (root/filename).write_text(content,encoding='utf-8')
                print(root/filename)
            print('以上为本机配置文件。豆包工作用户请运行 Run.cmd doubao 或 zsh Run.sh doubao，获取经过自检的连接字段。')
            print('本地 MCP / stdio\ncommand =',sys.executable,'\nargs =',json.dumps(args,ensure_ascii=False))
            return
    old=cfg.read_bytes() if cfg.exists() else b''
    raw=old.decode('utf-8-sig')
    legacy='# >>> FRAME Live (managed)'
    old_end='# <<< FRAME Live (managed)'
    key='zhenxuv'
    if legacy in raw or old_end in raw:
        if start in raw or end in raw:raise ValueError('存在两组受管配置，未修改。')
        key='frame-live'
        raw=raw.replace(legacy,start).replace(old_end,end)
    data=tomllib.loads(raw)
    if start in raw or end in raw:
        if raw.count(start)!=1 or raw.count(end)!=1:raise ValueError('配置标记不完整，未更改文件。')
        clean,n=re.subn('(?ms)^'+re.escape(start)+r'\r?\n.*?^'+re.escape(end)+r'(?:\r?\n|\Z)','',raw)
        if n!=1:raise ValueError('配置标记不完整，未更改文件。')
        prior=tomllib.loads(clean)
        other=data.get('mcp_servers',{}).pop(key,None)
        if not data.get('mcp_servers') and 'mcp_servers' not in prior:data.pop('mcp_servers',None)
        if not other or prior!=data:raise ValueError('此区块中有额外配置，未更改文件。')
    elif mode=='disconnect':
        print('没有检测到本安装程序写入的配置。');return
    else:
        if 'zhenxuv' in data.get('mcp_servers',{}):raise ValueError('存在自行配置的 zhenxuv，已保留原设置。')
        clean=raw
    new=clean
    if mode=='connect':
        new+=('' if not clean or clean.endswith('\n') else '\n')+block
    check=tomllib.loads(new)
    if mode=='connect' and check['mcp_servers']['zhenxuv']!={**server,'tool_timeout_sec':1800}:
        raise ValueError('配置校验失败，未写入。')
    if raw==new:print('配置已是最新。');return
    home.mkdir(parents=True,exist_ok=True)
    if old:
        backup=cfg.with_name('config.toml.zhenxuv-'+uuid.uuid4().hex[:10]+'.bak')
        shutil.copy2(cfg,backup)
        print('原配置已备份至',backup)
    with tempfile.NamedTemporaryFile(dir=home,delete=False) as f:
        temp=Path(f.name);f.write(new.encode('utf-8'))
    try:
        if (cfg.read_bytes() if cfg.exists() else b'')!=old:raise ValueError('配置刚刚被改动，请重试。')
        os.replace(temp,cfg)
    finally:temp.unlink(missing_ok=True)
    print('已更新',cfg)
    print('请重新启动 Codex，开启新对话。')
    if mode=='connect':print('试试说「zhenxuv 怎么用？」')

if __name__=='__main__':
    try:
        mode=sys.argv[1]
        if mode not in ['config','connect','disconnect']:raise ValueError(mode)
        install(mode)
    except Exception as e:
        print('设置未完成。',e);sys.exit(1)

