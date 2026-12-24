"""Rebase explicit, local screen corrections. Never use an old ordinal on a new timeline."""
from pathlib import Path
import copy,difflib,sys,subprocess as sp
import render_book as book,splice15 as sc

def checked(folder,name):
    path=folder/name
    if not book.valid(path):raise ValueError('返修证据缺失或被修改 '+name)
    return book.read(path)

def history(base,job,skill):
    import flash
    child=base/flash.clean_id(job)
    req=checked(child,'request.json')
    p=req['params']
    if req['skill']!=skill or p['action']!='patch' or p.get('approved') is not True or not p['patch'].get('views'):
        raise ValueError('需要同一 Skill 下已经确认的换画任务')
    parent=base/flash.clean_id(p['job'])
    first=checked(parent,'result.json')
    last=checked(child,'result.json')
    if (first['project']!=last['project'] or last['status']!='review' or
        req['inputs']!=[book.mc.sha256(parent/'result.json')]):raise ValueError('旧返修链不一致')
    before=checked(parent,'report.json')
    after=checked(child,'report.json')
    index=checked(parent,'index.json')
    if checked(child,'index.json')!=index:raise ValueError('旧素材索引不一致')
    expected=copy.deepcopy(before)
    sc.apply(expected,sc.mapping(before),index,p['patch'])
    if expected['cuts']!=after['cuts']:raise ValueError('旧修改结果与请求不一致')
    original=sc.ranges(before['cuts'],sc.mapping(before))[1]
    updated=sc.ranges(after['cuts'],sc.mapping(after))[1]
    rules=[]
    for key in p['patch']['views']:
        old=original[int(key)-1][2]
        new=updated[int(key)-1][2]
        shot=next(c for c in before['cuts'] if any(v is old for v in c['views']))
        if old.get('mode','card')!='card':raise ValueError('当前自动迁移仅支持画中画')
        rules.append(dict(previous=int(key),old=old,new=new,words=words(shot,old),
            take=index['takes'][shot['take']]['digest'],
            digests={v['source']:index['screens'][v['source']]['digest'] for v in (old,new)}))
    return rules

def words(shot,v):
    lo,hi=v['span']
    caps=shot['captions']
    return ''.join(s for (t,s),end in zip(caps,[c[0] for c in caps[1:]]+[shot['span'][1]]) if end>lo and t<hi)

def frames(path,sample,rect):
    import cv2 as cv,numpy as np
    x,y,w,h=rect
    a,b=sample
    if not all(type(z)==int and z>=0 for z in rect) or min(w,h)<60 or not 0<=a<=b:raise ValueError('无效画面范围')
    cap=cv.VideoCapture(str(path))
    try:
        result=[]
        for f in (.21,.5,.79):
            cap.set(cv.CAP_PROP_POS_MSEC,1000*(a+(b-a)*f))
            ok,im=cap.read()
            if not ok or x+w>im.shape[1] or y+h>im.shape[0]:raise ValueError('无法核对录屏范围')
            result.append(feature(im[y:y+h,x:x+w]))
        return result
    finally:cap.release()

def feature(im):
    import cv2 as cv
    return cv.cvtColor(cv.resize(im,(192,80),interpolation=cv.INTER_AREA),cv.COLOR_BGR2GRAY).astype('f')

def sim(a,b):
    import cv2 as cv
    if min(a.std(),b.std())<3:return 0.
    return max(0.,float(cv.matchTemplate(a,b,cv.TM_CCOEFF_NORMED)[0,0]))

def score(left,right):
    return sorted(max(sim(x,y) for y in right) for x in left)[1]

def bind(rules,plan,index,files):
    import cv2 as cv
    cv.setNumThreads(1)
    from concurrent.futures import ThreadPoolExecutor
    lookup={}
    for k,v in index['screens'].items():lookup.setdefault(v['digest'],[]).append(k)
    candidates=[(c,v) for c in plan['shots'] for v in c['views']]
    cache={}
    def grab(v):
        key=(v['source'],*v['sample'],*v['rect'])
        if key not in cache:cache[key]=frames(files[v['source']],v['sample'],v['rect'])
        return cache[key]
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(grab,[v for c,v in candidates if v.get('mode','card')=='card']))
    resolved=[];used=set()
    for rule in rules:
        old,new=copy.deepcopy((rule['old'],rule['new']))
        for v in (old,new):
            ids=lookup.get(rule['digests'][v['source']],[])
            if len(ids)!=1:raise ValueError('原录屏缺失或有重复，需复核')
            v['source']=ids[0]
        left,right=grab(old),grab(new)
        if score(left,right)>.94:raise ValueError('修正前后画面过于相似，需复核')
        ranks=[]
        for j,(c,v) in enumerate(candidates,1):
            if v.get('mode','card')!='card':continue
            pics=grab(v)
            raw,fixed=score(left,pics),score(right,pics)
            anchor=old if raw>=fixed else new
            same=anchor['source']==v['source']
            phrase=difflib.SequenceMatcher(None,rule['words'],words(c,v),autojunk=False).ratio()
            voice=index['takes'][c['take']]['digest']==rule['take']
            near=same and abs(sum(v['sample'])-sum(anchor['sample']))<1.6
            merit=.60*max(raw,fixed)+.22*phrase+.08*voice+.10*near
            ranks.append(dict(current=j,visual=round(raw,4),corrected=round(fixed,4),speech=round(phrase,4),
                score=round(merit,4),same_source=same,words=words(c,v)))
        ranks.sort(key=lambda x:-x['score'])
        if not ranks or ranks[0]['score']<.77 or ranks[0]['speech']<.43 or not ranks[0]['same_source'] or max(ranks[0]['visual'],ranks[0]['corrected'])<.70 or (len(ranks)>1 and ranks[0]['score']-ranks[1]['score']<.085):
            raise ValueError('旧目标已删除或候选不唯一，停止套用。'+str(ranks[:2]))
        top=ranks[0];j=top['current']
        if j in used:raise ValueError('多条修改指向同一画面')
        used.add(j)
        c,v=candidates[j-1]
        done=top['corrected']>top['visual']
        if not done:
            span=v['span']
            v.clear();v.update(new,span=span)
        resolved.append(dict(previous=rule['previous'],**top,action='unchanged' if done else 'replaced',
            rejected=old,expected=copy.deepcopy(v),take=c['take'],runner_up=ranks[1:2]))
    return resolved

def audit(root,report,links,files):
    import cv2 as cv,numpy as np
    cv.setNumThreads(1)
    clock=sc.mapping(report)
    visible=sc.ranges(report['cuts'],clock)[1]
    cap=cv.VideoCapture(str(root/'口播精剪.mp4'))
    results=[];images=[]
    try:
        for link in links:
            expected=link['expected'];old=link['rejected']
            matches=[(l,r,v) for l,r,v in visible if v==expected and any(c['take']==link['take'] and any(u is v for u in c['views']) for c in report['cuts'])]
            if len(matches)!=1:raise ValueError('修改目标已变化或已移除，需重新确认')
            l,r,v=matches[0]
            a=frames(files[old['source']],old['sample'],old['rect'])
            b=frames(files[v['source']],v['sample'],v['rect'])
            w,h=v['rect'][2:]
            k=min(954/w,(494 if v.get('action166') else 348)/h);w,h=round(w*k),round(h*k)
            x,y=(1080-w)//2,1342-h
            scores=[]
            cap.set(cv.CAP_PROP_POS_FRAMES,l)
            samples={l+round((r-l-1)*f) for f in (.21,.5,.79)}
            for i in range(l,r):
                ok,im=cap.read()
                if not ok:raise ValueError('目标区间缺帧')
                tile=im[y:y+h,x:x+w]
                f=feature(tile)
                scores.append([round(max(sim(f,z) for z in ref),4) for ref in (a,b)])
                if i in samples:images.append(cv.resize(tile,(384,160),interpolation=cv.INTER_AREA))
            good=sum(fixed>.48 and fixed>raw+.12 for raw,fixed in scores)
            bad=[i+l for i,(raw,fixed) in enumerate(scores) if raw>.74 and raw>fixed+.08]
            results.append(dict(previous=link['previous'],current=link['current'],interval=[l,r],checked=r-l,
                confirmed=good,old_visible=bad,passed=not bad and good>=.35*(r-l)))
        if images:(root/'proof163.jpg').write_bytes(cv.imencode('.jpg',np.vstack(images))[1])
        book.store(root/'audit163.json',dict(results=results))
        if not all(row['passed'] for row in results):raise ValueError('旧画面仍可见或替换证据不足，需核对 audit163.json')
    finally:cap.release()
    return results

def invoke(root,action,**data):
    import live_media as lm
    book.store(root/'review-input.json',dict(action=action,**data))
    r=sp.run([lm.ai_python(),'-B',Path(__file__).resolve(),root],capture_output=True,timeout=240)
    if r.returncode:raise ValueError(r.stderr.decode('utf8','replace')[-440:])
    return checked(root,'links163.json' if action=='bind' else 'audit163.json')

if __name__=='__main__':
    root=Path(sys.argv[1]);q=checked(root,'review-input.json')
    if q['action']=='bind':
        plan=q['plan']
        links=bind(q['rules'],plan,checked(root,'index.json'),q['files'])
        book.store(root/'links163.json',dict(plan=plan,links=links))
    else:audit(root,checked(root,'report.json'),q['links'],q['files'])
