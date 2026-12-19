"""Local screen comparison evidence and portrait presentation. Never paste desktop pixels into exports."""
from pathlib import Path
import cv2 as cv, numpy as np, json,subprocess as sp,sys,time,math
cv.setNumThreads(3)

def photo(path):
    im=cv.imdecode(np.fromfile(path,np.uint8),cv.IMREAD_COLOR)
    if im is None or min(im.shape[:2])<320:raise ValueError('需要可读取的高清照片')
    return im

def thumb(im,w,h):
    return cv.resize(im,(w,h),interpolation=cv.INTER_AREA)

def locate(g,p):
    H,W=g.shape
    aspect=p.shape[1]/p.shape[0]
    def test(h):
        w=round(h*aspect)
        if w>=W or w<24 or h>H:return -1,None
        r=cv.matchTemplate(g,thumb(p,w,h),cv.TM_CCOEFF_NORMED)
        _,score,_,(x,y)=cv.minMaxLoc(r)
        return score,(x,y,w,h)
    score,box=max((test(h) for h in range(round(.36*H),H,9)),key=lambda v:v[0])
    if box is None:return -1,None
    return max((test(h) for h in range(box[3]-7,box[3]+8)),key=lambda v:v[0])

def stable(runs,states,reducer):
    # Only A -> B -> A comparisons with stable shoulders; no inference from a cursor alone.
    choices=[]
    for u,v,w in zip(runs,runs[1:],runs[2:]):
        a,b=v[0],v[1]
        if [u[2],v[2],w[2]]!=[1,0,1] or not 2<=b-a<=40:continue
        if a-u[0]<3 or w[1]-b<3:continue
        if not (u[1]==a and w[0]==b):continue
        stable_ids=list(range(a-3,a))+list(range(a,b))+list(range(b,b+3))
        conf=float(np.mean([states[j][2] for j in stable_ids]))
        if conf<.82:continue
        change=float(np.mean(np.abs(reducer[b].astype('f')-reducer[a].astype('f'))))
        if change<4:continue
        choices.append(dict(press=a,release=b,confidence=round(conf,4),delta=round(change,2),room=w[1]-b))
    return sorted(choices,key=lambda s:(s['confidence']+.003*min(8,s['room']),s['press']),reverse=True)

def scan(cfg):
    started=time.perf_counter()
    p=[cv.cvtColor(photo(cfg[k]),cv.COLOR_BGR2GRAY) for k in ('before','after')]
    if abs(p[0].shape[1]/p[0].shape[0]-p[1].shape[1]/p[1].shape[0])>.01:raise ValueError('前后比例不符')
    p=[thumb(m,round(336*m.shape[1]/m.shape[0]),336) for m in p]
    path=cfg['recording']
    cap=cv.VideoCapture(path);sw,sh=map(int,[cap.get(3),cap.get(4)]);cap.release()
    if sw<sh or sh<320:raise ValueError('需要横向桌面录屏')
    W=420;H=2*round(W*sh/sw/2)
    if H<112:raise ValueError('录屏画幅过宽')
    args=['ffmpeg','-v','error','-nostdin','-threads','5','-i',path,'-vf',f'fps=10,scale={W}:{H}:flags=area,format=gray','-an','-f','rawvideo','pipe:1']
    states=[];reducer=[];runs=[];boxes=[];best=None
    with sp.Popen(args,stdout=sp.PIPE) as proc:
        while True:
            buf=proc.stdout.read(W*H)
            if not buf:break
            if len(buf)!=W*H:raise ValueError('录屏解码中断')
            g=np.frombuffer(buf,'u1').reshape(H,W);i=len(states)
            if i%60==0:
                s,bb=locate(g,p[1])
                if s>.76 and bb!=best:
                    best=bb
                    refs=[thumb(f,*best[2:]).astype('f') for f in p]
                    contrast=float(np.abs(refs[1]-refs[0]).mean())
            state=-1;conf=0.;sample=None
            if best:
                x,y,w,h=best
                sample=g[y:y+h,x:x+w]
                err=[float(np.abs(m-sample).mean()) for m in refs]
                k=int(np.argmin(err))
                if contrast>=4 and err[k]<min(14,contrast*.44) and err[1-k]-err[k]>.37*contrast:
                    conf=1-err[k]/max(2,contrast)
                    state=k
            boxes.append(best)
            reducer.append(thumb(sample,48,72) if best else None)
            states.append((i,state,conf))
            if not runs or runs[-1][2]!=state:runs.append([i,i+1,state])
            else:runs[-1][1]=i+1
        if proc.wait():raise ValueError('录屏解码失败')
    choices=[v for v in stable(runs,states,reducer) if len(set(boxes[v['press']-3:v['release']+3]))==1]
    if not choices:raise ValueError('未检出稳定的成片、原图、成片往返，禁止虚构操作')
    v=choices[0]
    rect=boxes[v['press']]
    return dict(seconds=round(time.perf_counter()-started,3),samples=len(states),candidates=choices[:10],rect=[round(a/b,6) for a,b in zip(rect,(W,H,W,H))],
                source_size=[sw,sh],resolution_s=.1)

def closeup(cfg,data):
    v=data['candidates'][0]
    cap=cv.VideoCapture(cfg['recording'])
    rate=cap.get(5);W,H=data['source_size']
    if not 8<=rate<=120:raise ValueError('帧率不适合逐帧核查')
    x,y,w,h=[round(a*b) for a,b in zip(data['rect'],(W,H,W,H))]
    targets=[thumb(cv.cvtColor(photo(cfg[k]),cv.COLOR_BGR2GRAY),60,90).astype('f') for k in ('before','after')]
    start=max(0,round((v['press']/10-2.2)*rate))
    stop=round((v['release']/10+1.4)*rate)
    cap.set(1,start)
    states=[];bars=[];frames=[]
    # Look below the canvas within the toolbar, keeping the desktop and chat out of the result.
    top=min(H-1,y+h+int(.007*H));bottom=min(H,top+round(.062*H))
    left=max(0,x-w//2);right=min(W,x+w+round(w*.8))
    for i in range(start,stop):
        ok,im=cap.read()
        if not ok:break
        part=thumb(im[y:y+h,x:x+w],(120),(180))
        frames.append(part)
        g=cv.cvtColor(thumb(part,60,90),cv.COLOR_BGR2GRAY).astype('f')
        errors=[np.abs(m-g).mean() for m in targets]
        states.append(int(np.argmin(errors)) if min(errors)<min(14,np.abs(targets[0]-targets[1]).mean()*.44) else -1)
        bars.append(im[top:bottom,left:right].copy())
    cap.release()
    def crossing(k,when):
        edges=[i for i in range(3,len(states)-2) if states[i-3:i]==[1-k]*3 and states[i:i+3]==[k]*3]
        if not edges:raise ValueError('逐帧未核实连续变化，暂不渲染')
        t=min(edges,key=lambda i:abs((i+start)/rate-when))
        if abs((t+start)/rate-when)>.24:raise ValueError('稀疏与逐帧时点冲突')
        return t
    down=crossing(0,v['press']/10);up=crossing(1,v['release']/10)
    if up<=down or any(states[down:up]):raise ValueError('中间状态不连续')
    panel=None
    if bottom-top>=28:
        diff=cv.absdiff(bars[0],bars[(down+up)//2]).max(axis=2)
        mask=cv.morphologyEx((diff>23).astype('uint8'),cv.MORPH_CLOSE,np.ones((5,5),'u1'))
        components=cv.connectedComponentsWithStats(mask)[2][1:]
        candidates=[]
        for X,Y,b,d,area in components:
            if not .63<=b/d<=1.48 or d<.015*H or d>.052*H or area<.39*b*d:continue
            cx,cy=int(X+b//2),int(Y+d//2);s=int(max(b,d)*.61)
            if min(cx,cy,mask.shape[1]-cx,mask.shape[0]-cy)<s:continue
            tiles=[a[cy-s:cy+s,cx-s:cx+s] for a in bars]
            early=np.mean([cv.absdiff(tiles[0],t).mean() for t in tiles[:max(1,down//5)]])
            contrast=cv.absdiff(tiles[0],tiles[down]).mean()
            temporal=max(cv.absdiff(tiles[up],t).mean() for t in tiles[up:])
            if early>6 or contrast<14 or temporal<4:continue
            candidates.append((float(contrast),tiles,[left+cx-s,top+cy-s,s*2,s*2]))
        if len(candidates)==1:
            _,panel,box=candidates[0]
            data['control']=box
    data['edge']=dict(fps=rate,down=down+start,up=up+start,held=round((up-down)/rate,3))
    ix=[max(0,down-int(rate*1.9)),down-2,(down+up)//2,up, min(len(frames)-1,up+int(rate*.48)),len(frames)-1]
    evidence=[]
    for k in ix:
        a=np.full((346,144,3),20,np.uint8)
        a[:216]=cv.resize(frames[k],(144,216))
        if panel is not None:a[220:316,24:120]=cv.resize(panel[k],(96,96),interpolation=cv.INTER_CUBIC)
        cv.putText(a,'%.3fs'%((start+k)/rate),(9,338),0,.6,(230,230,230),1,cv.LINE_AA)
        evidence.append(a)
    root=Path(cfg['folder'])
    (root/'evidence.jpg').write_bytes(cv.imencode('.jpg',np.hstack(evidence),[1,96])[1].tobytes())
    if panel is not None:np.save(root/'button.npy',np.stack(panel[down:]))
    return data

def decide(cfg,report):
    src,dst=[thumb(photo(cfg[k]),(180),(270)).astype('f') for k in ('before','after')]
    delta=dst-src
    # Prefer a single light pass when the recorded effect is a broad exposure lift.
    energy=np.abs(delta).mean(2)
    lo=float((energy>9).mean())
    ratio=float((delta.mean(2)>3).mean())
    yy,xx=np.mgrid[0:270,0:180]
    cx=float(np.average(xx,weights=energy+1)/180);cy=float(np.average(yy,weights=energy+1)/270)
    gain=float(delta.mean())
    broad=lo>.37 and ratio>.5 and gain>8
    mode='light_pass' if broad else 'registered_wipe'
    span=round(60*min(1.88,max(1.18,.97+abs(gain)/42)))
    return dict(mode=mode,lift=round(gain,2),coverage=round(lo,3),anchor=[round(cx,3),round(cy,3)],
                hold=60,travel=span,frames=480 if broad else 360,rate=60,
                basis='亮度提升覆盖主体，光从变化较强的一侧展开，最后留净画面' if broad else '局部变化，单次对位划像，保留原始色调')

def master(im):
    h,w=im.shape[:2]
    scale=min(h/1920,w/1080)
    cw,ch=round(1080*scale),round(1920*scale)
    x,y=(w-cw)//2,(h-ch)//2
    return cv.resize(im[y:y+ch,x:x+cw],(1350,2400),interpolation=cv.INTER_AREA)

def masks(A,B,plan):
    a,b=map(lambda x:thumb(x,270,480).astype('f'),(A,B))
    broad=plan['mode']=='light_pass'
    brightness=(b-a).mean(2)
    weight=cv.GaussianBlur(brightness,(0,0),5)
    y,x=np.mgrid[0:480,0:270].astype('f')
    x=x/269 if plan['anchor'][0]<.5 else 1-x/269
    field=.57*x+.43*y/479-.16*np.clip(weight/100,0,1) if broad else x
    field=(field-field.min())/max(.01,float(np.ptp(field)))
    band=.19 if broad else .008
    def mask(p):
        front=(1-(1-p)**1.75)*(1+band*2)-band if broad else ease(p)*(1+band*2)-band
        k=np.clip((front-field)/(2*band)+.5,0,1)
        return k*k*(3-2*k)
    return mask,np.abs(b-a).mean(2)

def plan_reveal(cfg,meta):
    import audience
    initial=meta['plan']
    mask,delta=masks(*[master(photo(cfg[k])) for k in ('before','after')],initial)
    norm=float(delta.sum())
    if norm<delta.size*3:raise ValueError('竖屏内看不到足够的变化')
    profile=[float(np.sum(delta*mask(i/100))/norm) for i in range(101)]
    places={y:float(delta[round(y*480)-14:round(y*480)+14,86:184].mean()/delta.mean()) for y in (.74,.78,.70)}
    plan,review=audience.choose(initial,profile,places,cfg['controls'])
    if meta.get('lessons'):
        import lesson_direction as director
        model=Path(__file__).resolve().parents[1]/'models/rvm_mobilenetv3_fp32.onnx'
        base=cv.resize(master(photo(cfg['after'])),(1080,1920))
        alpha=director.matte(base,model) if 'pullback' in meta['lessons'] else None
        direction=director.direct(dict(cfg,lessons=meta['lessons']),plan,alpha)
        review['direction']=direction
        if direction['chosen']=='depth':
            sim=director.project(None,base,alpha,direction)
            errors=[]
            for dt in (.4,.63,1.12):
                delta=cv.absdiff(sim(base,direction['peak']+dt),base)
                errors.append([round(float(delta[alpha>.95].mean()),3),round(float(delta[alpha<.05].mean()),3)])
            direction['subject_wall']=errors
            if all(face<2 and wall>1 for face,wall in errors):
                plan.update(direction=direction,show=False,frames=max(300,plan['hold']+plan['travel']+60))
            else:
                direction.update(chosen='hold',reason='主体变化过大或背景响应不足')
    return dict(plan=plan,review=review)

def inspect_export(path,cfg,meta):
    cap=cv.VideoCapture(str(path))
    n=0;last=None;diff=[];light=[];tiles=[]
    plan=meta['plan'];fps=plan['rate'];total=plan['frames']
    ids={0,fps-1,round(fps*1.25),round(fps*1.5),round(fps*1.9),round(fps*2.35),round(fps*3),total-1}
    while True:
        ok,im=cap.read()
        if not ok:break
        tile=thumb(im,180,320)
        if n in ids:tiles.append(tile)
        g=cv.cvtColor(tile,cv.COLOR_BGR2GRAY)
        if n:diff.append(float(cv.absdiff(g,last).mean()))
        light.append(float(g.mean()))
        last=g;n+=1
    cap.release()
    errors=[]
    if n!=total:errors.append('总帧数异常')
    if n==total:
        # Compare the opening and the ending against the two source photographs, avoiding controls.
        for key,tile,z in [('before',tiles[0],1),('after',tiles[-1],1 if plan.get('direction') else 1.066)]:
            src=master(photo(cfg[key]))
            s=1.25/z
            M=np.float32([[s*6,0,(1350-1080*s)*.5],[0,s*6,(2400-1920*s)*.365]])
            expected=cv.warpAffine(src,M,(180,320),flags=cv.INTER_LINEAR|cv.WARP_INVERSE_MAP)
            if cv.absdiff(tile[:200],expected[:200]).mean()>12:errors.append('首尾与原素材不符')
        if max(diff)>18:errors.append('突变过大')
        if plan['mode']=='light_pass':
            gain=light[-1]-light[0]
            if gain<4 or light[2*fps]-light[0]<.8*gain:errors.append('两秒内未看到改善')
        (Path(path).with_suffix('.jpg')).write_bytes(cv.imencode('.jpg',np.hstack(tiles),[1,96])[1].tobytes())
    if errors:raise ValueError('复核未通过 '+','.join(errors))
    return dict(frames=n,peak_delta=round(max(diff),3),luma=[round(light[t],2) for t in sorted(ids)])

def ease(t):
    x=min(1.,max(0.,t))
    return x*x*(3-2*x)

def render(cfg,meta):
    started=time.perf_counter()
    plan=meta['plan']
    anchors=[photo(cfg[k]) for k in ('before','after')]
    fps=plan['rate'];count=plan['frames'];hold=plan['hold'];travel=plan['travel']
    length=count/fps
    W,H=1080,1920
    direction=plan.get('direction',{})
    delay=round(1000*hold/fps) if direction.get('quiet') else 0
    path=Path(cfg['file'])
    cmd=['ffmpeg','-v','error','-nostdin','-y','-f','rawvideo','-pix_fmt','bgr24','-s',f'{W}x{H}','-r',str(fps),'-i','pipe:0']
    if cfg.get('music'):
        cmd+=['-protocol_whitelist','file','-i',cfg['music'],'-map','0:v','-map','1:a:0','-af',
              f'volume=-3.5dB,adelay={delay}:all=1,apad,atrim=duration={length},afade=t=out:st={length-.5}:d=0.5','-c:a','aac','-b:a','224k']
    cmd+=['-c:v','libx264','-threads','7','-preset','veryfast','-crf','14','-vf','scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,setsar=1',
          '-color_primaries','bt709','-color_trc','bt709','-colorspace','bt709','-color_range','tv','-movflags','+faststart',str(path)]
    controls=cfg.get('controls',False)
    if controls:
        from PIL import Image,ImageFont,ImageDraw
        button=np.load(Path(cfg['folder'])/'button.npy',allow_pickle=False)
        font=ImageFont.truetype(cfg['font'],32)
        # Compositor labels flank the actual icon. No invented interface values.
        pill=Image.new('L',(392,112))
        ImageDraw.Draw(pill).rounded_rectangle((1,1,390,110),55,fill=255)
        matte=cv.GaussianBlur(np.array(pill),(5,5),.85).astype('f')[:,:,None]/255
        stencils=[]
        for x,text in ((86,'原图'),(306,'成片')):
            sub=Image.new('L',pill.size)
            ImageDraw.Draw(sub).text((x,56),text,font=font,anchor='mm',fill=255)
            stencils.append(np.array(sub).astype('f')[:,:,None]/255)
        def badge(image,i):
            alpha=1-ease((i-hold-travel*.86)/25)
            if alpha<.001:return
            start=meta['edge']['up']-meta['edge']['down']
            j=min(start-1,round(start*i/hold)) if i<hold else start+round((i-hold)*meta['edge']['fps']/fps)
            raw=button[min(len(button)-1,j)]
            center=round(plan['badge_y']*H)
            region=image[center-56:center+56,344:736]
            card=cv.GaussianBlur(region,(39,39),13)*.18+19.
            edge=1-cv.erode(matte[:,:,0],np.ones((3,3),'u1'))[:,:,None]
            card+=edge*55
            active=ease((i-hold)/10)
            for mask,level in zip(stencils,[1-active,active]):
                card=card*(1-mask)+(132+121*level)*mask
            card[13:99,153:239]=cv.resize(raw,(86,86),interpolation=cv.INTER_CUBIC)
            region[:]=np.clip(region*(1-alpha*matte)+card*(alpha*matte),0,255)
    # Sample a fixed 9:16 field of view in source coordinates. Both states share the same camera.
    A,B=map(master,anchors)
    del anchors
    def camera(im,z):
        s=1.25/z
        M=np.float32([[s,0,(1350-W*s)*.5],[0,s,(2400-H*s)*.365]])
        return cv.warpAffine(im,M,(W,H),flags=cv.INTER_LINEAR|cv.WARP_INVERSE_MAP)
    mask,_=masks(A,B,plan)
    initial=camera(A,1.0)
    layer=None
    if direction.get('chosen')=='depth':
        import lesson_direction as ld
        base=camera(B,1.0)
        alpha=ld.matte(cv.resize(B,(1080,1920)),Path(__file__).resolve().parents[1]/'models/rvm_mobilenetv3_fp32.onnx')
        layer=ld.project(initial,base,alpha,direction)
    with sp.Popen(cmd,stdin=sp.PIPE) as enc:
        for i in range(count):
            p=(i-hold)/travel
            zoom=1+.066*ease((i-hold)/(count-hold-22))
            if layer:zoom=1.
            if p<=0:im=initial.copy()
            elif p>=1:im=camera(B,zoom)
            else:
                k=mask(p)
                flow=cv.resize(k,(W,H))
                im=cv.blendLinear(camera(A,zoom),camera(B,zoom),1-flow,flow)
            if layer:im=layer(im,i/fps)
            if controls:badge(im,i)
            enc.stdin.write(im.tobytes())
        enc.stdin.close()
        if enc.wait():raise ValueError('成片编码失败')
    elapsed=time.perf_counter()-started
    audit=inspect_export(path,cfg,meta)
    return dict(seconds=round(elapsed,3),duration=length,frames=count,controls=controls,audit=audit,review_s=round(time.perf_counter()-started-elapsed,3))

if __name__=='__main__':
    arg=json.loads(Path(sys.argv[1]).read_text('utf8'))
    if arg['op']=='probe':
        report=closeup(arg,scan(arg))
        report['plan']=decide(arg,report)
    elif arg['op']=='learn':
        import lesson_direction as ld
        report=ld.measure(arg['lesson_video'],arg['lessons'])
    elif arg['op']=='plan':report=plan_reveal(arg,arg['report'])
    elif arg['op']=='render':
        report=render(arg,arg['report'])
    else:raise ValueError('不支持的动作')
    Path(sys.argv[2]).write_text(json.dumps(report,ensure_ascii=False),'utf8')
