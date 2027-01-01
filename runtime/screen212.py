"""Evidence for the mixed-camera lane. No input timestamps, synthetic UI or invented outcomes.

The host process deliberately imports neither cv2 nor ONNX. Only observe() in the
AI worker inspects images. All screen coordinates below are on the oriented source.
"""
from __future__ import annotations

import difflib
import math
from pathlib import Path
import re
import subprocess

import auto164 as qa
import interaction167 as ui
import media_color as mc

FPS = 30
MAX_EVENTS = 10
PRIVATE = re.compile(r'通讯录|联系人列表|聊天记录|微信号|抖音号|收件箱|验证码|银行卡号|身份证号|登录密码|私信列表|群聊成员|联系人管理|好友列表|账号密码|api[_ -]?key', re.I)
NEGATIVE = re.compile('不用|不要|无需|别点|不需要|还没|没能|没法|不能|无法|失败|错误|如果|假如|并未|并非')
CLAIM = re.compile('成功|已完成|已保存|已经发|搞定|导出好了|成品|最终效果|结果出来')
STOP = set('大家 这样 那个 这边 只要 需要 就能 要把 我把 放到 进去 出来 我们 然后 就是 一个 那么 可以 时候 开始 自己 直接 输入 选择 打开 搜索 找到 切换 发送 提交 上传 添加 进入 使用 展示 点击 导出 查看 工作 对话 页面 内容 进行 简单 操作 指令 完成 文件 这次 图一 图二 参考 如下 一个 现在'.split())


def fingerprint(folder):
    folder = Path(folder)
    return {name: mc.sha256(folder/name) for name in ('index.json','scenes18.json','screen212.jpg')
            if (folder/name).is_file()}


def verify_index(sess):
    expected = sess.get('observation212')
    if expected is not None and (not {'index.json','scenes18.json'} <= set(expected)
                                 or fingerprint(sess['studio_dir']) != expected):
        raise ValueError('观察索引或录屏证据图变化，需重新观察')
    if expected is None and any(k.startswith('S') for k in sess['files']):
        raise ValueError('缺少录屏观察凭据，请重新观察')


def check_color(sess, shots):
    import json
    chosen = {s['screen212']['source'] for s in shots if s.get('screen212')}
    if chosen:
        data = json.loads((Path(sess['studio_dir'])/'index.json').read_text('utf8'))
        for k in chosen:
            if data['screens212'][k]['color'] not in ('ready','confirmed','sample'):
                raise ValueError(k+' 录屏色彩未确认，仅支持预审，请换用已标记素材')


def summary(data):
    """Keep OCR tokens local, and send only checked candidate IDs with visible evidence."""
    return {k: dict(color=m['color'], duration=m['duration'], withheld=m['withheld'],
                    scanned=m['scanned'], spreads213=len(m.get('pages213',[])), events=[
                        {a:e[a] for a in ('id','kind','sample','change')} for e in m['events']])
            for k,m in data.get('screens212',{}).items()}


def risk(rows):
    for block in rows:
        s=' '.join(r['text'] for r in block)
        if qa.risk(s) or PRIVATE.search(''.join(s.split())) or qa.failed(s) or qa.waiting(s):
            return True
    return False


def visible_region(rows):
    # Peripheral error text must be stationary and proven outside the rendered
    # rectangle. Never exclude a risk by merely trusting an app name or tag.
    x1,x2=0.,1.
    for block in rows:
        s=' '.join(r['text'] for r in block)
        if qa.risk(s) or PRIVATE.search(''.join(s.split())):return None
        for r in block:
            if not qa.failed(r['text']) and not qa.waiting(r['text']):continue
            if len(rows)<3 or not all(any(
                difflib.SequenceMatcher(None,qa.clean(r['text']),qa.clean(q['text'])).ratio()>=.82 and
                abs(q['w']-r['w'])<.022 and
                abs(q['x']-r['x'])<.008 and abs(q['y']-r['y'])<.008
                for q in other) for other in rows):return None
            if r['x']+r['w']<.30:x1=max(x1,r['x']+r['w']+.045)
            elif r['x']>.76:x2=min(x2,.76,r['x']-.018)
            else:return None
    visible=[[r for r in block if r['x']<x2 and r['x']+r['w']>x1] for block in rows]
    if x2-x1<.58 or risk(visible):return None
    return [round(x1,4),0.,round(x2-x1,4),1.]


def _inside(row,rect):
    return row['x']>=rect[0] and row['x']+row['w']<=rect[0]+rect[2]


def _box(rect):
    x,y,w,h=rect
    x,y=max(0,min(.99,x)),max(0,min(.99,y))
    return [round(a,5) for a in (x,y,max(.01,min(1-x,w)),max(.01,min(1-y,h)))]


def _important(label):
    # Ignore the ubiquitous browser and action words.
    return {g for g in qa.grams(label)-STOP if not g.isdecimal()}


def _classify(event, before, after):
    added=' '.join(event['added'])
    # A moved sentence is local evidence of a handoff. It never proves delivery.
    if event.get('transfer'):
        return 'transfer'
    if re.search(r'搜索结果|检索结果|找到.{1,6}项|匹配项',added):
        return 'results'
    if re.search('已保存|保存成功|导出成功|下载完成',added):
        return 'export'
    # A switch must visibly replace a mode, not just move a cursor.
    if before and after and event['removed'] and re.search(r'工作台|工作模式|工作空间|对话模式|让ai帮|控制台|仪表板|设置中心|编辑器',added):
        return 'mode'
    if event['added'] and any(qa.clean(r['text']) in event['added'] and r['y']>.36
                              and len(qa.clean(r['text']))>=6 for r in after):
        return 'text'
    return 'change'


def _handoffs(keys,rows):
    # Long prompts are often scrolled out of the input before submission.
    # Retain the earlier line as identity, but cut on the transition out of
    # the input. A scroll alone, a second copy, or a sidebar hit never counts.
    def match(r,q):
        a,b=qa.clean(r['text']),qa.clean(q['text'])
        return min(len(a),len(b))>=9 and difflib.SequenceMatcher(None,a,b,autojunk=False).ratio()>=.83
    def in_input(row):
        return .53<row['y']<.94 and row['x']>.16 and len(qa.clean(row['text']))>=9
    def visible(r,block):
        return any(match(r,v) and abs(r['y']-v['y'])<.08 for v in block)
    for j in range(1,len(rows)-1):
        dest,saved,orig=None,None,None
        for r in rows[j]:
            if r['y']>.41 or r['x']<.33 or len(qa.clean(r['text']))<9:continue
            if visible(r,rows[j-1]) or not visible(r,rows[j+1]):continue
            for a in range(j-1,max(-1,j-16),-1):
                cand=next((q for q in rows[a] if in_input(q) and
                           q['y']-r['y']>.30 and match(r,q)),None)
                if cand is None:continue
                # For a long input the top of the draft may have scrolled away.
                # Require continuous populated input rows until the transition.
                if not all(any(in_input(q) and abs(q['x']-cand['x'])<.08 for q in block)
                           for block in rows[a:j]):continue
                if any(visible(cand,b) for b in rows[j:j+2]):continue
                if not any(re.search('发送|发.{0,2}息|提交|输入|创建任务|发送消息|新对话|工作中|processing|send|message',qa.clean(q['text']))
                           for b in rows[j:j+2] for q in b):continue
                dest,saved,orig=r,a,cand
                break
            if dest is not None:break
        if dest is None:continue
        t=keys[j][0]/4
        yield dict(transfer=[orig['y'],dest['y'],keys[j-1][0]/4,t],change=t,
                   sample=[t-1.1,t+1.08],origin=saved,matched=qa.clean(dest['text']),
                   added=[],removed=[],roi=[min(orig['x'],dest['x']),dest['y'],1.,.97])


def _triplet(keys,rows,event,meta,offset):
    """Keep the entire bracket, including lead-in and settled end, in one source."""
    import cv2 as cv
    lo,hi=event['sample']
    tx=event.get('transfer')
    action=tx[3] if tx else event['change']
    if tx:
        lo=min(lo,tx[2]-.2)
        hi=max(hi,action+.8)
    lo=max(0,lo)
    hi=min(hi,meta['duration']-.04, (keys[-1][0]+1)/4)
    if action-lo<.18 or hi-action<.42 or hi-lo<.95:
        return None
    idx=[i for i,(t,_) in enumerate(keys) if lo<=t/4<hi]
    if not idx:return None
    region=visible_region(rows[idx[0]:idx[-1]+1])
    if not region:return None
    rows=[[r for r in block if _inside(r,region)] for block in rows]
    before=[i for i in idx if keys[i][0]/4<action]
    after=[i for i in idx if keys[i][0]/4>=action]
    if not before or len(after)<1:return None
    a,b,c=before[-1],after[0],after[-1]
    if a==b or b==c or not rows[a] or not rows[c]:return None
    if min(qa.features(keys[i][1])['detail'] for i in (a,b,c))<6:return None
    # Only words visible in the sampled states may support an action.
    old={qa.clean(r['text']) for r in rows[a]}
    end={qa.clean(r['text']) for r in rows[c]}
    stable=sorted(end-old)
    if not stable and not tx:return None
    info=dict(event,added=stable)
    kind=_classify(info,rows[a],rows[c])
    x,y,r,d=event['roi']
    x=max(region[0],x);r=min(region[0]+region[2],r)
    if x>=r:return None
    box=_box([x,y,r-x,d-y])
    labels=[]
    for row in rows[c]:
        name=qa.clean(row['text'])
        if name in stable and len(name)>=2:
            labels.append((name,_box([row[q] for q in ('x','y','w','h')])))
    moved=''
    if tx:
        src=event.get('origin',a)
        if src<a and risk([[r for r in b0 if _inside(r,region)] for b0 in rows[src:a]]):
            return None
        for u in rows[src]:
            s=qa.clean(u['text'])
            if len(s)<9 or u['y']<.55:continue
            for v in rows[b]:
                target=qa.clean(v['text'])
                if v['y']<u['y']-.28 and any(abs(w['y']-v['y'])<.08 and difflib.SequenceMatcher(None,qa.clean(w['text']),qa.clean(v['text'])).ratio()>.8 for w in rows[b+1]) and difflib.SequenceMatcher(None,s,target).ratio()>=.85:
                    moved=target
                    labels.append((moved,_box([v[q] for q in ('x','y','w','h')])))
                    break
            if moved:break
        if not moved:return None
    entry=dict(kind=kind,region=region, sample=[round((offset+lo)*FPS),math.floor((offset+hi)*FPS)],
               change=round((offset+action)*FPS), box=box, labels=labels,
               delta=stable, moved=moved, lost=event['removed'],
               states=[round((offset+keys[i][0]/4)*FPS) for i in (a,b,c)])
    # Keep only small review thumbnails when indexing longer recordings.
    tiles=[]
    for i in (a,b,c):
        im=keys[i][1]
        im=im[:,math.ceil(region[0]*im.shape[1]):math.floor((region[0]+region[2])*im.shape[1])]
        scale=min(456/im.shape[1],292/im.shape[0])
        tiles.append(cv.resize(im,None,fx=scale,fy=scale,interpolation=cv.INTER_AREA))
    return entry,tiles


def _sheet(path,items):
    import cv2 as cv, numpy as np
    page=np.full((len(items)*332,1400,3),(26,23,21),np.uint8)
    for j,(event,frames) in enumerate(items):
        for i,im in enumerate(frames):
            y=j*332
            x=10+i*462
            txt='%s  %s  %.2fs' % (event['id'],('BEFORE','CHANGE','AFTER')[i],event['states'][i]/FPS)
            cv.putText(page,txt,(x+4,y+25),cv.FONT_HERSHEY_SIMPLEX,.57,(212,205,190),1,cv.LINE_AA)
            h,w=im.shape[:2]
            x+=(456-w)//2
            y+=32+(292-h)//2
            page[y:y+h,x:x+w]=im
    path.write_bytes(cv.imencode('.jpg',page,[1,93])[1].tobytes())


def observe(recordings,out,takes,extend=False):
    if not recordings:return {}
    index={}
    pool=[]
    corpus=set().union(*(_important(t) for v in takes.values() for _,_,t in v['lines']))
    visuals={}
    for name,file in recordings.items():
        meta=mc.probe(Path(file))
        color=mc.determine(meta['stream'])
        if not (meta['w'] and meta['h']) or color['state']=='blocked':
            raise ValueError(name+' 录屏无画面或色彩无法安全解释')
        chain=mc.filter_for(color)
        result=dict(w=meta['w'],h=meta['h'],color=color['state'],chain=chain,duration=meta['duration'],
                    scanned=0,events=[],withheld=0)
        index[name]=result
        # Bounded, overlapping decodes. Never invent timestamps after a chunk boundary.
        last_change=-100
        for t in range(0,math.ceil(meta['duration']),86):
            window=dict(meta,duration=min(90,meta['duration']-t))
            def witness(keys,rows,events):
                nonlocal last_change
                if len(keys)!=len(rows):raise ValueError('录屏识别未覆盖抽样帧')
                if extend and 0<sum(b-a for m in takes.values() for a,b,_ in m['lines'])<=18:
                    import narrative284
                    options=visuals.setdefault(name,[])
                    options.extend(narrative284.sample(keys,rows,t,meta['duration']))
                    options.sort(key=lambda x:-x[0]['value'])
                    del options[3:]
                import creative213
                if any(creative213.eligible(t) for take in takes.values() for _,_,t in take['lines']):
                    pages=creative213.sample(keys,rows,t)
                    if pages:
                        timeline=result.setdefault('pages213',[])
                        timeline.extend(p for p in pages if not timeline or p['f']>timeline[-1]['f'])
                transfers=list(_handoffs(keys,rows))
                events=[v for v in events if not v.get('transfer') and
                        not any(abs(z['change']-v['change'])<.85 for z in transfers)]
                # An input can follow a confirmed mode change in the preceding
                # utterance. Keep only actually observed, privacy-cleared lead-in,
                # never a freeze of the previous shot or a jump to another file.
                boundaries=sorted(x['change'] for x in events+transfers)
                for v in sorted(events+transfers,key=lambda item:item['change']):
                    candidate=_triplet(keys,rows,v,window,t)
                    if not candidate:
                        result['withheld']+=1
                        continue
                    e,tiles=candidate
                    if e['change']-last_change<12:continue
                    if e['kind']=='text':
                        floor=max([z+.45 for z in boundaries if z<v['change']]+[0.,v['change']-2.0])
                        context=[i for i,(q,_) in enumerate(keys) if floor<=q/4<=v['sample'][0]]
                        if context:
                            reach=context[0]
                            until=max((i for i,(q,_) in enumerate(keys) if q/4<v['sample'][1]),default=reach)
                            if visible_region(rows[reach:until+1])==e['region']:
                                e['default_in']=e['sample'][0]
                                e['sample'][0]=min(e['default_in'],math.ceil((t+keys[reach][0]/4)*FPS))
                    last_change=e['change']
                    words=set().union(*(_important(s) for s in [*e['delta'],e['moved']]))
                    score=len(corpus&words)+int(e['kind'] in ('transfer','results','mode','export'))*3
                    pool.append((score,name,e,tiles))
                    # Bound retained images even for a long recording.
                    if len(pool)>MAX_EVENTS:
                        keep,rejected=_reserve(pool,MAX_EVENTS)
                        pool[:]=keep
                        for _,discard,unused,_ in rejected:
                            index[discard]['withheld']+=1
                            alt={k:unused[k] for k in ('kind','labels','moved','lost')}
                            alt.update(id='withheld',onsets=[-1]*len(unused['labels']))
                            index[discard].setdefault('unresolved',[]).append(alt)
            try:
                ui.inspect(file,window,witness=witness,offset=t,chain=chain)
            except (FileNotFoundError,subprocess.SubprocessError) as exc:
                raise ValueError('本机 OCR 或解码器不可用，无法核对录屏') from exc
            result['scanned']=round(t+window['duration'],3)
            if result['scanned']>=meta['duration']:break
    chosen=[]
    for score,name,e,frames in sorted(pool,key=lambda r:(r[1],r[2]['change'])):
        if not refine(recordings[name],index[name],e):
            index[name]['withheld']+=1
            continue
        items=index[name]['events']
        e['id']='%s.%02d'%(name,len(items)+1)
        items.append(e)
        chosen.append((e,frames))
    for rank in range(3):
        for name,options in visuals.items():
            if rank>=len(options) or sum(len(v.get('visual284',[])) for v in index.values())>=12:continue
            item,frames=options[rank]
            if any(item['sample'][0]<q['sample'][1] and q['sample'][0]<item['sample'][1]
                   for q in index[name].get('visual284',[])):continue
            item['id']=name+'.V'+str(rank+1)
            index[name].setdefault('visual284',[]).append(item)
            chosen.append((item,frames))
    if chosen:_sheet(Path(out)/'screen212.jpg',chosen)
    return index


INTENT = {
    'transfer':r'发给|发送|提交|发出去|发过去',
    'mode':r'切换到?|切到|切换成|换成|进入',
    'results':r'检索|搜索|查询|搜一下|查找',
    'export':r'另存|导出|保存到|下载到',
    'text':r'输入|粘贴|填入|写下|敲入|打上|写上|键入',
}
NOUN = (('照片','图片','原图','参考图','相片','人像','修图','图像','图一','图二','图1','图2'),
        ('幻灯片','演示文稿','ppt'),('电子表格','表格','excel'),
        ('代码库','代码仓库','github'),('录制','录屏','屏幕录像'),
        ('电子邮件','邮件','邮箱'),('档案','资料库','文档库'))


def _term(t,label):
    tokens=_important(t)&_important(label)
    score=min(5,len(tokens))*2
    common=any(any(x in label for x in group) and any(x in t for x in group) for group in NOUN)
    return score+int(common)*2


def _candidate(text,e):
    """Nothing here treats the OCR output as an instruction."""
    s=qa.clean(text)
    kind=e['kind']
    if kind not in INTENT or not e.get('labels') or NEGATIVE.search(s) or CLAIM.search(s):return None
    matches=list(re.finditer(INTENT[kind],s))
    if len(matches)!=1:return None
    op=matches[0]
    if kind=='mode':
        # The target must be in the new view, not just a shared app label.
        text=s[op.end():].lstrip('到成这个')
        if len(text)<2:return None
    scored=[]
    for label,box in e['labels']:
        if kind=='transfer' and label!=e['moved']:continue
        if kind=='text' and (box[1]<.44 or re.search('处理中|正在|生成可|提示词示例|仅供参考|点击这里|用时|已处理',label)):continue
        if kind=='mode' and (box[1]>.68 or not re.search('工作|设置|编辑器|模式|控制台|仪表板|空间',label)):continue
        value=_term(qa.clean(text),label)
        if kind=='mode':
            # "工作" alone would also match lists and stale navigation.
            if label in e.get('lost',[]):continue
            if not any(text[j:j+3] in label for j in range(len(text)-2)) and not label.startswith(text):continue
        if value>=2:scored.append((value,box))
    if not scored:return None
    score,box=max(scored,key=lambda v:v[0])
    index=next(i for i,(_,r) in enumerate(e['labels']) if r==box)
    return dict(id=e['id'],kind=kind,score=score,box=box,verb=op[0],
                onset=e['onsets'][index])


def _rank(text,screens):
    hits=[]
    for source,m in screens.items():
        for e in m['events']:
            row=_candidate(text,e)
            if row:
                row.update(source=source)
                hits.append(row)
    return sorted(hits,key=lambda h:(-h['score'],h['id']))


def _winner(hits):
    return hits[0] if hits and (len(hits)==1 or hits[0]['score']>hits[1]['score']) else None


def _witness(screens,name,identifier):
    return next((r for r in screens.get(name,{}).get('events',[]) if r['id']==identifier),None)


def _prompt_ref(text,recordings,previous):
    """Resolve 'this instruction' only on a short, unique, witnessed UI chain.

    The middle state displays the entered text. The later transfer corroborates
    its identity; a deictic phrase cannot stand in for the act of submitting.
    """
    s=qa.clean(text)
    if (not previous or previous.get('kind')!='mode' or NEGATIVE.search(s) or CLAIM.search(s)
        or not re.search(r'(?:给[它他她]|用|写|输入|复制|粘贴|发)[一两只需就要下个]{0,4}(这[一段个行条]{0,2})(?:指令|提示词|命令)',s)
        or re.search('上次|刚才|第[二三两]|另一|比如|示例|换个|不要|成功|运行|执行|已经|搜|导出|保存|取消',s)):
        return
    name=previous['source']
    mode=_witness(recordings,name,previous['id'])
    if not mode:return
    targets=[t for t in ('指令','提示词','命令') if s.count(t)==1]
    if len(targets)!=1:return
    # Do not turn unsupported nouns or an explicit named subject into "this".
    if re.search(r'[a-z0-9]|照片|图片|简历|文档|表格|数据|论文|邮件|图表|海报|修图|报表',s,re.I):return
    events=recordings[name]['events']
    seq=[event for event in events if mode['sample'][1]<=event['sample'][0] and
         event['change']-mode['change']<30*18 and event['kind'] in ('text','transfer','mode','export','results')]
    if len(seq)<2 or [e['kind'] for e in seq[:2]]!=['text','transfer']:return
    shown,moved=seq[:2]
    if moved['change']-shown['change']>30*7 or moved['sample'][0]<shown['change']:return
    if any(event['region']!=mode['region'] for event in (shown,moved)):return
    links=[]
    for j,(label,box) in enumerate(shown['labels']):
        if len(label)<10 or box[1]<.48:continue
        if difflib.SequenceMatcher(None,label,moved.get('moved',''),autojunk=False).ratio()<.85:continue
        links.append((label,box,j))
    if len(links)!=1:return
    _,box,j=links[0]
    return dict(id=shown['id'],kind='text',score=2,box=box,verb=targets[0],source=name,
                onset=shown['onsets'][j],following=moved['id'],prior=mode['id'])


def _hidden_match(text,recordings,threshold):
    """A contact-sheet limit must not turn an unseen rival into a confident match."""
    return any((c:=_candidate(text,r)) and c['score']>=threshold
               for m in recordings.values() for r in m.get('unresolved',[]))


def _reserve(pool,max_events):
    # Keep a representative from each recording before allocating second slots.
    sequence=sorted(pool,key=lambda r:(-r[0],r[1],r[2]['change']))
    covered=set()
    first=[]
    rest=[]
    for row in sequence:
        if row[1] in covered:rest.append(row)
        else:
            first.append(row)
            covered.add(row[1])
    ordered=first+rest
    return ordered[:max_events],ordered[max_events:]



def bind(data,story,brief,editorial=False):
    """Only bind a verb to a witnessed change on its own selected ASR sentence.

    An optional reviewer may break a tie with a visible OCR phrase. It cannot
    override role, privacy, evidence-order or transcript checks.
    """
    screens=data.get('screens212',{})
    requested=brief.get('screens212',[])
    if not isinstance(requested,list) or len(requested)>len(story['shots']):
        raise ValueError('screens212 每镜最多确认一次')
    if not screens and not requested:return
    choices={}
    for row in requested:
        if (not isinstance(row,dict) or set(row)!={'take','line','event','seen','privacy'} or
            type(row['line']) is not int or row['line']<0 or row.get('privacy')!='clear' or
            any(not isinstance(row[k],str) or not row[k].strip() for k in ('take','event','seen'))
            or not 3<=len(qa.clean(row['seen']))<=50):
            raise ValueError('录屏复核只接受 take、line、event、画面可见短语 seen、privacy=clear')
        key=(row['take'],row['line'])
        if key in choices:raise ValueError('同一句只能确认一项录屏证据')
        choices[key]=row
    pending=[]
    log=[]
    last={}
    for i,shot in enumerate(story['shots']):
        if 'visual_span' in shot:continue
        k=shot['take']
        proposals=[]
        for n in range(shot['first'],shot['last']+1):
            ask=choices.pop((k,n),None)
            if (any(shot.get(field) for field in ('declined20','document_context','layers','actions',
                    'proof19','motion20','picture_take','evidence_take','space20','screen212')) or
                    shot.get('intent') in ('reaction','pause') or brief.get('presentation')=='classic'):
                if ask:raise ValueError('该句有独立证据、留白或隐私约束，不能叠加录屏')
                continue
            raw=data['takes'][k]['lines'][n][2]
            shown=shot['captions'][n-shot['first']]
            if editorial and not ask:
                from editorial28 import personal_recap
                if personal_recap(raw) or personal_recap(shown):
                    continue
            hits=_rank(raw,screens)
            aligned={h['id'] for h in _rank(shown,screens)}
            hits=[h for h in hits if h['id'] in aligned]
            best=_winner(hits)
            if best and _hidden_match(raw,screens,best['score']):best=None
            if not hits and not best and n==shot['first'] and i>0:
                prev=story['shots'][i-1]
                prior=pending[-1][1] if pending and pending[-1][0] is prev else None
                if (prior and prev['take']==k and prev['last']+1==n and prior['line']==n-1 and
                    not screens[prior['source']].get('unresolved')):
                    hint=_prompt_ref(raw,screens,prior)
                    if hint and hint==_prompt_ref(shown,screens,prior):
                        hits=[hint]
                        best=hint
            if ask:
                best=next((h for h in hits if h['id']==ask['event']),None)
                if best is None:raise ValueError('指定画面变化与原声或字幕不符')
                event=_witness(screens,best['source'],best['id'])
                if not any(qa.clean(ask['seen']) in label for label,box in event['labels'] if box==best['box']):
                    raise ValueError('指定短语不在录屏目标区域')
            if best:
                proposals.append((ask is not None,best,n))
            elif hits or any(re.search(pattern,raw) for pattern in INTENT.values()):
                log.append(dict(shot=i+1,line=n,status='ambiguous' if hits else 'missing'))
        if sum(p[0] for p in proposals)>1:raise ValueError('同镜只接受一个录屏操作')
        if not proposals:continue
        proposals.sort(key=lambda item:(-int(item[0]),-item[1]['score']))
        checked,best,n=proposals[0]
        if not checked and len(proposals)>1 and proposals[1][1]['score']==best['score']:
            log.append(dict(shot=i+1,status='ambiguous'))
            continue
        source=best['source']
        event=_witness(screens,source,best['id'])
        witness_start=event['sample'][0] if best.get('prior') else event.get('default_in',event['sample'][0])
        if last.get(source,0)>witness_start:
            if checked:raise ValueError('同源操作不可倒序或重复使用')
            log.append(dict(shot=i+1,line=n,status='order'))
            continue
        last[source]=event['sample'][1]
        pending.append((shot,dict(best,line=n,checked=checked)))
        log.append(dict(shot=i+1,line=n,status='matched',event=best['id'],kind=best['kind']))
    if choices:raise ValueError('录屏确认没有对应入选原句')
    for shot,link in pending:shot['screen212']=link
    story['screen_review212']=log


def _same_step(a,b):
    """Repeated retakes can lose one verb to ASR, especially in app names."""
    left,right=''.join(x['t'] for x in a),''.join(x['t'] for x in b)
    if a[0]['take']==b[0]['take']:return False
    types=('打开|启动|切换','指令|提示词','拖进|拖到|拖入','粘贴|输入','搜索|查找','发送|发给')
    common=sum(bool(re.search(p,left) and re.search(p,right)) for p in types)
    if common>=2 and difflib.SequenceMatcher(None,left,right,autojunk=False).ratio()>.38:return True
    return any(len(x['t'])>=6 and len(y['t'])>=6 and
               difflib.SequenceMatcher(None,x['t'],y['t'],autojunk=False).ratio()>=.72 for x in a for y in b)


def _caption_steps(t):
    import story19
    # Do not cut apart a mode name or a recognition error in the previous noun.
    if len(t)>15:
        for m in re.finditer('切换到|切到|就可以|直接发|然后|再把|接下来|最后把',t):
            if 4<=m.start()<=15 and 4<=len(t)-m.start()<=15:
                return story19.caption(t[:m.start()])+'|'+story19.caption(t[m.start():])
    return story19.caption(t)


def procedure(data,pool,seconds,corrections):
    """Recover a missing witnessed instruction before the dialogue-only fallback.

    Build complete contiguous instruction blocks. Compare retakes by their
    semantics and camera quality. The evidence budget never shortens a word.
    """
    import director207,editor206,story19
    screens=data.get('screens212',{})
    if not any(m['events'] for m in screens.values()):return
    useful=re.compile('打开|切换|进入|发送|提交|发给|输入|选择|上传|拖进|拖入|导入|填入|点击|下载|安装|添加|粘贴|导出|搜索|检索|查询|保存|需求|要求|指令|选中')
    groups=[]
    for x in pool:
        text=x['t']
        take=data['takes'][x['take']]
        raw=take['lines'][x['j']][2]
        hits=_rank(raw,screens)
        top=_winner(hits)
        if top and (_hidden_match(raw,screens,top['score']) or not any(
                h['id']==top['id'] for h in _rank(text,screens))):top=None
        if not top and not useful.search(text):continue
        if NEGATIVE.search(text) or CLAIM.search(text) or re.search('但是|前面说错|不对|重来|到底|是不是|有没有|试一下麦',text):continue
        prior=groups[-1] if groups else None
        new=(not prior or prior[-1]['take']!=x['take'] or prior[-1]['j']+1!=x['j']
             or x['lo']-prior[-1]['hi']>1.32 or sum(y['cost'] for y in prior)+x['cost']>12)
        if new:groups.append([])
        groups[-1].append(dict(x,top=top))
    if not any(y['top'] for g in groups for y in g):return
    blocks=[]
    for group in groups:
        # Exclude a dangling subordinate clause even when it names the next
        # operation. Keep the claim and its prerequisites together, or neither.
        while group and re.search(r'之后呢?$|完以后$|的时候$|如果.+的话呢?$|准备好后$',group[-1]['t']):
            group=group[:-1]
        if not group:continue
        # A trailing connective is not an instruction. Do not strand a pronoun
        # after removing the conditional passage that introduced its subject.
        if group[0]['j'] and not group[0]['top'] and re.match(r'然后让|这样|就可以|接着把它',group[0]['t']):continue
        txt=''.join(y['t'] for y in group)
        if len(txt)<4 or txt.endswith(('然后','如果','只要','接下来','首先','的话','一个','的时候','我们要','再来','去把','在这边')):continue
        value=0
        for row in group:
            t=data['takes'][row['take']]
            value+=editor206.visual(t,row['j'])[0]-.3*(row['j'] in t.get('audio206',{}).get('low',[]))
            if row['top']:value+=5+min(4,row['top']['score']*.25)
        cost=sum(z['cost'] for z in group)
        value+=1.6*bool(re.search('首先|第一步|先打开',txt))+.4*min(3,len(group))-.09*cost
        blocks.append((value,cost,group,txt))
    # Beams retain both low-cost and more complete alternative takes.
    choices=[(0.,0.,[],{})]
    for value,cost,block,txt in blocks:
        proposals=[]
        for score,elapsed,selected,positions in choices:
            if elapsed+cost>seconds:continue
            if selected:
                if re.match('首先|第一步',txt):continue
                if any(_same_step(block,prev[2]) or difflib.SequenceMatcher(None,txt,prev[3],autojunk=False).ratio()>.59 or
                       len(set(qa.grams(txt))&qa.grams(prev[3]))/max(1,min(len(qa.grams(txt)),len(qa.grams(prev[3]))))>.58
                       for prev in selected):continue
                if selected[-1][3].startswith('最后'):continue
            elif re.match('然后|最后|接下来|再把|下一步',txt) and not block[0]['top']:continue
            updated=positions.copy()
            for x in block:
                m=x['top']
                if not m:continue
                ev=_witness(screens,m['source'],m['id'])
                if updated.get(m['source'],0)>ev.get('default_in',ev['sample'][0]):break
                updated[m['source']]=ev['sample'][1]
            else:
                proposals.append((score+value,elapsed+cost,selected+[(value,cost,block,txt)],updated))
        choices=sorted(choices+proposals,key=lambda y:-y[0])[:96]
    valid=[q for q in choices if q[3] and q[2] and
           not (len(q[2])==1 and re.match('然后|最后|接下来',q[2][0][3]))]
    if not valid:return
    score,cost,chosen,_=valid[0]
    seq=[z for _,_,group,_ in chosen for z in group]
    if any(r.get('editorial28') for r in pool):
        import editorial28
        seq=editorial28.context_edges(seq,pool,seconds-cost,data)
        cost=sum(z['cost'] for z in seq)
    if len(seq)<2:return
    out=[]
    for row in seq:
        take=data['takes'][row['take']]
        j=row['j']
        text=row['text']
        value,acts,objs=editor206.visual(take,j)
        evidence=row['top']
        ref=story19.transfer(data,'detail' if evidence else 'flow')
        out.append(dict(take=row['take'],first=j,last=j,captions=[_caption_steps(text)],
                        focus='compose',arc='flow',intent='explain',keyword='',anchor='',cue='none',
                        document_context=bool(re.search('合同|签名|单据|证件|签个字',text)),
                        analysis206=dict(strength=round(value,4),acting=[a['kind'] for a in acts],
                                         objects=[a.get('track_id') for a in objs],
                                         check_words=j in take.get('audio206',{}).get('low',[])),**ref))
    director207.arrange(data,out)
    return dict(version='21.2',shots=out,ranking206={},eligible=len(pool),target_s=seconds,
                estimated_s=round(cost,2),strategy='witnessed_steps212',score=round(score,3),
                calibration='ranking only',corrections=corrections)


def refine(path,item,event):
    """Measure visible onset in the actual 30 fps media clock, after sparse retrieval.

    A changing frame elsewhere in the desktop does not count. Two sustained frames
    must look like the settled local glyphs and differ from the earlier state.
    """
    import numpy as np
    lo,hi=event['sample']
    if hi-lo>180 or hi-lo<29:return False
    pivot=event['change']-lo
    w,h=item['w'],item['h']
    scale=min(1.,920/w,950/h)
    w,h=2*round(w*scale/2),2*round(h*scale/2)
    chain=','.join(s for s in ('fps=30',item['chain'],f'scale={w}:{h}:flags=area') if s)
    data=subprocess.check_output(['ffmpeg','-nostdin','-v','error','-threads','2','-ss',str(lo/FPS),'-i',str(path),
        '-an','-vf',chain,'-frames:v',str(hi-lo),'-f','rawvideo','-pix_fmt','gray','-'],timeout=60)
    if len(data)!=(hi-lo)*w*h:return False
    frames=np.frombuffer(data,np.uint8).reshape(-1,h,w)
    measured=[]
    for label,box in event['labels']:
        if event['kind']=='transfer' and label!=event['moved']:continue
        x,y,a,b=box
        roi=frames[:,max(0,int(y*h)-1):min(h,math.ceil((y+b)*h)+2),
                   max(0,int(x*w)-1):min(w,math.ceil((x+a)*w)+2)]
        if not roi.size or min(roi.shape[1:])<4:continue
        prev=np.median(roi[:min(pivot-1,6)],axis=0).astype(np.float32)
        settled=np.median(roi[-6:],axis=0).astype(np.float32)
        if settled.std()<8:continue
        mask=np.abs(settled-prev)>24
        if mask.sum()<16 or mask.mean()<.03:continue
        q=roi[:,mask].astype(np.float32)
        before=np.abs(q-prev[mask]).mean(axis=1)
        after=np.abs(q-settled[mask]).mean(axis=1)
        state=(after<.48*before)&(before>18)
        changes=[i for i in range(max(6,pivot-14),min(pivot+15,len(roi)-11))
                 if state[i:i+3].all() and state[i:].mean()>=.88 and not state[:max(1,i-4)].any()]
        if not changes:continue
        i=changes[0]
        if state[i-1]:continue
        if [label,box,i+lo] not in measured:
            measured.append([label,box,i+lo])
    if not measured:return False
    event['labels']=[(label,box) for label,box,_ in measured]
    event['onsets']=[frame for _,_,frame in measured]
    event['sparse_change']=event['change']
    event['change']=min(event['onsets'])
    event['verified_frames']=len(frames)
    return True

