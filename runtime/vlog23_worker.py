"""Offline visual evidence, proof and single approved export."""
import sys,time,traceback,subprocess as sp
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
import render_book as book,work254,plan256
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
    import intake254
    stats={}
    def collect(item):
        k,src=item
        try:rows=intake254.frames(root,req,k,windows,stats)
        except (OSError,ValueError,RuntimeError,sp.SubprocessError,ZeroDivisionError) as err:
            stats[k]='读取失败 '+type(err).__name__
            return []
        spans=[]
        for lo,hi,fps,crop,a in rows:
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
            spans.append((dict(take=k,crop=crop,start=lo,end=hi,fps=fps,energy=energy,quality=quality,cy=cy,
                               signature=signature),np.hstack(a)))
        return spans
    strips=[];views={}
    with ThreadPoolExecutor(3) as pool:
        for k,spans in enumerate(pool.map(collect,enumerate(files))):
            book.store(root/'progress254.json',dict(stage='observe',complete=k+1,total=len(files),
                reused=sum(v=='hit' for v in stats.copy().values())))
            if not spans:skipped.append(k+1)
            for card,pic in spans:
                key='C%03d'%(len(cards)+1)
                cards[key]=card
                if req.get('engine27') and not study:views[key]=np.split(pic,3,axis=1)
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
    if fingerprints(files)!=req['stamps']:raise ValueError('抽样期间素材变化，请重新观察')
    metrics=intake254.stats_for(stats,cards,skipped)
    if views:
        import audit27
        metrics['relative_inversion27']=audit27.orientation(views,cards)
    book.store(root/'index.json',dict(cards=cards,metrics254=metrics))
    if len(cards)<3:
        return dict(status='insufficient',metrics254=metrics,images=images,candidates=len(cards),skipped=skipped,
            next='可读画面不足三段。请用户补充 SDR 原片并重新 observe，或先通过 ask 申请查找授权。禁止自行搜索。')
    if not study and work254.direct(req['topic']):
        inv=plan256.inventory(req['topic'],cards)
        if not inv['ready']:
            return dict(status='insufficient',metrics254=metrics,images=images,inventory256=inv,skipped=skipped,
                        next='可用独立画面数量或时长不足，需补充用户指定素材或获准调整文案。不得循环建项。')
        return dict(status='observed',inventory256=inv,metrics254=metrics,images=images,skipped=skipped,
                    candidates=len(cards),skill_data_only=req['excerpts'],**work254.guide(req['topic']))
    if req.get('intent26'):
        import direct26
        return dict(status='observed',metrics254=metrics,topic=req['topic'],images=images,skipped=skipped,
                    candidates=len(cards),**direct26.observe(req,cards))
    return dict(status='observed',metrics254=metrics,topic=req['topic'],images=images,skipped=skipped,candidates=len(cards),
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
    if step in ('compose','script'):
        import vlog23_plan
        cards=checked(root/'index.json')['cards']
        for i in range((len(cards)+14)//15):
            if not book.valid(root/f'board{i}.jpg'):raise ValueError('观察图已变化')
        import vlog245,intake254
        import audit27
        data=checked(root/('script254.json' if step=='script' else 'brief.json'))
        inverted=data.pop('inverted27',[])
        if inverted:
            for note in data.get('observations',[]):
                if note['id'] not in inverted:continue
                for spec in (note.get('motion',{}),note.get('visual',{})):
                    if 'point' in spec:spec['point']=[1-x for x in spec['point']]
        replay=intake254.Replay(audit27.oriented(renderer.read,inverted))
        started=time.perf_counter()
        if step=='script':
            ranking=dict(mode='ordered_script')
            plan=work254.direct_plan(req,cards,data,root,replay)
            motion=plan['motion_review']
        else:
            import vlog23_semantics
            brief=data
            ranking=vlog23_semantics.rank(root,cards,brief,req.get('dialogue'))
            plan=vlog23_plan.compose(req,cards,brief)
            if plan.get('decision263'):
                import potential263
                selected=plan['decision263']['selected']
                if set(selected['evidence'])!={s['id'] for s in plan['shots'] if s['role'] in ('hook','pivot','close')}:
                    raise ValueError('复核后支撑选题的镜头已变，请重新核对并提交 compose')
                if selected.get('resonance264'):
                    import resonance264
                    resonance264.verify_plan(plan,selected['resonance264'])
                selected['opportunities']=potential263.visual(plan,cards,brief)
            if req.get('engine27'):plan['engine27']=req['engine27']
            motion=vlog245.direct(plan,cards,brief,root,replay,req.get('dialogue',{}).get('angle',{}))
        plan['ranking']=ranking
        if req.get('engine27'):
            metrics=checked(root/'index.json').get('metrics254',{})
            audit27.prepare(plan,inverted,metrics.get('relative_inversion27',[]))
        preview=time.perf_counter()
        import choice25,reconsider253
        plan['layout_engine']=choice25.VERSION
        renderer.run(plan,root,True,proxy_read=replay)
        problems=work254.issues(plan)
        book.store(root/'plan.json',plan)
        book.seal(root/'proof.jpg')
        images=['proof.jpg']
        if any('motion' in s for s in plan['shots']):
            book.seal(root/'motion.jpg')
            images.append('motion.jpg')
        if any(s.get('visual') for s in plan['shots']):
            book.seal(root/'visual.jpg')
            images.append('visual.jpg')
        if step=='script':
            return dict(status='proof',audit27=plan.get('audit27'),revision=book.key(plan),images=images,seconds=plan['frames']/30,
                proof253=reconsider253.proof(plan),issues254=problems,alternate254=plan['alternate254'],review258=motion,
                timing254=dict(direction=round(preview-started,2),proof=round(time.perf_counter()-preview,2)),
                proxy_hits=replay.hits,visual_review=plan['visual_review'],
                order=[(s['slot'],s['id']) for s in plan['shots']],
                next='核对画面、主体完整性、字幕和事实。'+('未达要求，沿用原 job 重交 script，禁止绕过预审。' if problems else
                     '确认后 phase=render 传原 job、原附件如有、approved=true 与 args_json 的 revision。'))
        if req.get('intent26'):
            return dict(status='proof',audit27=plan.get('audit27'),revision=book.key(plan),issues254=problems,images=images,
                        seconds=plan['frames']/30,timing254=dict(direction=round(preview-started,2),proof=round(time.perf_counter()-preview,2)),review258=motion,proof253=reconsider253.proof(plan),
                        intent26=req['intent26'],decision263=plan.get('decision263'),visual_review=plan.get('visual_review'),review28=plan.get('review28'),
                        next='核对字幕、真实运动、主体边缘、遮挡、落脚与前后关系。有问题沿用原 job 重交 compose 事实。仅经用户确认才可按 revision 导出。')
        return dict(status='proof',issues254=problems,proxy_hits=replay.hits,proof253=reconsider253.proof(plan),direction=plan.get('direction',{}),visual_review=plan.get('visual_review',[]),design25=plan.get('design25',{}),revision=book.key(plan),images=images,motion_review=motion,seconds=plan['frames']/30,
            intent=plan['intent'],transfer=plan.get('transfer'),story=plan.get('story'),connection=plan.get('connection'),ranking=ranking,callback=plan['callback'],shots=[{k:v for k,v in s.items() if k!='visual'} for s in plan['shots']],captions=plan['captions'],
            next=('先核对 issues254，修订后才能导出。' if problems else '')+'先看 proof253 对应的实际展示段，再核对 visual_review 的 recheck 和 trials253。只按最终采用的手法描述结果。已经否决的尝试不重复，确有新依据时由 Agent 重看原观察图补全主体和安全空景再 compose 一次，不问用户要标注。证据不足就保留原镜。continuation 核对动作退场和下一镜第一帧是否连续。visual.jpg 每行五帧，核对动作和含义是否一致、运镜是否抢戏、文字能否读清。若不合适改该镜 visual.purpose 为 hold，移除 visual.point 后重新 compose。proof.jpg 每组三张从左到右前中后，核对实际画面、字幕、隐私和情绪。若有换景复核图，每行按时间检查主体边缘、接触面、遮挡、身份和背景是否产生误导。有问题改为 hold 并移除 motion 再 compose。逐个确认细节仍在镜内，首尾是同一类物件且含义改变。结尾若只是复述，优先留白。需调整则重新 compose。获准后 phase=render，传 job、原 skill_path、approved=true 和 args_json 中的 revision。')
    plan=checked(root/'plan.json')
    if plan['provided']!=req['provided']:raise ValueError('素材范围变化')
    if plan.get('layout_engine') in ('M25.4','M25.6','M25.8') and work254.issues(plan):raise ValueError('方案未满足本次要求，请重新预审')
    if step!='render' or not book.valid(root/'proof.jpg'):raise ValueError('预审无效')
    if any('motion' in s for s in plan['shots']) and not book.valid(root/'motion.jpg'):
        raise ValueError('连续换景复核图已变更')
    if any(s.get('visual') for s in plan['shots']) and not book.valid(root/'visual.jpg'):
        raise ValueError('视觉编排复核图已变更')
    renderer.run(plan,root)
    book.seal(root/'overview.jpg')
    qa=checked(root/'review.json')
    if not qa['qa']['passed']:raise ValueError('编码回读失败')
    return dict(status='done',video=str(root/'vlog.mp4'),review=qa,images=['overview.jpg'],sfx=False,
                next='交付时注明无现场声，器乐配乐，无附加音效，运动和隐私仍需看图。以后仅在用户提供这条已发布作品的真实反馈时用 phase=feedback 汇总。必须先核对再获明确同意才能 learn，禁止模拟或自动写入。')

if __name__=='__main__':
    folder=Path(sys.argv[1]);op=sys.argv[2]
    start=time.monotonic()
    try:
        data=work(folder,op)
    except Exception as exc:
        traceback.print_exc()
        data=dict(status='revise' if op in ('compose','script') else 'failed',reason=str(exc)[:300])
    seconds=round(time.monotonic()-start,2)
    record=folder/'timing254.json'
    log=book.read(record) if book.valid(record) else {}
    stages=log.get('stages',[])
    finished=time.time()
    stage=dict(step=op,status=data['status'],seconds=seconds,started=finished-seconds,finished=finished)
    if data.get('timing254'):stage.update(data['timing254'])
    if data.get('metrics254'):stage['intake']=data['metrics254']
    if data.get('audit27'):stage['repairs']=len(data['audit27']['repairs'])
    stages.append(stage)
    elapsed=round(sum(v['seconds'] for v in stages),2)
    book.store(record,dict(stages=stages,worker_seconds=elapsed))
    import bridge27
    final=dict(data,job=folder.name,step=op,elapsed=seconds,worker_seconds=elapsed)
    timeline=bridge27.clock(folder,final,finished)
    if timeline:book.store(folder/'timing27.json',timeline)
    book.store(folder/'state.json',final)
