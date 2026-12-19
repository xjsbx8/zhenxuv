"""Host interprets lessons. Local engine verifies and composites real takes."""
from pathlib import Path
import json,time,subprocess as sp,sys,secrets,math
def command(p,a):
    import director_access as access,live_media as lm,media_color as mc,tutorial,teach_bridge
    start=time.time()
    if a['action']=='observe':
        p._studio=None
        auth=access.require(p)
        ids=a.get('footage',[])
        if not 1<=len(ids)<=24 or not set(ids)<=p.pool.keys() or a.get('choices') or a.get('lessons'):raise ValueError('只提供参考片与工程内口播编号')
        ref=lm.media(a['reference'],{'.mp4','.mov','.mkv'})
        files={k:str(lm.verified(p.pool[k])) for k in ids}
        hashes={str(f):mc.sha256(Path(f)) for f in [ref,*files.values()]}
        if len(set(hashes.values()))!=len(ids)+1:raise ValueError('素材重复')
        chains={k:mc.filter_for(p.pool[k]['color']) for k in files}
        token=secrets.token_hex(10);out=p.folder/'Studio'/token;out.mkdir(parents=True)
        teach_bridge.run(out,op='observe',reference=str(ref),files=files)
        index=out/'index.json';hashes[str(index)]=mc.sha256(index)
        p._studio=dict(director_session=auth['session'],hashes=hashes,files=files,chains=chains,out=out,token=token,start=start)
        data=json.loads(index.read_text('utf8'))
        images=sorted((out/'teacher').glob('lessons*.jpg'))+[out/(k+'.jpg') for k in files]
        return tutorial.message(dict(data,token=token,seconds=time.time()-start,next='结合讲解和示范图为各实拍选句。每镜填 take、first、last（零起句号）、demo、reason（讲解句）、seen、why、captions（逐句校对）。自主选 focus 原景/动作/主体，edge 控制描边，word 为主体背后的短词，cue 仅在有动机时用。无合适技巧时保持自然。'),[x.read_bytes() for x in images])
    st=getattr(p,'_studio',None)
    if not st or st['token']!=a.get('token') or not a.get('approved'):raise ValueError('需在本次会话先 observe 并确认')
    access.require(p,st)
    for path,h in st['hashes'].items():
        if mc.sha256(Path(path))!=h:raise ValueError('证据或素材已变化')
    out=st['out']
    music=str(lm.media(a['music_path'],{'.mp3','.wav','.m4a'})) if a.get('music_path') else None
    teach_bridge.run(out,op='perform',files=st['files'],chains=st['chains'],shots=a['shots'],music=music,font=lm.font_info()['path'],limit=access.active_profile(p)['profile'].get('max_seconds',14400))
    p._studio=None
    result=json.loads((out/'report.json').read_text('utf8'))
    return tutorial.message(dict(result,seconds=time.time()-start,elapsed=time.time()-st['start']),[(out/'check.jpg').read_bytes()])

def observe(cfg,out):
    from teach import listen,board,strips
    teacher=out/'teacher';teacher.mkdir(exist_ok=True)
    t=time.time()
    lines=listen(cfg['reference'],teacher)
    t1=time.time()
    examples=strips(teacher,board(cfg['reference'],teacher,'ref',.6),lines)
    t2=time.time()
    takes={}
    for key,f in cfg['files'].items():
        d=out/key;d.mkdir(exist_ok=True)
        tags=json.loads(sp.check_output(['ffprobe','-v','error','-show_format','-of','json',f]))['format']
        if any('aigc' in k.lower() for k in tags.get('tags',{})):raise ValueError('排除含生成标记的素材')
        duration=float(tags['duration'])
        if duration>180:raise ValueError('单条限三分钟')
        transcript=listen(f,d)
        step=max(.45,round(duration/30,3))
        board(f,d,'src',step)
        (out/(key+'.jpg')).write_bytes((d/'src0.jpg').read_bytes())
        takes[key]=dict(lines=transcript,step=step,duration=duration)
    return dict(teacher=lines,examples=examples,takes=takes,asr=t1-t,alignment=t2-t1,sources=time.time()-t2)
def decisions(data,shots):
    import difflib
    from teach import simplified
    events=[];seen=set()
    for x in shots:
        src=data['takes'][x['take']]
        a,b=x['first'],x['last']
        if not 0<=a<=b<len(src['lines']) or len(x['captions'])!=b-a+1:raise ValueError('核对选句编号及字幕数量')
        if not 0<=x['demo']<len(data['examples']) or not 0<=x['reason']<len(data['teacher']):raise ValueError('需依据本轮教学示范')
        if len(x['why'].strip())<10 or len(x['seen'].strip())<5:raise ValueError('说明示范与迁移依据')
        if x['focus'] not in ('still','action','isolate') or x.get('cue','none') not in ('none','tap','air'):raise ValueError('未知手法')
        if len(x.get('word',''))>7:raise ValueError('短标题限七字')
        lines=[]
        for i,label in enumerate(x['captions'],a):
            key=(x['take'],i)
            if key in seen:raise ValueError('重复使用口播')
            seen.add(key)
            lo,hi,raw=src['lines'][i]
            if not 1<=len(label)<=18 or '\n' in label or difflib.SequenceMatcher(None,simplified(raw),simplified(label)).ratio()<.3:raise ValueError('需核对字幕 '+raw)
            lines.append([lo,hi,label])
        e=dict(x,lines=lines,lesson=data['teacher'][x['reason']],sample=data['examples'][x['demo']])
        if x['focus']!='isolate':e['edge']=False
        if x['focus']=='still':e['cue']='none'
        if a and difflib.SequenceMatcher(None,src['lines'][a-1][2],src['lines'][a][2]).ratio()>.72:e['restart']=True
        events.append(e)
    if not events:raise ValueError('无可用镜头')
    return events

def mix(cfg,events,out):
    import numpy as np
    def decode(path):
        return np.frombuffer(sp.check_output(['ffmpeg','-v','error','-i',str(path),'-vn','-ar','48000','-ac','1','-f','f32le','-']),np.float32)
    audio={};parts=[];pos=0
    for e in events:
        k=e['take']
        if k not in audio:audio[k]=decode(cfg['files'][k])
        raw=audio[k];n=len(raw)//1600
        power=np.mean(abs(raw[:n*1600].reshape(-1,1600)),axis=1)
        def bound(t,head):
            at=max(0,min(n-1,round(t*30)))
            lo=max(0,at-6 if head else at);hi=min(n,at+1 if head else at+6)
            return min(range(lo,hi),key=lambda i:power[i]+abs(i-at+(3 if head else -3))*.00013)
        a=bound(e['lines'][0][0],True);b=bound(e['lines'][-1][1],False)+1
        if e.get('restart'):
            stop=min(n-2,round((e['lines'][0][1]-.9)*30))
            hits=[i for i in range(a+15,stop) if power[i:i+3].mean()>.003 and power[i-9:i].mean()<.0025]
            if hits:a=hits[-1]-3
        on=np.flatnonzero(power[a:b]>.003)
        if len(on) and on[0]>9:a+=min(int(on[0])-5,35)
        if b-a<6:raise ValueError('语句过短')
        e.update(start=a,end=b,at=pos)
        w=raw[a*1600:b*1600].copy()
        rms=np.sqrt((w*w).mean())
        w*=min(12,.095/max(.001,rms))
        w[:450]*=np.linspace(0,1,450);w[-600:]*=np.linspace(1,0,600)
        parts.append(w);pos+=b-a
    if pos/30>cfg['limit']:raise ValueError('超过 Skill 时长')
    sound=np.concatenate(parts);last=-10
    for e in events:
        kind=e.get('cue','none');at=e['at']/30
        if kind=='none' or at-last<4 or at==0:continue
        i=e['at']*1600;u=np.arange(7680)/48000
        if kind=='tap':
            tone=np.sin(2*np.pi*(735*u-520*u*u))*np.exp(-35*u)*.063
        else:
            noise=np.random.default_rng(47).normal(size=len(u))
            tone=np.convolve(noise,np.ones(16)/16,mode='same')*np.sin(np.pi*u/.16)**3*.055
        sound[i:i+len(tone)]+=tone
        e['played']=kind;last=at
    if cfg.get('music') and len(events)>2:
        bed=decode(cfg['music'])
        start=events[1]['at']*1600;end=events[-1]['at']*1600
        if len(bed)>48000 and end>start:
            track=bed.copy();fade=24000
            while len(track)<end-start:
                mix=np.linspace(0,1,fade);track[-fade:]=track[-fade:]*(1-mix)+bed[:fade]*mix
                track=np.concatenate((track,bed[fade:]))
            track=track[:end-start];u=np.arange(len(track))/48000
            sound[start:end]+=track*np.minimum(1,np.minimum(u/.24,(len(track)/48000-u)/.52))*.065
    sound=np.tanh(sound*1.25)*.94
    np.repeat(sound,2).astype('<f4').tofile(out/'audio.raw')
    return pos
def smooth(x):
    x=min(1,max(0,x));return x*x*(3-2*x)

class Matte:
    def __init__(self):
        import numpy as np,onnxruntime as ort
        opts=ort.SessionOptions();opts.intra_op_num_threads=3
        self.net=ort.InferenceSession(str(Path(__file__).resolve().parents[1]/'models/rvm_mobilenetv3_fp32.onnx'),opts,providers=['CPUExecutionProvider'])
        self.states=[np.zeros((1,1,1,1),'f')]*4
    def __call__(self,im):
        import numpy as np,cv2 as cv
        x=cv.resize(im,(360,640),interpolation=cv.INTER_AREA)
        inputs=dict(zip(('r1i','r2i','r3i','r4i'),self.states))
        _,a,*self.states=self.net.run(None,dict(inputs,src=x[:,:,::-1].transpose(2,0,1)[None].astype('f')/255,downsample_ratio=np.array([.5],'f')))
        return cv.resize(a[0,0],(1080,1920))

def label(text,font,size,color,stroke=2):
    from PIL import Image,ImageFont,ImageDraw
    import numpy as np
    f=ImageFont.truetype(font,size)
    w=round(f.getlength(text))+32
    img=Image.new('RGBA',(w,2*size))
    draw=ImageDraw.Draw(img)
    draw.text((w//2,size+3),text,font=f,fill='#120c0990',anchor='mm',stroke_width=stroke+2,stroke_fill='#120c0966')
    draw.text((w//2,size),text,font=f,fill=color,anchor='mm',stroke_width=stroke,stroke_fill='#171210df')
    return np.array(img)[:,:,[2,1,0,3]]
def paste(im,tile,cx,cy,gain=1):
    h,w=tile.shape[:2];x=int(cx-w/2);y=int(cy-h/2)
    dst=im[y:y+h,x:x+w]
    if dst.shape[:2]!=(h,w):return
    k=tile[:,:,3:].astype('f')*(gain/255)
    dst[:]=dst*(1-k)+tile[:,:,:3]*k

def scene(e,font):
    import numpy as np,cv2 as cv
    n=e['end']-e['start'];focus=e['focus']
    mask=Matte() if focus=='isolate' else None
    prev=None;cx=.5;cy=.44
    labels=[label(x,font,min(61,round(918/len(x))),'#fffdf6',3) for _,_,x in e['lines']]
    word=e.get('word','')
    title=label(word,font,90 if focus=='isolate' else 55,'#ffe08c') if word else None
    e.update(matte_frames=0,tracked=0,outline_frames=0)
    def apply(im,i):
        nonlocal prev,cx,cy
        t=i/30;timeleft=(n-1-i)/30
        if mask is not None and t<1.85:
            a=mask(im);coverage=float(a.mean())
            gain=smooth(t/.18)*smooth(min(1.85-t,timeleft)/.24)*smooth((coverage-.12)*8)*smooth((.99-coverage)*15)
            if gain>.001:
                bg=cv.resize(cv.GaussianBlur(cv.resize(im,(135,240)),(15,15),4),(1080,1920))
                bg=cv.addWeighted(bg,.51,np.full_like(im,(32,27,25)),.49,0)
                if e.get('edge'):
                    edge=np.clip(cv.dilate(a,cv.getStructuringElement(cv.MORPH_ELLIPSE,(13,13)))-a,0,1)
                    bg=cv.blendLinear(bg,np.full_like(im,(187,234,255)),1-edge,edge)
                    e['outline_frames']+=1
                k=(1-a)*gain
                im=cv.blendLinear(im,bg,1-k,k);e['matte_frames']+=1
        if focus=='action':
            g=cv.cvtColor(cv.resize(im,(216,384)),cv.COLOR_BGR2GRAY)
            if prev is not None:
                diff=cv.absdiff(g,prev)
                if 1<diff.mean()<23:
                    yy,xx=np.where(diff[65:278,12:204]>23)
                    if len(xx)>125:
                        cx=.9*cx+.1*(np.median(xx)+12)/216;cy=.9*cy+.1*(np.median(yy)+65)/384
                        e['tracked']+=1
            prev=g
            z=1+.083*smooth(t/.68)*smooth(timeleft/.58)*smooth(e['tracked']/6)
            im=cv.warpAffine(im,cv.getRotationMatrix2D((cx*1080,cy*1920),0,z),(1080,1920))
        if title is not None:
            opacity=smooth(t/.13)*smooth((min(n/30,2.05)-t)/.22)
            if opacity:
                if focus=='isolate':paste(im,title,540,1260,opacity)
                else:
                    paste(im,title,140+title.shape[1]//2,1224,opacity)
                    cv.line(im,(84,1226),(84+int(36*opacity),1226),(135,221,255),5,cv.LINE_AA)
        now=(e['start']+i)/30
        for j,(a,b,_) in enumerate(e['lines']):
            if a-.04<=now<b+.04:
                paste(im,labels[j],540,1420);break
        return im
    return apply

def perform(cfg,out):
    import numpy as np,cv2 as cv
    from teach import read
    t=time.time();events=decisions(read(out/'index.json'),cfg['shots'])
    total=mix(cfg,events,out);mixed=time.time()
    dest=out/'review.mp4'
    cmd=['ffmpeg','-v','error','-nostdin','-y','-f','rawvideo','-pix_fmt','bgr24','-s','1080x1920','-r','30','-i','pipe:0','-f','f32le','-ar','48000','-ac','2','-i',str(out/'audio.raw'),'-c:v','libx264','-threads','6','-preset','veryfast','-crf','16','-vf','scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,setsar=1','-colorspace','bt709','-color_trc','bt709','-color_primaries','bt709','-color_range','tv','-c:a','aac','-b:a','192k','-movflags','+faststart',str(dest)]
    with sp.Popen(cmd,stdin=sp.PIPE) as enc:
        for e in events:
            k=e['take'];n=e['end']-e['start']
            chain='fps=30,scale=1080:1920:flags=lanczos,'+cfg['chains'][k]+',tpad=stop_mode=clone:stop_duration=0.1'
            dec=['ffmpeg','-v','error','-nostdin','-threads','4','-ss',str(e['start']/30),'-i',cfg['files'][k],'-an','-vf',chain,'-frames:v',str(n),'-pix_fmt','bgr24','-f','rawvideo','-']
            draw=scene(e,cfg['font'])
            with sp.Popen(dec,stdout=sp.PIPE) as reader:
                for i in range(n):
                    buf=reader.stdout.read(1080*1920*3)
                    if len(buf)!=1080*1920*3:raise ValueError('源帧不足 '+k)
                    im=np.frombuffer(buf,np.uint8).reshape(1920,1080,3).copy()
                    enc.stdin.write(draw(im,i).tobytes())
                if reader.wait():raise ValueError('解码失败')
        enc.stdin.close()
        if enc.wait():raise ValueError('导出失败')
    encoded=time.time()
    (out/'audio.raw').unlink()
    cap=cv.VideoCapture(str(dest));count=0;tiles=[]
    while True:
        ok,im=cap.read()
        if not ok:break
        small=cv.resize(im,(162,288),interpolation=cv.INTER_AREA)
        if small.mean()<2:raise ValueError('检测到黑帧')
        if count%30==12:tiles.append(small)
        count+=1
    cap.release()
    duration=float(sp.check_output(['ffprobe','-v','error','-select_streams','a:0','-show_entries','stream=duration','-of','csv=p=0',str(dest)]))
    if count!=total or abs(duration-total/30)>.05:raise ValueError('音画时长不一致')
    if not tiles:tiles=[small]
    while len(tiles)%7:tiles.append(tiles[0]*0)
    (out/'check.jpg').write_bytes(cv.imencode('.jpg',np.vstack([np.hstack(tiles[i:i+7]) for i in range(0,len(tiles),7)]))[1])
    return dict(file=str(dest),frames=count,duration=duration,events=events,mix=mixed-t,encode=encoded-mixed,review=time.time()-encoded)
