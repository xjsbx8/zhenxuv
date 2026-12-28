"""One local decision contract across MCP hosts. Never auto-approve or invent an observation."""
import json, re, unicodedata
import auto164 as qa
import interaction167 as ui

GUIDE="实拍或口播配录屏用 frame_flow create，指定快剪才用 frame_flash scan→direct。核对 decision 中候选与原图，brief 可传 picks=[[候选ID,可见事实]]，或精细 views。不得编造，证据不足保持真人。"

def normalize(args):
    args=dict(args)
    if 'brief' in args and args['brief'] is None:args.pop('brief')
    if 'brief' in args and args.get('action')=='m18_preview':
        if not isinstance(args['brief'],dict) or set(args['brief'])-{'seconds','corrections','evidence','presentation','motion20','choices21','screens212'} or args.get('brief_json') is not None or args.get('shots') is not None:
            raise ValueError('自动预审支持 seconds、corrections、evidence、presentation、motion20、choices21、screens212，不能同时提交分镜')
        args['brief_json']=json.dumps(args.pop('brief'),ensure_ascii=False,allow_nan=False)
    elif 'brief' in args:
        if args.get('action')!='direct' or args.get('brief_json') is not None:raise ValueError('仅 direct 可用 brief，不可同时提交 brief_json')
        if not isinstance(args['brief'],dict):raise ValueError('brief 需为分镜对象')
        args['brief_json']=args.pop('brief')
    for field,op in [('brief_json','direct'),('patch_json','patch')]:
        if args.get('action')!=op:continue
        v=args.get(field)
        if isinstance(v,dict):
            args[field]=json.dumps(v,ensure_ascii=False,allow_nan=False,separators=(',',':'))
        elif isinstance(v,str):
            fenced=re.fullmatch(r'\s*' + chr(96)*3 + r'(?:json)?\s*(\{.*\})\s*'+chr(96)*3+r'\s*',v,re.S|re.I)
            if fenced:args[field]=fenced[1]
    return args

def preflight(brief,scan,counts):
    """Catch invented IDs before scheduling a worker. Never make creative choices here."""
    if not isinstance(brief,dict):raise ValueError('brief 需为对象')
    if type(brief.get('arc',True)) is not bool:raise ValueError('arc 需为布尔值')
    lines=scan['lines']
    order=brief.get('order')
    if not isinstance(order,list) or not order or any(not isinstance(k,str) or k not in lines for k in order) or len(set(order))!=len(order):
        raise ValueError('order 需列出不重复的口播编号，可用 '+','.join(lines))
    fix=brief.get('fix',{})
    if not isinstance(fix,dict) or any(not isinstance(t,str) or not t.strip() for t in fix.values()):
        raise ValueError('fix 应为原句编号到校对文字的对象')
    if type(brief.get('speech_auto',False)) is not bool:raise ValueError('speech_auto 只能是布尔值')
    allowed={'order','fix','arc','views','speech_auto'}
    if brief.get('speech_auto'):
        if len(order)>2:raise ValueError('speech_auto 仅支持一至两条同稿口播')
    else:
        allowed.update(('trim','keep','phrases'))
        brief.pop('speech_auto',None)
    if set(brief)-allowed:raise ValueError('请核对分镜字段 '+','.join(sorted(set(brief)-allowed)))
    ids={f'{k}.{i}' for k in order for i in range(1,len(lines[k])+1)}
    if set(fix)-ids:raise ValueError('fix 只能校对已选口播的原句编号')
    views=brief.get('views',[])
    if not isinstance(views,list):raise ValueError('views 为数组')
    screens={pair[0] for pair in scan.get('pages',[])}
    events={r['id'] for group in scan.get('events',{}).values() for r in group}
    for i,row in enumerate(views):
        label='views['+str(i)+'] '
        if not isinstance(row,list) or len(row) not in (4,5):raise ValueError(label+'需要句号、录屏图号、可见内容、千分比框和可选设置')
        line,key,seen,rect=row[:4]
        if not isinstance(line,str) or line not in ids:raise ValueError(label+'句号不属于选中的口播')
        if not isinstance(key,str) or not (key in events or (re.fullmatch(r'A\d+\.[1-9]\d*',key) and key.split('.')[0] in screens)):
            raise ValueError(label+'只能引用 scan 返回的录屏图或事件，无证据请保留真人')
        if key not in events:
            src,num=key.split('.')
            if int(num)>counts.get(src,0):raise ValueError(label+'录屏图号超出范围，'+src+' 共 '+str(counts.get(src,0))+' 张')
        if not isinstance(seen,str) or len(seen.strip())<4 or re.fullmatch('加载中|等待加载|空白页面|loading',seen.strip(),re.I):
            raise ValueError(label+'描述可验证的动作或结果，不能选择加载页')
        if (not isinstance(rect,list) or len(rect)!=4 or any(type(v) not in (int,float) for v in rect)
            or not (0<=rect[0]<rect[0]+rect[2]<=1000 and 0<=rect[1]<rect[1]+rect[3]<=1000)):
            raise ValueError(label+'框应为千分比 [x,y,w,h]，不可越界')
        if len(row)==5 and not isinstance(row[4],dict):raise ValueError(label+'第 5 项需为对象')


# A generic action alone cannot identify a target. Prefer a distinctive changed
# label, or a verified move from the input area into the conversation.
STOP=set('点击 打开 进入 一个 输入 我们 然后 就是 直接 这里 这个 现在 可以 一下 切换 换到 使用 已经 需要 自己 选择 点开'.split())
def intent(text):
    acts=set(ui.asks(text))
    if re.search(r'给.{0,5}(指令|命令)|发送|发给|发出|提交',text):acts.add('submit')
    return acts

def focus(e,meta,hits,moved):
    # Keep both the input and the resulting chat bubble for a submission.
    base=e.get('focus',[0,0,1000,1000])
    if moved or not hits:return base
    raw=meta['events'][int(e['id'].split('.e')[1])-1] if meta.get('events') else {}
    choices=[]
    for j,box in raw.get('labels',[]):
        score=len(set(hits)&qa.grams(e['added'][j]))
        if score:choices.append((score,box))
    if not choices:return base
    choices.sort(key=lambda v:-v[0])
    if len(choices)>1 and choices[0][0]==choices[1][0]:return base
    x,y,w,h=choices[0][1]
    W=min(base[2],max(480,w+190));H=min(base[3],max(250,h+195,round(W*meta['w']/meta['h']*.39)))
    return [max(base[0],min(base[0]+base[2]-W,round(x+(w-W)/2))),
            max(base[1],min(base[1]+base[3]-H,round(y+h*.5-H*.4))),W,H]

def propose(scan,index):
    pool=[]
    for src,events in sorted(scan.get('events',{}).items()):
        if index['screens'][src].get('history'):continue
        for e in events:
            words=' '.join(e['added'])
            if not words or qa.failed(words) or qa.risk(words) or qa.waiting(words):continue
            pool.append((e,qa.grams(words)-STOP))
    options=[];uncertain=[];gaps=[]
    for src,lines in scan['lines'].items():
        seq=index['takes'][src]['lines']
        for i,text in enumerate(lines):
            key=f'{src}.{i+1}'
            wants=intent(text)
            if not wants:continue
            if re.search('不要|不用|别再|无需|禁止|没法',text):continue
            ranked=[]
            duration=(seq[i+1][0] if i+1<len(seq) else seq[i][1])-seq[i][0]
            for e,grams in pool:
                common=wants.intersection(e['kinds'])
                if not common or duration<.48 or e['sample'][1]-e['sample'][0]>3*duration:continue
                if e.get('stationary_failure') and qa.affirmative(text):continue
                hits=sorted((qa.grams(text)-STOP)&grams)
                moved='submit' in wants and e.get('moved_text')
                if not hits and not moved:continue
                if 'submit' in wants and not (moved or 'submit' in common):continue
                score=len(hits)*3+len(common)+5*bool(moved)
                ranked.append((score,e['id'],dict(line=key,event=e['id'],rect=focus(e,index['screens'][e['id'].split('.')[0]],hits,moved),
                    why=(['输入内容移至上方'] if moved else [])+hits[:4])))
            ranked.sort(key=lambda x:(-x[0],x[1]))
            if not ranked:
                gaps.append(key)
                continue
            tie=len(ranked)>1 and ranked[0][0]-ranked[1][0]<=1
            if tie:uncertain.append(key)
            for _,_,row in ranked[:2 if tie else 1]:
                row['id']=key+'@'+row['event']
                options.append(row)
    takes={}
    for k,v in scan['lines'].items():
        flags=scan.get('speech',{}).get(k,{})
        takes[k]=dict(lines=len(v),restarts=len(flags.get('restarts',[])),echoes=len(flags.get('echoes',[])),
                      check_words=len(flags.get('differences',[])))
    return dict(takes=takes,candidates=options[:40],compare=uncertain[:30],no_event=gaps[:40],
                truncated=len(options)>40 or len(gaps)>40 or len(uncertain)>30,
                rule='候选只提示变化，需看原图。compare 有歧义，no_event 可手动看图选 views 或保留真人。picks 传 [id,核实所见]。')

def facts(s):
    x=re.sub(r'\s+','',unicodedata.normalize('NFKC',s)).lower()
    nums=re.findall(r'\d+(?:[.,]\d+)*(?:%|元|万|亿|毫秒|秒|分钟|小时|天|kg|ml|gb|mb|倍|折|件|种)?|[零〇一二两三四五六七八九十百千万亿]+(?:多|余)?(?:元|秒|分钟|小时|天|倍|折|件|种)',x)
    neg=re.findall(r'不是|不要|不用|不能|不支持|没有|没能|并非|不|未|没|无|失败|无法|禁止|别|从未',x)
    return nums,neg

def wording(old,new,key):
    if old==new:return
    if not isinstance(new,str) or not new.strip() or '\n' in new or '\r' in new:raise ValueError(key+' 需要非空单行字幕')
    if facts(old)!=facts(new):raise ValueError(key+' 数字、单位或否定关系变化，请核听后保留原话，勿猜改')
    claims=r'全网最低|销量第一|包治|根治|百分百|永久有效|绝对有效|零风险|无条件退款'
    if set(re.findall(claims,new))-set(re.findall(claims,old)):raise ValueError(key+' 不得新增原声没有的承诺')

def check_view(text,seen,key):
    s=qa.clean(seen)
    if qa.risk(seen) or qa.waiting(seen) or re.search('加载中|正在加载|等待加载|空白页面|白屏|黑屏|loading|正在缓冲',s):
        raise ValueError(key+' 涉及隐私、等待或空白，换有效证据或保留真人')
    if (qa.affirmative(text) and qa.failed(s)) or (qa.failed(text) and qa.affirmative(s)):
        raise ValueError(key+' 成败与口播矛盾，换画面或保留真人')

def canonical(brief,scan,index):
    picks=brief.pop('picks',[])
    if not isinstance(picks,list):raise ValueError('picks 应为数组')
    if picks:
        table={v['id']:v for v in scan.get('decision',{}).get('candidates',[])}
        views=brief.setdefault('views',[])
        if not isinstance(views,list):raise ValueError('views 应为数组')
        for pick in picks:
            if not isinstance(pick,list) or len(pick)!=2 or not isinstance(pick[0],str) or pick[0] not in table:
                raise ValueError('picks 需用本次 scan 的 [候选ID,核实所见]')
            row=table[pick[0]]
            views.append([row['line'],row['event'],pick[1],row['rect']])
    preflight(brief,scan,{k:len(v['windows']) for k,v in index['screens'].items()})
    order=brief['order']
    for name in ('trim','phrases'):
        if not isinstance(brief.get(name,{}),dict) or set(brief.get(name,{}))-set(order):
            raise ValueError(name+' 只能使用已选口播')
    by_line={}
    for k in order:
        raw=scan['lines'][k]
        span=brief.get('trim',{}).get(k,[1,len(raw)])
        if not isinstance(span,list) or len(span)!=2 or not all(type(n)==int for n in span) or not 1<=span[0]<=span[1]<=len(raw):
            raise ValueError(k+' 裁切句号越界')
        labels=[]
        for n in range(span[0],span[1]+1):
            key=f'{k}.{n}'
            label=brief.get('fix',{}).get(key,raw[n-1])
            wording(raw[n-1],label,key)
            by_line[key]=label
            labels.append(label)
        if k in brief.get('phrases',{}):
            words=brief['phrases'][k]
            if not isinstance(words,list) or not words or any(not isinstance(q,str) or not 1<=len(q.strip())<=18 for q in words):
                raise ValueError(k+' 分行不合法')
            wording(''.join(labels),''.join(words),k)
    keep=brief.get('keep',[])
    if not isinstance(keep,list) or any(not isinstance(k,str) or k not in by_line for k in keep) or set(brief.get('fix',{}))-set(by_line):
        raise ValueError('保留句或校字已被裁掉，核对 trim')
    zones={};unique={}
    for row in brief.get('views',[]):
        line,key,seen,rect=row[:4]
        opts=row[4] if len(row)>4 else {}
        if line not in by_line:raise ValueError(line+' 已被裁掉')
        check_view(by_line[line],seen,line)
        src,num=line.split('.')
        end=opts.get('until',line)
        if not isinstance(end,str) or end not in by_line or end.split('.')[0]!=src or int(end.split('.')[1])<int(num):
            raise ValueError(line+' until 必须在本段且不能倒序')
        part=opts.get('part',[0,1])
        if not isinstance(part,list) or len(part)!=2 or any(type(n) not in (float,int) for n in part) or not 0<=part[0]<part[1]<=1:
            raise ValueError(line+' part 需为 0 到 1 的递增范围')
        if len(row)==5 and not opts:row.pop()
        sig=json.dumps(row,sort_keys=True,ensure_ascii=False)
        if sig in unique:continue
        seq=index['takes'][src]['lines']
        l=int(num)-1;r=int(end.split('.')[1])
        lo=seq[l][0];hi=seq[r][0] if r<len(seq) else seq[-1][1]
        a,b=lo+(hi-lo)*part[0],lo+(hi-lo)*part[1]
        if any(a<y-1e-6 and b>x+1e-6 for x,y in zones.setdefault(src,[])):
            raise ValueError(line+' 同时安排多个示范，请只选一个或用 part 分时展示')
        zones[src].append((a,b));unique[sig]=(order.index(src),a,row)
    brief['views']=[v[2] for v in sorted(unique.values(),key=lambda v:v[:2])]
    for key in ('fix','keep','trim','phrases'):
        if not brief.get(key):brief.pop(key,None)
    if brief.get('arc') is True:brief.pop('arc')
    if brief.get('speech_auto') is False:brief.pop('speech_auto')
    return brief



def report(plan,index):
    """Compare actual post-QA edit choices, independent of the host's prose."""
    import hashlib
    def only(row,keys):
        return {k:row[k] for k in keys.split() if k in row}
    cuts=[];uncovered=[]
    for shot in plan['shots']:
        cut=only(shot,'take span captions')
        cut['views']=[only(v,'source sample span rect mode gap box before action166') for v in shot['views']]
        cuts.append(cut)
        for i,(start,end,text) in enumerate(index['takes'][shot['take']]['lines'],1):
            if start<shot['span'][0] or start>=shot['span'][1] or not intent(text):continue
            if not any(min(v['span'][1],end)>max(v['span'][0],start) for v in shot['views']):
                uncovered.append(shot['take']+'.'+str(i))
    payload={'cuts':cuts,'arc':plan.get('arc'),'sources':{k:v.get('digest') for role in ('takes','screens') for k,v in index[role].items()}}
    raw=json.dumps(payload,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()
    return dict(edit_id=hashlib.sha256(raw).hexdigest()[:20],shots=len(cuts),inserts=sum(len(c['views']) for c in cuts),
                check_uncovered=uncovered[:30],uncovered_count=len(uncovered))
