import math
def search_pane(path):
    """Pair a visible search term with its actual result count, verifying at both ends."""
    import cv2 as cv,numpy as np,re
    from rapidocr_onnxruntime import RapidOCR
    cap=cv.VideoCapture(path);fps=cap.get(5);count=int(cap.get(7))
    if fps<1 or count/fps<1.8:return None
    reader=RapidOCR(intra_op_num_threads=3,inter_op_num_threads=1)
    def inspect(frame):
        h,w=frame.shape[:2]
        # Inspect only the left column. Output crop is determined by detected labels.
        rows,_=reader(frame[:,:int(w*.36)],use_cls=False)
        matches=[];labels=[];dates=[]
        for box,txt,score in rows or []:
            if score<.78:continue
            s=txt.replace(' ','');x,y=np.min(box,axis=0);u,v=np.max(box,axis=0)
            hit=re.search(r'搜[索素]到(\d+)条.{0,16}?关于["“「]?([\w\u4e00-\u9fff]{1,14})["”」]?的结果',s)
            if hit and int(hit[1])>0:matches.append((hit[2],int(hit[1]),x,y,u,v))
            if '回溯' in s:labels.append((x,y,u,v))
            if re.search(r'\d\d[:：]\d\d[:：]\d\d',s):dates.append((x,y,u,v))
        if len(matches)!=1 or not labels or not dates:return
        term,num,x,y,u,v=matches[0];lx,ly,lu,lv=labels[0]
        if not any(text.strip().rstrip(' |I丨')==term and conf>.75 for _,text,conf in rows):return
        dx,dy,du,dv=min(dates,key=lambda a:a[1])
        if not y<ly<dy or du<=dx:return
        left=max(0,int(lx-15));right=min(int(w*.34),int(du+(du-dx)*.7))
        top=max(0,int(y-(v-y)*.8));bottom=min(h,int(dv+(dv-dy)*2))
        if right-left<100 or bottom-top<70:return
        return dict(term=term,count=num,crop=[left,top,right-left,bottom-top],time_box=[int(dx-left),int(dy-top),int(du-dx),int(dv-dy)],
            row=int(y-top),row_height=int(v-y),chat=any(re.search('微信|weixin',text,re.I) and abs(np.mean(box,axis=0)[1]-dy)<h*.06 for box,text,conf in rows if conf>.78))
    try:
        cap.set(1,int(count*.5));ok,frame=cap.read()
        if not ok:return
        info=inspect(frame)
        if not info:return
        x,y,w,h=info['crop'];step=max(1,round(fps/7))
        def patch(im):return cv.resize(cv.cvtColor(im[y:y+h,x:x+w],cv.COLOR_BGR2GRAY),(100,72))
        ref=patch(frame);prior=ref;motion=[];cap.set(1,0)
        for i in range(min(count,int(fps*75))):
            if not cap.grab():break
            if i%step:continue
            ok,im=cap.retrieve()
            if not ok:break
            cur=patch(im)
            score=float(cv.absdiff(cur[21:51],prior[21:51]).mean())
            if cv.absdiff(cur[:16],ref[:16]).mean()>3.5 or cv.absdiff(cur,ref).mean()>10:score=-1e5
            motion.append(score);prior=cur
        n=math.ceil(min(3.,count/fps-.15)*fps/step)
        if len(motion)<n:return
        ranked=np.convolve(motion,np.ones(n),'valid')
        if ranked.max()<0:return
        start=int(ranked.argmax())*step;end=min(count-1,start+(n-1)*step)
        for idx in (start,end):
            cap.set(1,idx);ok,im=cap.read()
            other=inspect(im) if ok else None
            if not other or any(other[k]!=info[k] for k in ('term','count','chat')) or max(abs(a-b) for a,b in zip(other['crop'],info['crop']))>6:return
        return dict(info,start=round(start/fps,4),seconds=round((end-start+1)/fps,4),features=['query','count','time'],motion=round(float(ranked.max()),2))
    finally:cap.release()
