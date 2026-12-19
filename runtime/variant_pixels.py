"""Isolated local video analysis/composition. Read only the project manifest passed by the MCP process."""
from pathlib import Path
import cv2 as cv,numpy as np,subprocess,json,sys,math
from PIL import Image,ImageDraw,ImageFont
from functools import lru_cache
cv.setNumThreads(2)
def frame(im,roi):
    h,w=im.shape[:2]
    a,b,c,d=roi
    return im[round(b*h):round(d*h),round(a*w):round(c*w)]
def shot(im,w,h):
    y,x=im.shape[:2]
    k=max(w/x,h/y)
    xx,yy=min(x,round(w/k)),min(y,round(h/k))
    x=(x-xx)//2;y=(y-yy)//2
    return cv.resize(im[y:y+yy,x:x+xx],(w,h),interpolation=cv.INTER_AREA)
def beats(cfg):
    cap=cv.VideoCapture(cfg['paths'][cfg['host']])
    rate=max(8,math.ceil(cfg['duration']/96))
    tiles=[]
    for i in range(cfg['duration']):
        if not cap.grab():break
        if i%rate:continue
        ok,im=cap.retrieve()
        if not ok:raise ValueError('证据图读取失败')
        view=shot(im,144,256)
        cv.putText(view,f'{i/30:.2f}',(3,250),cv.FONT_HERSHEY_SIMPLEX,.45,(30,250,255),1,cv.LINE_AA)
        tiles.append(view)
    cap.release()
    for i in range(0,len(tiles),24):
        group=tiles[i:i+24]
        while len(group)%6:group.append(np.zeros_like(group[0]))
        grid=np.vstack([np.hstack(group[x:x+6]) for x in range(0,len(group),6)])
        (Path(cfg['folder'])/f'beats{i//24}.jpg').write_bytes(cv.imencode('.jpg',grid,[1,90])[1].tobytes())
    return dict(pages=math.ceil(len(tiles)/24))

def locate(cfg):
    x=cfg['candidate'];cap=cv.VideoCapture(cfg['paths'][x['ref']]);cap.set(1,x['first'])
    a,b,w,h=x['box']
    frames=[];sharp=[]
    try:
        for _ in range(x['last']-x['first']):
            ok,im=cap.read()
            if not ok:raise ValueError('操作取证越界')
            roi=frame(im,[a,b,a+w,b+h])
            sharp.append(float(cv.Laplacian(cv.resize(roi,(240,60)),cv.CV_32F).var()))
            frames.append(cv.resize(roi,(72,24),interpolation=cv.INTER_AREA).astype(np.float32))
    finally:cap.release()
    arr=np.array(frames)
    values=[]
    for i in range(6,len(arr)-7):
        left=arr[i-6:i-2].mean(0);right=arr[i+3:i+7].mean(0)
        change=np.abs(right-left).mean(2)
        support=np.mean(change>17)
        stability=np.abs(arr[i-6]-arr[i-3]).mean()+np.abs(arr[i+3]-arr[i+6]).mean()
        if support>.08:values.append((float(change.mean()-.45*stability),i))
    if not values or max(values)[0]<5:raise ValueError('控件未发生持续变化，换用其他证据')
    peak=max(values)[1]
    threshold=np.median(sharp[max(0,peak-8):peak+9])*.24
    # Reject runs of three or more blurred control samples, allowing one noisy frame.
    soft=[j for j in range(len(sharp)-2) if max(sharp[j:j+3])<threshold]
    left=max([j+3 for j in soft if j+3<=peak]+[0])
    right=min([j for j in soft if j>peak]+[len(sharp)])
    if any(j<=peak<j+3 for j in soft):raise ValueError('切换本身失焦，请核对其他候选')
    return dict(change=x['first']+peak,clear=[x['first']+left,x['first']+right])

def returns(cfg):
    # Confidence signal only. An undetected pair by itself is not evidence of a blink.
    shifts={}
    try:
        xml=Path(cv.data.haarcascades)/'haarcascade_eye.xml'
        fs=cv.FileStorage(xml.read_text('utf8'),cv.FILE_STORAGE_READ|cv.FILE_STORAGE_MEMORY)
        eye=cv.CascadeClassifier()
        try:eye.read(fs.getFirstTopLevelNode())
        finally:fs.release()
        if eye.empty():return shifts
    except (OSError,AttributeError,cv.error):return shifts
    cap=cv.VideoCapture(cfg['paths'][cfg['host']])
    try:
        for t in cfg['cuts']:
            if t<6:continue
            cap.set(1,t-6)
            pair=[]
            for i in range(18):
                ok,im=cap.read()
                if not ok:break
                small=cv.resize(im,(200,356))
                g=cv.cvtColor(small[40:165],cv.COLOR_BGR2GRAY)
                boxes=eye.detectMultiScale(g,1.09,5,minSize=(15,15),maxSize=(60,60))
                pts=[(x+w/2,y+h/2,w) for x,y,w,h in boxes]
                pair.append(any(25<x2-x<99 and abs(y2-y)<.30*(x2-x) and .65<w/w2<1.55
                                for x,y,w in pts for x2,y2,w2 in pts))
            if len(pair)!=18 or pair[6] or sum(pair[:6])<4:continue
            for i in range(7,13):
                if all(pair[i:i+5]):
                    shifts[str(t)]=i+2-6
                    break
    finally:cap.release()
    return shifts

def band_cost(samples):
    # Measure both static edges and motion. A moving subject should not disappear under copy.
    seq=np.stack(samples).astype(np.float32)
    activity=np.abs(np.diff(seq,axis=0)).mean(0)
    edges=np.abs(np.diff(seq,axis=2)).mean(0)
    density=(edges+.8*activity[:,:-1])[:,6:-6].mean(1)
    h=len(density)
    return {str(c):round(float(density[round((c-.076)*h):round((c+.076)*h)].mean()/max(1,density.mean())),4)
            for c in (.20,.29,.55,.60,.63)}

def analyse(cfg):
    work=Path(cfg['folder'])
    results=[];tiles=[]
    for ref,path in cfg['paths'].items():
        cap=cv.VideoCapture(path);n=int(cap.get(7))
        if not cap.isOpened() or n<20:raise ValueError('无法读取 '+ref)
        if ref==cfg['host']:
            cap.release();continue
        region=cfg['regions'].get(ref,[0,0,1,1])
        small=[];thumb=[];motion=[];detail=[]
        for t in range(n):
            if not cap.grab():break
            if t%6:continue
            ok,im=cap.retrieve()
            if not ok:raise ValueError('读帧失败')
            im=frame(im,region)
            if im.size==0:raise ValueError('无有效候选区域')
            s=cv.resize(im,(90,144),interpolation=cv.INTER_AREA)
            g=cv.cvtColor(s,cv.COLOR_BGR2GRAY)
            motion.append(float(cv.absdiff(g,small[-1]).mean()) if small else 0)
            detail.append(float(cv.Laplacian(g,cv.CV_32F).var()))
            small.append(g)
            thumb.append(cv.resize(im,(174,94) if ref in cfg['regions'] else (96,170),interpolation=cv.INTER_AREA))
        cap.release()
        if not small:continue
        span=min(n-2,108)
        starts=list(range(0,max(1,n-span),54))
        if n-span-1-starts[-1]>15:starts.append(n-span-1)
        if len(starts)>16:starts=[starts[i] for i in np.linspace(0,len(starts)-1,16).astype(int)]
        for j,start in enumerate(starts):
            end=start+span
            if any(start<y and x<end for x,y in cfg.get('excluded',{}).get(ref,[])):continue
            lo=start//6;hi=min(len(small),end//6)
            if hi-lo<3:continue
            key=ref+'.'+str(j+1)
            series=motion[lo+1:hi]
            peak=(lo+1+int(np.argmax(series)))*6
            results.append(dict(id=key,ref=ref,first=start,last=end,peak=peak,
                  bands=band_cost(small[lo:hi]),energy=round(float(np.mean(series)),2),detail=round(float(np.median(detail[lo:hi])),1),panel=ref in cfg['regions']))
            row=np.full((178,660,3),20,np.uint8)
            cv.putText(row,key,(4,90),cv.FONT_HERSHEY_SIMPLEX,.52,(225,245,245),1,cv.LINE_AA)
            ids=np.linspace(lo,hi-1,3 if ref in cfg['regions'] else 6).astype(int)
            for i,u in enumerate(ids):
                pic=thumb[u];h,w=pic.shape[:2];x=74+i*(w+1)
                row[89-h//2:89-h//2+h,x:x+w]=pic
            tiles.append(row)
    for i in range(0,len(tiles),7):
        (work/f'evidence{i//7}.jpg').write_bytes(cv.imencode('.jpg',np.vstack(tiles[i:i+7]),[1,89])[1].tobytes())
    return dict(rows=results,pages=math.ceil(len(tiles)/7))

def label(text,size,color='white',border=0):
    f=ImageFont.truetype(cfg['font'],size)
    l,t,r,b=f.getbbox(text);m=border+4
    img=Image.new('RGBA',(r-l+2*m,b-t+2*m))
    ImageDraw.Draw(img).text((m-l,m-t),text,font=f,fill=color,stroke_width=border,stroke_fill='#13151B')
    return cv.cvtColor(np.asarray(img),cv.COLOR_RGBA2BGRA)
label=lru_cache(100)(label)
def place(im,ink,x,y):
    h,w=ink.shape[:2]
    y=int(y-h/2);x=int(x-w/2)
    roi=im[y:y+h,x:x+w]
    if roi.shape[:2]!=(h,w):raise ValueError('字幕越界')
    a=ink[:,:,3:]/255.
    roi[:]=np.rint(roi*(1-a)+ink[:,:,:3]*a).astype(np.uint8)
def sub(im,text,x,y,width,size,color='white'):
    while size>=12:
        pic=label(text,size,color,max(1,round(size*.059)))
        if pic.shape[1]<=width:break
        size-=1
    if pic.shape[1]>width:raise ValueError('单行文字过长')
    place(im,pic,x,y)
def compose(cfg):
    W=cfg['width'];H=W*16//9;k=W/1080
    style=cfg.get('style',{})
    tone=cfg['plan'].get('aesthetics',{}).get('layout',{}).get('tone','white')
    plan=cfg['plan'];out=cfg['file'];sources=cfg['paths']
    host=cfg['host'];anchor=cfg['anchor'];total=plan['events'][-1]['end'];talk=cfg['duration']
    # Continuous narration: no audio splices at visual cuts. Pad only after the sentence.
    args=['ffmpeg','-v','error','-y','-nostdin','-f','rawvideo','-video_size',f'{W}x{H}','-pix_fmt','bgr24','-framerate','30','-i','pipe:0','-ss',str(anchor/30),'-t',str(talk/30),'-i',sources[host],
          '-map','0:v','-map','1:a:0','-vf','scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,setsar=1',
          '-c:v','libx264','-preset','veryfast','-crf','18' if W==1080 else '19','-threads','4','-color_primaries','bt709','-colorspace','bt709','-color_trc','bt709','-color_range','tv',
          '-af',f'loudnorm=I=-16:LRA=8:TP=-1.5,aresample=48000,apad,atrim=end_sample={total*1600},asetpts=N/SR/TB',
          '-ar','48000','-ac','2','-c:a','aac','-b:a','192k','-movflags','+faststart',out]
    import render_book as book, tempfile
    # One local clip for each visible event. Keep narration continuous across the cuts.
    cache=Path(cfg['folder']).parent/'cache'/'variants'
    cache.mkdir(parents=True,exist_ok=True)
    used=[];hits=0
    renderer=book.mc.sha256(Path(__file__))
    effect=None
    if cfg.get('performance'):
        import performance_pixels
        effect=performance_pixels.Performance(cfg)
        renderer=book.key([renderer,book.mc.sha256(Path(performance_pixels.__file__)),cfg['performance']])
    def encode(e,tmp):
        command=args[:args.index('pipe:0')+1]+args[args.index('-vf'):args.index('-af')]+['-an',str(tmp)]
        with subprocess.Popen(command,stdin=subprocess.PIPE) as enc:
            try:
                ref=e['ref'];cap=cv.VideoCapture(sources[ref]);cap.set(1,e['inpoint'])
                second=None
                if e['layout'] in ('panel','inset'):
                    second=cv.VideoCapture(sources[host]);second.set(1,anchor+e['start'])
                try:
                    for n in range(e['start'],e['end']):
                        ok,im=cap.read()
                        if not ok:raise ValueError('镜头越界 '+ref)
                        if ref in cfg['regions']:im=frame(im,cfg['regions'][ref])
                        if second is not None:
                            ok,speaker=second.read()
                            if not ok:raise ValueError('人物轨不足')
                        if e['layout']=='filmed':
                            # A stable, aspect-safe framing before and after the switch.
                            x,y,w,h=e['box'];ih,iw=im.shape[:2]
                            scale=min(2.05,max(1.,.78/w))
                            cw,ch=round(iw/scale),round(ih/scale)
                            l=max(0,min(iw-cw,round((x+w/2)*iw-cw/2)))
                            u=max(0,min(ih-ch,round((y+h/2)*ih-ch*.46)))
                            im=shot(im[u:u+ch,l:l+cw],W,H)
                        elif e['layout']=='panel':
                            # The selected UI excerpt stays at its original aspect. Keep the face above.
                            view=shot(speaker,W,H)
                            base=cv.resize(cv.GaussianBlur(cv.resize(view,(36,64)),(13,13),3),(W,H))
                            base=cv.convertScaleAbs(base,alpha=.32)
                            ww=int(.58*W);hh=int(.424*H)
                            y=int(.047*H);x=(W-ww)//2
                            base[y:y+hh,x:x+ww]=shot(view,ww,hh)
                            ww=int(.94*W);hh=int(ww*im.shape[0]/im.shape[1])
                            if hh>.36*H:raise ValueError('操作区过高')
                            x=(W-ww)//2;y=int(.50*H)
                            base[y:y+hh,x:x+ww]=cv.resize(im,(ww,hh),interpolation=cv.INTER_CUBIC)
                            im=base
                        else:
                            im=shot(im,W,H)
                            if e['layout']=='inset':
                                r=int(W*.12);x=int(.18*W);y=int(.17*H)
                                face=shot(speaker[:int(speaker.shape[0]*.74)],r*2,r*2)
                                a,b=np.ogrid[-r:r,-r:r]
                                mask=a*a+b*b<r*r
                                im[y-r:y+r,x-r:x+r][mask]=face[mask]
                        if e['layout']=='card' and e.get('text_center'):
                            center=e['text_center']
                            extent=.046*(len(cfg['example'])-1)/2
                            distance=np.abs(np.arange(H)/H-center)
                            shade=np.clip((extent+.085-distance)/.069,0,1)*.68
                            im=(im*(1-shade[:,None,None])).astype('uint8')
                            for i,line in enumerate(cfg['example']):
                                sub(im,line,.5*W,(center-extent+i*.046)*H,.88*W,int((37 if not i else 52)*k),tone if not i else 'white')
                        elif e['layout']=='card':
                            bottom=np.clip((np.arange(H)[:,None]/H-.36)*5.15,0,.92)
                            im=(im*(1-bottom[:,:,None])).astype('uint8')
                            for i,line in enumerate(cfg['example']):
                                sub(im,line,.5*W,(.525+i*.058)*H,.88*W,int((39 if not i else 56)*k),'#FFE5A4' if not i else 'white')
                        if effect:im=effect.draw(n,im)
                        line=next((c for c in cfg['lines'] if c['start']<=n<c['end']),{})
                        caption=line.get('text','')
                        if caption:sub(im,caption,.5*W,line.get('y',.71 if style.get('height')=='raised' else .74)*H,.88*W,round({'large':63,'compact':50}.get(style.get('size'),57)*k),tone)
                        enc.stdin.write(im.tobytes())
                finally:
                    cap.release()
                    if second is not None:second.release()
            finally:enc.stdin.close()
            if enc.wait():raise ValueError('分镜渲染失败')
        actual=subprocess.check_output(['ffprobe','-v','error','-select_streams','v:0','-show_entries','stream=nb_frames','-of','csv=p=0',tmp])
        if int(actual)!=e['end']-e['start']:raise ValueError('分镜帧数不符')
    for e in plan['events']:
        a,b=e['start'],e['end']
        ref=e['ref']
        texts=[(max(a,c['start'])-a,min(b,c['end'])-a,c['text'],c.get('y')) for c in cfg['lines'] if c['start']<b and c['end']>a]
        face=[cfg['hashes'][host],anchor+a] if e['layout'] in ('panel','inset') else None
        sig=book.key([renderer,style,cfg['identity'],cv.__version__,W,ref,cfg['hashes'][ref],e['layout'],e['inpoint'],b-a,
                      cfg['regions'].get(ref),e.get('box'),tone,e.get('text_center'),face,texts,cfg['example'] if e['layout']=='card' else None])
        dest=cache/(sig+'.mp4')
        log=dest.with_suffix('.trace.json')
        if book.valid(dest) and (not effect or book.valid(log)):
            hits+=1
            if effect:effect.evidence=book.read(log)['trace']
        else:
            with tempfile.TemporaryDirectory(dir=cache) as tmp:
                staged=Path(tmp)/'clip.mp4'
                encode(e,staged)
                staged.replace(dest)
                book.seal(dest)
                if effect:book.store(log,dict(trace=effect.evidence))
        used.append((dest.name,b-a))
    with tempfile.TemporaryDirectory(dir=cache) as tmp:
        manifest=Path(tmp)/'list.txt'
        manifest.write_text(''.join("file '../%s'\nduration %.9f\n"%(f,n/30) for f,n in used),'ascii')
        assembled=Path(tmp)/'assembled.mp4'
        start=args[:5]+['-f','concat','-safe','0','-i',str(manifest)]+args[args.index('-ss'):args.index('-map')]
        if cfg.get('bed'):
            t=cfg['hook_s'];d=round(t*48000)
            music=f'[1:a:0]{args[args.index("-af")+1]}[spoken];[2:a:0]aresample=48000,volume=0.09,afade=in:st=0:d=0.4,adelay={d}S:all=1[bed];[spoken][bed]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.96:level=0:latency=1[mix]'
            mux=['-stream_loop','-1','-t',str(total/30),'-protocol_whitelist','file','-i',cfg['bed']['path'],'-filter_complex',music,'-map','0:v','-map','[mix]','-c:v','copy']+args[args.index('-ar'):-1]
        else:mux=['-map','0:v','-map','1:a:0','-c:v','copy']+args[args.index('-af'):-1]
        subprocess.run(start+mux+[str(assembled)],check=True)
        assembled.replace(out)
    return dict(inspect(cfg),cache_hits=hits,cache_total=len(used),performed=effect.evidence if effect else [])



def inspect(cfg):
    path=Path(cfg['file']);cap=cv.VideoCapture(str(path));W=cfg['width']
    events=cfg['plan']['events'];cuts={e['start'] for e in events[1:]}
    total=events[-1]['end']
    targets=sorted({min(total-1,i) for i in [0,29,59,total-2,*[(e['start']+e['end'])//2 for e in events],*[j for c in cuts for j in (c-1,c)]]})
    targets=sorted(set(targets+[e['change']+d for e in events if 'change' in e for d in (-6,6)]))
    targets=sorted(set(targets+[min(total-1,(e['at']+e['stop'])//2) for e in cfg.get('performance',[])]))
    thumbs=[];light=[];sharp=[];diff=[];run=longest=0;prev=None;bad=[];n=0
    while True:
        ok,im=cap.read()
        if not ok:break
        if im.shape[:2]!=(W*16//9,W):raise ValueError('比例异常')
        if n in targets:
            tile=shot(im,180,320)
            cv.putText(tile,f'{n/30:.2f}s',(6,308),cv.FONT_HERSHEY_SIMPLEX,.44,(0,0,0),3,cv.LINE_AA)
            cv.putText(tile,f'{n/30:.2f}s',(6,308),cv.FONT_HERSHEY_SIMPLEX,.44,(255,255,255),1,cv.LINE_AA)
            thumbs.append(tile)
        g=cv.cvtColor(cv.resize(im,(144,256),interpolation=cv.INTER_AREA),cv.COLOR_BGR2GRAY)
        content=g[12:177,6:-6]
        light.append(float(content.mean()))
        sharp.append(float(cv.Laplacian(content,cv.CV_32F).var()))
        if (np.max(content)<16 or np.min(content)>247) and content.std()<4:bad.append(n)
        delta=float(cv.absdiff(prev,content).mean()) if prev is not None else 0
        diff.append(delta)
        run=run+1 if n and n not in cuts and delta<.22 else 0
        longest=max(longest,run);prev=content;n+=1
    cap.release()
    if n!=total:raise ValueError(f'帧数 {n}/{total}')
    while len(thumbs)%5:thumbs.append(np.zeros_like(thumbs[0]))
    jpg=np.vstack([np.hstack(thumbs[i:i+5]) for i in range(0,len(thumbs),5)])
    path.with_suffix('.jpg').write_bytes(cv.imencode('.jpg',jpg,[1,91])[1].tobytes())
    streams=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_entries','stream=codec_type,duration,r_frame_rate','-of','json',path]))['streams']
    aud=next(s for s in streams if s['codec_type']=='audio')
    drift=round(abs(float(aud['duration'])-n/30),4)
    flashes=[i for i in range(1,n-1) if min(abs(light[i]-light[i-1]),abs(light[i]-light[i+1]))>54 and abs(light[i-1]-light[i+1])<18]
    return dict(frames=n,targets=targets,black=bad[:20],flash=flashes,freeze=longest,drift=drift,
        edge=round(float(np.median(sharp)),2),opening_motion=round(float(np.mean([v for i,v in enumerate(diff[:60]) if i not in cuts])),2),
        jumps=[round(abs(light[i]-light[i-1]),2) for i in sorted(cuts)],exposure=round(float(np.mean([(v<13 or v>238) for v in light])),3))
if __name__=='__main__':
    cfg=json.loads(Path(sys.argv[1]).read_text('utf8'))
    value={'returns':returns,'locate':locate,'beats':beats,'analyse':analyse,'compose':compose,'inspect':inspect}[cfg['op']](cfg)
    Path(sys.argv[2]).write_text(json.dumps(value,ensure_ascii=False),'utf8')

