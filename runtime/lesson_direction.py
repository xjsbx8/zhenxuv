"""Reference-derived direction for verified photographic comparisons."""
import numpy as np, cv2 as cv
from pathlib import Path
def matte(im,model):
    if not model.exists():return None
    import onnxruntime as ort
    opts=ort.SessionOptions();opts.intra_op_num_threads=4
    net=ort.InferenceSession(str(model),sess_options=opts,providers=['CPUExecutionProvider'])
    x=cv.resize(im,(576,1024),interpolation=cv.INTER_AREA)
    inp=dict(src=x[:,:,::-1].transpose(2,0,1)[None].astype('f')/255,downsample_ratio=np.array([.5],'f'))
    inp.update({k:np.zeros((1,1,1,1),'f') for k in ['r1i','r2i','r3i','r4i']})
    for _ in range(3):
        _,alpha,*states=net.run(None,inp)
        inp.update(dict(zip(('r1i','r2i','r3i','r4i'),states)))
    return cv.resize(alpha[0,0],(1080,1920))

def ease(x):
    p=min(1.,max(0.,x));return p*p*(3-2*p)

def measure(path,lessons):
    # The host pairs an audible explanation with a distinct visible example, locally.
    cap=cv.VideoCapture(path)
    fps=cap.get(5);seconds=cap.get(7)/max(fps,.1)
    result={}
    try:
        for note in lessons:
            kind=note['technique'];lo=note['example'];hi=note['end']
            if not 0<=lo<hi<=seconds or not .25<=hi-lo<=8 or not 0<=note['explained']<seconds or len(note['why'].strip())<8:
                raise ValueError('需提供独立的示范时间、讲解时间及理由')
            if kind in result:raise ValueError('同一手法只能提交一组已核对示范')
            item=dict(why=note['why'][:200],example=lo,end=hi,explained=note['explained'])
            if kind=='pullback':
                cap.set(1,round(lo*fps))
                border=[];center=[]
                for i in range(round((hi-lo)*fps)):
                    ok,im=cap.read()
                    if not ok:break
                    g=cv.resize(cv.cvtColor(im,cv.COLOR_BGR2GRAY),(90,160))
                    border.append(float(g[:14].mean()))
                    center.append(float(g[55:108,25:65].mean()))
                if len(border)<6:continue
                # Require the periphery to fall away with the central subject still present.
                pairs=[(border[i]-border[j]-.45*abs(center[i]-center[j]),i,j)
                        for i in range(len(border)) for j in range(i+2,min(i+round(.5*fps)+1,len(border)))
                        if center[j]>35 and border[j]<.55*border[i]]
                if not pairs or max(pairs)[0]<12:continue
                _,i,j=max(pairs)
                item.update(onset=round(lo+i/fps,3),span=round((j-i)/fps,3),fall=round(border[i]-border[j],2))
            result[kind]=item
    finally:cap.release()
    return result

def direct(cfg,plan,alpha):
    lessons=cfg['lessons']
    valid=alpha is not None and np.any(alpha>.95) and np.any(alpha<.05) and .12<float(alpha.mean())<.81 and float(((alpha>.17)&(alpha<.83)).mean())<.12
    separated=bool(valid and 'pullback' in lessons and plan['mode']=='light_pass')
    choices=[dict(id='parallel',allowed=False,why='对比动作不足以证明多个工具并行'),
             dict(id='hold',allowed=True,why='同构图对比，结果后长停留缺少新信息'),
             dict(id='depth',allowed=separated,why='主体可独立保留，明暗变化支持空间强调' if separated else '前景或示范证据不足')]
    if not separated:return dict(choices=choices,chosen='hold')
    # A quiet lead, a light pass, a short recoil at the change of depth, then a clean print.
    span=max(.30,min(.53,lessons['pullback']['span']*1.5))
    return dict(chosen='depth',choices=choices,span=span,quiet=bool('quiet' in lessons and cfg.get('music')),
                peak=round(plan['hold']/60+.45,3),coverage=round(float(alpha.mean()),3))

def project(A,B,alpha,plan):
    # Generate a clean back plate behind the silhouette from nearby background samples.
    H,W=1920,1080
    small=cv.resize(B,(270,480),interpolation=cv.INTER_AREA)
    a=cv.resize(alpha,(270,480))
    cut=cv.dilate(np.uint8(a>.13)*255,np.ones((9,9),'u1'))
    fill=cv.inpaint(small,cut,8,cv.INPAINT_NS)
    blur=cv.GaussianBlur(cv.resize(fill,(W,H)),(0,0),4)
    def mix(a,b,k):return cv.blendLinear(a,b,1-k,k)
    plate=mix(B,blur,cv.resize(cv.GaussianBlur(cut.astype('f')/255,(9,9),1.6),(W,H)))
    y,x=np.mgrid[0:480,0:270].astype('f')
    # A studio gobo travels on the wall only. Protect low-confidence edges at the lower sleeve.
    coord=x/270+y/480*.67
    safe=cv.resize(np.clip((.71-y/480)*9,0,1),(W,H))
    protected=1-safe*(1-cv.GaussianBlur(alpha,(7,7),1.4))
    def frame(im,t):
        at=plan['peak']
        impulse=ease((t-at+.17)/plan['span'])*(1-ease((t-at-.61)/1.43))
        if impulse<=0:return im
        z=1-.21*impulse
        M=cv.getRotationMatrix2D((540,703),0,z)
        wall=cv.warpAffine(plate,M,(W,H),borderMode=cv.BORDER_REFLECT_101)
        shift=.09+.47*(t-at)
        light=np.zeros_like(coord)
        for s,k in ((0,.30),(.12,1.),(.37,.56)):
            light+=k*np.clip((.07-np.abs(coord-shift-s))/.047,0,1)
        light=cv.resize(cv.GaussianBlur(light,(0,0),3),(W,H))
        wall=cv.addWeighted(wall,.70,cv.cvtColor((light*85).astype('uint8'),cv.COLOR_GRAY2BGR),1,0)
        return mix(im,wall,impulse*(1-protected))
    return frame

