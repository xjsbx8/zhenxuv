"""Frame-exact ripple repairs. Source frame ids stay stable across revisions."""
import math, re, time, tempfile, json, subprocess as sp, copy, bisect
from pathlib import Path
import av
import numpy as np
import splice15 as sc
from splice15 import require, book, mc
OPTIONS={'music_db','voice_db','drop','tail_frames'}
N=1600

def srt(root,report,clock):
    def stamp(i):
        m=round(i*1000/30)
        return f'{m//3600000:02}:{m//60000%60:02}:{m//1000%60:02},{m%1000:03}'
    captions,views=sc.ranges(report['cuts'],clock)
    lines=[]
    for a,b,c in captions:
        if report.get('arc') and report['cuts'][-1].get('views') and report['cuts'][-1]['views'][-1].get('mode')=='wipe':
            last=report['cuts'][-1]
            b=min(b,bisect.bisect_left(clock,last['at']+last['n']-11))
        if b>a:lines.append(f'{len(lines)+1}\n{stamp(a)} --> {stamp(b)}\n{c[1]}\n\n')
    (root/'result.srt').write_text(''.join(lines),'utf-8-sig')
    report['active_captions']=[(a,b,c[1]) for a,b,c in captions]
    report['active_views']=[(a,b,v['source'],v['seen']) for a,b,v in views]

def master(parent):
    for i in range(512):
        require(book.valid(parent/'request.json'),'缺少历史任务')
        p=book.read(parent/'request.json')['params']
        if p['action']=='direct':return parent
        require(p['action']=='patch' and re.fullmatch('[0-9a-f]{32}',p['job']),'工程链损坏')
        parent=parent.parent/p['job']
    raise ValueError('工程链过长')

def stems(base,index,cfg):
    import transfer_edit
    require(book.valid(base/'report.json') and book.valid(base/'plan.json'),'缺少原始剪辑配方')
    original=book.read(base/'report.json')
    job=book.read(base/'job.json')
    req=book.read(base/'request.json')
    plan=book.read(base/'plan.json')
    require(job['plan']==plan and job['takes']==cfg['takes'],'初始工程不匹配')
    has_music=bool(req['params'].get('music_path') and len(original['cuts'])>1)
    if (base/'job.json.receipt').exists():
        require(book.valid(base/'job.json'),'原始配置已变动')
        loc=base
    else:
        # M15.4/5 did not save separate tracks. Rebuild once; check against original PCM.
        loc=base/'stems156'
        loc.mkdir(exist_ok=True)
        if not book.valid(loc/'voice.f32') or (has_music and not book.valid(loc/'music.f32')):
            for e in original['cuts']:
                k=e['take']
                require(mc.sha256(cfg['takes'][k])==index['takes'][k]['digest'],'原片已变化')
            with tempfile.TemporaryDirectory(dir=loc) as folder:
                tmp=Path(folder)
                restore=dict(cfg,plan=plan,limit=job['limit'],music=req['params'].get('music_path'))
                transfer_edit.audio(restore,copy.deepcopy(original['cuts']),tmp)
                require(mc.sha256(tmp/'sound.raw')==mc.sha256(base/'sound.raw'),'旧工程重建音频与原始混音不一致')
                for name in (['music.f32'] if has_music else [])+['voice.f32']:
                    (tmp/name).replace(loc/name)
                    book.seal(loc/name)
    def load(name):
        require(book.valid(loc/name),'分轨缓存异常')
        return np.fromfile(loc/name,'<f4')
    voice=load('voice.f32').reshape(-1,N)
    require(len(voice)==original['frames'],'分轨长度错误')
    return original,voice,load('music.f32') if has_music else None,int(plan.get('music_in',0)*48000),job['limit']

def decide(report,clock,patch,voice,limit):
    require(not set(patch)-OPTIONS,'调音删句请与改字换画分轮提交')
    mix=dict(report.get('mix',dict(voice_db=0,music_db=0)))
    for k in mix:
        v=patch.get(k,mix[k])
        require(type(v) in (int,float) and -60<=v<=6,'绝对增益应在 -60 到 +6 dB')
        mix[k]=v
    caps,views=sc.ranges(report['cuts'],clock)
    drop=patch.get('drop',[])
    require(isinstance(drop,list) and all(type(i)==int and 1<=i<=len(caps) for i in drop) and len(set(drop))==len(drop),'核对删除句号')
    require(len(drop)<len(caps),'不能删除全部口播')
    keep=np.ones(len(clock),bool)
    level=np.sqrt(np.mean(voice**2,axis=1))
    for i in sorted(drop):
        a,b,_=caps[i-1]
        for t in (a,b):
            if t not in (0,len(clock)) and (t==a and i-1 not in drop or t==b and i+1 not in drop):
                require(min(level[t-1],level[t])<.034,'语音没有停顿，需核对原句边界')
        for l,r,v in views:
            if max(a,l)<min(b,r) and v.get('mode') in ('wipe','desk'):
                raise ValueError('此句包含示范或成品对照，需重新编导')
        keep[a:b]=False
    ids=np.flatnonzero(keep).tolist()
    delta=patch.get('tail_frames',0)
    require(type(delta)==int and -150<=delta<=150,'尾帧调整最多 5 秒')
    if delta:
        require(ids[-1]==len(clock)-1 and clock[-1]==clock[-2] and level[-1]<.0001,'仅调整已有的无口播定格')
        require(len(clock)-bisect.bisect_left(clock,clock[-1])+delta>=1,'不能裁入原声')
        if delta>0:ids.extend([ids[-1]]*delta)
        else:ids=ids[:delta]
    require(3<=len(ids)<=limit*30,'不符合时长限制')
    require(ids!=list(range(len(clock))) or mix!=report.get('mix',dict(voice_db=0,music_db=0)),'请求没有变化')
    return ids,mix

def segments(keys,ids):
    # Complete GOPs are copied even after time shifts. Merge adjacent partial fragments.
    parts=[];i=0
    while i<len(ids):
        k=bisect.bisect_right(keys,ids[i])-1
        a,b=keys[k:k+2]
        if ids[i]==a and ids[i:i+b-a]==list(range(a,b)):
            parts.append((i,i+b-a,a))
            i+=b-a
        else:
            l=i
            while i<len(ids) and ids[i]<b:i+=1
            if parts and parts[-1][2] is None:l=parts.pop()[0]
            parts.append((l,i,None))
    for j,(a,b,src) in enumerate(parts):
        if src is None and b-a<3:
            l=max(0,j-1);r=min(len(parts)-1,j+1)
            return collapse(parts,l,r)
    return parts

def collapse(parts,l,r):
    parts[l:r+1]=[(parts[l][0],parts[r][1],None)]
    for i,(a,b,k) in enumerate(parts):
        if k is None and b-a<3:return collapse(parts,max(0,i-1),min(len(parts)-1,i+1))
    return parts

def soundtrack(tmp,dry,bed,start,original,ids,mix):
    import film_arc
    signal=dry[ids].copy().ravel()
    for j in np.flatnonzero(np.diff(ids)>1)+1:
        at=j*N
        signal[at-400:at]*=np.linspace(1,0,400)
        signal[at:at+400]*=np.linspace(0,1,400)
    signal*=10**(mix['voice_db']/20)
    if bed is not None:
        start=min(start,original['frames']*N)
        offset=bisect.bisect_left(ids,start//N)
        at=offset*N+(start%N if offset<len(ids) and ids[offset]==start//N else 0)
        n=len(signal)-at
        if n>0:
            env=np.ones(len(signal),'f')
            if original.get('arc'):
                env=film_arc.envelope(original['arc'],original['frames']*N).reshape(-1,N)[ids].ravel()
            u=np.arange(n)/48000
            music=np.resize(bed,n)*env[at:]
            music*=.009*10**(mix['music_db']/20)/(np.sqrt(np.mean(music*music))+.00001)
            signal[at:]+=music*np.minimum(1,np.minimum(u/.38,(n/48000-u)/.78))
    raw=(.94*np.tanh(signal*1.13)).astype('<f4')
    f=tmp/'track.m4a'
    sp.run(['ffmpeg','-v','error','-f','f32le','-ar','48000','-ac','1','-i','-','-c:a','aac','-b:a','192k','-movie_timescale','48000',f],input=raw.tobytes(),check=True)
    return f,raw


def packets(src,parts,extra,tmp):
    with av.open(str(src)) as f:
        seq=(p for p in f.demux(video=0) if p.size)
        cursor=0
        for a,b,k in parts:
            if k is None:
                yield from sc.replacement(tmp/f'{a}.mp4',a,b,extra)
            else:
                while cursor<k:next(seq);cursor+=1
                require(cursor==k,'不可复用非顺序镜头')
                for i in range(b-a):
                    p=next(seq);cursor+=1
                    shift=(a-k)/(30*p.time_base)
                    require(shift.denominator==1,'时钟不兼容')
                    p.pts+=int(shift);p.dts+=int(shift)
                    yield p

def join(src,audio,parts,extra,tmp,total):
    dest=tmp/'joined.mp4'
    with av.open(str(src)) as f,av.open(str(audio)) as m,av.open(str(dest),'w',options={'movflags':'+faststart','movie_timescale':'48000'}) as out:
        v=out.add_stream_from_template(f.streams.video[0])
        s=out.add_stream_from_template(m.streams.audio[0])
        it=(q for q in m.demux(audio=0) if q.size)
        q=next(it,None)
        for p in packets(src,parts,extra,tmp):
            while q is not None and q.dts*q.time_base<=p.dts*p.time_base:
                q.duration=min(q.duration,total*N-q.pts)
                q.stream=s;out.mux(q);q=next(it,None)
            p.stream=v;out.mux(p)
        while q is not None:
            q.duration=min(q.duration,total*N-q.pts)
            q.stream=s;out.mux(q);q=next(it,None)
    return dest

def run(root,parent,report,clock,index,cfg,start):
    base=master(parent)
    original,voice,bed,offset,limit=stems(base,index,cfg)
    prior=report.get('audio_frames',list(range(len(clock))))
    patch=cfg['patch']
    require(bed is not None or 'music_db' not in patch,'工程没有独立配乐')
    ids,mix=decide(report,clock,patch,voice[prior],limit)
    new=[clock[i] for i in ids]; audioids=[prior[i] for i in ids]
    src=parent/'口播精剪.mp4'
    keys,extra,video,_=sc.inspect(src,len(clock))
    parts=segments(keys,ids)
    spans=[(a,b) for a,b,k in parts if k is None]
    cfg['_arc']=report.get('arc')
    need=set()
    for a,b in spans:
        for e in report['cuts']:
            if new[a]<e['at']+e['n'] and new[b-1]>=e['at']:need.add(('takes',e['take']))
        for l,r,v in sc.ranges(report['cuts'],new)[1]:
            if l<b and r>a:need.add(('screens',v['source']))
    for kind,k in need:require(mc.sha256(cfg[kind][k])==index[kind][k]['digest'],'原素材已变化')
    ready=time.monotonic()
    with tempfile.TemporaryDirectory(dir=root) as t:
        tmp=Path(t)
        track,raw=soundtrack(tmp,voice,bed,offset,original,audioids,mix)
        sound=time.monotonic()
        for a,b in spans:sc.encode(tmp/f'{a}.mp4',report,cfg,new,a,b)
        encoded=time.monotonic()
        dest=join(src,track,parts,extra,tmp,len(new))
        joined=time.monotonic()
        boundaries,header,after,au=sc.inspect(dest,len(new))
        require(header==extra and au[3]==len(raw) and au[4]==0,'音轨长度或编码格式改变')
        for a,b,k in parts:
            require(a in boundaries,'关键帧异常')
            if k is not None:
                require(all(video[k+i][-1]==after[a+i][-1] for i in range(b-a)),'复用画面已变化')
        pcm=np.frombuffer(sp.check_output(['ffmpeg','-v','error','-xerror','-i',dest,'-vn','-f','f32le','-']),'<f4')
        require(len(pcm)==len(raw),'尾部采样异常')
        score=float(np.dot(pcm,raw)/(np.linalg.norm(pcm)*np.linalg.norm(raw)+1e-12))
        require(score>.95,'音频复核失败')
        checkpoints=spans or [(0,min(4,len(new)))]
        sc.review(dest,checkpoints,checkpoints,root)
        dest.replace(root/src.name)
    now=time.monotonic()
    count=sum(b-a for a,b in spans)
    details=dict(encoded=count,copied=len(new)-count,segments=parts,audio_samples=len(raw),pcm_similarity=score,
                 timing=dict(prepare=ready-start,mix=sound-ready,encode=encoded-sound,join=joined-encoded,verify=now-joined))
    report.update(file=str(root/src.name),frames=len(new),seconds=len(new)/30,timeline=new,audio_frames=audioids,
                  mix=mix,incremental=details,render_check=now-start)
    srt(root,report,new)
    book.store(root/'report.json',report)
    book.store(root/'index.json',index)
    mc.write(root/'clock.json',new)

