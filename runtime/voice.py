"""zhenxuv M01. Speech processing on the original timeline sample clock."""
import copy, json, math, os, shutil, tempfile, hashlib
from pathlib import Path
from array import array
import media_color

REV='speech-1.0'
FIELDS=('noise','room','sibilance','bass','breath','level','presence','repair')
PROFILES={'natural':(.49,.22,.52,.74,.46,.65,.5,.85),
          'studio':(.22,.10,.4,.55,.24,.52,.32,.7),
          'noisy':(.78,.35,.56,.88,.62,.72,.49,.93),
          'room':(.4,.68,.45,.74,.4,.63,.48,.85)}
GUIDE="""For spoken voice, frame_voice analyze or audition (original and processed WAVs), then apply with revision. Leave music and intentional ambience untreated. Use voice="natural" on frame_finish or frame_apply for requested dialogue cleanup. Never claim to reconstruct lost syllables or remove all echo."""
import host
BIN=host.voice_bin()
RATE=48000
def settings(preset,custom=None):
    import live_media as lm
    if preset not in PROFILES:raise ValueError('未知人声预设')
    custom=custom or {}
    return dict(preset=preset,**{k:lm.number(custom.get(k,v),0,1) for k,v in zip(FIELDS,PROFILES[preset])})

def enabled(seq):return any(c.get('voice') for c in seq)
def select(seq,ids):
    if ids is None:return seq
    if not ids or len(ids)!=len(set(ids)) or set(ids)-{c['id'] for c in seq}:raise ValueError('镜头编号错误或重复')
    return [c for c in seq if c['id'] in ids]
def configure(seq,pool,preset,ids=None,custom=None):
    out=copy.deepcopy(seq);picked=select(out,ids)
    if preset!='off' and not any(pool[c['source']]['audio'] and c['volume'] for c in picked):raise ValueError('所选镜头没有可听主轨音频')
    for c in picked:
        if preset=='off':c.pop('voice',None)
        elif pool[c['source']]['audio'] and c['volume']:c['voice']=settings(preset,custom)
    return out
def runs(seq,pool):
    from live_media import frames_at
    result=[]
    for c,(a,b) in zip(seq,frames_at(seq)):
        m=pool[c['source']]
        cfg=c.get('voice')
        if cfg:cfg=settings(cfg['preset'],cfg)
        if result:
            prev=result[-1]
            if (not prev.get('window') and not c.get('voice_window') and prev['source']==c['source'] and abs(prev['end']-c['start'])<.0001
                and prev['voice']==cfg and prev['volume']==c['volume']):
                prev['end']=c['end'];prev['samples']+=(b-a)*1600;prev['shots'].append(c['id']);continue
        result.append(dict(source=c['source'],start=c['start'],end=c['end'],shots=[c['id']],
            samples=(b-a)*1600,volume=c['volume'],voice=cfg,key=m['media_key']))
        if c.get('voice_window'):result[-1]['window']=c['voice_window']
    return result

def raw(path):
    return ['-f','f32le','-ar',RATE,'-ac',2,'-i',path]
def extract(m,r,dest):
    import live_media as lm
    n=r['samples']
    if m['audio'] and r['volume']:
        args=[*lm.RESTRICT,'-threads',1,'-ss',r['start'],'-t',round(r['end']-r['start'],6),'-i',lm.verified(m),'-map','0:a:0']
    else:args=['-f','lavfi','-i','anullsrc=r=48000:cl=stereo']
    from timeline import voice_filter
    lm.ff(*args,'-vn','-af',f'aresample=48000:async=1:first_pts=0,apad,atrim=end_sample={n}'+voice_filter(r.get('window'),n),
          '-ac',2,'-ar',RATE,'-f','f32le',dest)
    if dest.stat().st_size!=n*8:raise ValueError('口播采样点数不符，请核对原片音轨')
def process(td,cfg):
    import live_media as lm
    meta=json.loads(lm.cmd([BIN,*[cfg[x] for x in FIELDS]],cwd=td))
    if (td/'in.f32').stat().st_size!=(td/'out.f32').stat().st_size:raise ValueError('人声音轨长度变化')
    return meta

def edge(f,at,n):
    f.seek(at*8)
    return array('f',f.read(n*8))
def joins(path,parts):
    # Use only kept samples. Across a quiet edit, reflect the low-level handles
    # at zero crossings so the crossfade does not shorten the timeline.
    notes=[];at=0
    with path.open('r+b') as f:
        for i,r in enumerate(parts[:-1]):
            at+=r['samples'];b=parts[i+1]
            if not (r['volume'] and b['volume']):
                # Keep muted clips exactly silent.
                muted=True
            else:muted=False
            n=min(960,r['samples']//3,b['samples']//3)
            x=edge(f,at-n,n*2)
            def power(v):return math.sqrt(sum(t*t for t in v)/max(len(v),1))
            quiet=max(power(x[:2*n]),power(x[2*n:]))
            if muted:quiet=max(.035,quiet)
            k=min(n,960 if quiet<.009 else 480 if quiet<.035 else 240)
            def nearest(dir):
                return min(range(0,min(100,k//2)),key=lambda j:sum(abs(x[2*(n+(j if dir else -1-j))+z]) for z in range(2))+.00009*j)
            l=n-1-nearest(False);h=n+nearest(True)
            y=x[:]
            for j in range(n-k,n+k):
                blend=.5-.5*math.cos(math.pi*(j-n+k)/(2*k-1))
                for z in (0,1):
                    left=x[2*(j if j<=l else max(0,2*l-j))+z] if j<=l or quiet<.035 else 0.
                    right=x[2*(j if j>=h else min(2*n-1,2*h-j))+z] if j>=h or quiet<.035 else 0.
                    if quiet>=.035:
                        if j<=l:blend=.5-.5*math.cos(math.pi*(j-n+k)/(l-n+k))
                        elif j>=h:blend=.5-.5*math.cos(math.pi*(j-h)/(n+k-1-h))
                    y[2*j+z]=(1-blend)*left+blend*right
            f.seek((at-n)*8);f.write(y.tobytes())
            notes.append(dict(sample=at,ms=round(2000*k/RATE,2),mode='quiet_crossfade' if quiet<.035 else 'voiced_fade'))
        for at,sign in ((0,1),(sum(r['samples'] for r in parts)-288,-1)):
            x=edge(f,at,288)
            for j in range(288):
                w=(j if sign==1 else 287-j)/287
                for z in (0,1):x[j*2+z]*=w
            f.seek(at*8);f.write(x.tobytes())
    return notes

def normalize(src,dest,n,target):
    import live_media as lm
    before,_=lm.measure(raw(src),target if target is not None else -16)
    integrated=before['lufs']
    gain=0 if target is None or integrated is None else max(-24,min(14,target-integrated))
    if integrated is not None and integrated<-58:gain=min(0,gain)
    for step in range(3):
        # 4x oversampled limiter with latency compensation. Measure the result,
        # not just the requested gain. Reserve headroom for lossy encoding.
        chain=f'volume={gain:.4f}dB,aresample=192000,alimiter=limit=0.77:level=0:attack=5:release=85:latency=1,aresample=48000,apad,atrim=end_sample={n},asetpts=N/SR/TB'
        lm.ff(*raw(src),'-af',chain,'-ar',48000,'-ac',2,'-c:a','pcm_s24le','-rf64','auto',dest)
        measured,_=lm.measure(['-i',dest],target if target is not None else -16)
        if target is None or measured['lufs'] is None or integrated is None or integrated<-58:break
        error=target-measured['lufs']
        if abs(error)<.3 or step==2:break
        gain=max(-24,min(14,gain+max(-2,min(2,error))))
    return dict(processed=integrated,gain_db=round(gain,3),target=target,**measured)


def bundle(pool,seq,folder,target,original=False):
    import live_media as lm
    parts=runs(seq,pool)
    if not BIN.is_file():raise ValueError('缺少 '+BIN.name+'，请重新完整解压发布包或运行 native/macos/build.sh')
    for m in {r['source'] for r in parts}:lm.verified(pool[m])
    sig=lm.digest([REV,hashlib.sha256(BIN.read_bytes()).hexdigest(),parts,target])
    root=folder/'Voice';root.mkdir(exist_ok=True)
    wav=root/(sig+'.wav');report=root/(sig+'.json');dry=root/(sig+'-dry.wav')
    if report.is_file() and wav.is_file() and (not original or dry.is_file()):
        try:
            data=json.loads(report.read_text('utf8'))
            if (data['engine']==REV and data['samples']==sum(r['samples'] for r in parts)
                and data['sha256']==media_color.sha256(wav) and (not original or data.get('dry_sha256')==media_color.sha256(dry))):
                data.update(wav=str(wav),report=str(report))
                if 'original' in data:data['original']=str(dry)
                return wav,dict(data,reused=True)
        except (OSError,ValueError,TypeError,KeyError):pass
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        td=Path(tmp);clean=td/'clean.f32';untreated=td/'raw.f32'
        total=0;rows=[];warnings=[]
        with clean.open('wb') as dst,untreated.open('wb') as base:
            for r in parts:
                inp=td/'in.f32';extract(pool[r['source']],r,inp)
                def append(path,handle):
                    if r['volume']!=1:
                        lm.ff(*raw(path),'-af','volume='+str(r['volume']),'-f','f32le',td/'volume.f32')
                        path=td/'volume.f32'
                    with path.open('rb') as file:shutil.copyfileobj(file,handle,1<<20)
                append(inp,base)
                row=dict(shots=r['shots'],source=r['source'],start_sample=total,samples=r['samples'],settings=r['voice'])
                total+=r['samples']
                if r['voice'] and r['volume'] and pool[r['source']]['audio']:
                    row.update(process(td,r['voice']))
                    if row['clipped_samples']>0:warnings.append(r['shots'][0]+' 有近满幅采样，已丢失的波形无法精确还原')
                    if row['active_db']<-50:warnings.append(r['shots'][0]+' 电平过低，请确认原声')
                    if row['quiet_db']>-38:warnings.append(r['shots'][0]+' 安静段较少，检查环境声与降噪强度')
                    inp=td/'out.f32'
                append(inp,dst);rows.append(row)
        edits=joins(clean,parts);joins(untreated,parts)
        if clean.stat().st_size!=total*8:raise ValueError('混音长度与时间轴不符')
        before,_=lm.measure(raw(untreated),-16)
        dest=td/'master.wav'
        met=normalize(clean,dest,total,target)
        if met['lufs'] is None:warnings.append('过短或接近静音，无法可靠测量综合响度')
        elif target is not None and abs(met['lufs']-target)>1:warnings.append('为避免过度放大，实际响度偏离目标')
        data=dict(engine=REV,profile=sorted({r['voice']['preset'] for r in parts if r['voice']}),
                  before=before['lufs'],input_peak=before['peak'],samples=total,sample_rate=RATE,**met,
                  segments=rows,cuts=edits,warnings=warnings,wav=str(wav),report=str(report),sha256=media_color.sha256(dest))
        if original:
            lm.ff(*raw(untreated),'-c:a','pcm_s24le','-rf64','auto',td/'dry.wav')
            os.replace(td/'dry.wav',dry);data.update(original=str(dry),dry_sha256=media_color.sha256(dry))
        os.replace(dest,wav);media_color.write(report,data)
    return wav,dict(data,reused=False)

def player(path,info):
    import base64
    template=Path(__file__).with_name('Voice-Compare.tpl').read_text('utf8')
    text=template.replace('__CONFIG__',json.dumps(info,ensure_ascii=False).replace('<',r'\u003c')).replace('__WAV__',base64.b64encode(path.read_bytes()).decode('ascii'))
    html=path.with_suffix('.html')
    html.write_text(text,encoding='utf8')
    return str(html)

def audition(data,seq,args):
    # The comparison is gain-matched on the requested excerpt, independent of
    # delivery loudness. Quiet or short samples are never artificially boosted.
    import live_media as lm
    start=0
    if args.get('shots'):
        first=select(seq,args['shots'])[0]
        start=next(a/30 for c,(a,b) in zip(seq,lm.frames_at(seq)) if c['id']==first['id'])
    start=lm.number(args.get('at',start),0,data['samples']/RATE-.01)
    length=min(lm.number(args.get('seconds',12),.4,60),data['samples']/RATE-start)
    clips=[['-ss',start,'-t',length,'-i',data[k]] for k in ('original','wav')]
    measures=[lm.measure(c,-16)[0] for c in clips]
    valid=all(m['lufs'] is not None and m['peak'] is not None for m in measures)
    target=min([-18]+[min(m['lufs']-m['peak']-2,m['lufs']+12) for m in measures]) if valid else None
    gains=[target-m['lufs'] if valid else 0 for m in measures]
    graph=(f'[0:a]asetpts=N/SR/TB,volume={gains[0]}dB,apad=pad_dur=0.75[a];'
           f'[1:a]asetpts=N/SR/TB,volume={gains[1]}dB[b];[a][b]concat=n=2:v=0:a=1[out]')
    path=Path(data['wav']).with_name('compare-'+lm.digest([data['sha256'],data['dry_sha256'],start,length])+'.wav')
    with tempfile.TemporaryDirectory(dir=path.parent) as td:
        temp=Path(td)/'compare.wav'
        lm.ff(*clips[0],*clips[1],'-filter_complex',graph,'-map','[out]','-c:a','pcm_s16le',temp)
        os.replace(temp,path)
    info=dict(start=start,seconds=length,after_at=length+.75,
                matched_lufs=round(target,2) if valid else None,order='original, processed')
    return dict(info,file=str(path),player=player(path,info))

def summary(data):
    return {k:v for k,v in data.items() if k not in ('segments','cuts','dry_sha256','sha256','warnings')}|dict(warnings=data['warnings'][:12],runs=len(data['segments']),edits=len(data['cuts']))
def command(env,p,a):
    if not p.seq:raise ValueError('请先建立时间轴')
    op=a.get('action','analyze')
    if op=='status':
        return dict(**p.get(),settings=[dict(shot=c['id'],voice=c['voice']) for c in p.seq if c.get('voice')])
    if op in ('apply','reset') and a.get('revision')!=p.version:raise ValueError('请核对工程 revision')
    preset='off' if op=='reset' else a.get('preset','natural')
    seq=configure(p.seq,p.pool,preset,a.get('shots'),a)
    if op in ('analyze','audition'):
        wav,data=bundle(p.pool,seq,p.folder,-16,op=='audition')
        if op=='audition':data['comparison']=audition(data,seq,a)
        return dict(revision=p.version,committed=False,**summary(data),segments=data['segments'][:16],cuts=data['cuts'][:16])
    changed=p.seq!=seq
    if changed:
        board=env.director.current(p)
        if board and (board.get('review') or {}).get('state')=='pending':
            raise ValueError('当前为待审母版，请用 frame_apply voice 重提方案')
        if board:
            board=copy.deepcopy(board);board.pop('review',None)
            p.boards[env.digest(seq)]=board
        p.commit(seq,'已更新人声处理' if op=='apply' else '恢复原声')
    res=p.preview() if a.get('preview') else p.get()
    return dict(res,committed=changed)
def install(env):
    env.tool('voice',GUIDE+' analyze / audition evaluate proposed preset (default natural) on shots or whole timeline without committing. Audition also returns a matched WAV A/B (original, 750 ms gap, processed), optional at in timeline seconds, seconds 0.4..60. Apply with identical preset/options and current revision. Reset with revision, optional shots. Status lists current settings. Optional strengths 0..1: noise, room (late reverb), sibilance, bass (plosives), breath, level, presence, repair (clicks, short flat tops).',
             dict(action=env.enum('analyze','audition','apply','reset','status'),shots=env.array_of(env.S),
                  preset=env.enum(*PROFILES),at=env.N,seconds=env.N,revision=env.I,preview=env.B,**dict.fromkeys(FIELDS,env.N)))

