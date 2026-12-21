"""Process retries and sealed, independent video partitions for the production lane."""
import os,subprocess as sp,time,uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import media_color as mc,render_book as book

def lanes():
    return min(2,max(1,(os.cpu_count() or 1)//6))

def supervised(root,label,cmd,timeout):
    # A normal Python validation error returns 1 with a traceback. Never replay it.
    path=root/(label+'-attempts.json')
    history=[]
    for i in range(2):
        proc=sp.Popen(cmd,stdout=sp.PIPE,stderr=sp.PIPE,stdin=sp.DEVNULL,
                      creationflags=getattr(sp,'CREATE_NO_WINDOW',0))
        row=dict(pid=proc.pid,start=time.time())
        history.append(row)
        mc.write(path,dict(attempts=history))
        try:out,err=proc.communicate(timeout=timeout)
        except BaseException:
            proc.kill();proc.communicate();raise
        row.update(end=time.time(),code=proc.returncode)
        mc.write(path,dict(attempts=history))
        if not proc.returncode or b'Traceback (most recent call last)' in err or i:
            return sp.CompletedProcess(cmd,proc.returncode,out,err)
        time.sleep(.4)

def partition(cfg,out,cuts,mapping,total,master,tmp):
    import transfer_edit as te,splice15,cv2
    clock=mapping or list(range(total))
    ids=splice15.idrs(cuts,clock)
    import bisect
    starts=[bisect.bisect_left(clock,c['at']) for c in cuts]+[total]
    groups=[]
    for i,e in enumerate(cuts):
        if groups and (starts[i] not in ids or starts[i+1]-starts[i]<3):
            groups[-1].append(i)
        else:groups.append([i])
    data=book.read(out/'index.json')
    signature=book.key(dict(engine=book.code_id(),master=master,cuts=cuts,clock=clock,
        font=mc.sha256(Path(cfg['font'])),filters=cfg['chains'],arc=cfg.get('_arc'),
        media={k:v['digest'] for role in ('takes','screens') for k,v in data[role].items()},
        ff=sp.check_output(['ffmpeg','-version']).decode(errors='replace').splitlines()[0],cv=cv2.__version__))
    folder=out/'parts16'/signature
    folder.mkdir(parents=True,exist_ok=True)
    for stale in folder.glob('*.mp4'):
        if len(stale.stem)==32 and all(c in '0123456789abcdef' for c in stale.stem):
            try:stale.unlink()
            except OSError:pass
    keep=set(clock)
    def encode(ix):
        start=time.monotonic()
        g=groups[ix];lo=starts[g[0]];hi=starts[g[-1]+1]
        dest=folder/f'{ix}.mp4'
        decode_stats=[]
        hit=book.valid(dest)
        if not hit:
            work=folder/(uuid.uuid4().hex+'.mp4')
            flags=splice15.flags([x-lo for x in ids if lo<=x<hi])
            cmd=['ffmpeg','-nostdin','-v','error','-f','rawvideo','-pix_fmt','bgr24','-s','1080x1920','-r','30','-i','-',*master,*flags,'-an',work]
            p=sp.Popen(cmd,stdin=sp.PIPE)
            count=0
            try:
                with ThreadPoolExecutor(1) as pool,ThreadPoolExecutor(1) as decoder:
                    local=dict(cfg,_pool=pool,_decode_stats=decode_stats,_decode_pool=decoder)
                    for j in g:
                        e=cuts[j];n=0
                        for im in te.compose(e,local):
                            if e['at']+n in keep:
                                p.stdin.write(im);count+=1
                            n+=1
                        if n!=e['n']:raise ValueError('口播不完整')
                        if j==len(cuts)-1 and mapping:
                            for _ in range(cfg['_arc'][-1].get('hold_frames',0)):
                                p.stdin.write(im);count+=1
                p.stdin.close()
                if p.wait() or count!=hi-lo:raise ValueError('分片编码或时钟错误')
            finally:
                if p.poll() is None:p.kill();p.wait()
            frames=int(sp.check_output(['ffprobe','-v','error','-select_streams','v:0','-show_entries','stream=nb_frames','-of','csv=p=0',work]))
            if frames!=count:raise ValueError('分片缺帧')
            work.replace(dest)
            book.seal(dest)
        return dict(index=ix,decode=decode_stats,start=lo,end=hi,hit=hit,seconds=round(time.monotonic()-start,3))
    with ThreadPoolExecutor(lanes()) as pool:
        jobs={i:pool.submit(encode,i) for i in sorted(range(len(groups)),key=lambda i:-sum(cuts[j]['n'] for j in groups[i]))}
        rows=[jobs[i].result() for i in range(len(groups))]
    manifest=folder/'concat.txt'
    manifest.write_text(''.join("file '%d.mp4'\nduration %.9f\n"%(r['index'],(r['end']-r['start'])/30) for r in rows),'ascii')
    sp.run(['ffmpeg','-nostdin','-v','error','-y','-f','concat','-safe','1','-i',manifest,'-f','f32le','-ar','48000','-ac','1','-i',out/'sound.raw','-map','0:v','-map','1:a','-c:v','copy','-c:a','aac','-b:a','192k','-movie_timescale','48000','-movflags','+faststart',tmp],check=True)
    pts=sp.check_output(['ffprobe','-v','error','-select_streams','v:0','-show_entries','packet=pts_time','-of','csv=p=0',tmp])
    stamps=sorted(float(x.split(b',')[0]) for x in pts.splitlines() if x)
    if len(stamps)!=total or any(abs(t-i/30)>.0001 for i,t in enumerate(stamps)):raise ValueError('拼接时钟不连续')
    return dict(lanes=lanes(),parts=rows,reused=sum(r['end']-r['start'] for r in rows if r['hit']))
