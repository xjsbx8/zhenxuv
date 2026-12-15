"""Local read-only technical scan. Files, paths and metadata are untrusted data."""
import hashlib,json,math,os,re,shutil,subprocess,time
from pathlib import Path
from fractions import Fraction
import live_media as lm

EXT={'.mp4','.mov','.mkv','.webm','.m4v','.avi'}
REV='scan-v1'

def sha(f):
    with Path(f).open('rb') as fp:return hashlib.file_digest(fp,'sha256').hexdigest()

def local(path):
    if str(path).startswith(('//','\\\\')):raise ValueError('仅支持本地路径')
    path=Path(path).resolve(strict=True)
    if str(path).startswith(('//','\\\\')):raise ValueError('仅支持本地路径')
    return path

def files(directory):
    root=local(directory)
    if not root.is_dir():raise ValueError('请选择本地目录')
    paths=sorted((p for p in root.iterdir() if p.suffix.lower() in EXT and not p.is_symlink() and p.is_file() and p.resolve().parent==root),key=lambda p:p.name.casefold())
    if not 1<=len(paths)<=500:raise ValueError('每批 1–500 个视频，只读取当前目录')
    return paths

def probe(path):
    data=json.loads(lm.cmd(['ffprobe','-v','error',*lm.RESTRICT,'-show_streams','-show_format','-of','json',path],timeout=40))
    streams=data['streams']
    video=next(s for s in streams if s['codec_type']=='video' and not s.get('disposition',{}).get('attached_pic'))
    audios=[s for s in streams if s['codec_type']=='audio']
    audio=audios[0] if audios else {}
    dur=float(video.get('duration') or data['format']['duration'])
    if not 0<dur<=3600:raise ValueError('视频时长不在单条 1 小时内')
    w,h=video['width'],video['height']
    if max(w,h)>8192 or w*h>34000000:raise ValueError('源分辨率过高')
    if any(float(s.get('rotation',0))%180 for s in video.get('side_data_list',[])):w,h=h,w
    return dict(duration=round(dur,5),w=w,h=h,aspect='横屏' if w>h else '竖屏' if h>w else '方形',
                fps=round(float(Fraction(video['avg_frame_rate'])),5),codec=video['codec_name'],
                video_index=video['index'],audio_tracks=len(audios),streams=len(streams),
                declared_frames=int(video.get('nb_frames') or 0),audio_codec=audio.get('codec_name'),
                audio_duration=float(audio.get('duration',0)),rate=int(audio.get('sample_rate',0)),
                channels=audio.get('channels',0),start=float(video.get('start_time',0)),
                audio_start=float(audio.get('start_time',0)),transfer=video.get('color_transfer'))

def ranges(log,a,b,end):
    # Paired starts/ends from FFmpeg filters, seconds relative to the input timeline.
    active=None;rows=[]
    for key,val in re.findall(r'\b('+a+'|'+b+r')[:=]\s*(-?[\d.]+(?:e[+-]?\d+)?)',log):
        if key==a:active=max(0,float(val))
        elif active is not None:
            if float(val)>active:rows.append([round(active,4),round(float(val),4)])
            active=None
    if active is not None and active<end:rows.append([round(active,4),round(end,4)])
    return rows

def scan(path):
    path=local(path)
    m=probe(path)
    # Native PTS retained. The small grayscale stream is a signature, not the editing source.
    cmd=['ffmpeg','-nostdin','-hide_banner','-nostats','-xerror','-threads','2',*lm.RESTRICT,'-i',str(path),
         '-filter_threads','1','-map','0:'+str(m['video_index']),'-an','-vf',
         'scale=64:36:flags=area,format=gray,blackdetect=d=0.16:pix_th=0.028:pic_th=0.99,freezedetect=n=-58dB:d=1.2',
         '-fps_mode','passthrough','-pix_fmt','gray','-f','rawvideo','pipe:1']
    if m['audio_tracks']:
        cmd+=['-map','0:a:0','-vn','-af','silencedetect=n=-55dB:d=0.5,loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json','-f','null','-']
    # Avoid buffering decoded pictures in memory, including unusually long input streams.
    import tempfile
    with tempfile.TemporaryFile() as fp:
        cp=subprocess.run(cmd,stdout=fp,stderr=subprocess.PIPE,timeout=1800,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        log=cp.stderr.decode('utf8','replace')
        if cp.returncode:raise ValueError('解码失败 '+log[-320:])
        n=fp.tell()
        if not n or n%2304:raise ValueError('视频帧数据不完整')
        fp.seek(0);m.update(frames=n//2304,visual=hashlib.file_digest(fp,'sha256').hexdigest())
    m['black']=ranges(log,'black_start','black_end',m['duration'])
    m['freeze']=ranges(log,'freeze_start','freeze_end',m['duration'])
    m['silence']=ranges(log,'silence_start','silence_end',m['audio_duration'] or m['duration'])
    if m['audio_tracks']:
        raw=re.findall(r'\{\s*"input_i".*?\}',log,re.S)
        if not raw:raise ValueError('缺少响度测量')
        data=json.loads(raw[-1])
        for dst,key in [('lufs','input_i'),('peak','input_tp')]:
            value=float(data[key]);m[dst]=value if math.isfinite(value) else None
    return m

def write(path,data):
    import uuid
    tmp=path.with_name('.'+uuid.uuid4().hex+'.tmp')
    tmp.write_text(json.dumps(data,ensure_ascii=False,indent=1,allow_nan=False),'utf8')
    os.replace(tmp,path)

def collect(directory,folder,workers=2,progress=None):
    from concurrent.futures import ThreadPoolExecutor,as_completed
    paths=files(directory)
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    t=time.perf_counter();rows=[];first={};jobs={}
    for i,path in enumerate(paths,1):
        r=dict(id='V%03d'%i,name=path.name);rows.append(r)
        try:
            digest=sha(path);r['sha256']=digest
            if digest in first:r['duplicate']=first[digest]['id']
            else:first[digest]=r;jobs[path]=r
        except OSError:r['error']='文件不可读'
    def run(path):
        r=jobs[path]
        try:
            m=scan(path)
            if sha(path)!=r['sha256']:raise ValueError('扫描期间素材已变化')
            r['media']=m
        except Exception as e:r['error']=type(e).__name__+' '+str(e)[:350]
        write(folder/(r['id']+'.json'),r)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for i,f in enumerate(as_completed([pool.submit(run,path) for path in jobs]),1):
            f.result()
            if progress:progress(i,len(jobs),'解码与检测 · '+str(i)+' / '+str(len(jobs)))
    for r in rows:
        if 'duplicate' in r and 'error' in first[r['sha256']]:r['error']='同内容原件不可用'
    data=dict(rev=REV,seconds=round(time.perf_counter()-t,3),rows=rows)
    write(folder/'scan.json',data)
    return data
