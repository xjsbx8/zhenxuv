"""Conservative corrections: never cut dialogue, title holds, fades or silent B-roll."""
from pathlib import Path
import hashlib,json,math,os,tempfile
import live_media as lm
from batch_scan import scan,sha

def gain(m,target):
    if m.get('lufs') is None or m.get('peak') is None:return 0
    if m['lufs']<=target+4 and m['peak']<=0:return 0
    # No dynamics compression, no gain boost, no inference of speech from music.
    return round(min(0,target-m['lufs'] if m['lufs']>target+4 else 0,-1.5-m['peak']),2)

def tail_timing(src):
    # MP4 demuxers can expose a nominal final packet duration despite a shorter
    # stream duration. Reconstruct that tail from the original DTS span.
    data=json.loads(lm.cmd(['ffprobe','-v','error',*lm.RESTRICT,'-select_streams','v:0','-show_packets',
                            '-show_streams','-show_entries','stream=duration_ts,time_base:packet=dts,duration','-of','json',src]))
    packets=data['packets'];stream=data['streams'][0]
    if len(packets)<2 or 'duration_ts' not in stream:return []
    first,last=packets[0],packets[-1]
    if 'dts' not in first or 'dts' not in last or 'duration' not in last:return []
    ticks=int(stream['duration_ts'])-(int(last['dts'])-int(first['dts']))
    base,scale=map(int,stream['time_base'].split('/'))
    if base!=1 or not 0<ticks<int(last['duration']):return []
    expr=f'setts=pts=PTS:dts=DTS:duration=if(eq(N\\,{len(packets)-1})\\,{ticks}\\,DURATION)'
    return ['-video_track_timescale',str(scale),'-bsf:v',expr]

def packet_hash(path):
    # Include packet timestamps as rational seconds as well as compressed frame payloads.
    raw=lm.cmd(['ffprobe','-v','error',*lm.RESTRICT,'-select_streams','v:0','-show_packets',
                '-show_entries','packet=pts_time,dts_time,duration_time,data_hash',
                '-show_data_hash','sha256','-of','compact',path])
    if b'SHA256:' not in raw:raise ValueError('视频流不可验证')
    return hashlib.sha256(raw).hexdigest()

def verify(a,b,db):
    if any(a[k]!=b[k] for k in ('w','h','fps','frames','visual','codec','rate','channels','start','transfer','duration')):
        raise ValueError('画面、编码或声道与输入不一致')
    if abs(a['audio_start']-b['audio_start'])>.002 or abs(a['audio_duration']-b['audio_duration'])>.045:
        raise ValueError('音轨时间偏移')
    if b['peak'] is None or b['lufs'] is None or b['peak']>-1.35 or abs(b['peak']-a['peak']-db)>.18 or abs(b['lufs']-a['lufs']-db)>.4:
        raise ValueError('响度或峰值复测异常')

def repair(src,m,digest,db,dest):
    if not -12<=db<0:raise ValueError('增益超出安全范围')
    if m['streams']!=2 or m['audio_tracks']!=1 or m['channels'] not in (1,2) or m['codec'] not in ('h264','hevc') or m['audio_duration']<=0:
        raise ValueError('仅支持单视频单音轨的常规素材')
    if min(m['duration'],m['audio_duration'])<=0 or abs(m['audio_duration']-m['duration'])>.12:
        raise ValueError('请先复核音画时长差')
    if sha(src)!=digest:raise ValueError('源文件已变更')
    dest=Path(dest)
    if dest.exists():raise FileExistsError(dest)
    with tempfile.TemporaryDirectory(dir=dest.parent) as folder:
        temp=Path(folder)/'candidate.mp4'
        timing=tail_timing(src)
        lm.ff('-xerror',*lm.RESTRICT,'-i',src,'-map','0:v:0','-map','0:a:0','-map_metadata','-1','-map_chapters','-1',
              '-c:v','copy',*timing,'-af',f'volume={db:.2f}dB:precision=double','-c:a','alac','-sample_fmt','s32p','-movflags','+faststart',temp)
        after=scan(temp)
        verify(m,after,db)
        signature=packet_hash(src)
        if packet_hash(temp)!=signature or sha(src)!=digest:raise ValueError('视频包、时间戳或原文件有变化')
        result=dict(file=dest.name,sha256=sha(temp),gain_db=db,peak=after['peak'],lufs=after['lufs'],
                    video_packets_sha256=signature,tail_preserved=bool(timing),verified=True)
        os.rename(temp,dest)
        return result
