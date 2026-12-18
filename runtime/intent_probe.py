"""Only numeric visual descriptors leave this local sidecar."""
import json,sys
from pathlib import Path
import cv2 as cv,numpy as np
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
        features.append(dict(faces=len(widths),face_width=round(fw,2),echo=echo,
              travel=round(float(np.abs(thumb[2]-thumb[0]).mean())/255,3),
              scale='close' if fw>.4 else 'medium' if fw>.2 else 'wide' if fw else 'unknown'))
    out.write_text(json.dumps(features),'utf8')
if __name__=='__main__':run(*map(Path,sys.argv[1:]))

