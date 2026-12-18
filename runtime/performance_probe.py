"""Visual/acoustic measurements only. No topic-specific prompts or timecodes."""
import cv2 as cv,numpy as np,json,sys,subprocess,math
from pathlib import Path
cv.setNumThreads(2)

def decode(path,opts):
    return subprocess.check_output(['ffmpeg','-v','error','-nostdin','-threads','4','-i',str(path),*opts,'-'],timeout=200)
def audio(path,limit):
    try:
        a=np.frombuffer(decode(path,['-t',str(limit),'-vn','-ac','1','-ar','16000','-f','f32le']),'f')
    except subprocess.CalledProcessError:return np.zeros(1,'f')
    return a
def acoustic(a,t):
    start=max(0,round(t*16000)-400)
    z=a[start:start+800]
    if len(z)<800:return -90,0
    z=z-z.mean()
    amp=20*math.log10(1e-6+np.linalg.norm(z)/math.sqrt(800))
    v=np.correlate(z,z,'full')[799:]
    k=int(v[44:224].argmax()+44)
    return round(amp,2),round(16000/k) if v[k]>.36*v[0] and amp>-48 else 0
def hand_motion(im,prev,face):
    # Flow-weighted, skin-coloured moving area outside the tracked face.
    h,w=im.shape[:2];fx,fy,fw=face
    gray=cv.cvtColor(im,cv.COLOR_BGR2GRAY)
    Y,C,R=cv.split(cv.cvtColor(im,cv.COLOR_BGR2YCrCb))
    mask=(C>136)&(C<191)&(R<138)&(R>69)&(Y>48)
    yy,xx=np.ogrid[:h,:w]
    mask &= (((xx/w-fx)/(fw*.58))**2+((yy/h-fy)/(fw*.68*w/h))**2>1.0)
    mask &= (yy/h>fy-.05)&(yy/h<.93)
    delta=cv.absdiff(gray,prev) if prev is not None else np.zeros_like(gray)
    mv=cv.dilate((delta>13).astype('uint8'),np.ones((5,5),np.uint8))
    mask=mask& (mv>0)
    blobs=cv.connectedComponentsWithStats(mask.astype('uint8'))
    if blobs[0]==1:return gray,(0.,.5,.5)
    i=1+blobs[2][1:,4].argmax()
    area=blobs[2][i,4]/(h*w);x,y=blobs[3][i]
    return gray,(round(float(area),5),round(float(x/w),3),round(float(y/h),3))
def detector():
    if not hasattr(cv,'CascadeClassifier'):return None
    file=Path(cv.data.haarcascades)/'haarcascade_frontalface_default.xml'
    if not file.is_file():return None
    # OpenCV on Windows cannot always open a Unicode installation path.
    fs=cv.FileStorage(file.read_text('utf8'),cv.FILE_STORAGE_READ | cv.FILE_STORAGE_MEMORY)
    det=cv.CascadeClassifier()
    try:det.read(fs.getFirstTopLevelNode())
    finally:fs.release()
    return None if det.empty() else det

def track(path,chain):
    fps=15;w,h=144,256
    a=audio(path,180)
    det=detector()
    from interaction import Hands,candidates,products,stats
    try:model=Hands()
    except (ImportError,OSError):model=None
    points=[];regions=[]
    def stream():
        cmd=['ffmpeg','-v','error','-nostdin','-threads','4','-i',str(path),'-t','180','-vf',f'fps={fps},scale={2*w}:{2*h},'+chain,'-pix_fmt','bgr24','-f','rawvideo','-']
        with subprocess.Popen(cmd,stdout=subprocess.PIPE) as proc:
            try:
                while buf:=proc.stdout.read(12*w*h):
                    yield np.frombuffer(buf,np.uint8).reshape(2*h,2*w,3)
                if proc.wait():raise ValueError('口播解码失败')
            finally:
                if proc.poll() is None:proc.kill()
                if model:model.close()
    prev=None;face=(.5,.36,.60);hits=0;record=[]
    for i,big in enumerate(stream()):
        points.append(model.read(big,round(i*1000/fps))if model else [])
        regions.append(list(candidates(big))if model else [])
        im=cv.resize(big,(w,h),interpolation=cv.INTER_AREA)
        gray=cv.cvtColor(im,cv.COLOR_BGR2GRAY)
        if det is not None and i%3==0:
            f=det.detectMultiScale(gray,1.10,4,minSize=(w//4,w//4))
            if len(f):
                x,y,s,_=max(f,key=lambda b:b[2]);hits+=1
                face=tuple(round(float(v),4) for v in ((x+s*.5)/w,(y+s*.5)/h,s/w))
        fx,fy,fw=face
        # Local contrast change around eyes and mouth after compensating for head translation.
        cx,cy=int(w*fx),int(h*fy)
        roi=cv.getRectSubPix(gray,(int(fw*w*.72),int(fw*w*.66)),(cx,cy))
        patch=cv.resize(roi,(40,34))
        express=0 if i==0 else round(cv.absdiff(patch,old).mean().item(),2)
        old=patch
        prev,hand=hand_motion(im,prev,face)
        record.append([round(i/fps,4),*face,*hand,*acoustic(a,i/fps),express])
    objects=products(regions,points,fps)
    return dict(fps=fps,face_hits=hits,frames=record,hands=points,objects=objects,tracking=dict(face_detector='haar' if det is not None else 'unavailable',detector='HandLandmarker' if model else 'motion-only',**stats(points,objects)))
def reference(path):
    # Sample the complete tutorial, isolate recurring full-frame presenter demonstrations.
    fps=5;w,h=90,160
    vid=decode(path,['-t','600','-vf',f'fps={fps},scale={w}:{h}:flags=area','-pix_fmt','bgr24','-f','rawvideo'])
    images=np.frombuffer(vid,'uint8').reshape(-1,h,w,3)
    if len(images)<15:raise ValueError('参考片需至少三秒')
    a=audio(path,600);bins=[];light=[];faces=[];mov=[];amp=[];scales=[];prev=None;small=[];inks=[]
    det=detector()
    for i,im in enumerate(images):
        hsv=cv.cvtColor(im,cv.COLOR_BGR2HSV)
        hue,s,v=cv.split(hsv[91:140,12:78])
        hist=np.bincount(((hue[s>100].astype(int)+6)%180)//12,minlength=15)
        bins.append(hist.argmax() if hist.max()>s.size*.14 else -1)
        g=cv.cvtColor(im,cv.COLOR_BGR2GRAY)
        light.append(float(np.percentile(g,92)))
        small.append(cv.resize(g,(15,22)))
        if i%2==0:
            found=det.detectMultiScale(g,1.12,3,minSize=(16,16)) if det is not None else []
            face=(.5,.36,.40)
            if len(found):
                x,y,size,_=max(found,key=lambda b:b[2]);face=((x+.5*size)/w,(y+.5*size)/h,size/w)
        faces.append(float(face[1]));scales.append(float(face[2]))
        prev,hand=hand_motion(im,prev,face);mov.append(hand[0])
        amp.append(acoustic(a,i/fps)[0])
        # Small, high-contrast clustered strokes on the lower foreground.
        mask=(g>202)&(cv.absdiff(g,cv.GaussianBlur(g,(5,5),0))>27)
        inks.append(mask[80:139,10:80].sum(axis=1))
    bins=np.array(bins);lit=np.array(light);vol=np.array(amp);mov=np.array(mov)
    valid=(lit>110)&(np.array(faces)<.53)
    mode=max(set(bins[valid].tolist())-{-1},key=lambda k:(bins[valid]==k).sum(),default=-1)
    # Reject dimmed overlays and holds in tutorial commentary.
    thumb=np.array(small,dtype='f')
    change=np.abs(np.diff(thumb,axis=0,prepend=thumb[:1])).mean((1,2))
    active=np.convolve((change>3).astype(int),np.ones(5),'same')>=2
    selected=(bins==mode)&valid&active&(lit>=np.percentile(lit,45)*.90)
    if mode<0 or selected.sum()<fps*3:selected=valid&active
    if selected.sum()<fps*2:selected=np.ones(len(images),bool)
    selected=np.convolve(selected.astype(int),np.ones(3),'same')>=2
    starts=np.where(np.diff(np.r_[0,selected,0])==1)[0];ends=np.where(np.diff(np.r_[0,selected,0])==-1)[0]
    ranges=[];seen=[];ids=[];dups=0
    for lo,hi in zip(starts,ends):
        if hi-lo<3:continue
        segment=np.array(small[lo:hi],dtype='f')
        matches=0
        if seen:
            pool=np.array(seen)
            for u in segment[::3]:
                if np.min(np.abs(pool-u).mean((1,2)))<11:matches+=1
        if matches>len(segment[::3])*.62:dups+=1;continue
        seen.extend(segment[::2]);ids.extend(range(lo,hi))
        ranges.append([float(lo/fps),float(hi/fps)])
    if not ids:ids=list(range(len(images)))
    ii=np.array(ids)
    sc=np.array(scales)[ii]
    widths=sc[sc!=.40]
    spread=float(np.percentile(widths,80)/np.percentile(widths,30)-1) if len(widths)>6 else .12
    gestures=mov[ii];voice=vol[ii]
    peaks=(gestures>max(.003,np.percentile(gestures,75)))
    beat=(voice>np.percentile(voice,60))
    match=np.convolve(beat.astype(float),np.ones(3),'same')>0
    ys=np.array(inks)[ii].mean(0)
    # Example moments are descriptive measurements, never copied into the cut.
    examples=[]
    for pos in np.argsort(gestures*match)[::-1]:
        if not peaks[pos] or not match[pos]:continue
        t=round(float(ii[pos]/fps),2)
        if any(abs(t-e['second'])<1.5 for e in examples):continue
        examples.append(dict(second=t,motion=float(gestures[pos]),db=float(voice[pos]),face_width=round(float(sc[pos]),3)))
        if len(examples)==8:break
    stroke=[]
    for i in ids:
        hue,sat,val=cv.split(cv.cvtColor(images[i],cv.COLOR_BGR2HSV))
        light_text=(sat>74)&(val>214)&(cv.absdiff(val,cv.GaussianBlur(val,(5,5),0))>17)
        stroke.extend(hue[light_text].tolist())
    key_hue=int(np.argmax(np.bincount(np.array(stroke)//8))*16+8) if len(stroke)>45 else None
    return dict(highlight_hue=key_hue,duration=round(len(images)/fps,1),scope='recurring_subject' if mode>=0 else 'full_frame',
        windows=ranges[:50],samples=len(ids),duplicate_runs=dups,scale_spread=round(spread,3),
        gesture_ratio=round(float(peaks.mean()),3),voice_gesture_overlap=round(float(match[peaks].mean()),3) if peaks.any()else 0,
        caption_band=round((80+int(ys.argmax()))/h,3),examples=examples,
        accent_hue=int(mode*24) if mode>=0 else None)
if __name__=='__main__':
    import visual_probe,story_probe
    job=json.loads(Path(sys.argv[1]).read_text('utf8'))
    result=dict(model=reference(job['ref']),source=track(job['raw'],job['chain']),screens={})
    for name in job['screens']:
        try:result['screens'][name]=(story_probe.search_pane if job.get('creative') else visual_probe.inspect_screen)(name)
        except Exception:result['screens'][name]=None
    Path(sys.argv[2]).write_text(json.dumps(result),'utf8')
