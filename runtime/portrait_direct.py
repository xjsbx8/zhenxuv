"""Reference-conditioned portrait direction. All editorial choices derive from current inputs."""
from pathlib import Path
import colorsys, json, re, subprocess, tempfile
import live_media as lm
import motifs, director_access

def palette(profile,index):
    hues=profile['hues']
    if not hues:return 'paper' if profile['light_share']>.5 else 'ink',None
    hue=hues[0]/360
    warm=next((h/360 for h in hues[1:] if 25<=h<=75),(hue+.5)%1)
    def rgb(h,s,v):return '#'+''.join('%02x'%round(x*255) for x in colorsys.hsv_to_rgb(h,s,v))
    light=profile['light_share']>.54 or (index%3==1 and profile['light_share']>.16)
    if light:return 'paper',[rgb(warm,.22,.996),rgb(warm,.56,.96),rgb(hue,.67,.17),rgb(hue,.9,.56)]
    return 'ink',[rgb(hue,.66,.148),rgb(hue,.84,.39 if index==0 else .56),'#fffef7',rgb(warm,.67,1)]

def title_for(text):
    # Prefer source spans. Preserve negation and avoid clipping an arbitrary number of characters.
    s=re.sub(r'[^\w]','',text)
    q=re.search(r'什么时候|多少[钱个次秒分]?|在哪里|为什么|怎么办|怎么做|几点|多久',s)
    if q:return q[0]+'？'
    s=re.sub(r'^(?:那|我|他|她|你|这款|这个|真正的|其实|今天|给你|就是|原来|终于|来看看|一个|一款|推荐|分享|介绍|给大家)+','',s)
    s=re.sub(r'(?:来啦|来了|神器|工具|真的|一下|这个.*|这条.*|那个.*|了|啊|呀|吧|呢)+$','',s)
    if 2<=len(s)<=7:return s
    m=re.search(r'\d+(?:\.\d+)?(?:分钟|小时|秒|天|元|倍|次|%)',text)
    return m[0] if m and len(m[0])<=8 else ''

def direct(pages,profile,assets):
    """Rank evidence before decoration. One dominant visual per page."""
    candidates=[];rows=[]; choices=[]
    for i,(a,b,t) in enumerate(pages):
        short=title_for(t); words=''.join(row[2] for row in pages[max(0,i-1):i+1])
        q=short.endswith('？')
        conflict=bool(re.search('没(?:有)?|并非|却|别再|无法|失败|错了|从未|否认',t))
        action=bool(re.search('搜|查|找|点开|点击|打开|选择|筛选|输入|回看|定位|显示',words))
        bridge=bool(re.match('然后|比如|接着|后来|所以|那这个|假如|举个',t))
        motif=motifs.choose('auto',t)
        asset=None;kind='person';why='过渡、举例或缺少可靠证据，保留口播表情';score=0
        for item in assets:
            if item['kind']=='photo' and any(k in t for k in item['tags']) and not conflict:
                kind='photo';score=8;asset=item;why='口播实物与本地图片的可见物品标签相符';break
            if item['kind']=='screen' and action and b-a<=item['seconds'] and not conflict:
                time_match=motif=='clock' and 'time' in item['features']
                search_match=bool(re.search('查找|搜索|查询|检索|回看',t)) and 'search' in item['features']
                if time_match or search_match:
                    asset=item;kind='screen';score=10 if time_match else 8
                    why='前后文要求查找，录屏可核对搜索结果与时间列，仅作操作示例';break
        if not asset and short and (not bridge or conflict):
            if i==0 or re.search(r'\d',short):
                kind='headline';score=7;why='提炼开场主题或量化结论，保留原话'
            elif motif!='none' and (conflict or q or action or re.search('解释|过程|原因|步骤|原理|关系|消息',t)):
                kind='diagram';score=6 if conflict or q else 4;why='用概念图解释语义，避免把描述伪装成真实证据'
            elif conflict or q:
                kind='headline';score=5;why='保留否定或疑问的原意'
        if not short and asset and kind=='photo':
            short=next(k for k in asset['tags'] if k in t)
        if b-a<.7 or not short:score=0
        row=dict(page=i+1,start=round(a,4),end=round(b,4),speech=t,kind='person',reason='原声叙述，保留人物')
        rows.append(row)
        if score:candidates.append((score,i,kind,short,why,motif,asset))
    budget=max(1,min(12,round(pages[-1][1]/max(1.3,profile['pace'])*profile['emphasis'])))
    used=set()
    for score,i,kind,short,why,motif,asset in sorted(candidates,key=lambda x:-x[0]):
        if len(choices)>=budget:break
        if asset and asset['file'] in used:continue
        if kind=='diagram' and any(c[2]==kind and motif==c[5] and abs(i-c[1])<=3 for c in choices):continue
        if any(abs(i-c[1])<=1 and (min(score,c[0])<7 or kind==c[2]) for c in choices):continue
        choices.append((score,i,kind,short,why,motif,asset))
        if asset:used.add(asset['file'])
    for j,(_,i,kind,short,why,motif,asset) in enumerate(sorted(choices,key=lambda x:x[1])):
        style,colors=palette(profile,j)
        anchor=pages[i][2]
        norm=lambda x:''.join(k for k in x.casefold() if k.isalnum())
        occ=sum(norm(anchor) in norm(x[2]) for x in pages[:i+1])
        item=dict(text=short,anchor=anchor,occurrence=occ,style=style,colors=colors,
                  graphic=motif if kind=='diagram' else 'none',kind=kind,asset=asset,
                  accent=(re.search('没有|从未|不是|无法|失败',short)[0] if re.search('没有|从未|不是|无法|失败',short) else (short[-1] if short.endswith('？') else '')))
        rows[i].update(kind=kind,reason=why,headline=short,colors=colors,graphic=item['graphic'])
        if asset:rows[i]['asset']=Path(asset['file']).name
        # Preserve separate page records for the host and the local compositor.
        rows[i]['cue']=item
    return dict(profile=profile,headlines=[row.pop('cue') for row in rows if 'cue'in row],decisions=rows,budget=budget)

def prepare(project,a,pages):
    auth=director_access.require(project)
    if a.get('headlines'):raise ValueError('自主视觉编导不接收预设标题或配色')
    if not pages:raise ValueError('请先完成口播转写与精剪')
    reference=lm.media(a['reference'],{'.mov','.mp4','.mkv','.m4v'})
    assets=[];screens=[]
    for spec in a.get('candidates',[]):
        if spec['kind']=='photo':
            f=lm.media(spec['file'],{'.png','.jpg','.jpeg','.webp'})
            tags=[t for t in spec.get('tags',[]) if 2<=len(t)<=7]
            if not tags:tags=re.findall('[一-鿿]{2,7}',f.stem)
            assets.append(dict(kind='photo',file=str(f),tags=tags,stamp=lm.fingerprint(f)))
        else:
            f=lm.media(spec['file'],{'.mov','.mp4','.mkv','.m4v'})
            screens.append(str(f))
        if f==reference:raise ValueError('参考片不能当作内容素材')
    key=lm.digest([auth['session'],[(str(f),lm.fingerprint(f))for f in [reference,*map(Path,screens)]]])
    if getattr(project,'_portrait_style',None) and project._portrait_style[0]==key:
        result=project._portrait_style[1]
    else:
        with tempfile.TemporaryDirectory(dir=project.folder) as tmp:
            src=Path(tmp)/'job.json';output=Path(tmp)/'analysis.json'
            src.write_text(json.dumps(dict(reference=str(reference),screens=screens)),'utf8')
            proc=subprocess.run([str(lm.ai_python()),'-B',str(Path(__file__).with_name('visual_probe.py')),str(src),str(output)],
                 stdin=subprocess.DEVNULL,capture_output=True,timeout=185)
            if proc.returncode:raise ValueError('参考片测量失败 '+proc.stderr.decode('utf8','replace')[-320:])
            result=json.loads(output.read_text('utf8'))
            project._portrait_style=(key,result)
    for name,info in result['clips'].items():
        if info:assets.append(dict(kind='screen',file=name,stamp=lm.fingerprint(Path(name)),**info))
    plan=direct(pages,result['style'],assets)
    omit=set(a.get('omit_pages',[]))
    if omit:
        if not omit.issubset(range(1,len(pages)+1)):raise ValueError('无效的口播页码')
        kept=[];it=iter(plan['headlines'])
        for row in plan['decisions']:
            if row['kind']=='person':continue
            cue=next(it)
            if row['page'] in omit:
                for field in ('asset','colors','graphic','headline'):row.pop(field,None)
                row.update(kind='person',reason='宿主复核后保留人物')
            else:kept.append(cue)
        plan['headlines']=kept
    plan['unverified']=[Path(k).name for k,v in result['clips'].items() if not v]
    return plan
