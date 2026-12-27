"""Short HDR edits share the unmodified output of the delivery filter graph."""
import os,sys,time,subprocess as sp,hashlib,json,shutil,contextlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import numpy as np
SIZE=1080*1920*3
def options():
    return ['-hwaccel','d3d11va'] if sys.platform=='win32' and os.getenv('ZX_ANALYSIS_CPU')!='1' else []
def frames(e):
    return e['end']-e['start']
def spec(cfg,e):
    from studio import picture_scale
    k=e.get('picture_take',e['take'])
    f=Path(cfg['files'][k]).resolve()
    stat=f.stat()
    chain=','.join(x for x in ('fps=30',picture_scale(e),cfg['chains'][k],'tpad=stop_mode=clone:stop_duration=0.1') if x)
    return [str(f),stat.st_size,stat.st_mtime_ns,stat.st_ctime_ns,e.get('picture_start',e['start']),frames(e),chain]
def checksum(path):
    with path.open('rb') as src:return hashlib.file_digest(src,'sha256').hexdigest()
def prepare(folder,s):
    folder.mkdir(exist_ok=True)
    path=folder/(hashlib.sha256(json.dumps(s).encode()).hexdigest()+'.bgr')
    side=path.with_suffix('.json')
    size=s[5]*SIZE
    if path.is_file() and side.is_file() and path.stat().st_size==size:
        try:
            entry=json.loads(side.read_text('utf8'))
            if entry['digest']==checksum(path):
                return path,dict(entry,hit=True)
        except (KeyError,ValueError):pass
    if shutil.disk_usage(folder).free<size+1500_000_000:return
    part=path.with_suffix('.part')
    try:
        for opts in ([options(),[]] if options() else [[]]):
            cmd=['ffmpeg','-nostdin','-v','error','-xerror','-threads','4',*opts,'-ss',str(s[4]/30),'-i',s[0],'-an','-vf',s[6],'-frames:v',str(s[5]),'-pix_fmt','bgr24','-f','rawvideo','-']
            with part.open('wb') as out:
                rc=sp.run(cmd,stdout=out,stderr=sp.PIPE,timeout=max(90,s[5]*2)).returncode
            if rc or part.stat().st_size!=size:continue
            entry=dict(frames=s[5],backend=opts[-1] if opts else 'cpu',digest=checksum(part),hit=False)
            part.replace(path)
            side.write_text(json.dumps(entry),'utf8')
            return path,entry
    finally:part.unlink(missing_ok=True)

def stage(cfg,events,base,track):
    # Only cache small, fixed-source HDR reels. All other paths use the existing decoder.
    t=time.monotonic()
    jobs=[]
    used=0
    folder=base/'frames207'
    with ThreadPoolExecutor(max_workers=1) as pool:
        for e in events:
            if (os.getenv('ZX_HDR_CACHE')=='0' or e.get('visual_span') or e.get('evidence_take')
                or e.get('motion20') or 'tonemap=' not in (cfg.get('chains',{}).get(e['take']) or '')):continue
            s=spec(cfg,e)
            if used+s[5]*SIZE>3_200_000_000:continue
            used+=s[5]*SIZE
            jobs.append((e,s,pool.submit(prepare,folder,s)))
        track()
        tracked=time.monotonic()-t
    report=[]
    for e,s,task in jobs:
        try:value=task.result()
        except (OSError,sp.SubprocessError):continue
        if not value or spec(cfg,e)!=s:continue
        path,record=value
        e['_raw207']=path
        report.append(record)
    meta=dict(tracking_s=round(tracked,3),stage_s=round(time.monotonic()-t,3),frames=report)
    (base/('export207.json' if cfg.get('op')=='perform' else 'preview207.json')).write_text(json.dumps(meta,indent=2),'utf8')

def read(e,indices):
    with e['_raw207'].open('rb') as f:
        for i in indices:
            if not 0<=i<frames(e):raise ValueError('采样越界')
            f.seek(i*SIZE)
            yield i,np.fromfile(f,dtype=np.uint8,count=SIZE).reshape(1920,1080,3)

@contextlib.contextmanager
def source(e,cmd):
    if '_raw207' in e:
        with e['_raw207'].open('rb') as f:yield f
    else:
        with sp.Popen(cmd,stdout=sp.PIPE) as reader:
            yield reader.stdout
            if reader.wait():raise ValueError('解码失败')

def release(events):
    for e in events:
        if '_raw207' in e:
            p=e.pop('_raw207')
            p.unlink(missing_ok=True)
            p.with_suffix('.json').unlink(missing_ok=True)

