"""M22.4 local reference-led travel mode. Same pipeline for frame_variants and offline acceptance."""
import time
START=time.monotonic()
import sys,json
from pathlib import Path
import render_book as book

def execute(args,out):
    start=START if __name__=='__main__' else time.monotonic()
    import cv2 as cv,index224,match224,cut224
    cv.setNumThreads(2)
    ref=args['reference']
    run=out/'index'
    out.mkdir(exist_ok=True,parents=True)
    if run.exists() or (out/'journey.mp4').exists():raise ValueError('请为本次创作选择独立空目录')
    index224.run(args['files'],ref,run)
    t1=time.monotonic()
    info=match224.load(run/'files.json')
    reference=match224.load(run/'reference.json')
    if not 1.72<=reference['aspect']<=1.82:raise ValueError('连续换景当前输出横屏 16:9，请使用横屏参考片')
    guide=cut224.plan(run)
    t2=time.monotonic()
    from master224 import master
    result=master(info,reference,guide,args.get('music'),out)
    t3=time.monotonic()
    result['clock']=dict(index=round(t1-start,3),decision=round(t2-t1,3),render_and_review=round(t3-t2,3),total=round(t3-start,3))
    result['input']=dict(count=len(info),seconds=round(sum(v['duration'] for v in info.values()),2),
        proxy_count=sum(v['file']!=v['proxy'] for v in info.values()),
        orientation_review=[k for k,v in info.items() if v['orientation_review']])
    result['reference']=reference
    result['used']=sorted({v['k'] for v in guide})
    result['review']=str(out/'check.jpg')
    result['scope']='frame_variants.autotravel.reference'
    book.store(out/'report.json',result)
    return result

def command(p,a):
    import live_media as lm,director_access as access,secrets,subprocess as sp,tutorial
    access.require(p)
    if a.get('approved') is not True:raise ValueError('自动合成需获得导出许可')
    if any(k in a for k in ('scenes','lyrics','subjects','bpm','shots','plan_json')):raise ValueError('参考换景模式自动编排，不接收分镜标注')
    names=a.get('fast_paths') or []
    if not 2<=len(names)<=32:raise ValueError('参考换景需要 fast_paths 提供 2–32 条主素材')
    cfg=dict(files=[str(lm.media(v)) for v in names],reference=str(lm.media(a['reference'],{'.mp4','.mov','.mkv'})))
    if a.get('music_path'):cfg['music']=str(lm.media(a['music_path'],{'.mp3','.wav','.m4a','.flac'}))
    dest=p.folder/'Journeys'/secrets.token_hex(10)
    dest.mkdir(parents=True)
    book.store(dest/'inputs.json',cfg)
    r=sp.run([lm.ai_python(),'-B',Path(__file__),dest/'inputs.json',dest],capture_output=True,timeout=1800)
    if r.returncode:raise ValueError(r.stderr.decode('utf8','replace')[-650:])
    result=book.read(dest/'report.json')
    if not book.valid(dest/'report.json') or not book.valid(dest/'journey.mp4'):raise ValueError('导出校验不通过')
    return tutorial.message(result,[(dest/'check.jpg').read_bytes()])

if __name__=='__main__':
    result=execute(json.loads(Path(sys.argv[1]).read_text('utf-8-sig')),Path(sys.argv[2]).resolve())
    print(result['clock'],flush=True)
