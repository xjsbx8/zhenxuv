"""zhenxuv 3.4 M01–M08. Local ingest, source-time maps and a Rec.709 working space.

Source dictionaries always identify the original file. Only ephemeral views passed
to the preview renderer may identify a proxy. Never trust a saved filter string.
"""
from __future__ import annotations
import gzip
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import time
import uuid
from array import array
from fractions import Fraction
from functools import lru_cache
from pathlib import Path
from threading import RLock, BoundedSemaphore

ROOT = Path(__file__).resolve().parents[1]
REV = 'frame34-media-01.2'
FPS = 30
SAMPLE_RATE = 48000
RESTRICT = ['-protocol_whitelist','file','-format_whitelist',
            'mov,matroska,webm,avi,flv,mpegts,mpeg,asf,ogg,wav,mp3,aac,flac,aiff']
OUTPUT = ['-color_primaries','bt709','-color_trc','bt709','-colorspace','bt709','-color_range','tv']
STAMP = 'setparams=range=limited:color_primaries=bt709:color_trc=bt709:colorspace=bt709'
CFR = 'fps=30:start_time=0:round=near'
# preset = (primaries, transfer, YUV matrix)
PRESETS = {
    'rec709': ('bt709','bt709','bt709'),
    'hlg': ('bt2020','arib-std-b67','bt2020nc'),
    'pq': ('bt2020','smpte2084','bt2020nc'),
    'rec2020_sdr': ('bt2020','bt709','bt2020nc'),
    'rec2020_10': ('bt2020','bt2020-10','bt2020nc'),
    'rec2020_12': ('bt2020','bt2020-12','bt2020nc'),
    'ntsc': ('smpte170m','smpte170m','smpte170m'),
    'pal': ('bt470bg','bt709','bt470bg'),
    'srgb': ('bt709','iec61966-2-1','bt709'),
    'p3_srgb': ('smpte432','iec61966-2-1','bt709'),
}
FIELDS = ('color_primaries','color_transfer','color_space','color_range')
LOCKS = [RLock() for _ in range(32)]
_D3D_SLOT = BoundedSemaphore(1)

def run(program,*args,timeout=7200):
    from live_media import cmd
    return cmd([shutil.which(program) or program,*args],timeout=timeout)

def sha256(path):
    with Path(path).open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()

def key(*items):
    return hashlib.sha256(json.dumps(items,sort_keys=True).encode()).hexdigest()[:28]

def write(path,data):
    tmp=path.with_name(uuid.uuid4().hex+'.tmp')
    try:
        tmp.write_text(json.dumps(data,ensure_ascii=False,allow_nan=False,indent=2),'utf-8')
        os.replace(tmp,path)
    finally:
        tmp.unlink(missing_ok=True)

def binaries():
    result=[]
    for name in ('ffmpeg','ffprobe'):
        p=shutil.which(name)
        if not p: raise ValueError('需要本地 '+name)
        st=os.stat(p)
        result.append((p,st.st_size,st.st_mtime_ns))
    return tuple(result)

@lru_cache(4)
def versions(signature):
    data={}
    for program,identity in zip(('ffmpeg','ffprobe'),signature):
        raw=run(program,'-version')
        data[program]=raw.decode('utf8','replace').splitlines()[0]
        data[program+'_build']=hashlib.sha256(raw).hexdigest()
    return data

@lru_cache(4)
def capabilities(signature):
    filters=run('ffmpeg','-hide_banner','-filters').decode('utf8','replace')
    sides=run('ffmpeg','-hide_banner','-h','filter=sidedata').decode('utf8','replace')
    return set(re.findall(r'^\s*\S{2,4}\s+(\w+)\s+',filters,re.M)),sides

def read_streams(path):
    j=json.loads(run('ffprobe','-v','error',*RESTRICT,'-show_streams','-show_entries',
                     'format=duration,start_time,format_name','-of','json',path))
    streams=j.get('streams',[])
    v=next((s for s in streams if s['codec_type']=='video' and not s.get('disposition',{}).get('attached_pic')), {})
    a=next((s for s in streams if s['codec_type']=='audio'),{})
    fmt=j.get('format',{})
    dur=float(fmt.get('duration',0))
    if not .1<=dur<=14400 or not (v or a): raise ValueError('素材需要 0.1 秒到 4 小时的音视频流')
    return fmt,v,a

def basic(fmt,v,a):
    rot=next((s['rotation'] for s in v.get('side_data_list',[]) if 'rotation' in s),
             v.get('tags',{}).get('rotate',0))
    w,h=v.get('width',0),v.get('height',0)
    if round(float(rot))%180==90: w,h=h,w
    return dict(duration=math.floor(float(fmt['duration'])*1000)/1000,w=w,h=h,audio=bool(a))

def bit_depth(v):
    pix=v.get('pix_fmt','')
    match=re.search(r'(?:p|gray|xyz|gbrap?)(9|10|12|14|16)(?:be|le)?$',pix)
    if match: return int(match[1])
    if re.match(r'^[pxy]0?10',pix):return 10
    raw=str(v.get('bits_per_raw_sample',0))
    return int(raw) if raw.isdigit() and int(raw)>0 else 8 if pix else None

def metadata(fmt,v,a):
    desc={'format':fmt.get('format_name'),'start_time':fmt.get('start_time','0'),
          'audio':{k:a.get(k) for k in ('index','codec_name','sample_rate','channels','start_time','time_base')} if a else None}
    if not v:return desc
    for k in ('index','codec_name','codec_tag_string','width','height','pix_fmt','time_base',
              'avg_frame_rate','r_frame_rate','sample_aspect_ratio','duration','nb_frames',*FIELDS):
        desc[k]=v.get(k)
    desc['video_start']=v.get('start_time','0')
    desc['bit_depth']=bit_depth(v)
    desc['rotation']=int(float(v.get('tags',{}).get('rotate',0)))
    for sd in v.get('side_data_list',[]):
        if 'rotation' in sd:desc['rotation']=int(round(float(sd['rotation'])))
        if 'dv_profile' in sd or 'dovi' in sd.get('side_data_type','').lower():
            desc['dolby_vision']={k:sd.get(k) for k in ('dv_profile','dv_level','rpu_present_flag','el_present_flag','bl_present_flag','dv_bl_signal_compatibility_id')}
    if v.get('codec_tag_string') in ('dvh1','dvhe','dvav','dva1','dav1'):
        desc.setdefault('dolby_vision',{})
    return desc

def probe(path):
    fmt,v,a=read_streams(path)
    return dict(**basic(fmt,v,a),stream=metadata(fmt,v,a))

def determine(desc,override=None,builtin=False):
    """Conflicts can be previewed, but final output always needs a resolved interpretation."""
    if 'width' not in desc:return dict(state='ready',route='audio',issues=[])
    issues=list(desc.get('frame_conflicts',[]))
    p,t,m,r=(desc.get(k) for k in FIELDS)
    rgb=bool(re.match('(?:gbr|rgb|bgr|argb|rgba|bgra|abgr)',desc.get('pix_fmt') or ''))
    if rgb and m in (None,'unknown','gbr'):m='gbr'
    if rgb and not r:r='pc'
    if not r and (desc.get('pix_fmt') or '').startswith('yuvj'):r='pc'
    dv=desc.get('dolby_vision')
    if dv is not None:
        compat=dv.get('dv_bl_signal_compatibility_id')
        ok=(dv.get('dv_profile')==8 and compat in (1,4) and dv.get('bl_present_flag')==1
            and dv.get('el_present_flag')==0 and desc.get('codec_name')=='hevc' and desc.get('bit_depth')==10)
        if not ok:
            return dict(state='blocked',route='unsupported_dolby_vision',dynamic_metadata=False,
                        issues=['Dolby Vision 配置没有经过验证的兼容底层，请换源或先转码为已正确标记的 SDR/HLG/PQ。'])
        expected='hlg' if compat==4 else 'pq'
        if (p,t,m)!=PRESETS[expected] or r not in ('tv','pc') or issues:
            return dict(state='blocked',route='conflicting_dolby_vision',dynamic_metadata=False,
                        issues=['Dolby Vision 兼容层标记不符，无法可靠解码，请换源或转码。'])
        if override and override['preset']!=expected:raise ValueError('不得更改 Dolby Vision 底层的传递函数')
    for k,value in zip(FIELDS,(p,t,m,r)):
        if value in (None,'unknown','unspecified','reserved'):issues.append(k+' 缺失')
    if r not in ('pc','tv',None,'unknown'):issues.append('不支持的量程 '+str(r))
    match=next((n for n,(pp,tt,mm) in PRESETS.items() if (p,t)==(pp,tt) and m==('gbr' if rgb else mm)),None)
    if not match:issues.append('原色、传递函数与矩阵缺失、冲突或不在支持列表')
    guess={'smpte2084':'pq','arib-std-b67':'hlg','bt2020-10':'rec2020_10','bt2020-12':'rec2020_12'}.get(
        t,'rec2020_sdr' if p=='bt2020' else 'rec709')
    preset=match or guess
    rng='full' if r=='pc' else 'limited'
    state='pending' if issues else 'ready'
    if builtin and issues and dv is None and not desc.get('frame_conflicts'):
        # Only hash-pinned demo assets under sample/, never similarly named user clips.
        if not any((p,t,m)):
            state='sample'
        elif (p,t,m,r)==('bt709','iec61966-2-1',None,'tv'):
            preset='srgb'
            state='sample'
    if override:
        preset=override['preset'];rng=override['range']
        if preset not in PRESETS or rng not in ('full','limited'):raise ValueError('色彩解释无效')
        state='confirmed'
    pp,tt,mm=PRESETS[preset]
    if rgb:mm='gbr'
    hdr=preset in ('pq','hlg')
    route='tone_map' if hdr else 'gamut' if preset!='rec709' or rgb else 'range_only' if rng=='full' else 'passthrough'
    cfg=dict(state=state,route=route,preset=preset,range=rng,primaries=pp,transfer=tt,matrix=mm,
             issues=issues,dynamic_metadata=False)
    if hdr:cfg['peak_nits']=int((override or {}).get('peak_nits',1000))
    if dv is not None:cfg['compatible_base']='DV 8.'+str(compat)+' / '+preset.upper()
    return cfg

def filter_for(cfg):
    if cfg['state']=='blocked':raise ValueError(' '.join(cfg['issues']))
    if cfg['route']=='audio':return ''
    cols=[]
    if cfg['route']!='passthrough':
        filters,sides=capabilities(binaries())
        hdr=cfg['route']=='tone_map'
        if 'zscale' not in filters or (hdr and 'tonemap' not in filters):
            raise ValueError('需要包含 zscale 和 tonemap 的 FFmpeg，缺少滤镜时禁止跳过转换')
        inp='zscale=pin={primaries}:tin={transfer}:min={matrix}:rin={range}'.format(**cfg)
        out='p=bt709:t=bt709:m=bt709:r=limited:dither=error_diffusion'
        if hdr:
            peak=cfg['peak_nits']/100
            cols += [inp+':p=bt2020:t=linear:m=gbr:r=full:npl=100','format=gbrpf32le','zscale=p=bt709',
                     f'tonemap=tonemap=hable:desat=0:peak={peak:g}',
                     'zscale='+out+':npl=100']
        else:cols.append(inp+':'+out)
        for side in ('MASTERING_DISPLAY_METADATA','CONTENT_LIGHT_LEVEL','DYNAMIC_HDR_PLUS','DOVI_RPU_BUFFER','DOVI_METADATA','DYNAMIC_HDR_VIVID'):
            if side in sides:cols.append('sidedata=mode=delete:type='+side)
    cols.append('format=yuv420p')
    if cfg['route'] in ('gamut','tone_map'):
        cols.extend(['limiter=min=16:max=235:planes=1','limiter=min=16:max=240:planes=6'])
    cols.append(STAMP)
    return ','.join(cols)

def video_chain(m):
    chain=STAMP if m.get('_proxy_view') else filter_for(m['color'])
    if m.get('_look'):
        from grading import filters
        chain+=','+filters(m['_look'])
    return chain

def stream_id(m):
    return str(0 if m.get('_proxy_view') else m['stream']['index'])

def preview_file(m,folder):
    """All analysis readers use the same working-space pixels as the editor."""
    from live_media import verified
    src=verified(m)
    if m.get('color',{}).get('state')=='blocked':raise ValueError(' '.join(m['color']['issues']))
    if m.get('proxy_deferred') and not m.get('proxy'):ensure_proxy(m,folder)
    if not m.get('proxy'):return src
    path=Path(folder)/m['proxy']['file']
    if not valid_proxy(path,m['proxy']):raise ValueError('代理已变化，请重新打开工程重建')
    return path

def shared_cache_dir(folder=None):
    try:
        if folder is not None:
            root=Path(folder).resolve().parent
        else:
            import sys
            ag=sys.modules.get('agent')
            if ag is not None and getattr(ag,'PROJECTS',None):
                root=Path(ag.PROJECTS).resolve()
            else:
                import intelligence
                root=Path(intelligence.HOME).resolve()
        base=root/'_shared'
        base.mkdir(parents=True,exist_ok=True)
        return base
    except Exception:return None

def sibling_caches(folder,filename):
    # Check O(1) shared content-addressed cache first, then exact content-keyed sibling project caches.
    sc=shared_cache_dir(folder)
    if sc is not None:
        cand=sc/filename
        try:
            if cand.is_file() and cand.resolve()==cand:yield cand
        except OSError:pass
    root=folder.parent.resolve()
    if not re.fullmatch('[0-9a-f]{12}',folder.name):return
    for child in root.iterdir():
        if child.name==folder.name or not re.fullmatch('[0-9a-f]{12}',child.name):continue
        path=child/'cache'/filename
        try:
            if path.is_file() and path.resolve()==path:yield path
        except OSError:continue

def indexed_timing(src,desc,folder,token):
    name='times-'+token+'.json.gz'
    stamp=name+'.meta'
    path=folder/'cache'/name
    for marker in sibling_caches(folder,stamp):
        try:
            saved=json.loads(marker.read_text('utf8'))
            timing=saved['timing']
            origin=marker.with_name(name)
            if (origin.resolve()!=origin or saved['token']!=token or timing['file']!='cache/'+name
                    or key(token,timing,saved['colors'],saved['conflicts'],sha256(origin))!=saved['checksum']):continue
            with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
                staged=Path(tmp)/name
                shutil.copyfile(origin,staged)
                if key(token,timing,saved['colors'],saved['conflicts'],sha256(staged))!=saved['checksum']:continue
                os.replace(staged,path)
            write(path.with_name(stamp),saved)
            desc.update(frame_colors=saved['colors'],frame_conflicts=saved['conflicts'])
            return timing
        except (ValueError,OSError,KeyError,TypeError):continue
    timing=scan_timing(src,desc,folder,token)
    colors=desc['frame_colors'];flags=desc['frame_conflicts']
    meta_rec=dict(token=token,timing=timing,colors=colors,conflicts=flags,
          checksum=key(token,timing,colors,flags,sha256(path)))
    write(path.with_name(stamp),meta_rec)
    return timing

def copy_proxy(m,folder,staged,manifest):
    token=m['media_key']
    for marker in sibling_caches(folder,manifest.name):
        try:
            data=json.loads(marker.read_text('utf8'))
            origin=marker.with_suffix('.mov')
            if (origin.resolve()!=origin or data['key']!=token or data['source_sha256']!=m['sha256']
                    or data['file']!='cache/'+origin.name or not data.get('proxy_sha256')
                    or origin.stat().st_size!=data['bytes']):continue
            shutil.copyfile(origin,staged)
            if sha256(staged)!=data['proxy_sha256']:continue
            _,v,a=read_streams(staged)
            if bool(m['w'])!=bool(v) or bool(m['audio'])!=bool(a):continue
            return v
        except (ValueError,OSError,KeyError,TypeError):continue
    return None

def _read_hw_log(lines,desc):
    """Accept a complete 1:1 decoded frame log only. No time interpolation."""
    count=int(desc['nb_frames'])
    tb=Fraction(desc['time_base'])
    stamps=array('q')
    configured=False
    pending=False
    for raw in lines:
        if not raw.startswith(b'[Parsed_showinfo_'):continue
        line=raw.partition(b'] ')[2].strip()
        if line.startswith(b'config in time_base:'):
            if configured or Fraction(line.split(b': ',1)[1].split(b',',1)[0].decode('ascii'))!=tb:
                raise ValueError('unexpected decoder time base')
            configured=True
        elif line.startswith(b'n:'):
            row=re.match(rb'n:\s*(\d+)\s+pts:\s*(-?\d+)\s',line)
            if not configured or pending or not row or int(row[1])!=len(stamps) or b' fmt:d3d11 ' not in line:
                raise ValueError('incomplete hardware decode')
            value=int(row[2])
            if (stamps and value<=stamps[-1]) or len(stamps)>=count:
                raise ValueError('invalid frame order')
            stamps.append(value)
            pending=True
        elif line.startswith(b'color_range:'):
            values=dict(part.split(':',1) for part in line.decode('ascii').split())
            values['color_transfer']=values.pop('color_trc',None)
            if not pending or any(values.get(k)!=desc[k] for k in FIELDS):
                raise ValueError('missing or inconsistent frame colors')
            pending=False
    if pending or not stamps or len(stamps)!=count:raise ValueError('frame count mismatch')
    return stamps

def _hardware_timing(path,desc):
    """Offload one large HEVC scan. CPU decoding remains the reference fallback.

    D3D11 only inspects timestamps and frame color tags, never renders pixels.
    The independent MOV packet list must match the entire displayed PTS array.
    """
    if (os.name!='nt' or os.environ.get('FRAME_HW_INDEX')=='0' or
            desc.get('codec_name')!='hevc' or desc.get('codec_tag_string')!='hvc1' or
            desc.get('width',0)*desc.get('height',0)<4_200_000 or
            not str(desc.get('nb_frames','')).isdigit() or int(desc['nb_frames'])<600 or
            desc.get('format','').split(',')[0]!='mov' or determine(desc)['state']!='ready'):return None
    _D3D_SLOT.acquire()
    try:
        # Suppress side-data dumps (e.g. Dolby metadata), keeping frame color tags.
        # The graph here has no pixel output and does not change the source file.
        args=[shutil.which('ffmpeg') or 'ffmpeg','-nostdin','-nostats','-hide_banner','-xerror',
              '-copyts',*RESTRICT,'-hwaccel','d3d11va','-hwaccel_output_format','d3d11',
              '-noautorotate','-threads','1','-i',str(path),'-map','0:'+str(desc['index']),
              '-vf','sidedata=mode=delete,showinfo=checksum=0','-an','-fps_mode','passthrough','-f','null','-']
        with tempfile.TemporaryFile() as log:
            proc=subprocess.run(args,stdout=subprocess.DEVNULL,stderr=log,timeout=7200,
                                creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            if proc.returncode:return None
            log.seek(0)
            stamps=_read_hw_log(log,desc)
        pts=run('ffprobe','-v','error',*RESTRICT,'-select_streams','V:0','-show_entries','packet=pts',
                '-of','compact=p=0',path)
        packets=sorted(int(line[4:].split(b'|',1)[0]) for line in pts.splitlines() if line.startswith(b'pts='))
        if len(packets)!=len(stamps) or any(a!=b for a,b in zip(packets,stamps)):return None
        return stamps
    except (OSError,subprocess.TimeoutExpired,ValueError,KeyError,IndexError,OverflowError,ZeroDivisionError):
        return None
    finally:_D3D_SLOT.release()

def scan_timing(path,desc,folder,token):
    """Decode presentation timestamps once; record conflicts even after mid-stream changes."""
    rel='cache/times-'+token+'.json.gz'
    target=folder/rel
    stamps=_hardware_timing(path,desc)
    if stamps is not None:
        desc['frame_conflicts']=[]
        desc['frame_colors']={k:desc[k] for k in FIELDS}
        return _save_timing(target,rel,desc,stamps)
    stamps=array('q')
    flags=set()
    first_fields={}
    cmd=[shutil.which('ffprobe') or 'ffprobe','-v','error',*RESTRICT,'-threads',str(min(6,max(2,(os.cpu_count() or 4)//3))),'-skip_loop_filter','all','-select_streams','V:0',
         '-show_frames','-show_entries','frame=best_effort_timestamp,color_space,color_range,color_primaries,color_transfer:frame_side_data=',
         '-of','compact=p=0',str(path)]
    with tempfile.TemporaryFile() as err:
        with subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=err,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) as proc:
            try:
                for raw in proc.stdout:
                    if not raw.startswith(b'best_effort_timestamp='):continue
                    data=dict(q.split('=',1) for q in raw.decode('ascii','replace').strip().split('|') if '=' in q)
                    ts=data['best_effort_timestamp']
                    if ts=='N/A':raise ValueError('原片缺少显示时间戳，无法可靠建立帧映射，请转码后重试')
                    pt=int(ts)
                    if stamps and pt<=stamps[-1]:raise ValueError('原片显示时间戳没有严格递增，请先修复时间轴')
                    stamps.append(pt)
                    for field in FIELDS:
                        x=data.get(field)
                        if x in (None,'unknown','unspecified'):continue
                        prev=first_fields.setdefault(field,x)
                        if prev!=x or desc.get(field) not in (x,None,'unknown','unspecified'):
                            flags.add(field+' 帧级标记不一致')
                if proc.wait() or not stamps:
                    err.seek(0)
                    raise ValueError('无法解码视频，请换源或先转码。'+err.read().decode('utf8','replace')[-280:])
            finally:
                if proc.poll() is None:proc.kill()
    desc['frame_conflicts']=sorted(flags)
    desc['frame_colors']=first_fields
    return _save_timing(target,rel,desc,stamps)

def _save_timing(target,rel,desc,stamps):
    tb=Fraction(desc['time_base'])
    lo=hi=None
    tmp=target.with_name(uuid.uuid4().hex+'.tmp')
    try:
        with gzip.open(tmp,'wt',encoding='ascii',compresslevel=2) as fp:
            fp.write('{"time_base":"'+str(tb)+'","source_pts":[')
            for j,x in enumerate(stamps):
                if j:
                    delta=x-stamps[j-1]
                    lo=min(lo,delta) if lo else delta
                    hi=max(hi or 0,delta)
                    fp.write(',')
                fp.write(str(x))
            fp.write(']}')
        os.replace(tmp,target)
    finally:tmp.unlink(missing_ok=True)
    # Alternating one-tick durations at e.g. 29.97 fps in a 1/1000 clock are not conclusive.
    variable=None if len(stamps)<3 else hi-lo>1 or (hi!=lo and lo<=2)
    return dict(file=rel,frames=len(stamps),first_pts=stamps[0],last_pts=stamps[-1],
                min_delta=lo,max_delta=hi,vfr=variable,method='best_effort_timestamp')

def frame_map(folder,m,num,dest):
    """Exact integer rounding used by fps=start_time=0:round=near. Last frame wins ties."""
    pts,boundary=_mapping(folder,m)
    with gzip.open(dest,'wt',encoding='ascii',compresslevel=2) as f:
        f.write('{"fps":30,"source_file":"'+m['timing']['file']+'","source_frame":[')
        j=0
        for i in range(num):
            while j+1<len(pts) and boundary(pts[j+1])<=i:j+=1
            f.write((',' if i else '')+str(j))
        f.write(']}')

def _mapping(folder,m):
    with gzip.open(folder/m['timing']['file'],'rt',encoding='ascii') as f:
        raw=json.load(f)
    tb=Fraction(raw['time_base'])
    start=Fraction(m['stream']['start_time'])
    # Work in the stream timebase before rescaling to the CFR clock.
    zero=round(start/tb)
    def boundary(stamp):
        x=(stamp-zero)*FPS*tb.numerator
        return (2*x+tb.denominator)//(2*tb.denominator)
    return raw['source_pts'],boundary

def inspect_frame(m,folder,t):
    """Read a single original PTS on the same 30 fps grid as the full proxy."""
    from bisect import bisect_right
    from live_media import verified,ff
    src=verified(m)
    size='scale=640:640:force_original_aspect_ratio=decrease'
    image_args=['-an','-frames:v','1','-c:v','mjpeg','-q:v','3','-f','image2pipe','pipe:1']
    if (m.get('proxy_deferred') and not m.get('proxy') and not m.get('masked') and
            m.get('color',{}).get('state')=='ready' and m.get('timing')):
        pts,boundary=_mapping(folder,m)
        index=min(round(m['duration']*FPS)-1,math.ceil(Fraction(str(t))*FPS))
        pt=pts[max(0,bisect_right(pts,index,key=boundary)-1)]
        seek=max(0,float(pt*Fraction(m['stream']['time_base'])-Fraction(m['stream']['start_time']))-.3)
        # Input seek is only a decoder optimization. Require the exact timestamp
        # before applying the same Rec.709 transform. Never pick a nearby frame.
        vf=f'trim=start_pts={pt}:end_pts={pt+1},setpts=PTS-STARTPTS,'+video_chain(m)+','+size
        try:
            jpeg=ff('-xerror','-copyts',*RESTRICT,'-threads','3','-ss',seek,'-t',1,'-i',src,
                    '-map','0:'+stream_id(m),'-filter_threads','2','-vf',vf,*image_args)
            if jpeg:return jpeg
        except ValueError:pass
    return ff(*RESTRICT,'-ss',t,'-i',preview_file(m,folder),'-vf',size,*image_args)

def valid_proxy(path,meta):
    try:
        return (path.stat().st_size==meta['bytes'] and path.stat().st_mtime_ns==meta['mtime']
                and (not meta.get('mapping') or (path.parent.parent/meta['mapping']).is_file()))
    except (OSError,KeyError):return False

def transcode(m,src,target,proxy=True,screen_filter=None,matte=None):
    """Encode only the proxy or a draft's normalized source; never feed proxies to a master."""
    from live_media import ff
    chain=video_chain(m) if m['w'] else ''
    args=['-xerror',*RESTRICT,'-threads','2','-i',src,'-filter_threads','2','-map_metadata','-1','-map_chapters','-1']
    if m['w']:
        vf=CFR+','+chain
        factor=min(1,960/max(m['w'],m['h'])) if proxy else 1
        w,h=(max(2,round(m[k]*factor/2)*2) for k in ('w','h'))
        nf=max(1,round(m['duration']*FPS))
        vf+=f',scale={w}:{h}:flags=bicubic,setsar=1,tpad=stop_mode=clone:stop=-1,trim=end_frame={nf},'+STAMP
        if screen_filter:vf+=','+screen_filter(w,h)+','+STAMP
        if matte is not None:
            args[args.index('-map_metadata'):args.index('-map_metadata')]=['-threads','2','-i',matte]
            args+=['-filter_complex_threads','2','-filter_complex',
                   '[0:'+stream_id(m)+']'+vf+'[redacted]','-map','[redacted]']
        else:args+=['-map','0:'+stream_id(m),'-vf',vf]
        args+=['-c:v','libx264','-threads:v','2',
               '-preset','veryfast','-crf','18' if proxy else '14','-g','30','-pix_fmt','yuv420p',
               '-fps_mode','cfr',*OUTPUT]
    if m['audio']:
        args+=['-map','0:a:0','-af','aresample=48000:async=1:first_pts=0','-ar',48000,
               '-ac',2,'-c:a','pcm_s16le']
    try:
        ff(*args,target)
        if m['w']:
            import live_media
            live_media.stamp_sdr(target)
    except ValueError as exc:
        raise ValueError('无法按指定色彩路径解码，请检查 FFmpeg、原片或换源转码。'+str(exc)) from exc
    _,v,a=read_streams(target)
    if m['audio'] and a.get('sample_rate')!='48000':raise ValueError('代理音频采样率异常')
    if m['w']:
        if (int(v.get('nb_frames',0))!=nf or (v.get('width'),v.get('height'))!=(w,h) or v.get('avg_frame_rate')!='30/1'
            or [v.get(k) for k in FIELDS]!=['bt709','bt709','bt709','tv']
            or any(s.get('rotation') or 'dv_profile' in s for s in v.get('side_data_list',[]))):
            raise ValueError('转换后视频流校验失败，请检查旋转、帧率或色彩标记')
    return v

def ensure_proxy(m,folder,cache_only=False):
    from live_media import verified
    src=verified(m)
    if m['color']['state']=='blocked':raise ValueError(' '.join(m['color']['issues']))
    folder=Path(folder)
    token=m['media_key']
    cache=folder/'cache'
    cache.mkdir(exist_ok=True)
    stem='proxy-'+token
    path=cache/(stem+'.mov')
    manifest=cache/(stem+'.json')
    with LOCKS[int(token[:2],16)%len(LOCKS)]:
        try:
            meta=json.loads(manifest.read_text('utf8'))
            if meta.get('key')==token and meta.get('file')=='cache/'+path.name and valid_proxy(path,meta):
                m['proxy']=meta;m.pop('proxy_deferred',None)
                return True
        except (ValueError,OSError,TypeError):pass
        with tempfile.TemporaryDirectory(dir=cache) as tmp:
            staged=Path(tmp)/'proxy.mov'
            v=copy_proxy(m,folder,staged,manifest) if m['w'] else None
            shared=v is not None
            if cache_only and not shared:return False
            if not shared:v=transcode(m,src,staged)
            meta=dict(key=token,proxy_sha256=sha256(staged),file='cache/'+path.name,bytes=staged.stat().st_size,
                      mtime=staged.stat().st_mtime_ns,filter=video_chain(m) if m['w'] else '',
                      source_sha256=m['sha256'],state=m['color']['state'])
            if v:
                idx=cache/(stem+'-map.json.gz')
                count=int(v['nb_frames'])
                frame_map(folder,m,count,Path(tmp)/idx.name)
                os.replace(Path(tmp)/idx.name,idx)
                meta.update(mapping='cache/'+idx.name,frames=count,width=v['width'],height=v['height'],fps=FPS)
            if m['audio']:meta['sample_rate']=SAMPLE_RATE
            verified(m)
            os.replace(staged,path)
            write(manifest,meta)
            m['proxy']=meta;m.pop('proxy_deferred',None)
            return shared

def setup(m,folder,refresh=False):
    from live_media import verified
    src=verified(m)
    folder=Path(folder)
    (folder/'cache').mkdir(exist_ok=True)
    tools=versions(binaries())
    if refresh or not m.get('sha256') or m.get('media_revision')!=REV or m.get('tools')!=tools or (
            m['w'] and (not m.get('timing') or not (folder/m['timing']['file']).exists())):
        m.update(probe(src),sha256=sha256(src),tools=tools,media_revision=REV)
        m['timing']=None
        if m['w']:
            token=key(REV,m['sha256'],tools,'timestamps')
            if determine(m['stream'])['state']!='blocked':
                m['timing']=indexed_timing(src,m['stream'],folder,token)
    builtin=False
    if src.is_relative_to(ROOT/'sample'):
        registry=ROOT/'sample/color-manifest.json'
        if registry.exists():
            builtin=json.loads(registry.read_text('utf8')).get(src.relative_to(ROOT).as_posix())==m['sha256']
    cfg=determine(m['stream'],m.get('color_override'),builtin)
    m['color']=cfg
    m['media_key']=key(REV,m['sha256'],cfg,tools,FPS,SAMPLE_RATE)
    m.pop('proxy',None)
    m.pop('proxy_deferred',None)
    if cfg['state']=='blocked':return
    # Full motion proofs read original media. Build a proxy only when an analysis
    # or preview actually consumes it. Keep immediate checks for manual overrides.
    if (cfg['state'] in ('ready','sample') and m['w'] and (m['duration']>=8 or
            (m['w']*m['h']>4_200_000 and cfg['route']=='tone_map')) and not m.get('color_override')
            and not (folder/'cache'/('proxy-'+m['media_key']+'.json')).exists()):
        m['proxy_deferred']=True
        return
    try:ensure_proxy(m,folder)
    except ValueError as exc:
        if 'dolby_vision' not in m['stream']:raise
        cfg['state']='blocked'
        cfg['issues'].append('Dolby Vision 底层解码失败，请转码或换源。'+str(exc))

def summary(m):
    return {k:m.get(k) for k in ('sha256','stream','timing','color','color_override','media_key','proxy','proxy_deferred','tools')}

def working_pool(pool,refs,folder,preview):
    from live_media import verified
    result=dict(pool)
    pending=[]
    for ref in refs:
        m=pool[ref]
        src=verified(m)
        if not m.get('media_key') or m.get('tools')!=versions(binaries()):
            setup(m,folder)
        state=m['color']['state']
        if state=='blocked' or (state=='pending' and not preview):
            pending.append(ref+' '+m['name']+'：'+'，'.join(m['color']['issues']))
        if not preview and sha256(src)!=m['sha256']:
            raise ValueError('原片校验值变化，请重新导入 '+m['name'])
    if pending:raise ValueError('无法交付。请先用 frame_color 核对色彩解释，或换源转码。'+' / '.join(pending))
    if preview:
        import accelerate,live_media
        from concurrent.futures import ThreadPoolExecutor
        def prepare(ref):
            m=pool[ref]
            hit=ensure_proxy(m,folder)
            path=preview_file(m,folder)
            return ref,dict(m,path=str(path),size=path.stat().st_size,mtime=path.stat().st_mtime_ns,
                            _proxy_view=True,_proxy_hit=hit)
        limit=min(4,live_media.workers(len(refs),'medium')) if accelerate.enabled() else 1
        if limit>1:
            with ThreadPoolExecutor(max_workers=limit) as ex:result.update(ex.map(prepare,refs))
        else:result.update(map(prepare,refs))
    return result

def render_log(pool,refs,folder,name,preview,grades=None):
    entries={}
    for ref in refs:
        m=pool[ref]
        entries[ref]=dict(sha256=m['sha256'],color=m['color'],override=m.get('color_override'),
                          key=m['media_key'],timing=m.get('timing'),source='proxy' if preview else 'original',
                          decode_filter=video_chain(m) if m['w'] else '',proxy=m.get('proxy') if preview else None)
    report=Path(folder)/(name+'.media.json')
    write(report,dict(schema=REV,video=name,output='Rec.709 limited 30 fps / 48000 Hz',
                      tools=versions(binaries()),assets=entries,grading=grades or []))
    return str(report)
