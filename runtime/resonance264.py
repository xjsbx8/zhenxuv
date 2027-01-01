"""Compare host-proposed language against the shots actually selected, without rendering."""
import re
import vlog244 as voice
from vlog246 import pressure, PRIVATE
from vlog23_plan import text
from vlog23_dialogue import words
from vlog23_transfer import domain, matches
from vlog24 import INDEX, PAIRS, DOM

FORMAT = dict(entry='观众也熟悉的动作或处境原词，至少两字',
              point='去掉修辞后的意思，含 entry 和 answer',
              answer='结尾回应词，至少两字',
              alternatives=['同一处境的另一种开场，含 entry，至少一句直述'],
              analogy=dict(concept='跨领域概念',field='来源领域',mapping='含概念及开场、转折两处 cue 的共同机制',
                           limit='哪里不能类推'))
GUIDE = ('每个 idea 写 connection。想象观众会想起哪件自己的小事，不代写观众反应。'
         '先找具体处境，再想另一件结构相似的事，试试换掉关键画面这句话还成不成立。'
         '不限定题材、句式和情绪。hook/pivot/close 各一条，cue 分别写进 tension/turn/ending。'
         'entry 同时出现在 viewer、tension、point 和每个首句。answer 写进 point、ending 和收尾 meaning，收尾可无字。'
         '首选放 hook 的 line，另交 1–2 种不同说法（每句三秒读完，除入口还需有画面或观点依据）。'
         '类比仅用于候选首句，有明确映射才填 analogy，否则省略此键，允许全是直述。'
         '不编造人生经历，不写互动口号。真实观察不足就停止。')
LIVE_GUIDE = ('优先找观众也做过的小动作、预期和实际结果的落差。核对同一拍次前后原话和画面，'
              '检验去掉后句是否会曲解意思。不要替人物写台词，线索不能证明因果。')

def dialogue(data):
    """Surface nearby verbatim reversals, without joining different takes or generating text."""
    from potential263 import similarity
    ranked=[]
    for take,source in data.get('takes',{}).items():
        lines=source.get('lines',[])
        acting={m.get('sentence_index') for m in source.get('creative_moments',[])
                if m.get('acting_events') or m.get('has_hand_motion')}
        for j,(start,end,opening) in enumerate(lines):
            if len(plain(opening))<4 or PRIVATE.search(opening) or pressure(opening):continue
            for k in range(j+1,min(j+3,len(lines))):
                lo,hi,outcome=lines[k]
                if lo<end-.15 or lo-end>6 or hi-start>15:continue
                context=[v[2] for v in lines[j:k+1]]
                if any(PRIVATE.search(x) or pressure(x) for x in context):continue
                if len(plain(outcome))<3 or similarity(opening,outcome)>.65:continue
                relations=[r for a,b,r,_ in PAIRS if any(matches(a,opening)) and any(matches(b,outcome))]
                turn=bool(re.search('结果|反而|原来|到头来|没想到|其实|却|才发现|但是|偏偏',outcome))
                setup=bool(re.search('以为|本来|明明|每次|好不容易|想要|总是|最怕|怎么|为什么|难道|是不是',opening))
                if not relations and not (setup and turn):continue
                # Adjacent statements are clues only. Never label a causal relation from proximity.
                evidence=sorted(acting.intersection(range(j,k+1)))
                value=2*bool(relations)+int(setup and turn)+bool(evidence)-.2*(k-j-1)
                ranked.append((value,dict(take=take,first=j,last=k,quotes=context,
                                relation=relations,action_lines=evidence)))
    result=[]
    for _,r in sorted(ranked,key=lambda v:(-v[0],str(v[1]['take']),v[1]['first'])):
        if any(similarity(q['quotes'][0],r['quotes'][0])>.65 or
               (q['take']==r['take'] and q['last']>=r['first'] and r['last']>=q['first']) for q in result):
            continue
        result.append(r)
        if len(result)==3:break
    return result

def enabled(policy):
    return bool(policy and policy.get('resonance264'))

def plain(s):
    return voice.key(s)

def check_language(line):
    if pressure(line) or PRIVATE.search(plain(line)) or voice.FILLER.search(line):
        raise ValueError('去掉标题党、宣传套话、互动要求或隐私信息')
    if re.search('你一定也|你肯定也|所有人都|每个人都会|谁看了都|看哭了多少人',line):
        raise ValueError('不要替观众预设反应')

def exact(row,keys):
    if not isinstance(row,dict) or set(row)!=set(keys):
        raise ValueError('请按 connection 格式提交，禁止自填评分或反馈')

def analogy(raw,first,change,seen):
    exact(raw,FORMAT['analogy'])
    d={k:text(v,18 if k in ('concept','field') else 90) for k,v in raw.items()}
    concept=d['concept']
    if min(len(plain(concept)),len(plain(d['field'])))<2 or concept in ''.join(seen):
        raise ValueError('类比不能只是给画面里的对象换标签')
    if any(x not in d['mapping'] for x in (concept,first,change)):
        raise ValueError('类比没有解释两处画面的共同机制')
    if len(plain(d['limit']))<5 or plain(d['limit'])==plain(d['mapping']):
        raise ValueError('请说明类比失效的边界')
    if d['field'] in DOM.get(domain([dict(early=seen[0],late=seen[1])]),()):
        raise ValueError('类比领域与素材过近')
    relations={r for a,b,r,_ in PAIRS if any(matches(a,seen[0])) and any(matches(b,seen[1]))}
    for name,field,rs,_ in INDEX:
        if concept==name and (field!=d['field'] or relations and relations.isdisjoint(rs.split())):
            raise ValueError('概念与真实变化不匹配')
    return d

def context(idea):
    c=idea.get('connection')
    if not isinstance(c,dict):raise ValueError('开放创作需要 connection，说明谁会想起什么')
    exact(c,set(FORMAT) if 'analogy' in c else set(FORMAT)-{'analogy'})
    entry,answer,point=text(c['entry'],18),text(c['answer'],18),text(c['point'])
    if min(len(plain(entry)),len(plain(answer)))<2 or entry in answer or answer in entry:
        raise ValueError('明确不同的入口和回应')
    for part in ('viewer','tension'):
        if entry not in text(idea.get(part),160):raise ValueError('入口没有落到观众的具体处境')
    if entry not in point or answer not in point or answer not in text(idea.get('ending'),160):
        raise ValueError('去掉修辞后，主旨和结尾需要回应同一件事')
    if len(plain(idea['viewer'].replace(entry,'')))<2:raise ValueError('请写观众会想起的具体时刻')
    if min(len(plain(idea['viewer'])),len(plain(point)))<5:
        raise ValueError('需要能讲清经历和收获的具体内容')
    if plain(point)==plain(idea['viewer']):raise ValueError('主旨没有推进观众处境')
    check_language(text(idea.get('topic'),48))
    check_language(point)
    rows=idea.get('readings')
    if not isinstance(rows,list) or not all(isinstance(r,dict) for r in rows):raise ValueError('缺少读法')
    core=[]
    for role,field in zip(('hook','pivot','close'),('tension','turn','ending')):
        subset=[r for r in rows if r.get('role')==role]
        if len(subset)!=1:raise ValueError('每个角度各需一条开头、转折和收束')
        row=subset[0]
        if text(row.get('cue'),32) not in text(idea.get(field),160):
            raise ValueError('叙事依据未落到画面 '+field)
        core.append(row)
    if answer not in text(core[2].get('meaning'),45):
        raise ValueError('收尾画面没有回应主旨')
    other=c['alternatives']
    if not isinstance(other,list) or not 1<=len(other)<=2:
        raise ValueError('请附一到两种不同的开场说法')
    return c,core,[core[0].get('line')]+other

def verify_plan(plan,review):
    """Recheck after semantic reranking. Literal captions can have been dropped."""
    actual=[(s['role'],s['id']) for s in plan['shots'] if s['role'] in ('hook','pivot','close')]
    if actual!=list(zip(('hook','pivot','close'),review['ids'])):
        raise ValueError('入选画面变化，请重新核对观众处境')
    first=plan['shots'][0]
    start,end,_,_,lines=plan['captions'][0]
    if ''.join(lines)!=review['line'] or end>first['n'] or start+review['read_frames']>min(90,end):
        raise ValueError('实际开场字幕变化或三秒内读不完')
    for caption in plan['captions'][1:]:
        line=''.join(caption[-1])
        check_language(line)
        if plain(line)==plain(review['line']):raise ValueError('正文重复首句')

def assess(plan,idea,c,core,facts,line):
    ids=[r['id'] for r in core]
    first,change,last=[r['cue'] for r in core]
    seen=[facts[k]['seen'] for k in ids]
    entry,answer,point=c['entry'].strip(),c['answer'].strip(),c['point'].strip()
    check_language(line)
    if entry not in line or len(plain(line.replace(entry,'')))<2:
        raise ValueError('开场缺少生活入口或具体表达')
    if plain(line) in {plain(x) for x in seen+[idea['ending']]}:
        raise ValueError('开场只复述画面或重复结论')
    bridge=None
    raw=c.get('analogy')
    if 'analogy' in c:
        if not isinstance(raw,dict):raise ValueError('类比请说明共同机制和边界')
        concept=text(raw.get('concept'),18)
        if concept in line:
            if concept in entry or entry in concept:raise ValueError('类比与入口没有区分')
            bridge=analogy(raw,first,change,seen)
            if concept in point:raise ValueError('请用直白的话还原观点')
    rest=line.replace(entry,'')
    links=words(rest)
    visible=[links & words(s.replace(entry,'')) for s in seen]
    if entry not in ''.join(seen) and not any(visible) and not bridge and not (
            words(idea['viewer'].replace(entry,'')) & words(' '.join(seen)) or
            words(point.replace(entry,'')) & words(' '.join(seen))):
        raise ValueError('开场与观众处境缺少实拍细节，请试换景后是否仍成立')
    if not bridge and not any(visible) and not links & words(point.replace(entry,'')):
        raise ValueError('除处境词外，开场与画面或观点没有联系')
    digits=set(re.findall(r'\d+',line+' '+point))
    if digits-set(re.findall(r'\d+',' '.join(seen))):raise ValueError('开场或主旨数字没有证据')
    # Contrastive check against *other* observations, without using subject names as emotional labels.
    distinct=[]
    for k,cue in zip(ids,(first,change,last)):
        if not any(cue in f['seen'] for j,f in facts.items() if j!=k):
            distinct.append(k)
    opening_hits=words(line)&words(seen[0])
    specific=opening_hits-set().union(*(words(f['seen']) for j,f in facts.items() if j!=ids[0]))
    read=round(30*(.52+voice.units(line)/6.2))
    result=dict(entry=entry,point=point,answer=answer,line=line,ids=ids,read_frames=read,
                association=bridge,distinct=distinct,opening_detail=sorted(specific))
    verify_plan(plan,result)
    # Narrative plausibility, not a forecast of audience behavior. No bonus for using a metaphor.
    experience=words(idea['viewer'].replace(entry,''))
    recalled=experience & (links | words(idea['turn']) | words(point.replace(entry,'')))
    result['viewer_links']=sorted(recalled)
    result['signals']=dict(visible_entry=entry in seen[0],specific_entry=bool(specific),
                           viewer_detail=bool(recalled),
                           turn_supported=bool(visible[1] or bridge or change in point),
                           payoff_visible=answer in seen[2] or any(
                               cap[0]>=plan['shots'][-1]['at'] and answer in ''.join(cap[-1])
                               for cap in plan['captions']),
                           replaceability_check=len(distinct)/3)
    return result

def compare(req,cards,facts,idea,evaluate):
    if not isinstance(idea,dict):raise ValueError('选题必须是对象')
    c,core,lines=context(idea)
    base={k:v for k,v in idea.items() if k!='connection'}
    candidates=[];rejected=[];unique=set()
    for i,line in enumerate(lines):
        try:
            line=text(line,26)
            key=plain(line)
            if not key or key in unique:raise ValueError('只改标点不算不同说法')
            unique.add(key)
            rows=[dict(r,line=line) if r is core[0] else r for r in idea['readings']]
            brief,score,plan=evaluate(req,cards,facts,dict(base,readings=rows))
            review=assess(plan,idea,c,core,facts,line)
            signals=review['signals']
            relevance=sum(signals.values())/len(signals)
            # Old wording overlap is retained for auditing only, not counted twice.
            p=score['basis']
            feasibility=(.42*p['clarity']+.33*p['fit']+.08*p['echo'])/.83
            score.update(resonance264=review,technical_fit=round(feasibility,5),
                         fit=round(.55*feasibility+.45*relevance,5))
            prefs=req['intent26'].get('editorial28')
            if prefs is not None:
                import editorial28
                result=editorial28.opening(review,idea,facts,prefs)
                review['review28']=result
                score['fit']=round(min(1,score['fit']+result['adjustment']),5)
            candidates.append((brief,score))
        except ValueError as exc:
            rejected.append(dict(index=i,reason=str(exc)))
    if len(unique)<2:raise ValueError('请提供两种不同的开场表达')
    if not candidates:raise ValueError('请只修订以下内容。'+' / '.join(dict.fromkeys(r['reason'] for r in rejected)))
    if not any(not s['resonance264']['association'] for _,s in candidates):
        raise ValueError('需要一条能独立成立的直述作比较')
    def rank(pair):
        s=pair[1];review=s['resonance264']
        return (-s['fit'],review['read_frames'],bool(review['association']),review['line'])
    candidates.sort(key=rank)
    brief,score=candidates[0]
    review=score['resonance264']
    review.update(rejected=rejected,others=[dict(line=s['resonance264']['line'],fit=s['fit'],
                  signals=s['resonance264']['signals']) for _,s in candidates[1:]])
    return brief,score
