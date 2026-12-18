"""Local visual measurements. Keep reference pixels and OCR strings out of the plan."""
import cv2 as cv, numpy as np, sys,json,re,subprocess,math
from pathlib import Path
cv.setNumThreads(2)
def sample(path):
    cap=cv.VideoCapture(path)
    w,h=[cap.get(i) for i in (3,4)]
    cap.release()
    if min(w,h)<1:raise ValueError('无法读取样片')
    shape='320:-2' if w>=h else '-2:320'
    buf=subprocess.check_output(['ffmpeg','-nostdin','-v','error','-i',path,'-t','300','-vf','fps=2,scale='+shape+':flags=area,setsar=1','-pix_fmt','bgr24','-f','rawvideo','-'],timeout=100)
    a,b=(320,round(160*h/w)*2) if w>=h else (round(160*w/h)*2,320)
    if len(buf)<6*a*b*3:raise ValueError('参考片需至少三秒')
    return np.frombuffer(buf,np.uint8).reshape(-1,b,a,3)
def learn(path):
    frames=sample(path)
    n,h,w,_=frames.shape
    x=y=0;rw=w;rh=h
    if w>h:
        # Find a coherent changing portrait inset with relatively static surroundings.
        delta=np.abs(np.diff(frames.astype(np.int16),axis=0)).mean(3)
        motion=(delta>27).mean(0).astype('f')
        best=-1
        for height in range(int(h*.48),int(h*.94),4):
            width=round(height*9/16)
            inner=cv.boxFilter(motion,-1,(width,height))
            outer=cv.boxFilter(motion,-1,(width+18,height+18))
            score=(inner-outer)*((width+18)*(height+18)/((width+18)*(height+18)-width*height))*height**.55
            score[:height//2]=-5;score[h-height//2:]=-5;score[:,:width//2]=-5;score[:,w-width//2:]=-5
            _,v,_,(u,t)=cv.minMaxLoc(score)
            if v>best:best=v;x=u-width//2;y=t-height//2;rw=width;rh=height
        if best<.07:raise ValueError('未找到活动竖屏区域，请提供竖屏样片')
    strips=frames[:,y:y+rh,x:x+rw]
    mini=np.stack([cv.resize(im,(36,64),interpolation=cv.INTER_AREA)for im in strips])
    delta=np.abs(np.diff(mini.astype('f'),axis=0)).mean((1,2,3))
    # For a tutorial isolate the active example before the presenter pauses playback.
    a=0;b=n
    if w>h and n>32:
        length=min(32,len(delta))
        a=int(np.argmax(np.convolve(np.minimum(delta,10),np.ones(length),'valid')))
        b=a+length
        while a>=6 and np.max(delta[a-6:a])>10:a-=3
        while b+6<n and np.max(delta[b:b+6])>10:b+=3
    motion=delta[a:b-1]
    threshold=max(12,float(np.median(motion)*1.8))
    cuts=[]
    for i,z in enumerate(motion,1):
        if z>=threshold and (not cuts or i-cuts[-1]>2):cuts.append(i)
    pace=float(np.median(np.diff([0,*cuts,b-a]))/2)
    scene=mini[a:b]
    hsv=np.stack([cv.cvtColor(im,cv.COLOR_BGR2HSV) for im in scene])
    head=hsv[:,2:15]
    bright=((head[...,2]>182)&((head[...,1]<96)|((head[...,0]>15)&(head[...,0]<38)))).mean((1,2))
    density=float(np.clip(np.mean(bright>.055),.18,.72))
    sides=np.concatenate([hsv[:,3:27,:6],hsv[:,3:27,-6:]],2).reshape(-1,3)
    sat=sides[(sides[:,1]>90)&(sides[:,2]>58)]
    bins=np.bincount(((sat[:,0].astype(int)+5)%180)//10,minlength=18)
    colors=[]
    for k in bins.argsort()[::-1]:
        if bins[k]<max(8,len(sat)*.045):break
        if any(min(abs(int(k)-v),18-abs(int(k)-v))<3 for v in colors):continue
        colors.append(int(k))
        if len(colors)>=3:break
    return dict(region=[round(i,4) for i in (x/w,y/h,rw/w,rh/h)],window=[a/2,b/2],sample_count=b-a,
      cuts=[round((a+k)/2,2) for k in cuts],pace=round(pace,2),emphasis=round(density,3),
      hues=[i*20 for i in colors],light_share=round(float(np.mean(sides[:,2]>172)),3),
      top_ink=round(float(np.mean(bright)),3))

def inspect_screen(path):
    # Locate a search-results pane outside the actual conversation. No full-frame fallback.
    cap=cv.VideoCapture(path);fps=cap.get(5);count=int(cap.get(7))
    if fps<1 or count/fps<1.5:return None
    cap.set(1,int(count*.5))
    ok,frame=cap.read()
    if not ok:return None
    h,w=frame.shape[:2]
    gray=cv.cvtColor(frame,cv.COLOR_BGR2GRAY)
    edge=np.where(((gray<70).mean(0)>.64)&(np.arange(w)>w*.22)&(np.arange(w)<w*.8))[0]
    if not len(edge):return None
    right=int(edge[0])-int(w*.02)
    from rapidocr_onnxruntime import RapidOCR
    reader=RapidOCR(intra_op_num_threads=3,inter_op_num_threads=1)
    rows,_=reader(frame[:,:right],use_cls=False)
    if not rows:return None
    def hits(p):return [np.array(box).astype(int) for box,txt,conf in rows if conf>.65 and re.search(p,txt.replace(' ',''),re.I)]
    dates=hits(r'\d\d[:：]\d\d[:：]\d\d')
    query=hits('搜[索素]|search')
    apps=hits('微信|Weixin|聊天')
    if len(dates)<2 or not query or not apps:return None
    pair=[d for d in dates if any(abs(d[:,1].mean()-a[:,1].mean())<h*.03 for a in apps)]
    if len(pair)<2:return None
    # Keep the search control, timestamp and app columns. Obscure thumbnails on output.
    pair=sorted(pair,key=lambda d:d[:,1].mean())[:2]
    x=int(w*.004)
    right=min(right,int(max(v[:,0].max()for v in apps)+w*.026))
    y=max(0,int(pair[0][:,1].min()-h*.265))
    bot=min(h,int(pair[1][:,1].max()+h*.015))
    if right-x<w*.1 or bot-y<.25*h:return None
    rect=[int(k//2*2) for k in (x,y,right-x,bot-y)]
    x,y,rw,rh=rect
    if right>int(w*.75) or min(v[:,0].min()for v in pair)<x+rw*.23:return None
    # Reject scene changes and rank windows by real motion inside the selected area.
    cap.set(1,0)
    ref=cv.resize(gray[y:y+rh,x:x+rw],(100,80))
    last=None; scores=[];step=max(1,round(fps/6))
    for i in range(min(count,int(fps*90))):
        if not cap.grab():break
        if i%step:continue
        ok,im=cap.retrieve()
        if not ok:break
        cur=cv.resize(cv.cvtColor(im[y:y+rh,x:x+rw],cv.COLOR_BGR2GRAY),(100,80))
        if cv.absdiff(cur,ref).mean()>8 or cv.absdiff(cur[41:],ref[41:]).mean()>5:scores.append(-1e5)
        else:scores.append(float(cv.absdiff(cur,last).mean()) if last is not None else 0.)
        last=cur
    cap.release()
    size=math.ceil(3*fps/step)
    if len(scores)<size:return None
    weights=np.convolve(scores,np.ones(size),'valid')
    if weights.max()<=.2:return None
    return dict(start=round(float(weights.argmax()*step/fps),3),crop=rect,thumb_end=round((min(v[:,0].min() for v in pair)-x-4)/rw,3),seconds=3,features=['search','time','chat'])
if __name__=='__main__':
    data=json.loads(Path(sys.argv[1]).read_text('utf8'))
    profile=learn(data['reference'])
    clips={}
    for s in data['screens']:
        try:clips[s]=inspect_screen(s)
        except Exception:clips[s]=None
    Path(sys.argv[2]).write_text(json.dumps(dict(style=profile,clips=clips)),'utf8')
