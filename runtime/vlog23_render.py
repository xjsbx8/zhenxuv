"""Frame Vlog extension, invoked in the zhenxuv runtime environment."""
import json,subprocess as sp,sys,time
from pathlib import Path
import cv2 as cv,numpy as np
from PIL import ImageFont,Image,ImageDraw,ImageFilter
import steady223,visual218,render_book,journey,media_color as mc
ROOT=Path(journey.__file__).resolve().parents[1]
W,H=1080,1920
def scope(provided):
    from vlog23 import sources
    return sources(provided)

def validate(job):
    names=scope(job['provided'])
    seq=job['shots']
    if seq[0]['at']!=0:raise ValueError('时间线起点')
    for s,end in zip(seq,[v['at'] for v in seq[1:]]+[job['frames']]):
        if type(s['take']) is not int or not 0<=s['take']<len(names):raise ValueError('素材越界')
        s['n']=end-s['at']
        if s['n']<12 or s['start']<0 or not .5<=s['speed']<=1:raise ValueError('镜头范围')
    return names

def read(src,s,proxy=False):
    w,h=(270,480) if proxy else (W,H)
    rate=30/s['speed']
    cmd=['ffmpeg','-v','error','-nostdin','-ss',str(s['start']),'-threads','4','-protocol_whitelist','file','-format_whitelist','mov','-i',src,'-map','0:v:0','-an',
        '-filter_threads','3','-vf',f'fps={rate},scale={w}:{h}:flags=lanczos','-pix_fmt','bgr24','-frames:v',str(s['n']),'-f','rawvideo','-']
    with sp.Popen(cmd,stdout=sp.PIPE) as p:
        for i in range(s['n']):
            b=p.stdout.read(w*h*3)
            if len(b)!=w*h*3:raise ValueError('素材不足')
            yield np.frombuffer(b,'uint8').reshape(h,w,3)
        if p.wait():raise RuntimeError('视频解码失败')

def label(cap):
    start,end,cy,size,lines=cap
    ft=ImageFont.truetype(str(ROOT/'fonts/NotoSerifSC-VF.ttf'),size*2)
    ft.set_variation_by_axes([580])
    height=round(len(lines)*size*1.52+100)
    a=Image.new('L',(W*2,height*2))
    d=ImageDraw.Draw(a)
    for j,line in enumerate(lines):
        if d.textlength(line,font=ft)>W*1.77:raise ValueError('字幕过宽 '+line)
        d.text((W,height+(j-(len(lines)-1)/2)*size*3.04),line,anchor='mm',font=ft,fill=255)
    a=a.resize((W,height),Image.Resampling.LANCZOS)
    shadow=np.array(a.filter(ImageFilter.GaussianBlur(5)))
    return start,end,round(H*cy-height/2),np.asarray(a),np.roll(shadow,3,axis=0)

def stamp(im,labels,i):
    for a,b,y,alpha,shadow in labels:
        if not a<=i<b:continue
        t=min(1,(i-a+1)/7,(b-i)/7)
        roi=im[y:y+len(alpha)]
        k=cv.cvtColor(np.uint8(alpha*t),cv.COLOR_GRAY2BGR)
        mask=cv.cvtColor(np.uint8(255-np.minimum(255.,alpha*t+shadow*t*1.45)),cv.COLOR_GRAY2BGR)
        cv.multiply(roi,mask,dst=roi,scale=1/255)
        cv.add(roi,cv.multiply(k,(.90,.96,1,1)),dst=roi)
    return im

def tone(im):
    return cv.LUT(im,LUT)
LUT=np.uint8(np.stack([np.interp(np.arange(256),[0,20,62,130,204,255],p) for p in
    ([12,26,59,115,184,244],[9,20,56,125,197,249],[7,17,54,129,207,254])],axis=1)).reshape(256,1,3)
def run(job,out,preview=False):
    start=time.perf_counter()
    cv.setNumThreads(3)
    names=validate(job);labels=list(map(label,job['captions']))
    out.mkdir(exist_ok=True)
    for k in {v['take'] for v in job['shots']}:
        meta=mc.probe(Path(names[k]))
        if abs(meta['w']/meta['h']-9/16)>.004 or mc.determine(meta['stream'])['route']!='passthrough':raise ValueError('本模式仅支持已确认 SDR 竖拍')
    if preview:
        sheets=[]
        for s in job['shots']:
            samples=list(read(names[s['take']],s,True))
            strips=[]
            indices=(6,s['n']//2,s['n']-8)
            if s.get('beat'):
                anchor=s.get('evidence_frame',s['n']//2)
                indices=(min(6,anchor-1) if anchor>0 else 0,anchor,max(anchor+1,s['n']-8))
                indices=tuple(min(s['n']-1,i) for i in indices)
            for j in indices:
                im=stamp(tone(cv.resize(samples[j],(W,H))),labels,s['at']+j)
                strips.append(cv.resize(im,(144,256),interpolation=3))
            sheets.append(np.hstack(strips))
        if len(sheets)%2:sheets.append(np.zeros_like(sheets[0]))
        (out/'proof.jpg').write_bytes(cv.imencode('.jpg',np.vstack([np.hstack(sheets[j:j+2])for j in range(0,len(sheets),2)]))[1].tobytes())
        return
    journey.soundtrack(dict(guide=job['shots'],bpm=job['bpm']),out)
    review=visual218.Encoded(job['shots'])
    path=out/'vlog.mp4'
    proc=['ffmpeg','-v','error','-nostdin','-n','-f','rawvideo','-pix_fmt','bgr24','-s','1080x1920','-r','30','-i','-',
        '-f','f32le','-ar','48000','-ac','2','-i',out/'mix.f32','-vf','scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,setsar=1',
        '-c:v','libx264','-threads','6','-crf','16','-preset','veryfast','-colorspace','bt709','-color_trc','bt709','-color_primaries','bt709',
        '-color_range','tv','-c:a','aac','-b:a','224k','-movflags','+faststart',path]
    with sp.Popen(proc,stdin=sp.PIPE) as enc:
        for s in job['shots']:
            frames=list(read(names[s['take']],s))
            motion=steady223.plan(np.stack([cv.cvtColor(cv.resize(im,(270,480),interpolation=3),cv.COLOR_BGR2GRAY)for im in frames]))
            s['stabilization']={k:v for k,v in motion.items() if k!='shifts'}
            print(s['at'],s['stabilization'],flush=True)
            for j,im in enumerate(frames):
                i=s['at']+j
                frame=stamp(tone(steady223.warp(im,motion,j)),labels,i)
                if i>=job['frames']-9:frame=cv.convertScaleAbs(frame,alpha=(job['frames']-1-i)/9)
                review.expect(frame)
                enc.stdin.write(memoryview(frame))
            del frames
        enc.stdin.close()
        if enc.wait():raise ValueError('编码失败')
    mid={s['at']+s['n']//2 for s in job['shots']}
    cap=cv.VideoCapture(str(path));shots=[];i=0
    while True:
        ok,im=cap.read()
        if not ok:break
        review.add(i,im)
        if i in mid:shots.append(cv.resize(im,(216,384),interpolation=3))
        i+=1
    cap.release()
    qa=review.finish();qa.pop('compared',None)
    if not shots:raise ValueError('未能读取成片')
    while len(shots)%3:shots.append(np.zeros_like(shots[0]))
    (out/'overview.jpg').write_bytes(cv.imencode('.jpg',np.vstack([np.hstack(shots[j:j+3])for j in range(0,len(shots),3)]))[1].tobytes())
    render_book.seal(path)
    render_book.store(out/'review.json',dict(qa=qa,shots=job['shots'],seconds=time.perf_counter()-start,sfx=False,source_count=len(names)))
    print(qa,flush=True)
