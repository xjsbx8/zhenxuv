"""Only numeric visual descriptors leave this local sidecar."""
import json,sys
from pathlib import Path
import cv2 as cv,numpy as np
def strokes(frames):
    votes=[]
    for frame in frames:
        h,w=frame.shape[:2]
        hsv=cv.cvtColor(frame,cv.COLOR_BGR2HSV)
        mask=(hsv[:,:,1]>=78)&(hsv[:,:,2]>=112)
        for hue in np.argsort(np.bincount(hsv[:,:,0][mask]//10,minlength=18))[::-1][:5]:
            delta=np.abs(hsv[:,:,0].astype(int)-int(hue)*10-5)
            selected=mask & (np.minimum(delta,180-delta)<10)
            count=selected.sum(axis=1)
            for y in range(round(.59*h),round(.81*h)):
                b=max(2,round(h*.018))
                region=selected[y-b:y+b+1]
                total=int(region.sum())
                if total<w*.31 or total>w*1.65 or count[y-2*b:y-b].sum()+count[y+b+1:y+2*b+1].sum()>total*.43:continue
                xs=np.where(region.any(axis=0))[0]
                if xs[-1]-xs[0]<.31*w or abs((xs[-1]+xs[0])/w-1)>.42:continue
                if np.count_nonzero(region[1:]!=region[:-1])<w*.28:continue
                rgb=frame[y-b:y+b+1][region][:,::-1]
                votes.append((total,dict(y=round(y/h,3),h=int(hue)*10+5,rgb=np.percentile(rgb,80,axis=0).astype(int).tolist())))
    return max(votes,key=lambda p:p[0])[1] if votes else None

def run(dest,out):
    rows=json.loads((dest/'analysis.json').read_text('utf8'))
    w,h=rows['w'],rows['h']
    from performance_probe import detector
    face=detector();previous=[];features=[]
    for i,shot in enumerate(rows['shots']):
        if not i%12:sheet=cv.imdecode(np.frombuffer((dest/f'{i//12}.jpg').read_bytes(),np.uint8),cv.IMREAD_COLOR)
        y=i%12*(h+4)
        frames=[sheet[y:y+h,x:x+w] for x in [88+j*(w+4) for j in range(3)]]
        thumb=np.stack([cv.resize(f,(10,14),interpolation=cv.INTER_AREA).astype(np.float32) for f in frames])
        distances=np.array([np.abs(t-thumb).mean() for t in previous[:-1]])
        echo=int(distances.argmin())+1 if distances.size and distances.min()<12 and thumb.std()>23 else None
        previous.append(thumb)
        widths=[]
        if face is not None:
            for f in frames:
                boxes=face.detectMultiScale(cv.cvtColor(f,cv.COLOR_BGR2GRAY),1.12,4,minSize=(16,16))
                if len(boxes):widths.append(max(b[2] for b in boxes)/w)
        fw=float(np.median(widths)) if widths else 0
        features.append(dict(strokes=strokes(frames),faces=len(widths),face_width=round(fw,2),echo=echo,
              travel=round(float(np.abs(thumb[2]-thumb[0]).mean())/255,3),
              scale='close' if fw>.4 else 'medium' if fw>.2 else 'wide' if fw else 'unknown'))
    out.write_text(json.dumps(features),'utf8')
if __name__=='__main__':run(*map(Path,sys.argv[1:]))

