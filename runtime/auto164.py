"""Cross-source evidence retrieval and preflight, plus a decoded output pass."""
from pathlib import Path
import sys,re,subprocess as sp,tempfile,json,bisect
from concurrent.futures import ThreadPoolExecutor
import render_book as book,splice15 as sc,review163
def vision():
    global cv,np
    import cv2 as cv,numpy as np
    cv.setNumThreads(2)

# Intent groups are generic. A hit needs specific words as well as an operation.
GROUPS=('查找 搜索 检索 查一下 找到 查询 搜一下 搜一搜', '点击 选择 打开 进入 启动', '设置 选项 偏好 配置', '导出 下载 保存 存储', '录制 录屏 录像 记录 回放', '结果 完成 成功 已经 成品', '发送 提交 发布 分享', '拖入 导入 添加 上传', '提取 识别 分析 总结', '切换 更换 切到', '对比 比较 前后', '登录 登陆 注册')
def clean(t):
    return re.sub(r'[^a-z0-9一-鿿]','',t.lower())
def intents(t):
    t=clean(t)
    return {i for i,row in enumerate(GROUPS) if any(w in t for w in row.split())}
def grams(t):
    t=clean(t)
    return {t[i:i+2] for i in range(len(t)-1)}-set('这个 就是 然后 一个 可以 这里 我们 你的 直接 一下 时候'.split())
def match(text,evidence):
    keys=grams(text)&grams(evidence)
    acts=intents(text)&intents(evidence)
    return min(1.,.21*len(keys)+.18*len(acts)),sorted(keys)
def risk(t):
    return bool(re.search(r'(?<!\d)1[3-9]\d{9}(?!\d)|[\w.+-]+@[\w.-]+\.[a-z]{2,}|(?:微信号|抖音号|手机号码)[:：]?\w{4,}',re.sub(r'\s+','',t),re.I))
def waiting(t):
    return bool(re.search('加载中|正在加载|请稍候|正在连接|正在缓冲|loading\\.\\.',t,re.I))
def features(im):
    g=cv.cvtColor(cv.resize(im,(128,72),interpolation=cv.INTER_AREA),cv.COLOR_BGR2GRAY)
    return dict(detail=round(float(g.std()),2),edge=round(float(np.mean(cv.Canny(g,40,90)>0)),4))
def ocr(tiles):
    if not tiles:return []
    with tempfile.TemporaryDirectory() as tmp:
        for i,im in enumerate(tiles,1):
            w=min(1440,im.shape[1])
            im=cv.resize(im,(w,round(im.shape[0]*w/im.shape[1])),interpolation=cv.INTER_AREA)
            (Path(tmp)/('%06d.jpg'%i)).write_bytes(cv.imencode('.jpg',im,[1,90])[1])
        result=[[] for _ in tiles]
        import host
        lines=sp.check_output([host.ocr_helper()],cwd=tmp,timeout=180).decode('utf-8-sig').splitlines()
        for line in lines:
            row=json.loads(line)
            result[row['i']-1].append(row)
        return result

def survey(path,info):
    cap=cv.VideoCapture(str(path))
    try:
        times=[w['t'] for w in info['windows']]
        picks=sorted(set(np.linspace(0,len(times)-1,min(15,len(times)),dtype=int)))
        tiles=[]
        for i in picks:
            cap.set(cv.CAP_PROP_POS_MSEC,1000*times[i])
            ok,im=cap.read()
            if not ok:raise ValueError('录屏取证失败')
            tiles.append(cv.resize(im,(min(1440,im.shape[1]),round(im.shape[0]*min(1440,im.shape[1])/im.shape[1]))))
        return [dict(i=int(i)+1,t=times[i],rows=rows,**features(im)) for i,im,rows in zip(picks,tiles,ocr(tiles))]
    finally:cap.release()

def extract(files,data):
    vision()
    with ThreadPoolExecutor(2) as pool:
        jobs={k:pool.submit(survey,p,data['screens'][k]) for k,p in files.items()}
        return {k:f.result() for k,f in jobs.items()}

def failed(t):
    return bool(re.search(r'没有找到|未找到|暂无结果|搜索到0条|搜索到o条|未成功|失败|出错|noresults',clean(t)))
def affirmative(t):
    return bool(re.search('找到|查到|搜到|成功|完成|已保存|有结果',t)) and not failed(t)
def roles(t):
    t=clean(t)
    out=set()
    if re.search('什么时候|几点|时间戳|时间列|timestamp|时间记录',t):out.add('time')
    if re.search('查找|搜索|检索|关键词|关键字|查询',t):out.add('search')
    if re.search('回溯|回看|回放|历史记录|记录下来|回顾',t):out.add('history')
    if re.search('消息|聊天|对话',t):out.add('message')
    if re.search('上传|导入|拖入|添加文件',t):out.add('import')
    if re.search('下载|保存|导出',t):out.add('export')
    return out
def candidates(text,bank,index):
    ranked=[]
    for k,items in bank.items():
        meta=index['screens'][k]
        for item in items:
            rows=item['rows']
            raw=' '.join(r['text'] for r in rows)
            if risk(raw) or waiting(raw) or item['detail']<5 or (failed(raw) and not failed(text)):continue
            for r in rows:
                score,keys=match(text,r['text'])
                shared=roles(text)&roles(r['text'])
                if shared and not failed(r['text']):
                    score=min(1.,score+.29)
                    keys=sorted(set(keys)|{'@'+k for k in shared})
                if not keys:continue
                w,h=meta['w'],meta['h']
                W=min(w,max(480,int((r['w']+.10)*w)))
                H=min(h,max(175,int(W*.365)))
                x=max(0,min(w-W,int((r['x']+r['w']/2)*w-W/2)))
                y=max(0,min(h-H,int((r['y']+r['h']/2)*h-H/2)))
                ranked.append(dict(score=round(score,3),source=k,t=item['t'],rect=[x,y,W,H],keys=keys))
    return sorted(ranked,key=lambda x:-x['score'])

def crop(files,v):
    x,y,w,h=v['rect']
    a,b=v['sample']
    cap=cv.VideoCapture(str(files[v['source']]))
    try:
        out=[]
        for k in (.15,.5,.85):
            cap.set(cv.CAP_PROP_POS_MSEC,1000*(a+(b-a)*k))
            ok,im=cap.read()
            if not ok:raise ValueError('候选录屏缺帧')
            out.append(im[y:y+h,x:x+w].copy())
        return out
    finally:cap.release()
def diagnose(utterance,tiles,rows):
    strings=[' '.join(r['text'] for r in block) for block in rows]
    if any(risk(t) for t in strings):return 'private'
    if any(waiting(t) for t in strings):return 'waiting'
    if any(features(im)['detail']<4 for im in tiles):return 'empty'
    if affirmative(utterance) and any(failed(s) for s in (strings[1:] or strings)):return 'conflict'
    return ''
def preflight(plan,index,files,bank,protected=False):
    rows=[];all_views=[(c,v) for c in plan['shots'] for v in c['views']]
    with ThreadPoolExecutor(2) as pool:
        samples=list(pool.map(lambda cv:crop(files,cv[1]),all_views))
    words=ocr([tile for group in samples for tile in group])
    last=None
    for i,(c,v) in enumerate(all_views):
        text=review163.words(c,v)
        blocks=words[3*i:3*i+3]
        original=copy_view(v)
        problem=diagnose(text,samples[i],blocks)
        score,keys=match(text,' '.join(r['text'] for block in blocks for r in block))
        ranked=[] if v.get('history168') else candidates(text,bank,index)
        best=ranked[0] if ranked else None
        action='keep'
        if last is not None and score<.2 and review163.sim(last,review163.feature(samples[i][1]))>.985:
            problem=problem or 'duplicate'
        last=review163.feature(samples[i][1])
        # Do not treat a silent image as a contradiction. Only a better, distinctive text match can displace a weak one.
        if not problem and best and score==0 and any(grams(s['text']) for block in blocks for s in block) and not (roles(text)&roles(' '.join(s['text'] for block in blocks for s in block))) and best['score']>=.83 and len(keys)==0 and any(blocks) and intents(text):
            problem='semantic_gap'
        if problem and v.get('history168'):raise ValueError('历史证据画面未通过 '+problem)
        if problem and v.get('action166'):raise ValueError('操作链复核异常，请核对录屏 '+problem)
        if problem:
            if protected or v.get('mode','card')!='card':
                raise ValueError(f'第{i+1}个示范需核查 {problem}，保留受保护画面，暂停导出')
            action='speaker'
            for alt in ranked[:8]:
                if alt['score']<max(.59,score+.18 if problem in ('semantic_gap','duplicate') else 0) or len(alt['keys'])<2:break
                if any(q['source']!=alt['source'] and q['score']>=alt['score']-.08 for q in ranked):break
                option=dict(source=alt['source'],sample=[alt['t'],alt['t']],rect=alt['rect'],span=v['span'],cut=v['cut'],seen='实帧复核 '+' '.join(alt['keys']))
                frames=crop(files,option)
                lines=ocr(frames[:1])
                window=' '.join(r['text'] for r in lines[0])
                support=match(text,window)[0]+.29*bool(roles(text)&roles(window))
                if diagnose(text,frames,lines) or support<.55 or (failed(window) and not failed(text)):continue
                if affirmative(text) and problem=='conflict' and not re.search(r'成功|已完成|已保存|找到|搜索到[1-9]|\d{1,2}:\d{2}',window.replace(' ','')):continue
                v.clear();v.update(option);action='replace';break
            if action=='speaker':c['views'].remove(v)
        rows.append(dict(id=i+1,utterance=text,original=original,issue=problem,action=action,selected=copy_view(v) if action!='speaker' else None,keys=keys,other=next((item for item in ranked if item['source']!=original['source']),None)))
    return rows

def copy_view(v):return {k:v[k] for k in ('source','rect','sample','span')}
def audit(root,report,files):
    vision()
    clock=sc.mapping(report)
    caps,views=sc.ranges(report['cuts'],clock)
    video=root/'口播精剪.mp4'
    cap=cv.VideoCapture(str(video))
    still=0;prev=None;count=0;bad=[];summary=[];probes={};regions=[];warnings=[]
    try:
        for j,(l,r,v) in enumerate(views):
            if r<=l:continue
            if v.get('mode','card')!='card':
                warnings.append(dict(at=l,check='non_card'));continue
            expected=[review163.feature(t) for t in crop(files,v)]
            entry=dict(view=j+1,interval=[l,r],similarity=[])
            summary.append(entry)
            for i in {l+round(f*(r-l-1)) for f in (.22,.5,.78)}:probes[i]=(entry,expected,v)
        while True:
            ok,im=cap.read()
            if not ok:break
            g=cv.resize(im,(96,160),interpolation=cv.INTER_AREA)
            if g.std()<3:bad.append(count)
            if prev is not None and cv.absdiff(g,prev).mean()<.32:still+=1
            else:still=0
            if still==45:warnings.append(dict(at=count-45,check='freeze'))
            prev=g
            if count in probes:
                entry,refs,v=probes[count]
                w,h=v['rect'][2:];s=min(954/w,(494 if v.get('action166') else 348)/h);w,h=round(w*s),round(h*s)
                x=(1080-w)//2;y=1342-h
                tile=im[y:y+h,x:x+w]
                entry['similarity'].append(round(max(review163.sim(review163.feature(tile),ref) for ref in refs),3))
                regions.append((count,tile.copy()))
            count+=1
    finally:cap.release()
    for row in summary:
        if max(row['similarity'],default=0)<.36:warnings.append(dict(at=row['interval'][0],check='visual_mismatch'))
    for (i,_),lines in zip(regions,ocr([im for i,im in regions])):
        raw=' '.join(x['text'] for x in lines)
        if risk(raw) or waiting(raw):bad.append(i)
        spoken=''.join(c[1] for a,b,c in caps if a<=i<b)
        if affirmative(spoken) and failed(raw):bad.append(i)
    for l,r,c in caps:
        if len(c[1])>18 or '\n' in c[1] or r<=l:bad.append(l)
        elif r-l<12:warnings.append(dict(at=l,check='short_caption'))
    streams=json.loads(sp.check_output(['ffprobe','-v','error','-show_entries','stream=duration','-of','json',video]))['streams']
    if len(streams)!=2 or any(abs(float(s['duration'])-count/30)>.034 for s in streams) or count!=len(clock):raise ValueError('全片时钟不一致')
    return dict(frames=count,lines=len(caps),inserts=len(views),probes=len(regions),cards=summary,blocked=bad,warnings=warnings)

def run(root,action,**params):
    import live_media as lm
    book.store(root/'qa-input.json',dict(action=action,**params))
    r=sp.run([lm.ai_python(),'-B',Path(__file__).resolve(),root],capture_output=True,timeout=600)
    if r.returncode:raise ValueError(r.stderr.decode('utf8','replace')[-500:])
    return review163.checked(root,action+'164.json')

if __name__=='__main__':
    root=Path(sys.argv[1]);q=review163.checked(root,'qa-input.json')
    files=q['files'];action=q['action']
    if action=='prepare':
        index=review163.checked(root,'index.json')

        import action166
        actions=action166.bind(q['plan'],index,q['protected'])
        import history168
        actions.extend(history168.bind(q['plan'],index,files,q['protected']))
        vision()
        need_search=any(not v.get('history168') for shot in q['plan']['shots'] for v in shot['views'])
        bank=extract(files,index) if need_search else {}
        rows=preflight(q['plan'],index,files,bank,q['protected'])
        result=dict(actions=actions,plan=q['plan'],decisions=rows,windows=sum(map(len,bank.values())))
    else:result=audit(root,review163.checked(root,'report.json'),files)
    book.store(root/(action+'164.json'),result)



