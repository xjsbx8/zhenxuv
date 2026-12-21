import subprocess as sp,time,json,secrets
from pathlib import Path
import director_access as access,live_media as lm,media_color as mc,tutorial
def run(out,**cfg):
    mc.write(out/'job.json',dict(out=str(out),**cfg))
    cmd=[lm.ai_python(),'-B',Path(__file__).with_name('teach.py'),out/'job.json']
    if cfg.get('library') and cfg['op']=='production':
        import schedule16
        r=schedule16.supervised(out,'render',cmd,1500)
    else:r=sp.run(cmd,capture_output=True,timeout=1500)
    if r.returncode:raise ValueError(r.stderr.decode('utf8','replace')[-700:])
def command(p,a):
    start=time.time()
    if a['action']=='study':
        p._lesson=None;auth=access.require(p)
        if a.get('lessons') or a.get('choices'):raise ValueError('学习阶段只接收素材')
        ref=lm.media(a['reference'],{'.mp4','.mov','.mkv'})
        target=lm.verified(p.pool[a['source']])
        token=secrets.token_hex(10)
        out=p.folder/'Teaching'/token;out.mkdir(parents=True)
        hashes={str(k):mc.sha256(Path(k)) for k in [ref,target]}
        if len(set(hashes.values()))!=2:raise ValueError('请更换迁移素材')
        run(out,op='scan',reference=str(ref),target=str(target))
        hashes[str(out/'index.json')]=mc.sha256(out/'index.json')
        p._lesson=dict(director_session=auth['session'],token=token,out=out,hashes=hashes,target=str(target),start=start)
        data=json.loads((out/'index.json').read_text('utf8'))
        imgs=sorted((out/'teacher').glob('lessons*.jpg'))+sorted((out/'target').glob('ref*.jpg'))
        return tutorial.message(dict(token=token,teacher=data['teacher']['lines'],examples=data['teacher']['examples'],target=data['target']['lines'],seconds=time.time()-start,next='字幕和示范按零起编号。Agent 自行对照讲解和图组，排除讲师及反例。用 transfer 提交 choices，sentence 为目标句，demo 为示范组，reason 为讲解句，seen 写示范内容，why 写意图与适用理由，caption 为校对字幕。lead 首组原声，follow 跟动作，still 或 release 保持原景。'),[x.read_bytes() for x in imgs])
    state=getattr(p,'_lesson',None)
    if not state or state['token']!=a.get('token'):raise ValueError('请先 study')
    access.require(p,state)
    for path,digest in state['hashes'].items():
        if mc.sha256(Path(path))!=digest:raise ValueError('素材或索引已变更')
    out=state['out']
    music=str(lm.media(a['music_path'],{'.wav','.mp3','.m4a'})) if a.get('music_path') else None
    if not a.get('approved'):raise ValueError('Agent 需审核证据')
    run(out,op='cut',target=state['target'],music=music,choices=a['choices'],font=lm.font_info()['path'])
    p._lesson=None
    report=json.loads((out/'report.json').read_text('utf8'))
    return tutorial.message(dict(report,seconds=time.time()-start,elapsed=time.time()-state['start']),[(out/'review.jpg').read_bytes()])
