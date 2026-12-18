"""Local hand landmarks and short, hand-anchored packaging tracks."""
from pathlib import Path
import cv2 as cv, numpy as np, math,hashlib
MODEL=Path(__file__).resolve().parents[1]/'models'/'hand_landmarker.task'
DIGEST='fbc2a30080c3c557093b5ddfc334698132eb341044ccee322ccf8bcf3607cde1'
class Hands:
    def __init__(self):
        import mediapipe as mp
        self.mp=mp
        vis=mp.tasks.vision
        data=MODEL.read_bytes()
        if hashlib.sha256(data).hexdigest()!=DIGEST:raise ValueError('手势模型校验失败')
        self.det=vis.HandLandmarker.create_from_options(vis.HandLandmarkerOptions(
            base_options=mp.tasks.BaseOptions(model_asset_buffer=data),
            running_mode=vis.RunningMode.VIDEO,num_hands=2,
            min_hand_detection_confidence=.25,min_hand_presence_confidence=.32,min_tracking_confidence=.34))
    def read(self,im,ms):
        mp=self.mp
        a=mp.Image(image_format=mp.ImageFormat.SRGB,data=cv.cvtColor(im,cv.COLOR_BGR2RGB))
        result=self.det.detect_for_video(a,ms)
        return [[[round(p.x,4),round(p.y,4)]for p in hand]for hand in result.hand_landmarks]
    def close(self):self.det.close()
def candidates(im):
    # Pale packaging only. Strong text strokes and faces should not seed a track.
    H,W=im.shape[:2]
    y,cr,cb=cv.split(cv.cvtColor(im,cv.COLOR_BGR2YCrCb))
    h,s,v=cv.split(cv.cvtColor(im,cv.COLOR_BGR2HSV))
    mask=((v>158)&(s<105)&(cr<142)&(y>141)).astype('uint8')
    k=max(3,int(W*.014)|1)
    mask=cv.morphologyEx(mask,cv.MORPH_CLOSE,np.ones((k*2+1,k),np.uint8))
    mask=cv.morphologyEx(mask,cv.MORPH_OPEN,np.ones((k,k),np.uint8))
    for x,y,w,h,a in cv.connectedComponentsWithStats(mask)[2][1:]:
        if .012<a/(W*H)<.28 and .088<w/W<.6 and .125<h/H<.66 and a>.49*w*h and .21<w/h<1.65:
            yield tuple(round(float(v),4)for v in ((x+w/2)/W,(y+h/2)/H,w/W,h/H))
def products(boxes,hands,fps):
    # Offline association allows confirmation of a track after a finger becomes visible.
    tracks=[]
    for i,items in enumerate(boxes):
        pairs=[]
        for t,tr in enumerate(tracks):
            j,b,_=tr[-1]
            if i-j>max(2,round(.14*fps)):continue
            for k,(x,y,w,h) in enumerate(items):
                d=math.hypot((x-b[0])*.65,y-b[1])
                dr=abs(math.log((w/h)/(b[2]/b[3])))
                if d<.20 and dr<.62 and .45<w*h/(b[2]*b[3])<2.25:pairs.append((d+.19*dr,t,k))
        linked={}
        for _,t,k in sorted(pairs):
            if k not in linked and t not in linked.values():linked[k]=t
        for k,b in enumerate(items):
            x,y,w,h=b
            if y+h/2>.986 or y-h/2<.012:continue
            grip=any(abs(px-x)<w*.6 and abs(py-y+h*.42)<min(.11,.31*h+.025)
                     for hand in hands[i]for px,py in (hand[z]for z in (4,8,12)))
            if k not in linked:tracks.append([])
            tracks[linked.get(k,-1)].append((i,b,grip))
    rows=[[]for _ in hands];serial=0
    for tr in tracks:
        grips=[i for i,_,g in tr if g]
        if len(tr)<max(4,fps*.24) or len(grips)<max(2,len(tr)*.16):continue
        serial+=1
        for k,(i,b,g) in enumerate(tr):
            if min(abs(i-j)for j in grips)>.65*fps:continue
            # Three-sample symmetric filter reduces wobble without a trailing label.
            a=tr[max(0,k-1)][1];c=tr[min(k+1,len(tr)-1)][1]
            box=[round(.16*u+.68*v+.16*w,4)for u,v,w in zip(a,b,c)]
            before=tr[max(0,k-round(.18*fps))][1]
            lift=before[1]-b[1]
            rows[i].append(dict(id=serial,box=box,grip=g,lift=round(lift,3)))
    active=None
    for row in rows:
        if not row:active=None;continue
        def priority(o):
            x,y,w,h=o['box']
            return .56-y+o['lift']*.58+(.074 if o['id']==active else 0)
        active=max(row,key=priority)['id']
        for o in row:o['active']=o['id']==active
    return rows

def stats(hands,rows):
    return dict(samples=len(hands),with_hands=sum(bool(h)for h in hands),both_hands=sum(len(h)==2 for h in hands),
                with_objects=sum(bool(r)for r in rows),dual_objects=sum(len(r)>1 for r in rows),
                tracks=sorted({o['id']for r in rows for o in r}))

def diagnostic(job,folder):
    import subprocess,json
    path,start,duration=job['path'],job['start'],job['duration']
    # Preserve display aspect, even on anamorphic or landscape inputs.
    cmd=['ffmpeg','-v','error','-nostdin','-ss',str(start),'-i',path,'-t',str(duration)]
    vf="fps=30,scale=w='if(gte(dar,1),960,2*round(480*dar))':h='if(gte(dar,1),2*round(480/dar),960)',setsar=1"
    if job.get('chain'):vf+=','+job['chain']
    dec=cmd+['-vf',vf,'-an','-f','image2pipe','-c:v','ppm','-']
    fps=15;hands=[];boxes=[]
    def frames():
        with __import__('subprocess').Popen(dec,stdout=subprocess.PIPE) as reader:
            while reader.stdout.readline()==b'P6\n':
                w,h=map(int,reader.stdout.readline().split())
                assert reader.stdout.readline().strip()==b'255'
                yield np.frombuffer(reader.stdout.read(w*h*3),np.uint8).reshape(h,w,3)[:,:,::-1].copy()
            if reader.wait():raise ValueError('视频解码失败')
    model=Hands()
    try:
        for i,im in enumerate(frames()):
            if i%2==0:
                h,w=im.shape[:2];small=cv.resize(im,(round(w*512/max(w,h)),round(h*512/max(w,h))),interpolation=cv.INTER_AREA)
                hands.append(model.read(small,round(i*1000/30)))
                boxes.append(list(candidates(small)))
    finally:model.close()
    if not hands:raise ValueError('视频没有可解码帧')
    objs=products(boxes,hands,fps)
    meta=dict(**stats(hands,objs),fps=fps,start=start,coordinates='normalized cx,cy,width,height; landmarks x,y',hands=hands,objects=objs)
    (folder/'track.json').write_text(json.dumps(meta,ensure_ascii=False),'utf8')
    enc=['ffmpeg','-nostdin','-loglevel','error','-y','-f','rawvideo','-pix_fmt','bgr24','-s',f'{w}x{h}','-r','30','-i','-',*cmd[4:],
        '-map','0:v','-map','1:a:0?','-pix_fmt','yuv420p','-c:v','libx264','-preset','veryfast','-crf','17','-c:a','aac','-movflags','+faststart',str(folder/'track.mp4')]
    with subprocess.Popen(enc,stdin=subprocess.PIPE) as proc:
        for i,im in enumerate(frames()):
            n=i//2
            for hand in hands[n]:
                for k in (4,8,12):
                    x,y=hand[k];pt=round(x*w),round(y*h)
                    cv.circle(im,pt,5,(44,40,38),2,cv.LINE_AA)
                    cv.circle(im,pt,4,(255,255,255),2,cv.LINE_AA)
            for o in objs[n]:
                nxt=next((p for p in objs[n+1] if p['id']==o['id']),None)if i%2 and n+1<len(objs)else None
                x,y,b,d=[(a+c)/2 for a,c in zip(o['box'],nxt['box'])] if nxt else o['box']
                color=(103,238,255) if o['active'] else (255,255,255)
                for u in (-1,1):
                    for v in (-1,1):
                        l=round(w*(x+u*b/2))+u*3;t=round(h*(y+v*d/2))+v*3
                        pts=np.array([[l-16*u,t],[l,t],[l,t-16*v]],np.int32)
                        for col,thick in [((42,36,34),5),(color,3 if o['active']else 2)]:
                            cv.polylines(im,[pts],False,col,thick,cv.LINE_AA)
                org=(max(3,round((x-b/2)*w)),max(22,round((y-d/2)*h)-12))
                for col,thick in [((30,30,30),4),(color,2)]:
                    cv.putText(im,str(o['id']).zfill(2),org,cv.FONT_HERSHEY_SIMPLEX,.62,col,thick,cv.LINE_AA)
            proc.stdin.write(im.tobytes())
        proc.stdin.close()
        if proc.wait():raise ValueError('跟踪预览编码失败')
if __name__=='__main__':
    import json,sys
    f=Path(sys.argv[1]);diagnostic(json.loads(f.read_text('utf8')),f.parent)
