"""M13.1. Silent-montage survey, semantic decisions by host, and tracked foreground."""
from pathlib import Path
import subprocess as sp,time,json,secrets,math,sys
def command(p,a):
    import director_access as access,live_media as lm,media_color as mc,tutorial,teach_bridge
    start=time.perf_counter()
    auto=a['action']=='autotravel'
    if auto and (not a.get('music_path') or not a.get('approved') or any(k in a for k in ['lyrics','subjects','scenes','bpm'])):raise ValueError('全自动模式需提供音乐、素材与导出许可，无需预填分镜、歌词或节奏')
    if auto or a['action']=='survey':
        p._trip=None
        auth=access.require(p)
        fast=None
        if auto and a.get('fast_paths'):
            import flight
            files,hashes,chains,fast=flight.prepare(a['fast_paths'])
        else:
            ids=a.get('footage',[])
            if not 1<=len(ids)<=32 or not set(ids)<=p.pool.keys() or a.get('scenes'):raise ValueError('仅提供 1–32 条工程实拍素材编号')
            files={k:str(lm.verified(p.pool[k])) for k in ids}
            hashes={k:mc.sha256(Path(f)) for k,f in files.items()}
            if len(set(hashes.values()))!=len(ids):raise ValueError('请移除重复文件')
            for k in ids:
                m=p.pool[k]
                if abs(m['w']/m['h']-9/16)>.003 or not 0<m['duration']<=90:raise ValueError('旅行模式目前支持90秒内竖屏短镜头')
            chains={k:mc.filter_for(p.pool[k]['color']) for k in files}
        token=secrets.token_hex(10);out=p.folder/'Journeys'/token;out.mkdir(parents=True)
        teach_bridge.run(out,op='survey',files=files,automatic=auto,fast=fast)
        index=json.loads((out/'index.json').read_text('utf8'))
        song=None;music=None;digest=None
        if a.get('music_path'):
            music=str(lm.media(a['music_path'],{'.mp4','.mov','.wav','.mp3','.m4a','.flac'}))
            digest=mc.sha256(Path(music))
            sp.run([lm.ai_python(),'-B',Path(__file__).with_name('vocal.py' if auto else 'song.py'),music,out/'song.json'],check=True,timeout=300)
            song=json.loads((out/'song.json').read_text('utf8'))
            if auto and song.get('screen',{}).get('reject'):raise ValueError('疑似密集口播或缺少伴奏，停止导出，请更换音乐')
        p._trip=dict(fast=fast,song=song,music=music,digest=digest,director_session=auth['session'],files=files,hashes=hashes,chains=chains,token=token,out=out,start=start,index=index)
        if auto:
            import musical
            subjects=json.loads((out/'subjects.json').read_text('utf8'))
            lyrics=song['auto_lyrics']
            scenes=musical.arrange(index,song,subjects,lyrics)
            total=scenes[-1]['until_frame']
            for l in lyrics:
                # Keep bright sky and faces clear by using the lower third on busy shots.
                k=next(sc['take'] for sc in scenes if sc['until_frame']>l['frames'][0])
                l['y']=.64 if index[k]['category'] in ('户外旅人','户外自拍','旅客','旅途行人') else .32
            p._trip['titles']=musical.titles(lyrics,total)
            mc.write(out/'decisions.json',dict(subjects=subjects,scenes=scenes,lyrics=lyrics))
            return command(p,dict(action='journey',approved=True,token=token,scenes=scenes))
        return tutorial.message(dict(song=song,token=token,index=index,seconds=time.perf_counter()-start,next='逐镜观察前中后景与连续动作，Agent 自定主题、镜头顺序及哪些应留白。journey 提交 scenes。每镜 take、start 秒、beats 拍数、subject、setting、why、layer。跟踪 track 时由 Agent 按所选起帧提供归一化 box。title 需留出前景遮挡空间。'),[f.read_bytes() for f in sorted(out.glob('page*.jpg'))])
    state=getattr(p,'_trip',None)
    if not state or state['token']!=a.get('token') or (a['action']=='journey' and not a.get('approved')):raise ValueError('请在当前工程核对 survey 证据后再提交')
    access.require(p,state)
    import flight
    for k,f in state['files'].items():
        if (flight.stamp(Path(f)) if state.get('fast') else mc.sha256(Path(f)))!=state['hashes'][k]:raise ValueError('原片已变化')
    out=state['out']
    font=Path('C:/Windows/Fonts/NotoSerifSC-VF.ttf')
    if not font.is_file():font=Path(lm.font_info()['path'])
    music=state['music']
    if music and mc.sha256(Path(music))!=state['digest']:raise ValueError('歌曲已变化，请重新分析')
    bpm=state['song']['bpm'] if music else a.get('bpm',100)
    if a['action']=='score':
        import musical
        state.pop('titles',None)
        if not music:raise ValueError('需要先用 music_path 完成 survey')
        lines=a.get('lyrics',[])
        if lines:
            (out/'heard.json').write_text(json.dumps(lines),'utf8')
            sp.run([lm.ai_python(),'-B',Path(__file__).with_name('song.py'),music,out/'sync.json',out/'heard.json'],check=True,timeout=300)
            lines=json.loads((out/'sync.json').read_text('utf8'))
        scenes=musical.arrange(state['index'],state['song'],a['subjects'],lines)
        titles=musical.titles(lines,scenes[-1]['until_frame'])
        state['titles']=titles
        return tutorial.message(dict(scenes=scenes,lyrics=lines,titles=titles,seconds=time.perf_counter()-start),[])
    guide=plan(state['index'],a['scenes'],bpm,access.active_profile(p)['profile'].get('max_seconds',14400))
    if music and sum(s['n'] for s in guide)>round(state['song']['duration']*30):raise ValueError('音乐过短')
    if any(l['end']>sum(s['n'] for s in guide) for l in state.get('titles',[])):raise ValueError('歌曲图层超出成片')
    teach_bridge.run(out,op='journey',titles=state.get('titles',[]),music=music,files=state['files'],chains=state['chains'],guide=guide,font=str(font),bpm=bpm)
    p._trip=None
    result=json.loads((out/'report.json').read_text('utf8'))
    if (out/'decisions.json').exists():
        result.update(evidence=str(out),bpm=state['song']['bpm'],lyrics=state['song']['auto_lyrics'],separation=state['song']['separation'],recognition=state['song']['recognition'])
    return tutorial.message(dict(result,seconds=time.perf_counter()-start,elapsed=time.perf_counter()-state['start']),[(out/'check.jpg').read_bytes()])

def plan(index,scenes,bpm,limit):
    if not scenes or not 55<=bpm<=170:raise ValueError('需完整分镜及合理拍速')
    result=[];beats=0;at=0
    for s in scenes:
        k=s['take'];layer=s['layer'];rect=s.get('box',[])
        if k not in index or not 1<=s['beats']<=32 or s['start']<0:raise ValueError('素材或片段区间不正确')
        beats+=s['beats'];end=s.get('until_frame',round(beats*1800/bpm));length=end-at
        if length<6:raise ValueError('镜头结束帧需递增且至少六帧')
        if 'until_frame' in s:beats=end*bpm/1800
        if s['start']+length/30>index[k]['duration']+.01 or end/30>limit:raise ValueError('超出时长 '+k)
        if any(not s[x].strip() for x in ('subject','setting','why')):raise ValueError('缺少主体、环境或动机')
        if layer not in ('person','foliage','track','clean'):raise ValueError('未知分层方式')
        if layer=='track' and (len(rect)!=4 or min(rect)<0 or min(rect[2:])<.04 or rect[0]+rect[2]>1 or rect[1]+rect[3]>1):raise ValueError('跟踪需片段首帧主体框')
        if len(s.get('title',''))>9 or not .13<=s.get('height',.36)<=.75:raise ValueError('文字不在安全区')
        for plane in s.get('layers',[]):
            if plane.get('layout'):
                from verse import schedule
                if plane['kind']!='words' or 'rect' in plane or not .1<=plane.get('x',.5)<=.9:raise ValueError('文字布局需全幅坐标')
                schedule(plane,dict(at=at),bpm)
        result.append(dict(s,at=at,n=length));at=end
    from journey_stack import validate
    return validate(index,result)

def survey(cfg):
    if cfg.get("fast"):
        import flight
        return flight.survey(cfg)
    import cv2 as cv,numpy as np
    out=Path(cfg['out']);info={};rows=[]
    for key,f in cfg['files'].items():
        meta=json.loads(sp.check_output(['ffprobe','-v','error','-show_format','-show_streams','-of','json',f]))
        if any('aigc' in k.lower() for k in meta['format'].get('tags',{})):raise ValueError('排除带生成标记的素材')
        v=next(x for x in meta['streams'] if x['codec_type']=='video')
        d=float(v.get('duration') or meta['format']['duration'])
        auto=cfg.get('automatic')
        span=min(d,5.0) if auto else d
        offset=(d-span)*.5
        hz=max(.5,min(6,48/span))
        buf=sp.check_output(['ffmpeg','-v','error','-threads','3','-ss',str(offset),'-i',f,'-t',str(span),'-an','-vf',f'fps={hz},scale=144:256','-pix_fmt','bgr24','-f','rawvideo','-'])
        frames=np.frombuffer(buf,np.uint8).reshape(-1,256,144,3)
        if not len(frames):raise ValueError('无画面 '+key)
        gray=[cv.cvtColor(x,cv.COLOR_BGR2GRAY) for x in frames]
        inds=np.linspace(0,len(frames)-1,7).round().astype(int)
        row=np.hstack([frames[i] for i in inds])
        samples=[]
        for j,i in enumerate(inds):
            t=round(offset+(i+.5)/hz,2);samples.append(t)
            x=j*144;cv.rectangle(row,(x,0),(x+110,20),(14,14,14),-1)
            cv.putText(row,f'{key} {t:.2f}',(x+2,15),0,.47,(213,249,255),1,cv.LINE_AA)
        rows.append(row)
        delta=[float(cv.absdiff(a,b).mean()) for a,b in zip(gray,gray[1:])]
        info[key]=dict(saturation=round(float(np.mean([cv.cvtColor(f,cv.COLOR_BGR2HSV)[:,:,1].mean() for f in frames]))),duration=d,samples=samples,motion=round(float(np.median(delta)),2) if delta else 0,
            luma=[round(float(gray[i].mean())) for i in inds],audio=any(x['codec_type']=='audio' for x in meta['streams']))
        if auto:
            np.save(out/(key+'.npy'),frames[inds])
            info[key]['vision']=str(out/(key+'.npy'))
    if cfg.get('automatic'):
        from landmark import describe
        (out/'subjects.json').write_text(json.dumps(describe(info),ensure_ascii=False),'utf8')
    for j in range(0,len(rows),5):(out/f'page{j//5:02d}.jpg').write_bytes(cv.imencode('.jpg',np.vstack(rows[j:j+5]))[1])
    return info
def smooth(v):
    v=max(0.,min(1.,v));return v*v*(3-2*v)
class Track:
    """Forward/backward-tested local flow. Stop after loss, never relock on an unrelated feature."""
    def __init__(self,box):
        import numpy as np
        self.rect=np.array(box,dtype='f')*np.array([360,640,360,640],'f')
        self.pos=self.rect[:2]+.5*self.rect[2:]
        self.prev=None;self.anchor=None;self.live=True;self.path=[]
    def step(self,im):
        import cv2 as cv,numpy as np
        g=cv.cvtColor(cv.resize(im,(360,640),interpolation=cv.INTER_AREA),cv.COLOR_BGR2GRAY)
        if self.prev is None:
            x,y,w,h=self.rect.astype(int)
            roi=np.zeros_like(g);roi[y:y+h,x:x+w]=255
            self.p=cv.goodFeaturesToTrack(g,100,.008,3,mask=roi)
            self.live=self.p is not None and len(self.p)>=5
        elif self.live:
            q,a,_=cv.calcOpticalFlowPyrLK(self.prev,g,self.p,None,winSize=(19,19),maxLevel=3)
            back,b,_=cv.calcOpticalFlowPyrLK(g,self.prev,q,None,winSize=(19,19),maxLevel=3)
            valid=((a*b).ravel()>0)&(np.linalg.norm(back-self.p,axis=2).ravel()<1.25)
            if valid.sum()>=4:
                d=(q-self.p).reshape(-1,2);med=np.median(d[valid],axis=0)
                valid &= np.linalg.norm(d-med,axis=1)<3.2
            if valid.sum()<4:self.live=False
            else:
                step=np.median(d[valid],axis=0)
                self.p=q[valid];self.pos+=step
                if np.linalg.norm(step)>45 or not (0<=self.pos[0]<360 and 0<=self.pos[1]<640):self.live=False
        # For a compact, high-contrast dark target, correct feature drift on its silhouette.
        if self.live and (self.prev is None or self.anchor):
            x,y=self.pos.astype(int);w,h=self.rect[2:]
            if 0<=x<360 and 0<=y<640 and (self.anchor or g[y,x]<65):
                _,_,stats,centers=cv.connectedComponentsWithStats(np.uint8(g<66))
                candidates=[(np.linalg.norm(c-self.pos),c,sz) for c,(_,_,bw,bh,sz) in zip(centers[1:],stats[1:])
                            if .09*w*h<sz<1.3*w*h and bw<w*1.6 and bh<h*1.6 and (not self.anchor or .55<sz/self.anchor<1.75)]
                if candidates:
                    distance,c,sz=min(candidates,key=lambda x:x[0])
                    if distance<.29*min(w,h):
                        if not self.anchor:self.anchor=float(sz)
                        self.pos[:]=.55*self.pos+.45*c
        self.prev=g
        self.path.append([round(float(self.pos[0])/360,5),round(float(self.pos[1])/640,5),len(self.p)] if self.live else None)
        return self.path[-1]

def lettering(s,font):
    import cv2 as cv,numpy as np
    from PIL import Image,ImageDraw,ImageFont
    text=s.get('title','')
    if not text:return None
    large=s['layer']=='person' and len(text)<=3
    size=min(366 if large else 158 if s['layer']=='foliage' else 109,round(945/(len(text)+(.42 if large else .7))))
    f=ImageFont.truetype(font,size)
    try:f.set_variation_by_axes([710 if large else 550])
    except (ValueError,OSError,AttributeError):pass
    gap=round(size*(.22 if large else .105))
    art=Image.new('L',(1080,1920));draw=ImageDraw.Draw(art)
    x=(1080-len(text)*size-gap*(len(text)-1))/2
    y=round(s.get('height',.36)*1920)
    for i,ch in enumerate(text):
        draw.text((round(x+i*(size+gap)+size/2),y),ch,font=f,anchor='mm',fill=255)
    a=np.array(art,dtype='f')/255
    shadow=cv.GaussianBlur(cv.resize(a,(270,480)),(0,0),3.1)
    return a,cv.resize(shadow,(1080,1920))

def foliage(im):
    import numpy as np,cv2 as cv
    sm=cv.resize(im,(540,960),interpolation=cv.INTER_AREA)
    h,s,v=cv.split(cv.cvtColor(sm,cv.COLOR_BGR2HSV).astype('f'))
    green=np.clip((h-20)/10,0,1)*np.clip((90-h)/13,0,1)*np.clip((s-25)/49,0,1)
    dark=np.clip((98-v)/44,0,1)
    a=cv.GaussianBlur(np.maximum(green,dark),(3,3),.65)
    return cv.resize(a,(1080,1920))

def paint(im,letter,mask,opacity):
    import cv2 as cv,numpy as np
    a,shadow=letter
    scale=opacity*(1-mask) if mask is not None else opacity
    w=a*scale
    depth=shadow*scale*.43
    under=cv.blendLinear(im,np.zeros_like(im),1-depth,depth)
    return cv.blendLinear(under,np.full_like(im,(220,247,255)),1-w,w)

def footage(path,chain,start,n):
    import numpy as np
    cmd=['ffmpeg','-v','error','-nostdin','-threads','3','-ss',str(start),'-i',path,'-an','-vf','fps=30,scale=1080:1920:flags=lanczos,'+chain+',tpad=stop_mode=clone:stop_duration=0.06','-frames:v',str(n),'-pix_fmt','bgr24','-f','rawvideo','-']
    with sp.Popen(cmd,stdout=sp.PIPE) as p:
        for _ in range(n):
            b=p.stdout.read(1080*1920*3)
            if len(b)!=1080*1920*3:raise ValueError('镜头超出原片')
            yield np.frombuffer(b,np.uint8).reshape(1920,1080,3).copy()
        if p.wait():raise ValueError('原片解码失败')

def layer_frames(cfg,s,out,proof):
    import cv2 as cv,numpy as np
    from studio import Matte
    kind=s['layer'];k=s['take'];n=s['n']
    matte=Matte() if kind=='person' else None
    track=Track(s['box']) if kind=='track' else None
    from journey_stack import Stack
    stack=Stack(cfg,s,proof)
    art=lettering(s,cfg['font'])
    counts=[];cx=cy=.5;trail=[];saved=[]
    for i,im in enumerate(footage(cfg['files'][k],cfg['chains'][k],s['start'],n)):
        raw=cv.resize(im,(180,320)) if i==n//2 else None
        fade=smooth((i+1)/9)*smooth((n-i)/8)
        mask=None
        if matte:
            mask=matte(im)
            if i==0:
                for _ in range(2):mask=matte(im)
            if not .013<mask.mean()<.96:mask=None
        if kind=='foliage':mask=foliage(im)
        if kind=='person' and s.get('layers') and mask is not None:
            from journey_stack import refine
            mask=refine(mask)
        if mask is not None:
            counts.append(round(float(mask.mean()),4))
            saved.append(cv.resize(mask,(270,480),interpolation=cv.INTER_AREA))
        elif kind in ('person','foliage'):saved.append(np.zeros((480,270),'f'))
        if track:
            pos=track.step(im)
            if pos:
                cx=.84*cx+.16*pos[0];cy=.84*cy+.16*pos[1]
                trail.append((int(pos[0]*1080),int(pos[1]*1920)))
            z=1+.085*smooth(i/16)*smooth((n-1-i)/16)
            if pos and s.get('trace') and len(trail)>9:
                canvas=im.copy()
                for j,p in enumerate(trail[:-6:3][-12:]):
                    cv.circle(canvas,p,2+j//3,(188,244,255),-1,cv.LINE_AA)
                im=cv.addWeighted(im,1-.8*fade,canvas,.8*fade,0)
            im=cv.warpAffine(im,cv.getRotationMatrix2D((cx*1080,cy*1920),0,z),(1080,1920))
        if art:
            remain=1 if mask is None else 1-float((art[0]*mask).sum()/max(1,art[0].sum()))
            if kind=='foliage':
                mask=mask*.54
                remain=1-(1-remain)*.54
            if kind=='person' and mask is None:remain=0
            fade*=smooth((remain-.29)/.32)
            if fade>.001:im=paint(im,art,mask,fade)
        im=stack.apply(im,i,mask)
        if i==n//2 and (mask is not None or track):
            if mask is not None:
                mid=cv.cvtColor(np.uint8(cv.resize(mask,(180,320))*255),cv.COLOR_GRAY2BGR)
            else:
                mid=raw.copy()
                if len(trail)>1:cv.polylines(mid,[np.int32(trail)//6],False,(100,240,255),2,cv.LINE_AA)
            proof.append(np.hstack([raw,mid,cv.resize(im,(180,320))]))
        yield im
    stack.close()
    if track:s.update(track=track.path,tracked=sum(x is not None for x in track.path))
    if saved:
        file='alpha-'+str(s['at'])+'.npz'
        np.savez_compressed(out/file,alpha=np.uint8(np.array(saved)*255))
        s.update(matte=file,valid=len(counts),coverage=round(float(np.mean(counts)),3) if counts else 0)
def soundtrack(cfg,out):
    import numpy as np
    sr=48000;beat=60/cfg['bpm'];duration=sum(x['n'] for x in cfg['guide'])/30
    total=round(duration*sr);mix=np.zeros((total,2),'f')
    if cfg.get('music'):
        sp.run(['ffmpeg','-v','error','-y','-i',cfg['music'],'-vn','-af',f'apad,atrim=end={duration},afade=t=out:st={duration-min(.38,duration/2)}:d={min(.38,duration/2)}','-ar','48000','-ac','2','-f','f32le',out/'mix.f32'],check=True)
        return
    def note(at,n,level,length,pan,pad=False):
        start=round(at*beat*sr);count=min(total-start,round(sr*length))
        if count<1:return
        t=np.arange(count)/sr;w=2*np.pi*440*2**((n-69)/12)*t
        if pad:
            env=(1-np.exp(-t*3))*np.minimum(1,(length-t)*1.8)
            a=.5*np.sin(w*1.001)+.5*np.sin(w*.999)+.11*np.sin(w*2)
        else:
            env=(1-np.exp(-t*130))*np.exp(-t*1.76)*np.minimum(1,(length-t)*8)
            a=.72*np.sin(w)+.26*np.sin(w*1.002)+(.31*np.sin(2.001*w)+.11*np.sin(3.006*w)+.05*np.sin(w*5.018))*np.exp(-t*4)
        mix[start:start+count]+=level*(a*env)[:,None]*np.array([1-pan,1+pan])
    chords=[(38,57,61,64,66),(45,56,59,61,64),(42,57,61,64,68),(40,56,59,62,66),(38,57,61,64,66),(37,56,59,64,68),(35,54,57,61,62),(40,56,59,62,66),(33,52,59,61,64)]
    melody=[[(1,76),(2.5,73),(3,71)],[(0,69),(1.5,73),(2,76),(3.5,80)],[(0,78),(2,76),(2.75,73),(3.5,71)],[(0,68),(1.5,71),(2.5,76)],[(0,78),(1,81),(2.5,80),(3,76)],[(0,73),(2,71),(3,69)],[(0,66),(1.5,69),(2,73),(3.5,74)],[(0,76),(2,71),(3,68)],[(0,69),(1,76)]]
    for j in range(math.ceil(duration/beat/4)):
        idx=8 if j==math.ceil(duration/beat/4)-1 else j%8
        bass,*chord=chords[idx]
        note(j*4,bass,.087,beat*4.9,0,True)
        for l,k in enumerate(chord):
            pan=(-1)**l*.29
            note(j*4+l*.015,k,.033,beat*4.7,pan,True)
            note(j*4+l*.5,k,.052,1.9,pan)
        for u,k in melody[idx]:note(4*j+u,k,.126,2.7,.065)
    dry=mix.copy()
    for lag,gain in [(.11,.12),(.19,.09),(beat*.75,.14),(beat*1.5,.06)]:
        samples=int(sr*lag)
        if total>samples:mix[samples:]+=gain*dry[:-samples,::-1]
    for s in cfg['guide']:
        if not s.get('ambience'):continue
        n=s['n']*1600
        p=sp.run(['ffmpeg','-v','error','-ss',str(s['start']),'-i',cfg['files'][s['take']],'-vn','-t',str(n/sr),'-af','highpass=f=115,lowpass=f=7800','-ar','48000','-ac','2','-f','f32le','-'],capture_output=True)
        if p.returncode or not p.stdout:continue
        sound=np.frombuffer(p.stdout,np.float32).reshape(-1,2)[:n]
        u=np.arange(len(sound))/sr
        envelope=np.minimum(1,np.minimum(u/.10,(len(u)/sr-u)/.16))
        pos=s['at']*1600
        mix[pos:pos+len(sound)]+=sound*min(3,.024/max(.001,float(np.sqrt(np.mean(sound**2)))))*envelope[:,None]
    u=np.arange(total)/sr
    mix*=np.minimum(1,np.minimum(u/.03,(duration-u)/1.15))[:,None]
    mix*=.86/max(.1,float(np.max(np.abs(mix))))
    mix.astype('<f4').tofile(out/'mix.f32')

def render(cfg):
    import cv2 as cv,numpy as np
    out=Path(cfg['out']);dest=out/'journey.mp4'
    from musical import Ink
    ink=Ink(cfg.get('titles',[]),cfg['font'])
    start=time.perf_counter();soundtrack(cfg,out);a=time.perf_counter()
    cmd=['ffmpeg','-v','error','-nostdin','-y','-f','rawvideo','-pix_fmt','bgr24','-s','1080x1920','-r','30','-i','pipe:0','-f','f32le','-ar','48000','-ac','2','-i',str(out/'mix.f32'),'-c:v','libx264','-threads','6','-preset','veryfast','-crf','16','-vf','scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,setsar=1','-colorspace','bt709','-color_trc','bt709','-color_primaries','bt709','-color_range','tv','-c:a','aac','-b:a','224k','-movflags','+faststart',str(dest)]
    proof=[];ids=[]
    with sp.Popen(cmd,stdin=sp.PIPE) as enc:
        for s in cfg['guide']:
            ids.append(s['at']+s['n']//2)
            for pos,frame in enumerate(layer_frames(cfg,s,out,proof)):
                ink.draw(frame,s['at']+pos)
                enc.stdin.write(frame.tobytes())
        enc.stdin.close()
        if enc.wait():raise ValueError('编码失败')
    b=time.perf_counter()
    (out/'mix.f32').unlink()
    if proof:(out/'layers.jpg').write_bytes(cv.imencode('.jpg',np.vstack(proof),[1,95])[1])
    cap=cv.VideoCapture(str(dest));count=0;tiles=[]
    while True:
        ok,im=cap.read()
        if not ok:break
        if count in ids:tiles.append(cv.resize(im,(204,363),interpolation=cv.INTER_AREA))
        if float(im[::12,::12].mean())<1:raise ValueError('黑帧')
        count+=1
    cap.release()
    seconds=float(sp.check_output(['ffprobe','-v','error','-select_streams','a:0','-show_entries','stream=duration','-of','csv=p=0',str(dest)]))
    if count!=sum(s['n'] for s in cfg['guide']) or abs(seconds-count/30)>.05:raise ValueError('输出时长校验失败')
    while len(tiles)%6:tiles.append(np.zeros_like(tiles[0]))
    (out/'check.jpg').write_bytes(cv.imencode('.jpg',np.vstack([np.hstack(tiles[i:i+6]) for i in range(0,len(tiles),6)]),[1,94])[1])
    return dict(file=str(dest),frames=count,duration=seconds,audio=a-start,encode=b-a,review=time.perf_counter()-b,scenes=cfg['guide'])
