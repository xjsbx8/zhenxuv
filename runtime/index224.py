"""Local SDR travel index. No user annotations, scene IDs or decisions required."""
from pathlib import Path
import json,time,subprocess as sp
from concurrent.futures import ThreadPoolExecutor
import numpy as np,cv2 as cv
import media_color as mc,flight,anchor223,steady223
from collections import Counter

def write(file,data):
    mc.write(file,data)

def inspect(name):
    path=Path(name)
    m=mc.probe(path)
    color=mc.determine(m['stream'])
    if color['state']!='ready' or color['route']!='passthrough':
        raise ValueError('需要已确认的 SDR 原片 '+path.name)
    d=float(m['stream'].get('duration') or m['duration'])
    side=path.with_suffix('.LRF')
    if not side.is_file() or side.is_symlink():side=path
    if side!=path:
        try:
            mm=mc.probe(side)
            if (abs(float(mm['stream'].get('duration') or mm['duration'])-d)>.13
                or abs(mm['w']/mm['h']-m['w']/m['h'])>.01
                or mm['stream']['rotation']!=m['stream']['rotation']):side=path
        except (ValueError,KeyError,OSError):side=path
    return dict(file=str(path),proxy=str(side),stamp=flight.stamp(path),side_stamp=flight.stamp(side),
                duration=d,rotation=m['stream']['rotation']%360,w=m['w'],h=m['h'])

def read(path,w,h,fps,at=0,n=None):
    cmd=['ffmpeg','-loglevel','error','-nostdin','-threads','3','-ss',str(at),'-i',str(path),
         '-map','0:v:0','-an','-vf',f'fps={fps}:round=near,scale={w}:{h}:flags=area','-pix_fmt','bgr24']
    if n:cmd+=['-frames:v',str(n)]
    with sp.Popen(cmd+['-f','rawvideo','-'],stdout=sp.PIPE) as dec:
        while True:
            raw=dec.stdout.read(w*h*3)
            if not raw:break
            yield np.frombuffer(raw,np.uint8).reshape(h,w,3)
        if dec.wait():raise ValueError('素材解码失败')

def profile(path):
    m=mc.probe(path)
    fps=30
    n=min(round(float(m['stream'].get('duration') or m['duration'])*fps),60*fps)
    if n<90:raise ValueError('参考片需要至少三秒')
    frames=np.array([cv.cvtColor(x,cv.COLOR_BGR2GRAY) for x in read(path,192,108,fps,n=n)])
    diffs=np.array([0.]+[float(cv.absdiff(a,b).mean()) for a,b in zip(frames,frames[1:])])
    cuts=[i for i in range(2,len(diffs)-2) if diffs[i]>max(27,1.6*np.median(diffs[max(0,i-5):i+5]))
          and diffs[i]==max(diffs[i-2:i+3])]
    intent=anchor223.study(frames[::2],15)
    if intent['intent']=='hold':intent=anchor223.reference(path)
    def borders(g):
        edges=cv.Canny(g,80,180)
        lines=cv.HoughLinesP(edges,1,np.pi/180,20,minLineLength=16,maxLineGap=2)
        return 0 if lines is None else sum(1 for x,y,u,v in lines.reshape(-1,4) if min(abs(x-u),abs(y-v))>=5)
    ang=[borders(g) for g in frames[::3]]
    tail=int(len(ang)*.14)
    return dict(n=len(frames),fps=fps,aspect=round(m['w']/m['h'],4),cuts=cuts,reference=intent,
        closing_detail=[round(float(np.mean(ang[:-tail])),2),round(float(np.mean(ang[-tail:])),2)],
        audio=m['audio'],stamp=flight.stamp(Path(path)))

class Detect:
    def __init__(self):
        from scene18 import _VisionSuite
        self.suite=_VisionSuite()
        self.det=self.suite.get_detector()
        if not self.det:raise ValueError('请安装本地实物检测模型')
    def __call__(self,im):
        mp=self.suite.mp
        p=mp.Image(image_format=mp.ImageFormat.SRGB,data=cv.cvtColor(im,cv.COLOR_BGR2RGB))
        boxes=[]
        for item in self.det.detect(p).detections:
            c=item.categories[0]
            b=item.bounding_box
            x,y,w,h=b.origin_x,b.origin_y,b.width,b.height
            boxes.append([c.category_name,round(c.score,4),int(x),int(y),int(w),int(h)])
        return boxes

def scan(k,m,out,detect):
    w=270
    h=round(w*m['h']/m['w'])
    rate=1.25 if m['duration']>30 else 3
    rows=[]
    images=[]
    for i,im in enumerate(read(m['proxy'],w,h,rate)):
        t=(i+.5)/rate
        g=cv.cvtColor(im,cv.COLOR_BGR2GRAY)
        if g.std()<13 or g.mean()<13 or g.mean()>242:continue
        detections=detect(im)
        rows.append(dict(t=round(t,4),boxes=detections))
        images.append(cv.imencode('.jpg',im,[1,85])[1].tobytes())
    with (out/(k+'.bin')).open('wb') as stream:
        for row,blob in zip(rows,images):
            row.update(offset=stream.tell(),size=len(blob))
            stream.write(blob)
    write(out/(k+'.json'),rows)
    print(k,len(rows),Counter(d[0] for r in rows for d in r['boxes']).most_common(5),flush=True)

def run(files,ref,out):
    cv.setNumThreads(2)
    t0=time.perf_counter()
    out.mkdir(parents=True,exist_ok=False)
    write(out/'start.json',dict(epoch=time.time(),count=len(files)))
    if not 2<=len(files)<=32 or len(set(files+[ref]))!=len(files)+1:raise ValueError('需要两条以上不同的实拍及单独的参考片')
    with ThreadPoolExecutor(4) as pool:
        future=pool.submit(profile,ref)
        info={f'V{i+1:02d}':m for i,m in enumerate(pool.map(inspect,files))}
        if len(set(x['stamp'] for x in info.values()))!=len(files):raise ValueError('重复素材')
        suspect=steady223.orientation_review({k:m['rotation'] for k,m in info.items()})
        for k,m in info.items():m['orientation_review']=k in suspect
        write(out/'files.json',info)
        print('index',len(info),'proxy',sum(v['file']!=v['proxy'] for v in info.values()),'orientation_review',suspect,flush=True)
        def group(keys):
            detect=Detect()
            for k in keys:scan(k,info[k],out,detect)
        tasks=[pool.submit(group,keys) for keys in (list(info)[::2],list(info)[1::2])]
        prof=future.result()
        print('reference',prof,flush=True)
        write(out/'reference.json',prof)
        for task in tasks:task.result()
    write(out/'index_time.json',dict(seconds=round(time.perf_counter()-t0,3)))

if __name__=='__main__':
    import sys
    task=json.loads(Path(sys.argv[1]).read_text('utf8'))
    run(task['files'],task['reference'],Path(sys.argv[2]))
