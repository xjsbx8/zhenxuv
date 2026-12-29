"""Native M22.4 renderer. Full-resolution source pixels, reference rhythm only."""
from pathlib import Path
import subprocess as sp,math,json
import cv2 as cv,numpy as np
import journey,flight,cut224,lock224,index224,render_book as book,visual218

W,H=1920,1080

def full(m,s):
    sc=m['w']/270
    y0=max(0,int(min(c[1] for c in s['crop'])*sc/2)*2-12)
    y1=min(m['h'],math.ceil(max(c[1]+c[2]*H/W for c in s['crop'])*sc/2)*2+12)
    w=m['w'];h=y1-y0
    cmd=['ffmpeg','-loglevel','error','-nostdin','-threads','3','-ss',str(s['start']),'-i',m['file'],
        '-map','0:v:0','-an','-vf',f'fps=30:round=near,crop=iw:{h}:0:{y0}',
        '-pix_fmt','bgr24','-frames:v',str(s['n']),'-f','rawvideo','-']
    with sp.Popen(cmd,stdout=sp.PIPE) as dec:
        try:
            for x,y,width in s['crop']:
                raw=dec.stdout.read(w*h*3)
                if len(raw)!=w*h*3:raise ValueError('源画面不完整 '+s['k'])
                a=np.frombuffer(raw,np.uint8).reshape(h,w,3)
                f=W/(width*sc)
                yield cv.warpAffine(a,np.float64([[f,0,-f*x*sc],[0,f,-f*(y*sc-y0)]]),(W,H),
                    flags=cv.INTER_CUBIC,borderMode=cv.BORDER_REPLICATE)
        finally:dec.stdout.close()
        if dec.wait():raise ValueError('主素材解码失败')

def reference_patch(m,s):
    mid=s['n']//2
    im=list(index224.read(m['proxy'],270,s['height'],30,at=s['start'],n=mid+1))[-1]
    x,y,w=s['crop'][mid]
    return small(im[round(y):round(y+w*H/W),round(x):round(x+w)])

def small(im):
    return cv.cvtColor(cv.resize(im,(120,68),interpolation=cv.INTER_AREA),cv.COLOR_BGR2GRAY)

def recall(ref,guide):
    n=ref['n']
    early,late=ref['closing_detail']
    if (sum(i>=n*.88 for i in ref['cuts'])<4 or late<max(2,.9*early)
        or guide[-1]['n']<32 or guide[-1]['kind']!='scene'):return []
    choices=[s for s in guide[:-1] if s['kind']=='scene']
    chosen=[]
    for i in (1,.45,.75,.25,0):
        options=[s for s in choices if all(s['k']!=x['k'] for x in chosen)]
        if not options:break
        chosen.append(max(options,key=lambda s:s['merit']-.55*abs(i-s['at']/n)+.45*s['texture']))
    return [s['at'] for s in chosen] if len(chosen)>=3 else []

def photo(pic):
    pic=cv.resize(pic,(980,551),interpolation=cv.INTER_AREA)
    return cv.copyMakeBorder(pic,17,51,17,17,cv.BORDER_CONSTANT,value=(233,243,248))

def fan(frame,prints,t):
    if t<=0:return frame
    fog=cv.resize(cv.GaussianBlur(cv.resize(frame,(240,135)),(13,13),3),(W,H))
    fade=min(1,t*2.6)
    frame=cv.addWeighted(frame,1-fade,fog,fade*.37,0)
    slots=[(654,354,640,-14),(1254,335,668,12),(423,518,768,-9),(1495,491,772,10),(951,604,893,-3)]
    for i,(p,(cx,cy,size,ang)) in enumerate(zip(prints,slots[-len(prints):])):
        u=float(np.clip((t-i*.09)/.54,0,1))
        if not u:continue
        d=(1-u)**3
        scale=size*(1+.24*d)
        angle=math.radians(ang*(1-d))
        axis=np.array([[math.cos(angle),math.sin(angle)],[-math.sin(angle),math.cos(angle)]])
        src=np.float32([[0,0],[p.shape[1]-1,0],[p.shape[1]-1,p.shape[0]-1],[0,p.shape[0]-1]])
        quad=(src-src[2]/2)/p.shape[1]
        depth=1+quad[:,0:1]*(cx-960)*.00012-quad[:,1:2]*.08
        dst=np.float32((quad@axis)*scale/depth+[cx+(cx-960)*d*.7,cy+1240*d])
        x,y,w,h=cv.boundingRect(dst)
        l=max(0,x-85);r=min(W,x+w+85);top=max(y-70,0);b=min(H,y+h+92)
        if l>=r or top>=b:continue
        chunk=frame[top:b,l:r]
        local=dst-np.float32([l,top])
        mat=cv.getPerspectiveTransform(src,local)
        shadow=np.zeros(((b-top+3)//4,(r-l+3)//4),np.uint8)
        cv.fillConvexPoly(shadow,np.int32((local+[0,20])/4),122)
        mask=cv.resize(cv.GaussianBlur(shadow,(29,29),5),(r-l,b-top))
        cv.multiply(chunk,cv.cvtColor(255-mask,cv.COLOR_GRAY2BGR),dst=chunk,scale=1/255)
        cv.warpPerspective(p,mat,(r-l,b-top),dst=chunk,borderMode=cv.BORDER_TRANSPARENT,flags=cv.INTER_LINEAR)
    return frame

def measure(s,seq):
    mid=len(seq)//2
    x,y,w,h=s['box']
    dx,dy,width=s['crop'][mid]
    rect=np.array([x-dx,y-dy,w,h])*384/width
    path=lock224.track(seq,rect,mid)
    if path is None:return dict(at=s['at'],tracked=False)
    path=path/[384,216]
    return dict(at=s['at'],tracked=True,first=path[0].round(5).tolist(),last=path[-1].round(5).tolist(),
            excursion_pct=round(float(100*np.linalg.norm(path-path[mid],axis=1).max()),3),
            relative_height=s['height_ratio'])

def movement_review(tracks,limit=3.6):
    """Compare delivered positions to the same tolerance as the composition solver."""
    alerts=[]
    for row in tracks:
        if not row['tracked']:
            alerts.append(dict(at=row['at'],reason='无法跟踪锁定段'))
            continue
        for metric,note in (('excursion_pct','主体偏离镜内中心帧'),('join_pct','主体在换景切口跳位')):
            if row.get(metric,0)>limit:
                alerts.append(dict(at=row['at'],reason=note,pct=row[metric]))
    return dict(tolerance_pct=limit,alerts=alerts,
        status='not_used' if not tracks else 'needs_review' if alerts else 'within_tolerance')

def review(path,guide,proof,out):
    cap=cv.VideoCapture(str(path))
    if not cap.isOpened():raise ValueError('无法回读编码')
    thumbs=[];n=0;tracks=[];last=None
    try:
        for s in guide:
            seq=[]
            for i in range(s['n']):
                ok,im=cap.read()
                if not ok:raise ValueError('帧数不完整')
                proof.add(n,im)
                if s['kind']=='detail':seq.append(cv.cvtColor(cv.resize(im,(384,216),interpolation=cv.INTER_AREA),cv.COLOR_BGR2GRAY))
                if i==s['n']//2:thumbs.append(cv.resize(im,(384,216),interpolation=cv.INTER_AREA))
                n+=1
            if seq:
                d=measure(s,seq)
                if last and last['tracked'] and d['tracked']:
                    d['join_pct']=round(float(np.linalg.norm(np.array(d['first'])-last['last'])*100),3)
                tracks.append(d);last=d
            else:last=None
        if cap.read()[0]:raise ValueError('额外帧')
        thumbs.append(cv.resize(im,(384,216),interpolation=cv.INTER_AREA))
    finally:cap.release()
    while len(thumbs)%4:thumbs.append(thumbs[-1]*0)
    sheet=np.vstack([np.hstack(thumbs[i:i+4]) for i in range(0,len(thumbs),4)])
    (out/'check.jpg').write_bytes(cv.imencode('.jpg',sheet,[1,93])[1].tobytes())
    qa=proof.finish()
    qa['encoded_checks']=qa['frames']
    qa.pop('compared',None)
    if not qa['passed']:raise ValueError(str(qa['errors'][:3]))
    data=json.loads(sp.check_output(['ffprobe','-v','error','-show_entries','stream=codec_type,codec_name,duration,width,height,avg_frame_rate','-of','json',path]))
    streams=data['streams']
    if {s['codec_type'] for s in streams}!={'video','audio'} or any(abs(float(s['duration'])-n/30)>.038 for s in streams):
        raise ValueError('音视频时长异常')
    return dict(qa=qa,tracking=tracks,streams=streams,motion=movement_review(tracks))

def master(info,reference,guide,music,out):
    for k in {s['k'] for s in guide}:
        m=info[k]
        if flight.stamp(Path(m['file']))!=m['stamp'] or flight.stamp(Path(m['proxy']))!=m['side_stamp']:
            raise ValueError('索引后源文件变化 '+k)
    bpm=cut224.beat(reference)*1800/reference['n']
    journey.soundtrack(dict(guide=guide,bpm=bpm,music=music),out)
    selected=recall(reference,guide)
    proof=visual218.Encoded(guide)
    tmp=out/'pending.mp4'
    cmd=['ffmpeg','-v','error','-nostdin','-n','-f','rawvideo','-pix_fmt','bgr24','-s','1920x1080','-r','30',
         '-i','pipe:0','-f','f32le','-ar','48000','-ac','2','-i',out/'mix.f32','-c:v','libx264','-threads','6',
         '-preset','veryfast','-crf','16','-vf','scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,setsar=1',
         '-colorspace','bt709','-color_trc','bt709','-color_primaries','bt709','-color_range','tv',
         '-c:a','aac','-b:a','224k','-movflags','+faststart',tmp]
    lut=np.uint8(np.stack([np.interp(np.arange(256),[0,33,105,192,255],values)
        for values in ([5,35,104,188,252],[3,32,107,194,253],[3,31,109,197,254])],axis=-1)).reshape(256,1,3)
    cards={};diff=[]
    with sp.Popen(cmd,stdin=sp.PIPE) as enc:
        for j,s in enumerate(guide):
            m=info[s['k']]
            target=reference_patch(m,s)
            for i,frame in enumerate(full(m,s)):
                if i==s['n']//2:
                    diff.append(round(float(cv.absdiff(small(frame),target).mean()),2))
                    if diff[-1]>32:raise ValueError('代理与主素材内容差异过大 '+s['k'])
                im=cv.LUT(frame,lut)
                if i==s['n']//2 and s['at'] in selected:cards[s['at']]=photo(im)
                if selected and j==len(guide)-1:
                    length=min(s['n'],round(2.85*1800/bpm))
                    t=(i+length-s['n'])/(length*.8)
                    im=fan(im,[cards[a] for a in selected],t)
                proof.expect(im)
                enc.stdin.write(memoryview(im))
            print('composited',j+1,len(guide),diff[-1],flush=True)
        enc.stdin.close()
        if enc.wait():raise ValueError('成片编码失败')
    result=review(tmp,guide,proof,out)
    dest=out/'journey.mp4'
    tmp.replace(dest)
    book.seal(dest);book.seal(out/'check.jpg')
    return dict(result,video=str(dest),shots=len(guide),fps=30,seconds=round(reference['n']/30,4),
        music='user' if music else 'journey.soundtrack',bpm=round(bpm,3),sfx=False,recap_frames=selected,
        proxy_mae=diff,edit=str(out/'index'/'edit.json'))
