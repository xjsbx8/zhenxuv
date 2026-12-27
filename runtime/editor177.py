"""Local visual project generation. Never overwrite the source task."""
import bisect,datetime,json,subprocess as sp,sys,os,shutil,webbrowser,threading
from pathlib import Path
BASE=Path(__file__).resolve().parents[1]
sessions={}
lock=threading.Lock()
def read(p):return json.loads(p.read_text('utf8'))
def save(p,data):
    tmp=p.with_suffix('.tmp')
    tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2),'utf8')
    tmp.replace(p)

def generate(source,d):
    import splice15,transfer_edit as tx,render_book as book,media_color
    for name in ('job.json','report.json','口播精剪.mp4','index.json'):
        if not book.valid(source/name):raise ValueError('任务文件失效 '+name)
    cfg=read(source/'job.json')
    report=read(source/'report.json')
    index=read(source/'index.json')
    clock=splice15.mapping(report);cuts=report['cuts']
    caps,views=splice15.ranges(cuts,clock)
    for kind in ['takes','screens']:
        for k,path in cfg[kind].items():
            if media_color.sha256(Path(path))!=index[kind][k]['digest']:raise ValueError('原素材变化 '+k)
    d.mkdir(parents=True,exist_ok=True)
    media=d/'media';media.mkdir(exist_ok=True)
    n=len(clock);layers=[];assets=[]
    def add(key,title,kind,l,r,x,y,w,h,**extra):
        props=['startFrame','durationFrames','visible','locked']
        if kind!='audio':props+=['x','y','width','height','rotation','opacity']
        if kind=='text':props+=['text','textStyle']
        else:
            props+=['mediaStartFrame']
            if kind=='video':props+=['borderRadius','objectFit','transitionIn','transitionOut','effects']
            name=key+('.wav' if kind=='audio' else '.mp4')
            assets.append(dict(id=key,kind=kind,name=title,relativePath='media/'+name,mimeType='audio/wav' if kind=='audio' else 'video/mp4',durationMs=round((r-l)*1000/30)))
            extra['assetId']=key
        layers.append(dict(id=key,name=title[:155],kind=kind,startFrame=l,durationFrames=r-l,x=x,y=y,width=w,height=h,rotation=0,opacity=1,visible=True,deleted=False,locked=False,allowedEdits=props,**extra))
    def encode(key,gen,indices):
        last=-1;proc=None
        try:
            for i in indices:
                while last<i:im=next(gen);last+=1
                if proc is None:
                    h,w=im.shape[:2]
                    proc=sp.Popen(['ffmpeg','-v','error','-y','-f','rawvideo','-pix_fmt','bgr24','-s',f'{w}x{h}','-r','30','-i','pipe:0','-vf','pad=ceil(iw/2)*2:ceil(ih/2)*2,scale=out_color_matrix=bt709','-colorspace','bt709','-pix_fmt','yuv420p','-preset','veryfast','-crf','15','-g','15',media/(key+'.mp4')],stdin=sp.PIPE)
                proc.stdin.write(im.tobytes())
        finally:
            if proc:
                proc.stdin.close()
                if proc.wait():raise ValueError('图层转码失败')
            gen.close()
        return w,h
    for i,c in enumerate(cuts):
        l,r=[bisect.bisect_left(clock,t) for t in (c['at'],c['at']+c['n'])]
        if r<=l:continue
        key=f'actor-{i+1}'
        base=dict(c,captions=[],views=[],_lift=any(v.get('mode','card')=='card' for v in c['views']))
        encode(key,tx.compose(base,cfg),[x-c['at'] for x in clock[l:r]])
        add(key,'口播 '+c['take'],'video',l,r,0,0,1080,1920)
    for i,(l,r,v) in enumerate(views):
        key=f'screen-{i+1}'
        e=next(c for c in cuts if any(u is v for u in c['views']))
        a,b=v['span'];size=max(1,round((b-a)*30))
        ix=[max(0,min(size-1,round((e['span'][0]+(f-e['at'])/30-a)*30))) for f in clock[l:r]]
        w,h=encode(key,tx.view(v,cfg),ix)
        card=v.get('mode','card')=='card'
        add(key,v.get('seen') or key,'video',l,r,(1080-w)//2,1342-h if card else (1920-h)//2,w,h,borderRadius='24px' if card else '0px',objectFit='fill')
    for i,(l,r,(_,text)) in enumerate(caps):
        add(f'line-{i+1}',text,'text',l,r,38,1355,1004,120,text=text,textStyle=dict(fontSize=min(61,935//max(1,len(text))),color='#fffdf9',textAlign='center',fontWeight=600))
    sp.run(['ffmpeg','-v','error','-y','-i',source/'口播精剪.mp4','-vn','-ar','48000','-t',str(n/30),media/'mix.wav'],check=True)
    add('mix','成片混音','audio',0,n,0,0,0,0)
    seed(d,n,assets,layers,source.name)

def seed(d,n,assets,layers,key):
    canvas=dict(width=1080,height=1920,fps=30)
    import re,hashlib
    ident=key if re.fullmatch(r'[a-zA-Z0-9._-]{1,125}',key) else hashlib.sha256(key.encode('utf8')).hexdigest()[:24]
    artifact=dict(schemaVersion='1',artifactId='zx-'+ident,workflowId='zhenxuv',mode='footage',engine='hyperframes',projectDir='.',compositionId='main',sourceRevision=0,editRevision=0,status='preview-ready',capabilities=dict(preview=False,render=True,editableParameters=[]),canvas=dict(canvas,durationFrames=n),editableLayers=layers,outputs=[],updatedAt=datetime.datetime.now(datetime.timezone.utc).isoformat().replace('+00:00','Z'))
    save(d/'seed.json',dict(title='帧序 · '+key[:10],settings=dict(canvas,durationMs=round(n*1000/30)),artifact=artifact,assets=assets))

def compare(d):
    before=read(d/'seed.json')['artifact']
    f=d/'visualhyper.artifact.json'
    now=read(f) if f.exists() else before
    old={l['id']:l for l in before['editableLayers']}
    changes=[]
    for l in now['editableLayers']:
        prev=old.pop(l['id'],None)
        patch={k:v for k,v in l.items() if k!='allowedEdits' and (not prev or prev.get(k,False if k=='deleted' else None)!=v)}
        if patch:changes.append(dict(id=l['id'],name=l.get('name'),at=l['startFrame']/30,patch=patch))
    changes.extend(dict(id=k,deleted=True) for k in old)
    return dict(folder=str(d),revision=now['editRevision'],layers=len(now['editableLayers']),changes=changes,outputs=[str(f) for f in (d/'outputs').glob('*.mp4') if not f.name.endswith('.part.mp4')])

def launch(d):
    if d in sessions and sessions[d][0].poll() is None:return sessions[d][1]
    node=shutil.which('node')
    if not node:raise ValueError('专业剪辑需要 Node.js 22 或更高版本')
    log=d/'editor.log'
    with log.open('ab') as err:
        proc=sp.Popen([node,BASE/'editor/server.mjs',d],stdin=sp.PIPE,stdout=sp.PIPE,stderr=err,creationflags=getattr(sp,'CREATE_NO_WINDOW',0))
    line=proc.stdout.readline()
    if not line:raise ValueError('编辑器启动失败 '+str(log)+' '+log.read_text('utf8',errors='replace')[-380:])
    url=json.loads(line)['url']
    sessions[d]=(proc,url)
    return url

def command(env,a):
    import flash,live_media
    key=flash.clean_id(a.get('job',''))
    source=env.PROJECTS/'Flash'/key
    d=env.PROJECTS/'Visual'/key
    with lock:
        if a['action']=='editor_diff':
            if not (d/'seed.json').exists():raise ValueError('请先使用 editor 建立工程')
            return compare(d)
        if not (d/'seed.json').exists():
            result=flash.read_result(source)
            if result.get('m18_mode') and result.get('editor') and (Path(result['editor'])/'seed.json').exists():
                if Path(result['editor']).resolve()!=d.resolve():shutil.copytree(result['editor'],d)
            else:
                if result.get('lane')!='15' or result.get('status')!='review':raise ValueError('需要已完成的 Flash direct、patch 或 m18_perform 任务')
                run=sp.run([live_media.ai_python(),'-B',__file__,'build',source,d],capture_output=True)
                if run.returncode:raise ValueError(run.stderr.decode('utf8','replace')[-900:])
        url=launch(d)
        if a.get('show') is True:webbrowser.open(url)
        return dict(url=url,**compare(d))

if __name__=='__main__':
    if sys.argv[1]=='build':generate(Path(sys.argv[2]),Path(sys.argv[3]))
    else:
        d=Path(sys.argv[1]).resolve()
        url=launch(d);print(url,flush=True)
        if '--show' in sys.argv:webbrowser.open(url)
        sessions[d][0].wait()

