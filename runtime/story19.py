"""Extractive dialogue arcs. No source names, per-take shot lists or preset timelines."""
import re, difflib
from collections import Counter

num=r'(?:[一二两三四五六七八九十百千万零]+\d*|[0-9]+(?:[.]\d+)?)(?:分钟|秒钟|秒|块钱|小时|天|万元|元|件|次|倍|斤|克|折|%|岁|年|个)'
money=r'(?:[一二两三四五六七八九十]+[万千百][零一二两三四五六七八九十千百]*|[0-9]{3,6})'
hook=r'最[^，。？！, ]{1,4}的|没想到|竟然|居然|没见过|到底|凭什么|怎么可能|真的吗|为什么|千万别|万万没想到'
question=r'多少[钱]?|价[格钱]|贵不贵|便不便宜|多贵|什么价|什么型号|多长时间|多久|多大'
detail=r'都是.{1,3}色|摸起来|看起来|闻起来|手感|细节|大小|质感|材质|仔细看|软软|可爱|眼睛|颜色|看这|看这里|特别|像.{1,4}一样'
decision=r'就这[一个款件只套种]|买单|拿下|决定了|就选|就要这|搞定|选好|决定买|选它|成交|就它'
reaction=r'圆梦|实现了|太.{1,4}了|真香|终于|成功了|喜欢了|胜利|太值|找到了|好了耶|好开心|太棒|好幸福|找到.{1,3}了|完美|爱了'
risk=r'电话|手机号|身份证|签个字|地址|二维码|银行卡|微信号|录上了|重来|再录|重新拍|没录|[0-9]{7}'
def norm(t):return re.sub(r'[^\w%]','',t)
def match(p,t):return bool(re.search(p,t))
def words(t):
    return {t[j:j+2] for j in range(len(t)-1)}-set('这个 那个 然后 我们 你们 他们 一个 真的 现在 可以 不是 就是 一下 还是 那就 因为 直接'.split())

def caption(t):
    t=re.sub('[,，。！？?!、 ]+',' ',t.strip()).strip()
    if not t or len(t)>38:return ''
    if len(t)<=15 and ' ' in t:
        parts=t.split()
        if len(parts)==2 and min(map(len,parts))>=3:return '|'.join(parts)
    out=[]
    while len(t)>15:
        n=min(14,round(len(t)/((len(t)+13)//14)))
        k=max(range(max(4,n-3),min(16,len(t)-3)),key=lambda j:10*(t[j]==' ')+3*match(r'^(但|然后|我|你|那|就|还|是|都|因为|再|不)',t[j:])-abs(j-n)-12*any(t[j-a:j-a+len(word)]==word for word in ('什么时候','为什么','怎么','哪里','多少','什么','时候','这个','那个','已经','一份','直接','可以','全部','排版','文档','格式','排好版','行距','字号') for a in range(1,len(word)) if j>=a)-9*(t[j-1].isascii() and t[j-1].isalnum() and t[j].isascii() and t[j].isalnum()))
        out.append(t[:k].strip());t=t[k:].strip()
    return '|'.join(out+[t])

def anchor(t,role,common):
    patterns={'hook':[hook,question],'reveal':[money,num],'turn':[decision],'answer':[r'不看.{1,3}格|喜欢就.{1,2}|没关系|不在乎|当然|肯定|不需要|不可能|不用.{1,2}',question],
              'detail':[r'[\u4e00-\u9fff]{0,1}(?:眼睛|爪子|手感|材质|质感)|.{1,2}色的|.{1,2}一样',detail],'payoff':[reaction]}
    if role in ('question','flow'):return ''
    for p in patterns.get(role,[])+[num,decision,reaction]:
        m=re.search(p,t)
        if m and 2<=len(m[0])<=8:return m[0]
    return ''

def transfer(data,role):
    if data.get('source_only21') is True:
        return dict(demo=None,reason=None,seen='仅依据本轮实拍素材',why=WHY[role]+'。依据原片上下文',reference_frames=30)
    cards=[c for c in data['measured'] if not c.get('pedagogical_only') and c.get('replay_of') is None and 0<=c['id']<len(data['examples'])]
    if not cards:raise ValueError('未找到可核实的原示范，需复核参考片')
    goal={'hook':'开头|注意力|聚集','detail':'主体|位置|跟随|细节','question':'引导|注意力','answer':'喜剧|情绪|反差','turn':'强调|放大|转折','reveal':'主体|强调|视觉','payoff':'不动|保持|情绪|喜剧'}.get(role,'稳定|不动')
    def score(c):
        s=data['teacher'][data['examples'][c['id']]['explain']][2]
        purpose=c.get('purpose','')
        connection={'hook':'开场|开头|注意力','question':'留白|原声','answer':'动态标题|喜剧|反差','detail':'点名|实物|跟随','turn':'推进|放大','reveal':'大号|标题|强调','payoff':'保持|稳定'}.get(role,'稳定')
        return 3*match(connection,purpose)+2*match(goal,s)+match(goal,purpose)+.5*bool(c.get('person_stable') and role=='payoff')+float(c.get('confidence') or 0)*.3
    c=max(cards,key=score)
    purpose=c.get('purpose') or '依据画面重心引导观看注意力'
    return dict(demo=c['id'],reason=data['examples'][c['id']]['explain'],seen=purpose,why=WHY[role]+'。'+purpose,reference_frames=c.get('duration_frames') or 30)
WHY=dict(hook='先听反常判断，把悬念交给下一句',question='保留完整提问，让下一句有回应对象',answer='接住前句反问，保留真实回答节奏',detail='回到现场细节，解释人物为什么会这样选择',turn='保留作出决定的原声，承接前面展示',reveal='量化回答前面的疑问，不能先泄露结果',payoff='保留当事人反应，让结果自然落地',flow='沿用原声顺序，补齐上下文')

def plan(data,brief,policy=None):
    import editor206
    corrections=brief.get('corrections',{})
    if not isinstance(corrections,dict) or len(corrections)>80 or any(not isinstance(v,str) or not k or len(k)>18 or len(v)>18 for k,v in corrections.items()):raise ValueError('校字仅接受短词映射')
    duration=max(8,min(60,float(brief.get('seconds',26))))
    pool=[]; tokens=Counter(); by={}
    for take,s in data['takes'].items():
        for j,(l,h,raw) in enumerate(s['lines']):
            text=raw
            for a,b in corrections.items():text=text.replace(a,b)
            t=norm(text)
            if match('逐字稿|字幕由',t) or match(risk,norm(raw)+ ' '+t) or not caption(text) or h-l>(9 if data.get('screens212') else 6.2) or h-l<.24:continue
            row=dict(take=take,j=j,lo=l,hi=h,t=t,text=text,i=len(pool),cost=h-l+.12)
            pool.append(row);by[take,j]=row; tokens.update(words(t))
    if not any(t['lines'] for t in data['takes'].values()):
        return editor206.silent_plan(data,duration)
    prefs=(policy or {}).get('editorial28')
    if prefs is not None:
        import editorial28
        editorial28.annotate(pool,data,prefs)
    if brief.get('presentation','auto')=='auto' and not brief.get('evidence') and not brief.get('motion20'):
        if data.get('screens212'):
            import screen212,creative213
            chosen=creative213.story(data,pool,duration,corrections)
            if chosen:return chosen
            chosen=screen212.procedure(data,pool,duration,corrections)
            if chosen:return chosen
        import sequence215
        chosen=sequence215.plan(data,pool,duration,corrections)
        if chosen:return chosen
        import director208
        chosen=director208.procedure(data,pool,duration,corrections)
        if chosen:
            import intent209
            return intent209.enrich(data,chosen)
    common=[w for w,n in tokens.most_common(16) if n>=3]
    # Price/reveal, question/answer, demonstrations and reactions compete without
    # reordering dialogue, scoring evidence on both sides of a proposed cut.
    def after(x,n=1):
        y=by.get((x['take'],x['j']+n))
        return y if y and y['lo']-x['hi']<1.15 else None
    def quality(x):
        take=data['takes'][x['take']]
        strength=take.get('scene_summary',{}).get('creative_potential',{}).get('overall_score',0)
        moment=next((m for m in take.get('creative_moments',[]) if m['sentence_index']==x['j']),{})
        action=.35*bool(moment.get('has_hand_motion'))+.28*bool(moment.get('acting_events'))+.35*bool(moment.get('has_verified_object'))
        return 1.6*(editor206.visual(take,x['j'])[0]-.5)+action+min(1,float(strength or 0)/100)+.45*min(2,len(words(x['t']).intersection(common))) - .22*x['cost']
    def options(x):
        t=x['t']; y=after(x); nxt=y['t'] if y else ''
        reading=x.get('editorial28',{})
        if reading.get('pair') and y:
            yield 'hook',3.2+reading['weight']
        if by.get((x['take'],x['j']-1),{}).get('editorial28',{}).get('pair'):
            yield 'turn',3.1
        if len(t)<3 or match('逐字稿|字幕由|感谢观看|点赞关注',t):return
        if match(hook,t) or match(question,t) or x['j']==0:
            yield 'hook',3*match(hook,t)+2*match(question,nxt)+1.2*(x['cost']<=3.5)+.6*match('没|不|最',t)+reading.get('weight',0)
        if match(question,t):yield 'question',3+match('没|还|不',t)
        if match(r'不看|喜欢就|不用|对呀|我就|当然|我喜欢|我想|没关系|我觉得',t):yield 'answer',2+match('就|不',t)
        if match(detail,t):yield 'detail',2.3+match('看|是|像',t)+match('喜欢|圆梦|我想',nxt)
        if match(decision,t):yield 'turn',3.2+.5*match('直接|就',t)
        if match(money+'|'+num,t) and not match('^(一个|一次|一天)$',re.search(money+'|'+num,t)[0]):yield 'reveal',2+2*match(money,t)+match('是|只要|一共',t)
        if match(reaction,t):yield 'payoff',2.5+match(reaction,nxt)+match('终于|成功|圆梦|胜利',t)
        yield 'flow',.15
    seqs=[(0,[],0)]
    order=['hook','question','answer','detail','turn','reveal','payoff']
    for x in pool:
        proposals=[]
        for role,val in options(x):
            if role=='flow':continue
            for score,seq,cost in seqs:
                if not seq and role!='hook':continue
                if seq:
                    prior,prev=seq[-1]
                    if prev.get('editorial28',{}).get('pair') and after(prev)!=x:continue
                    if order.index(role)<=order.index(prior):continue
                    if role=='question' and (x['take']!=prev['take'] or x['j']!=prev['j']+1):continue
                    if role=='answer' and (prior not in ('hook','question') or after(prev)!=x):continue
                    if role=='reveal' and any(match('贵|价|多少钱|便宜',z['t']) for _,z in seq) and not match(money+'|元|块钱|折',x['t']):continue
                    if role=='reveal' and not any(match(question+'|贵|便宜|价格|时间|第几|几次|多大',z['t']) for _,z in seq):continue
                    if role=='payoff' and prior=='reveal' and (prev['take']!=x['take'] or x['lo']-prev['hi']>18):continue
                    if role=='payoff' and prior not in ('turn','reveal','detail','answer'):continue
                    if any(difflib.SequenceMatcher(None,x['t'],z['t']).ratio()>.73 for _,z in seq):continue
                    if x['i']<=prev['i']:continue
                if cost+x['cost']>duration:continue
                linkage=0
                if seq:
                    linkage=.8*(after(prev)==x)+min(1.4,.55*len(words(prev['t'])&words(x['t'])))
                    if role=='answer' and prior=='question':linkage+=2
                    if role=='reveal' and any(match(question,z['t']) for _,z in seq):linkage+=2
                    if prev['take']!=x['take']:linkage-=.55
                proposals.append((score+val+quality(x)+linkage,seq+[(role,x)],cost+x['cost']))
        # retain per-stage alternatives; a cheap early branch must survive for later answers
        bins=Counter(); best=[]
        for entry in sorted(seqs+proposals,key=lambda p:-p[0]):
            key=entry[1][-1][0] if entry[1] else ''
            if bins[key]<12:best.append(entry);bins[key]+=1
        seqs=best
    score,seq,cost=max((p for p in seqs if not p[1] or not p[1][-1][1].get('editorial28',{}).get('pair')),key=lambda p:p[0])
    retake,ranking=editor206.select(data,pool,duration)
    if retake and len(ranking)>1:
        seq=[(editor206.role(data['takes'][x['take']],x),x) for x in retake]
        cost=sum(x['cost'] for x in retake)
        score=ranking[retake[0]['take']]['total']
    elif len(seq)<3 or (len(seq)>1 and not any(a in ('answer','turn','payoff','reveal') for a,_ in seq)):
        # single topic without a turn: contiguous speech only
        seq=[];cost=0
        def track_score(k):
            keep=[z for z in pool if z['take']==k]
            evidence=sum(editor206.visual(data['takes'][k],z['j'])[0] for z in keep)/len(keep)
            return .75*evidence+.25*min(1,sum(len(z['t']) for z in keep)/60)
        scores={k:track_score(k) for k in {z['take'] for z in pool}}
        for x in sorted(pool,key=lambda x:(-scores[x['take']],x['take'],x['j'])):
            if seq and after(seq[-1][1])!=x:break
            if cost+x['cost']>duration:break
            if x.get('editorial28',{}).get('pair') and (not after(x) or cost+x['cost']+after(x)['cost']>duration):break
            seq.append(('flow',x));cost+=x['cost']
    shots=[]
    for i,(role,x) in enumerate(seq):
        group=[x]; stop=seq[i+1][1]['i'] if i+1<len(seq) else len(pool)
        if role in ('detail','turn','payoff'):
            for _ in range(3):
                y=after(group[-1])
                if not y or y['i']>=stop or cost+y['cost']>duration:break
                if not ((role=='turn' and len(y['t'])<=3 and match('^[嗯恩好对行啊]',y['t'])) or match(detail+'|'+reaction+'|我想|喜欢|^你可以看|^你看|^对呀|^可以$|^好$|^没错',y['t']) or (len(y['t'])<=3 and after(y) and match(detail,after(y)['t']))):break
                if match(question,y['t']) or match('但是|不过|谢谢',y['t']):break
                if sum(z['cost'] for z in group)+y['cost']>6.5:break
                group.append(y);cost+=y['cost']
        key=anchor(x['t'],role,common)
        captions=[caption(z['text']) for z in group]
        if role=='reveal' and key and norm(x['text']).endswith(key):
            # Do not subtitle a numeric answer during the setup of the line.
            setup=norm(x['text'])[:-len(key)]
            if 2<=len(setup)<=15:captions[0]=setup+'|'+key
        shots.append(dict(take=x['take'],first=x['j'],last=group[-1]['j'],captions=captions,focus='compose',arc=role,
            intent=dict(hook='introduce',question='explain',answer='contrast',detail='demonstrate',turn='result',reveal='result',payoff='reaction',flow='explain')[role],
            keyword=key,anchor=key,cue='none',document_context=any(match('合同|签字|签名|单据|证件|表格|单子|签个字',z['t']) for z in pool if z['take']==x['take'] and 0<=x['lo']-z['lo']<=24),**transfer(data,role)))
    if not shots:raise ValueError('没有足够的可用原声')
    for shot in shots:
        t=data['takes'][shot['take']]
        j=shot['first']
        value,acts,objs=editor206.visual(t,j)
        shot['analysis206']=dict(strength=round(value,4),acting=[a['kind'] for a in acts],objects=[a.get('track_id') for a in objs],check_words=j in t.get('audio206',{}).get('low',[]))
        if len(ranking)>1:
            shot['why']=('保留实测人物反应，给表情留白' if shot['intent']=='reaction' else '保留已核实的物体展示' if objs else '保持同一拍次的叙事连续，不切换无关画面')
    import director207
    if brief.get('presentation','auto')=='auto':director207.arrange(data,shots)
    return dict(version='20.7',ranking206=ranking,shots=shots,eligible=len(pool),target_s=duration,estimated_s=round(cost,2),strategy='visual_retake' if len(ranking)>1 else 'ordered_dialogue' if seq[0][0]!='flow' else 'continuity',score=round(score,3),calibration='ranking only',corrections=corrections)
