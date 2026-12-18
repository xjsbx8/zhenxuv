"""Variant working copies. Only inputs verified by the project are decoded."""
from pathlib import Path
import json,secrets,concurrent.futures
import live_media as lm,media_color as mc

def samples(p,refs):
    root=p.folder/'Variants'/'Media'
    root.mkdir(parents=True,exist_ok=True)
    def trans(ref):
        m=p.pool[ref]
        if not m['w'] or m['color']['state'] not in ('ready','confirmed'):raise ValueError(ref+' 需要色彩已确认的视频源')
        src=lm.verified(m)
        if mc.sha256(src)!=m['sha256']:raise ValueError(ref+' 原片变化')
        width=min(m['w'],1080 if m['h']>=m['w'] else 1920)
        height=2*round(width*m['h']/m['w']/2)
        n=round(m['duration']*30)
        dest=root/(lm.digest(['variants-1',m['media_key'],width,height])+'.mov')
        stamp=dest.with_suffix('.json')
        if dest.exists() and stamp.exists() and json.loads(stamp.read_text('utf8'))['sha']==mc.sha256(dest):
            return ref,dest
        tmp=dest.with_name(secrets.token_hex(8)+'.mov')
        # One high quality mezzanine across plans. Scale in source space, retain 10 bit before tone mapping.
        vf=mc.CFR+f',scale={width}:{height}:flags=lanczos,setsar=1,'+mc.video_chain(m)+f',tpad=stop_mode=clone:stop=3,trim=end_frame={n}'
        args=[*lm.RESTRICT,'-threads',4,'-i',src,'-filter_threads',3,'-map','0:'+mc.stream_id(m),'-map_metadata','-1','-map_chapters','-1',
              '-vf',vf,'-c:v','libx264','-threads:v',3,'-crf',14,'-preset','veryfast','-g',30,'-pix_fmt','yuv420p',*mc.OUTPUT]
        if m['audio']:args+=['-map','0:a:0','-af','aresample=48000:async=1:first_pts=0','-ar',48000,'-ac',2,'-c:a','pcm_s16le']
        lm.ff(*args,tmp)
        _,v,_=mc.read_streams(tmp)
        if int(v['nb_frames'])!=n or v['width']!=width or v['height']!=height or v['avg_frame_rate']!='30/1' or any(s.get('rotation') for s in v.get('side_data_list',[])):raise ValueError(ref+' 工作副本校验失败')
        tmp.replace(dest)
        mc.write(stamp,dict(sha=mc.sha256(dest)))
        return ref,dest
    with concurrent.futures.ThreadPoolExecutor(2) as ex:return dict(ex.map(trans,refs))


def checked(p,paths):
    import editorial_guard as g,auto_privacy as ap,render_book
    reports={};exclusions={};safe={}
    for ref,path in paths.items():
        v=mc.probe(path)
        m=dict(v,id=ref,path=str(path),name=path.name,media_key=lm.digest(['observed',path.name]),color=mc.determine(v['stream']),
               mtime=path.stat().st_mtime_ns,size=path.stat().st_size)
        review=path.with_suffix('.guard.json')
        if not render_book.valid(review):
            spec=g.plan(p,m)
            spec.pop('hits')
            render_book.store(review,spec)
        spec=json.loads(review.read_text('utf8'))
        reports[ref]=spec['summary']
        exclusions[ref]=reports[ref]['review']
        if spec['ranges']:
            target=path.with_name(lm.digest([path.name,spec])+'.masked.mov')
            stamp=target.with_suffix('.verified.json')
            if not target.exists() or not stamp.exists() or json.loads(stamp.read_text('utf8'))['sha']!=mc.sha256(target):
                import tempfile
                with tempfile.TemporaryDirectory(dir=path.parent) as t:
                    out=Path(t)/'guard.mov'
                    ap.prepare(m,path,out,spec)
                    out.replace(target)
                    mc.write(stamp,dict(sha=mc.sha256(target)))
            path=target
        safe[ref]=str(path)
    return dict(paths=safe,privacy=reports,excluded=exclusions)
def run(cfg):
    import tempfile,subprocess
    with tempfile.TemporaryDirectory(dir=cfg['folder']) as t:
        inp=Path(t)/'in.json';out=Path(t)/'out.json'
        mc.write(inp,cfg)
        proc=subprocess.run([lm.ai_python(),'-B',Path(__file__).with_name('variant_pixels.py'),inp,out],
            stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=600,
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if proc.returncode:raise ValueError(proc.stderr.decode('utf8','replace')[-660:])
        return json.loads(out.read_text('utf8'))

