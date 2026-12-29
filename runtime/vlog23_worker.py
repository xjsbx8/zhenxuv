"""Offline visual evidence, proof and single approved export."""
import sys,time,traceback,subprocess as sp
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
import render_book as book
from vlog23 import checked,fingerprints,BRIEF,EXAMPLE,RULES

def windows(length,count):
    width=min(5.6,length/max(1,min(3,int(length/2.7))))
    count=min(count,max(1,int(length/width+.001)))
    for j in range(count):
        a=(length-width)*j/max(1,count-1)
        yield a,a+width

def observe(root,req):
    import cv2 as cv,numpy as np,media_color as mc
    import vlog23_transfer as transfer
    files=req['provided'];cards={};images=[];skipped=[]
    study=req.get('study_only',False)
    w,h=(320,224) if study else (126,224)
    scale=(f'scale={w}:{h}:flags=area:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2'
           if study else 'scale=126:224:flags=area')
    def collect(item):
        k,src=item
        m=mc.probe(Path(src))
        fps=float(Fraction(m['stream'].get('avg_frame_rate') or '0'))
        if (not m['h'] or (not study and (abs(m['w']/m['h']-9/16)>.004 or fps<23)) or m['duration']<1.6 or
            mc.determine(m['stream'])['route']!='passthrough'):return []
        spans=[]
        for lo,hi in windows(m['duration'],min(12,96//len(files))):
            # Sparse samples from the named file only. No sibling proxies or history.
            step=(hi-lo)/3
            raw=sp.check_output(['ffmpeg','-nostdin','-v','error','-threads','2','-ss',str(lo),
                '-protocol_whitelist','file','-format_whitelist','mov','-i',src,'-map','0:v:0','-an',
                '-filter_threads','1','-vf',f'fps={1/step},{scale}','-frames:v','3','-pix_fmt','bgr24','-f','rawvideo','-'],timeout=90)
            if len(raw)!=3*w*h*3:continue
            a=np.frombuffer(raw,np.uint8).reshape(3,h,w,3)
            g=[cv.cvtColor(v,cv.COLOR_BGR2GRAY) for v in a]
            if min(f.std() for f in g)<9:continue
            energy=min(1,float(np.mean([cv.absdiff(u,v).mean()for u,v in zip(g,g[1:])]))/62)
            focus=float(np.median([cv.Laplacian(f,cv.CV_32F).var()for f in g]))
            quality=.55*min(1,focus/620)+.45*min(1,float(g[1].std())/60)
            def noise(y):
                z=np.stack([v[y:y+36]for v in g])
                return z.mean()+z.std()*.65
            cy=.24 if noise(36)+12<noise(146) else .735
            signature=cv.resize(a[1],(5,7),interpolation=cv.INTER_AREA).ravel().tolist()
            spans.append((dict(take=k,start=lo,end=hi,fps=fps,energy=energy,quality=quality,cy=cy,
                               signature=signature),np.hstack(a)))
        return spans
    strips=[]
    with ThreadPoolExecutor(2) as pool:
        for k,spans in enumerate(pool.map(collect,enumerate(files))):
            if not spans:skipped.append(k+1)
            for card,pic in spans:
                key='C%03d'%(len(cards)+1)
                cards[key]=card
                bar=np.full((26,pic.shape[1],3),21,np.uint8)
                cv.putText(bar,f"{key}    V{k+1:02}    {card['start']:.1f} - {card['end']:.1f}s",
                           (6,18),cv.FONT_HERSHEY_SIMPLEX,.52,(219,236,243),1,cv.LINE_AA)
                strips.append(np.vstack((bar,pic)))

    group=6 if study else 15
    for j in range(0,len(strips),group):
        grid=strips[j:j+group]
        columns=1 if study else 3
        while len(grid)%columns:grid.append(np.zeros_like(grid[0]))
        sheet=np.vstack([np.hstack(grid[n:n+columns])for n in range(0,len(grid),columns)])
        name=f'board{j//group}.jpg';images.append(name)
        (root/name).write_bytes(cv.imencode('.jpg',sheet,[1,87])[1].tobytes())
        book.seal(root/name)
    book.store(root/'index.json',dict(cards=cards))
    if len(cards)<3:
        return dict(status='insufficient',images=images,candidates=len(cards),skipped=skipped,
            next='可读画面不足三段。请用户补充 SDR 竖拍原片并重新 observe，或先通过 ask 申请查找授权。禁止自行搜索。')
    return dict(status='observed',topic=req['topic'],images=images,skipped=skipped,candidates=len(cards),
        scope='仅指定文件及本次已批准补充',skill_data_only=req['excerpts'],guide=BRIEF,
        next=transfer.GUIDE,discover_format=transfer.FORMAT,study_only=study)

def work(root,step):
    import cv2 as cv
    cv.setNumThreads(2)
    req=checked(root/'request.json')
    if req['stamps']!=fingerprints(req['provided']):raise ValueError('文件变化，请重新观察')
    if step=='observe':return observe(root,req)
    if req.get('study_only'):raise ValueError('仅允许观察')
    import vlog23_render as renderer
    if step=='compose':
        import vlog23_plan,vlog23_semantics
        cards=checked(root/'index.json')['cards']
        for i in range((len(cards)+14)//15):
            if not book.valid(root/f'board{i}.jpg'):raise ValueError('观察图已变化')
        brief=checked(root/'brief.json')
        ranking=vlog23_semantics.rank(root,cards,brief,req.get('dialogue'))
        plan=vlog23_plan.compose(req,cards,brief)
        plan['ranking']=ranking
        book.store(root/'plan.json',plan)
        renderer.run(plan,root,True)
        book.seal(root/'proof.jpg')
        return dict(status='proof',revision=book.key(plan),images=['proof.jpg'],seconds=plan['frames']/30,
            intent=plan['intent'],transfer=plan.get('transfer'),story=plan.get('story'),connection=plan.get('connection'),ranking=ranking,callback=plan['callback'],shots=plan['shots'],captions=plan['captions'],
            next='每组三张从左到右前中后，核对实际画面、字幕、隐私和情绪。逐个确认细节仍在镜内，首尾是同一类物件且含义改变。结尾若只是复述，优先留白。需调整则重新 compose。获准后 phase=render，传 job、原 skill_path、approved=true 和 args_json 中的 revision。')
    plan=checked(root/'plan.json')
    if plan['provided']!=req['provided']:raise ValueError('素材范围变化')
    if step!='render' or not book.valid(root/'proof.jpg'):raise ValueError('预审无效')
    renderer.run(plan,root)
    book.seal(root/'overview.jpg')
    qa=checked(root/'review.json')
    if not qa['qa']['passed']:raise ValueError('编码回读失败')
    return dict(status='done',video=str(root/'vlog.mp4'),review=qa,images=['overview.jpg'],sfx=False,
                next='交付时注明无现场声，器乐配乐，无附加音效，运动和隐私仍需看图。以后有真实反馈可用 phase=feedback 核对，禁止自动写入。')

if __name__=='__main__':
    folder=Path(sys.argv[1]);op=sys.argv[2]
    start=time.monotonic()
    try:
        data=work(folder,op)
    except Exception as exc:
        traceback.print_exc()
        data=dict(status='revise' if op=='compose' else 'failed',reason=str(exc)[:300])
    book.store(folder/'state.json',dict(data,job=folder.name,step=op,elapsed=round(time.monotonic()-start,2)))
