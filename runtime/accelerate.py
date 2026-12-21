"""M15 reversible optimizations. No change to frame rate, color, voice or encoding presets."""
import json, os, re, tempfile
from pathlib import Path

def enabled():
    return os.getenv('FRAME_ACCEL','1')!='0'


def scan(source,m,folder):
    import live_media as lm
    import media_color as mc
    cache=folder/'cache'
    token=mc.key('voice-index-v2',m['media_key'])
    name='levels-'+token+'.json'
    for path in mc.sibling_caches(folder,name):
        try:
            if path.stat().st_size>32*1024*1024:continue
            record=json.loads(path.read_text('utf8'))
            data=record['levels']
            if mc.key(token,data)!=record['digest'] or len(data)!=3:continue
            if not all(type(x)==list for x in data):continue
            if not all(type(x) is int and 0<=x<=100 for x in data[0]):continue
            if not all(type(x)==list and len(x)==2 and all(type(v) in (int,float) for v in x) for rows in data[1:] for x in rows):continue
            lm.verified(m)
            m['voice_levels']=data[2]
            m['levels_reused']=True
            mc.write(cache/name,record)
            return data[:2]
        except (ValueError,KeyError,OSError,TypeError):continue
    # Match the original 48 kHz 16-bit stereo intermediate *before* downmixing.
    chain='aresample=48000:async=1:first_pts=0,aformat=sample_rates=48000:sample_fmts=s16:channel_layouts=stereo,aresample=4000'
    try:
        raw=lm.ff('-xerror',*lm.RESTRICT,'-threads',2,'-i',source,'-map','0:a:0',
                  '-vn','-af',chain,'-ac',1,'-ar',4000,'-f','s16le','pipe:1')
        wave,speech=lm.audio_scan(source,m,raw)
    except ValueError:
        with tempfile.TemporaryDirectory(dir=cache) as tmp:
            pcm=Path(tmp)/'audio.mov'
            mc.transcode(dict(m,w=0),source,pcm)
            wave,speech=lm.audio_scan(pcm,m)
    data=[wave,speech,m.get('voice_levels',[])]
    rec_obj=dict(levels=data,digest=mc.key(token,data))
    mc.write(cache/name,rec_obj)
    sc=mc.shared_cache_dir()
    if sc is not None:
        try:
            if not (sc/name).exists():mc.write(sc/name,rec_obj)
        except OSError:pass
    return wave,speech


def link(cache,visual,path,digest_hex=None):
    if not enabled():return
    import media_color as mc
    h=digest_hex or path.with_suffix('.mov.sha256').read_text('ascii')
    mc.write(cache/('visual-'+visual+'.json'),dict(name=path.name,hash=h))


def remux(cache,visual,td,media,c,af,duration):
    """Copy the identical H.264 packets. Rebuild PCM using the same AF graph as a full render."""
    if not enabled():return False
    import live_media as lm
    try:
        row=json.loads((cache/('visual-'+visual+'.json')).read_text('utf8'))
        if not re.fullmatch('[a-f0-9]{16,64}\\.mov',row['name']):return False
        prior=cache/row['name']
        if prior.resolve()!=prior or not lm._verified_shot(prior) or row['hash']!=prior.with_suffix('.mov.sha256').read_text('ascii'):return False
        inp=[]
        if media['audio']:
            a,b=(c.get('_audio_start',c['start']),c.get('_audio_duration',duration)) if c.get('motion') else (c['start'],duration)
            inp=[*lm.RESTRICT,'-threads',1 if c.get('motion') else 2,'-ss',a,'-t',b,'-i',lm.verified(media)]
        lm.ff(*inp,'-i',prior,'-filter_complex_threads',2,'-filter_complex',af,
              '-map',str(int(bool(inp)))+':v:0','-map','[a]','-c:v','copy','-c:a','pcm_s16le','-ar',48000,
              '-map_metadata','-1',*lm.media_color.OUTPUT,'out.mov',cwd=td)
        return True
    except (ValueError,KeyError,TypeError,OSError):return False


_HW_PROBE_CACHE = {}

HW_ARGS = dict([
        ('h264_nvenc', ['-c:v', 'h264_nvenc', '-preset', 'p2', '-cq', '22', '-pix_fmt', 'yuv420p']),
        ('h264_qsv',   ['-c:v', 'h264_qsv', '-preset', 'veryfast', '-global_quality', '22', '-pix_fmt', 'nv12']),
        ('h264_amf',   ['-c:v', 'h264_amf', '-quality', 'speed', '-rc', 'cqp', '-qp_i', '22', '-qp_p', '22', '-pix_fmt', 'yuv420p']),
        ('h264_videotoolbox', ['-c:v', 'h264_videotoolbox', '-b:v', '8M', '-pix_fmt', 'yuv420p']),
    ])

def probe_hw_encoder():
    """Benchmark local H.264 hardware encoders (NVENC/QSV/AMF) vs CPU once per FFmpeg build."""
    import subprocess, shutil, time
    import media_color as mc
    sig = mc.key('hw-enc-v1', mc.binaries())
    if sig in _HW_PROBE_CACHE:
        return _HW_PROBE_CACHE[sig]
    sc = mc.shared_cache_dir()
    cache_file = (sc / f'hw-enc-{sig}.json') if sc is not None else None
    if cache_file and cache_file.is_file():
        try:
            data = json.loads(cache_file.read_text('utf8'))
            _HW_PROBE_CACHE[sig] = data
            return data
        except (OSError, ValueError):
            pass

    ff_bin = shutil.which('ffmpeg') or 'ffmpeg'
    candidates = list(HW_ARGS.items())
    best_hw = None
    cpu_ms = 9999.0
    with tempfile.TemporaryDirectory() as td:
        td_p = Path(td)
        # Measure 30-frame 540x960 CPU baseline
        t0 = time.perf_counter()
        cp = subprocess.run(
            [ff_bin, '-nostdin', '-hide_banner', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=0x203040:s=540x960:r=30:d=1',
             '-c:v', 'libx264', '-preset', 'veryfast', '-threads', '4', '-crf', '22', '-pix_fmt', 'yuv420p', *mc.OUTPUT, str(td_p / 'cpu.mp4')],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
        )
        if cp.returncode == 0:
            cpu_ms = round((time.perf_counter() - t0) * 1000.0, 1)

        for name, enc_args in candidates:
            out_p = td_p / f'{name}.mp4'
            t0 = time.perf_counter()
            try:
                res = subprocess.run(
                    [ff_bin, '-nostdin', '-hide_banner', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=0x203040:s=540x960:r=30:d=1',
                     *enc_args, *mc.OUTPUT, str(out_p)],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8,
                    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
                )
                elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
                if res.returncode == 0 and out_p.is_file() and out_p.stat().st_size > 256:
                    _, v_st, _ = mc.read_streams(out_p)
                    if [v_st.get(k) for k in mc.FIELDS] == ['bt709', 'bt709', 'bt709', 'tv']:
                        if best_hw is None or elapsed_ms < best_hw['ms']:
                            best_hw = dict(codec=name, args=enc_args, ms=elapsed_ms)
            except Exception:
                continue

    info = dict(cpu_ms=cpu_ms, best_hw=best_hw, auto_use_for_short_shots=bool(best_hw and best_hw['ms'] < cpu_ms * 0.88))
    _HW_PROBE_CACHE[sig] = info
    if cache_file is not None:
        try:
            mc.write(cache_file, info)
        except OSError:
            pass
    return info


def video_encoder_args(width, hw_encode=False, force_cpu=False):
    """Select H.264 encoder flags: default CPU parity for 1080p master; calibrated HW/CPU for preview or explicit hw_encode."""
    cpu_default = ['-c:v', 'libx264', '-preset', 'veryfast', '-threads', '4', '-crf', '18' if width == 1080 else '22']
    if force_cpu or not enabled():
        return cpu_default, 'libx264'
    hw_pref = os.getenv('FRAME_HW_PREVIEW', 'auto').strip().lower()
    if width == 1080 and not hw_encode:
        return cpu_default, 'libx264'
    if not hw_encode and hw_pref == '0':
        return cpu_default, 'libx264'
    import subprocess
    try:probe = probe_hw_encoder()
    except (OSError, subprocess.SubprocessError, ValueError):
        return cpu_default, 'libx264'
    hw = probe.get('best_hw') if isinstance(probe,dict) else None
    if not isinstance(hw,dict) or not isinstance(hw.get('codec'),str) or hw['codec'] not in HW_ARGS:
        return cpu_default, 'libx264'
    if hw and (hw_encode or hw_pref == '1' or (width != 1080 and probe.get('auto_use_for_short_shots'))):
        args = list(HW_ARGS[hw['codec']])
        if width == 1080:
            # Raise quality to master-equivalent 18 when explicit hw_encode=True on 1080p
            args = [('18' if x == '22' else x) for x in args]
        return args, hw['codec']
    return cpu_default, 'libx264'
