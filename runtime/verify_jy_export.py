"""Offline comparison for 30 fps zhenxuv / Jianying exports of the same cut."""
import argparse,json,subprocess,shutil
from pathlib import Path
from tempfile import TemporaryFile
import live_media as lm

W,H=54,96

def luma(path,out):
    info=lm.probe(path)
    v=info['stream']
    if (info['w'],info['h'])!=(1080,1920) or v['avg_frame_rate']!='30/1':
        raise ValueError('此项比对只支持 1080×1920、30 fps 竖屏视频')
    if not info['audio']:raise ValueError('缺少音轨')
    subprocess.run([shutil.which('ffmpeg') or 'ffmpeg','-nostdin','-xerror','-v','error',
                    '-protocol_whitelist','file,pipe','-threads','3','-i',str(path.resolve(strict=True)),
                    '-map','0:v:0','-vf',f'scale={W}:{H}:flags=area,format=gray','-an',
                    '-fps_mode','passthrough','-f','rawvideo','-'],stdout=out,check=True)
    out.seek(0)

def compare(a,b):
    n=0
    worst=0
    spans=[]
    dark=0
    while True:
        x=a.read(W*H)
        y=b.read(W*H)
        if not x and not y:break
        if len(x)!=W*H or len(y)!=W*H:raise ValueError('帧数不一致或尾帧解码不完整')
        # Ignore lower captions: native subtitle metrics can vary.
        x=x[:69*W];y=y[:69*W]
        err=sum(abs(i-j) for i,j in zip(x,y))/len(x)
        lost=sum(y)<22*len(y) and sum(x)>42*len(x)
        worst=max(worst,err)
        dark+=int(lost)
        if lost or err>12:
            if spans and spans[-1][1]==n:spans[-1][1]+=1
            else:spans.append([n,n+1])
        n+=1
    if not n:raise ValueError('没有可比对的视频帧')
    return dict(frames=n,near_black_changes=dark,peak_luma_mae=round(worst,3),
                review_ranges_frames=spans,visual_check='review' if spans else 'ok',
                scope='上方 69/96 区域缩略亮度检测，帧区间左闭右开。仅检查音轨是否存在，不判断字幕、听感、打码或语义。')

def verify(master,client):
    with TemporaryFile() as a,TemporaryFile() as b:
        luma(master,a)
        luma(client,b)
        return compare(a,b)

if __name__=='__main__':
    arg=argparse.ArgumentParser(description=__doc__)
    arg.add_argument('master',type=Path)
    arg.add_argument('client',type=Path)
    report=verify(**vars(arg.parse_args()))
    print(json.dumps(report,ensure_ascii=False,indent=2))
    raise SystemExit(0 if report['visual_check']=='ok' else 2)
