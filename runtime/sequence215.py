"""Compose from measured performances. Host path stays free of vision dependencies."""
import re
from difflib import SequenceMatcher

ITEM=re.compile(r'[\u4e00-\u9fff]{1,3}(?:盘|膏|乳|油|霜|液|笔|贴|粉|刷|杯|垫|仪|器|机|锅|瓶|包|筒|夹|盒|棒|袋|罐|镜|梳|套|刀|板|巾|膜|线|灯|架|扣|壳|链)|这(?:款|支|瓶|盒|个产品|件|双|把|罐|套)')
USE=re.compile('打上|打在|打[一两]层|涂|抹|擦|刷|拍开|推开|抹开|贴|晕开|揉|挤|按[下压]|抬起|打开|放进|装上|扣上|拧|抬手|倒进|取[出下]|拿起|套上|穿上|试[一试下]|对准|遮|高光|上脸|撕开|贴合|夹住|抬高')
OUT=re.compile('变得|看得出|看得到|明显|差[异别]|区别|效果|好看|好用|自然|舒服|干净|细腻|成功|方便|满意|喜欢|好[多了]|不见了|这样就|没有了|解决|对比|是不是|怎么样|搞定|完成|看起来|透亮|看一下')
BAD=re.compile('不吝|打赏|重来|重新录|忘词|重新说|手机号码|微信号|地址|身份证|密码|二维码|银行卡|合同|签名')
BLOCK=re.compile('假如|如果|千万别|别用|不要|不能|不用|错误|没用|不推荐|失败')
def key(t):
    return re.sub(r'^(?:这种|这个|那个|这款|一个|我的|我用|用了|用|的|个|种|款|把|是|这|那)','',t) or t

def lessons(data):
    """Pair non-replay demonstrations with nearby explanation, never with a fixed clock."""
    tokens={'shape':r'主体|轮廓|描[边遍]|产品出来|商品|实物|聚焦',
            'tool':r'手[势指]|跟.{0,4}动作|跟[到着随住]|跟[左右]|指向|轨迹',
            'response':r'反[差应]|情绪|转折|停顿|表情|留白|不动'}
    res={}
    for c in data.get('measured',[]):
        idx=c['id']
        if c.get('pedagogical_only') or c.get('replay_of') is not None or not 0<=idx<len(data.get('examples',[])):continue
        ex=data['examples'][idx];why=ex['explain']
        teacher=data['teacher']
        if not 0<=why<len(teacher):continue
        for role,pat in tokens.items():
            hits=[]
            for j in range(max(0,why-3),min(len(teacher),why+6)):
                if abs(teacher[j][0]-teacher[why][0])>9:continue
                label=teacher[j][2]
                if re.search('音效|音乐|配音',label):continue
                hits.extend((j,h) for h in re.findall(pat,label))
            if not hits:continue
            confidence=float(c.get('confidence') or 0)
            if confidence<.45:continue
            score=confidence+len(hits)*.55+sum(1 for j,_ in hits if j==why)+.6*bool(re.search(pat,c.get('purpose','')))
            if role not in res or score>res[role]['score']:
                res[role]=dict(score=round(score,3),demo=idx,reason=why,words=[v for _,v in hits],support=sorted(set(k for k,_ in hits)),duration=c.get('duration_frames') or 30)
    return res

def beat(text):
    if BAD.search(text):return None
    item=ITEM.search(text);use=USE.search(text);out=OUT.search(text)
    if item and not BLOCK.search(text):return 'show',key(item.group())
    if out:return 'response',out.group()
    if use and not BLOCK.search(text):return 'use',use.group()
    return 'connect',''

def similar(a,b):
    return a in b or b in a or SequenceMatcher(None,a,b).ratio()>.64

def held_name(text,contact):
    # A short noun at the end of a deictic demonstration can be outside the item lexicon.
    m=re.search('(?:用|拿|看|选|试)(?:这|那)[种款支个瓶盒把]([\u4e00-\u9fff]{2,5})$',text)
    if not m or not contact.get('grip') or not contact.get('outline'):return ''
    name=m[1]
    if OUT.search(name) or re.search('然后|方法|方式|时候|怎么|这样|那个|这个|一下|去|了|的',name):return ''
    return name

def orphan_risk(row,take):
    prefix=re.match(r'^第[二三四五六七八九十2-9]种(?:方法)?(?:就是)?(?=我|你可以)',row['text'])
    if not prefix:return False
    words=take.get('words') or []
    if row['j']>=len(words):return True
    spoken=''
    for a,b,w,conf in words[row['j']]:
        if spoken==prefix.group():return conf<.40 or not row['text'][len(spoken):].startswith(w)
        spoken+=w
    return True

def plan(data,pool,seconds,corrections):
    import story19
    if data.get('screens212') or not pool:return
    refs=lessons(data)
    if not refs:return
    ranked=[]
    for x in pool:
        t=x['t'];s=data['takes'][x['take']]
        m=next((v for v in s.get('creative_moments',[]) if v['sentence_index']==x['j']),{})
        c=m.get('contact214') or {}
        if not c or BAD.search(t) or len(t)<3 or re.search('^(啊|额|那|嗯)+$|[我这给然后你把就]$',t):continue
        question=bool(re.search(r'怎么.{1,5}的$',t))
        if t.endswith('的') and not question:continue
        role,k=beat(t)
        name=held_name(t,c)
        if name and not BLOCK.search(t):role,k='show',name
        if question:role,k='connect',''
        # Require both a spoken demonstration topic and a measured physical action.
        support=c.get('grip',0)+c.get('tool',0)+int(m.get('has_verified_object',False))*2
        hand=m.get('has_hand_motion') or support>0
        if role=='show' and not (hand or c.get('outline',0)):role='connect'
        if role=='use' and not hand:role='connect'
        score=min(1.3,len(t)*.075)+min(1.4,support*.32)+.4*bool(m.get('acting_events'))+.45*bool(c.get('face'))-.07*x['cost']
        acting=[z for z in m.get("acting_events",[]) if z.get("side")=="face" and z.get("confidence",0)>=.7
                and x['lo']-.1<=z.get("apex_t",-1)<=x['hi'] and z.get('release_t',0)>z['apex_t']]
        face=max(acting,key=lambda z:z['confidence'],default=None)
        import beats216
        if face and role in ('connect','use') and beats216.TURN.search(t) and not beats216.VETO.search(t):
            role='response'
        if face and role=='response':score+=.5*float(face['confidence'])
        ranked.append(dict(x,role=role,word=k,score=score,contact=c,action=hand,
                      face_event={k:face[k] for k in ('kind','apex_t','release_t','confidence')} if face else None))
    import discovery22
    continuous=discovery22.contiguous(data,pool,seconds,refs)
    if not continuous and not any(r['role']=='show' and r['action'] for r in ranked):return
    # Grow locally linked alternatives, with restart, contradiction and retake guards.
    paths=[]
    def standalone(a):
        return (a['role'] in ('show','use') and a['action'] and
                not (a['j'] and re.search(r'^(这个|然后|但是|所以|就是|也|再|它|还|直接)',a['t']))
                and not orphan_risk(a,data['takes'][a['take']]))
    for j,a in enumerate(ranked):
        if not standalone(a):continue
        if j+1<len(ranked):
            alt=ranked[j+1]
            if (alt['take']==a['take'] and alt['role']==a['role'] and standalone(alt)
                and similar(a['t'],alt['t']) and alt['score']>=a['score']):continue
        opts=[([a],a['score'],a['cost'])]
        for b in ranked[j+1:]:
            if b['i']-a['i']>18:break
            add=[]
            for seq,score,total in opts:
                prev=seq[-1]
                near=b['take']==prev['take'] and b['j']==prev['j']+1 and b['lo']-prev['hi']<1.45
                if total+b['cost']>seconds or len(seq)>=7 or b['i']-prev['i']>7:continue
                if prev['role']=='response' and not near:continue
                if any(similar(b['t'],r['t']) for r in seq):continue
                # Prefer an explicit persistence/contrast qualifier over a vague retake.
                if (not near and prev['take']==b['take'] and b['j']==prev['j']+2 and b['role']=='response'
                    and re.match('^(还是|依然|仍然|仍旧|却还是)',b['t'])):
                    bridge=next((r for r in ranked if r['take']==b['take'] and r['j']==b['j']-1),None)
                    if bridge and bridge['role']=='response' and bridge['t'][-4:]==b['t'][-4:] and not re.search('不|没|无',bridge['t']):
                        add.append((seq+[b],score+b['score']+3.7,total+b['cost']))
                if not near:
                    if b['take']==prev['take'] or b['j']!=0 or b['role']=='connect':continue
                    if re.match('^(而且|所以|但是|然后|再|也|它|还有|接着|这样)',b['t']):continue
                    if b['role']=='show' and any(r['role']=='show' for r in seq):continue
                    if not (story19.words(b['t']) & set().union(*(story19.words(r['t']) for r in seq))):continue
                restart=re.search('第[一二三四五12345][种个步]',b['t'])
                if restart and not near:continue
                gain=b['score']+1.45*near+.9*(b['role']!=prev['role'])-1.35*(not near)-1.6*(b['role']=='connect')
                add.append((seq+[b],score+gain,total+b['cost']))
            opts=sorted(opts+add,key=lambda v:-v[1])[:28]
        for seq,score,cost in opts:
            roles=set(x['role'] for x in seq)
            if len(seq)>1 and seq[-2]['role']==seq[-1]['role']=='response' and len(seq[-1]['t'])>=4 and seq[-1]['t'][-4:]==seq[-2]['t'][-4:]:continue
            if len(seq)<2 or 'show' not in roles or len(roles-{'connect'})<2 or seq[-1]['role']=='connect':continue
            if not any(x['role']=='show' and x['action'] for x in seq):continue
            score+=3*(seq[-1]['role']=='response')+2*('use' in roles)+1.5*('show'==seq[0]['role'])
            score+=seq[0].get('editorial28',{}).get('weight',0)
            if seq[-1]['role']=='response' and any(len(r['word'])>=2 and r['word'] in seq[-1]['t'] for r in seq if r['role']=='show'):
                score+=2.4
            paths.append((score,seq,cost))
    if not paths and not continuous:return
    use_continuous=bool(continuous and (not paths or continuous[0]>max(p[0] for p in paths)*.65
        or data['takes'][continuous[1][0]['take']].get('source_text22')))
    score,seq,cost=continuous if use_continuous else max(paths,key=lambda v:v[0])
    # Recover an earlier question only if it mentions the demonstrated region,
    # is supported by a visible presenter and agrees with the spoken result.
    if not use_continuous and seq[0]['role']=='show':
        area=r'眼|眉|鼻|唇|脸|皮肤|头发|头皮|衣服|鞋|桌面|相机|屏幕|杯|锅|厨房|牙齿|肩|腰|手臂|车窗'
        seent=set(re.findall(area,''.join(x['t'] for x in seq)))
        choices=[]
        for row in ranked:
            if row['i']>=seq[0]['i'] or row['cost']+cost>seconds or not row['contact'].get('face'):continue
            if not re.search(r'[吗呢？?]|为什么|怎么',row['text']):continue
            # Specific how-to questions need the same demonstrated action and its outcome.
            how=re.search('怎么(?:去|来)?(.{1,2})',row['t'])
            match_action=bool(how and USE.fullmatch(how[1][0]) and seq[-1]['role']=='response'
                and any(r['role']=='use' and r['contact'].get('face') and r['action'] and how[1][0] in r['t'] for r in seq)
                and re.search(area,row['t']) and not BLOCK.search(row['t']))
            if not seent.intersection(re.findall(area,row['t'])) and not (match_action and not seent):continue
            relevant=story19.words(row['t']) & story19.words(seq[-1]['t'])
            if len(relevant)<2 and not match_action:continue
            choices.append(row)
        if choices:
            q=max(choices,key=lambda r:r['score'])
            seq=[dict(q,role='connect',word='')]+seq
            cost+=q['cost']
    shots=[]
    for i,row in enumerate(seq):
        role=row['role']
        kind={'show':'shape','use':'tool','response':'response','connect':'link'}[role]
        arc={'show':'detail','use':'detail','response':'payoff','connect':'flow'}[role]
        tr=story19.transfer(data,arc)
        ref=refs.get(kind)
        if ref:
            tr.update(demo=ref['demo'],reason=ref['reason'],reference_frames=ref['duration'],
                      seen='示范与相邻讲解涉及'+ '、'.join(ref['words'][:4]),
                      why={'show':'核对品名出现时的展示动作，仅在能追踪真实外轮廓时引导视线',
                           'use':'动作方向由人物实拍决定，手部遮挡或动作中断即停',
                           'response':'原声给出感受，让观众看到表情和原始效果'}[role])
        text=row['text']
        omit=''
        prefix=re.match(r'^第[二三四五六七八九十2-9]种(?:方法)?(?:就是)?(?=我|我们|你可以)',text)
        if prefix and not any(re.search('第.种',v['t']) for v in seq[:i]):
            take=data['takes'][row['take']]
            words=take.get('words',[])
            raw=take['lines'][row['j']][2]
            if row['j']<len(words) and raw.startswith(prefix.group()):
                phrase=''
                for a,b,w,conf in words[row['j']]:
                    if phrase==prefix.group() and conf>=.40 and w.startswith(text[len(phrase)]):
                        omit=phrase
                        text=text[len(omit):]
                        break
                    phrase+=w
        label=story19.caption(text)
        if role=='use' and row['contact'].get('tool') and len(label)>=9 and '|' not in label:
            # Keep a moving hand clear by paging at a verb phrase with aligned words.
            bounds=set()
            words=data['takes'][row['take']].get('words',[])
            line=words[row['j']] if row['j']<len(words) else []
            for j in range(1,len(line)):
                if min(line[j][0]-row['lo'],row['hi']-line[j][0])>=.70:
                    bounds.add(len(story19.norm(''.join(w[2] for w in line[:j]))))
            slots=[j for j in bounds if 4<=j<=len(label)-4 and re.match('去|来|再|把|给|然后|接着|就',label[j:])]
            if slots:
                j=min(slots,key=lambda j:abs(len(label)-2*j))
                label=label[:j]+'|'+label[j:]
        if '|' not in label:
            for boundary in re.finditer('给我|给你|然后|接着|但是',text):
                if 5<=boundary.start()<=len(text)-4:
                    label=story19.caption(text[:boundary.start()])+'|'+story19.caption(text[boundary.start():])
                    break
        kw=row['word'] if row['word'] in row['t'] and role!='response' else ''
        shots.append(dict(take=row['take'],first=row['j'],last=row['j'],captions=[label],focus='compose',
                      arc=arc,intent=dict(show='product',use='demonstrate',response='reaction',connect='explain')[role],
                      keyword=kw,anchor=kw,cue='none',performance215=dict(omit=omit,onset_span=round((b-a)*30) if omit else 0,beat=role,observed=row['contact'],
                      support=ref,face_event=row['face_event'],predecessor=i-1 if i else None),**tr))
    import beats216
    beats216.apply(data,seq,shots)
    return dict(version='22.2' if use_continuous else '21.6',strategy='continuous_demo' if use_continuous else 'performance_sequence',ranking206={},target_s=seconds,shots=shots,
                eligible=len(pool),estimated_s=round(cost,2),corrections=corrections,score=round(score,3),calibration='relative')


def isolated_onset(power,first,span):
    # A recognizer can assign the previous vowel to a long initial syllable.
    # Require a distinct trough and a second attack within that single word.
    start=min(range(max(0,first-2),min(len(power),first+2)),key=lambda k:power[k]+.0001*abs(k-first))
    end=min(len(power)-4,first+min(14,span-3))
    for i in range(first+3,end):
        peak=max(power[first:i])
        if peak>.002 and max(power[i:i+2])<peak*.2 and max(power[i+2:i+6])>peak*.35:
            return i
    return start
