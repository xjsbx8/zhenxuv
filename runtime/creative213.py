"""Evidence-led visual insert selection. Host side has no video imports."""
import math
import re
from statistics import median

# Objects of the utterance. A number or a generic outcome alone never asks for an insert.
DOC=re.compile(r'文档|排版|版式|字号|行距|页码|段落|目录|字距|格式|排好|字体|文稿|表格|报表|底稿|页眉|页脚|word\b|docx',re.I)
BATCH=re.compile('批量|一键|自动|排版|排好|格式|整理|处理|统一|同步|整份|全部|一起|多处|调整|行距|字号|字体|对齐|标注|修改|检查')
RESULT=re.compile('排好|排完|效果|完成|成品|一份|生成|全文|完整|目录|文档|整理好|排版|文稿|报告|页面|表格|报表|已经|排出来|直接给')
UNSAFE=re.compile('身份证|号码|账号|密码|薪资|客户名单|通讯录|机密|合同|银行卡|保密|单据|隐私|病历|签名')
FAIL=re.compile('无法|不能|没[有能做]|还没|失败|不支持|没排|没改|别用|不要|错误|假如|如果|不成功')
def eligible(text):
    return bool(DOC.search(text) and not FAIL.search(text) and not UNSAFE.search(text))

def candidates(data):
    return {k:v for k,v in data.get('screens212',{}).items() if v.get('pages213')}

def sample(keys,rows,offset):
    """Check display geometry, independent rows, and readable content on both sides."""
    import page213,screen212
    result=[]
    for (idx,img),block in zip(keys,rows):
        raw=''.join(r['text'].replace(' ','') for r in block)
        if len(raw)<20 or UNSAFE.search(raw) or screen212.risk([block]):continue
        read=page213.inspect(img)
        if not read:continue
        rect,columns,entropy=read
        count=[len(c) for c in columns]
        if min(count)<3 or sum(count)<10:continue
        result.append(dict(f=round((offset+idx/4)*30),plane=rect,lines=count,score=round(entropy,3)))
    return result

def intent(text):
    if not eligible(text):return {}
    many=len(BATCH.findall(text))
    result=len(RESULT.findall(text))
    scores={}
    if many:
        scores['cluster']=2+many*1.3+int(bool(re.search('一键|自动|再也|不用|一堆|全部|批量',text)))
    if result:
        scores['spread']=2+result*1.4+int(bool(re.search('一份|排好|成品|生成|整体|完整',text)))
    return scores

def edits(raw,corrections):
    # Only approved one-character repairs with a surviving, unique anchor.
    return {b:a for a,b in corrections.items() if len(a)==len(b) and 2<=len(a)<=4
            and raw.count(a)==1 and sum(x!=y for x,y in zip(a,b))==1
            and not (FAIL.search(a) or UNSAFE.search(a))}

def spoken_anchor(e,raw,word):
    import ensemble212 as en
    if word in raw:return en._voice(e,word,e['first'])
    old=e.get('_lexical213',{}).get(word)
    if not old or word not in edits(raw,{old:word}):return
    phrase=e.get('_phrase',[])
    s=''.join(q[0] for q in phrase)
    if s.count(word)!=1:return
    i=s.index(word)
    survivors=[j for j,c in enumerate(word) if old[j]==c and phrase[i+j][2]]
    if not survivors:return
    return round(phrase[i+survivors[0]][1]*en.RATE)-e['start']

def story(data,pool,seconds,corrections):
    """Keep an intact short spoken thought when one document is its central subject."""
    docs=candidates(data)
    if len(docs)!=1 or not data.get('source_only21') or len(data['takes'])!=1:return
    take=next(iter(data['takes'].values()))
    if len(take['lines'])!=len(pool) or not pool:return
    if not any(intent(r['t']) for r in pool):return
    if any(r['lo']-q['hi']>1.5 or r['t']==q['t'] for q,r in zip(pool,pool[1:])):return
    if sum(r['cost'] for r in pool)>seconds:return
    import story19,screen212,director207
    shots=[]
    for r in pool:
        j=r['j']
        text=r['text']
        ref=story19.transfer(data,'flow')
        ref['why']='保留完整原声顺序，只有素材能支持时才插入文档实拍'
        shots.append(dict(take=r['take'],first=j,last=j,captions=[screen212._caption_steps(text)],
            focus='compose',arc='flow',intent='explain',keyword='',anchor='',cue='none',
            document_context=bool(UNSAFE.search(text)),_lexical213=edits(take['lines'][j][2],corrections),**ref))
    director207.arrange(data,shots)
    return dict(version='21.3',shots=shots,eligible=len(pool),ranking206={},target_s=seconds,
                estimated_s=round(sum(r['cost'] for r in pool),2),strategy='intact_explanation',
                corrections=corrections,calibration='evidence only')

def choose_window(m,count,mode,minimum=0):
    # Limit the insert to known, adjacent cue observations. Never stretch an insert.
    points=m['pages213']
    best=None
    for i,r in enumerate(points):
        if r['f']<minimum:continue
        w=[r]
        for q in points[i+1:]:
            if q['f']-w[-1]['f']>16:break
            w.append(q)
            if q['f']-r['f']>=count:break
        span=min(w[-1]['f']-r['f'],count)
        if span<max(30 if mode=='cluster' else 41,.73*count):continue
        if max(abs(v['plane'][j]-r['plane'][j]) for v in w for j in range(4))>.065:continue
        strength=sum(v['score'] for v in w)/len(w)
        score=(span/count)*4+strength+min(min(v['lines']) for v in w)*.024
        if best is None or score>best[0]:best=(score,r['f'],span,w)
    return best

def author(data,events,cfg):
    """Compete for the viewer's attention across the whole timeline, before assigning an effect."""
    import ensemble212 as en
    docs=candidates(data)
    if len(docs)!=1:return {}
    name,m=next(iter(docs.items()))
    if name not in cfg['files'] or m['chain']!=cfg['chains'].get(name):return {}
    if not .50<=m['w']/m['h']<=.68 or m['color'] not in ('ready','confirmed','sample'):return {}
    options=[]
    for pos,e in enumerate(events):
        if e.get('focus')!='compose' or en._gated(e) or e.get('layers') or e.get('screen212') or not e.get('layout19'):continue
        raw=''.join(r[2] for r in data['takes'][e['take']]['lines'][e['first']:e['last']+1])
        text=''.join(e['captions']).replace('|','')
        n=e['end']-e['start']
        if UNSAFE.search(raw) or FAIL.search(raw):continue
        read=raw
        for corrected,original in e.get('_lexical213',{}).items():
            if corrected in edits(raw,{original:corrected}):read=read.replace(original,corrected)
        for mode,weight in intent(read).items():
            if mode not in intent(text):continue
            if n<(31 if mode=='cluster' else 43):continue
            matches=[v.group() for v in (BATCH if mode=='cluster' else RESULT).finditer(text)]
            spoken=[(spoken_anchor(e,raw,k),k) for k in matches if k in read]
            anchor,keyword=next(((f,k) for f,k in spoken if f is not None and 0<=f<n),(None,''))
            if not keyword:continue
            dur=min(n,93 if mode=='cluster' else 110)
            options.append((weight+min(1,n/75),pos,mode,anchor,keyword,dur))
    # Try both single moves and complementary pairs. Prefer a different demonstration
    # over repeating a metaphor. Original time and order are both monotone.
    best=(0,{})
    for i,opt in enumerate(options):
        for seq in [[opt]]+[[opt,o] for o in options[i+1:] if o[1]>opt[1] and o[2]!=opt[2]]:
            last=0;stacks={};score=0
            for weight,j,mode,anchor,keyword,dur in seq:
                e=events[j];n=e['end']-e['start']
                fit=choose_window(m,dur,mode,last)
                if not fit:break
                quality,lo,length,points=fit
                start=max(0,min(n-length,anchor-round(length*.45)))
                if not start<=anchor<start+length:break
                last=lo+length
                # Avoid very short flashes of the host between two adjacent inserts.
                if (0<start<6 or 0<n-start-length<6):break
                if stacks and j-1 in stacks:
                    prev=stacks[j-1]
                    gap=events[j]['at']+start-(events[j-1]['at']+prev['end'])
                    if 0<gap<12:break
                p=stack(e,name,m,mode,start,length,lo,anchor,keyword,points)
                stacks[j]=p
                score+=weight+quality*.2
            else:
                if score>best[0]:best=score,stacks
    return best[1]

def stack(e,key,m,mode,start,count,lo,cue,word,points):
    import ensemble212 as en
    stop=start+count
    effect='cursor_group' if mode=='cluster' else 'page_space'
    rect=[round(median(pt['plane'][i] for pt in points),5) for i in range(4)]
    move=en.layer('guide' if mode=='cluster' else 'camera',effect,start+1,stop-1)
    p=dict(mode='document',kind=mode,source=key,source_crop=[0,0,m['w']//2*2,m['h']//2*2],
           source_in=lo,source_out=lo+count,plane=rect,start=start,end=stop,
           anchor=cue,keyword=word,observations=[v['f'] for v in points],declined=[],
           layers=[en.layer('evidence','document_live',start,stop),move],
           review=sorted({start,start+count//5,start+count//2,cue,stop-count//5,stop-1}))
    return p

def apply(e,p):
    import layout19,ensemble212 as en
    meta=e['layout19']
    for name in ('direction207','interaction208','acting209','rise208','presenter11'):
        if meta.pop(name,None):p['declined'].append(name)
    e['stack212']=p
    for c in meta['captions']:
        size,weight,w,h=layout19.measure(c['text'],'caption',900)
        for key in ('headline_only','runs207','emphasis207','accent207','serif11'):c.pop(key,None)
        c.update(size=size,weight=665,cx=540,cy=1420,box=[540-w//2,1420-h//2,w,h],
                 color=layout19.WHITE,smoke11=False)
    # Timing may rely on a verb or determiner. Emphasis belongs on the subject.
    word=p['keyword']
    layer=None
    if word in ('直接给','已经','一份','一起','全部','直接'):
        import pulse18
        visible=''.join(r[0] for r in e['_phrase'])
        for term in re.finditer('排好版|排好|版式|排版|成品|文档|报告|目录|报表|图表|表格',visible):
            tokens=e['_phrase'][term.start():term.end()]
            if not all(row[2] for row in tokens):continue
            at=round(tokens[0][1]*en.RATE)-e['start']
            if p['start']<=at<p['end']:
                layer=en._caption(e,term.group(),at,62)
                if layer:break
    else:layer=en._caption(e,word,p['anchor'],62)
    if layer:p['layers'].append(layer)
    e.setdefault('pulse',{})['design']='document213_'+p['kind']

