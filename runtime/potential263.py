"""Evidence-based angle competition. No media IO or rendering."""
import re
from vlog23_plan import text, compose, CURVES, ROLES
from vlog23_dialogue import words, distance
from vlog24 import witnessed

def open_topic(raw):
    raw=re.sub(r'(?:没有|没给|没想好|没|无|不指定|未指定|未|自选|自行决定|自主判断)(?:提供|给出|指定|想好)?(?:具体的?)?(?:选题|主题|创意|想法)|(?:选题|主题)(?:随意|自定|你定|你来|自由发挥)','',raw)
    return not re.search(r'主题|选题|围绕|关于|想表达|想讲|想说|讲述|表现出|讲讲|突出|展现|重点是|文案|定稿|标题|开头说|岁|[「“《"]',raw)

def observe(req,cards):
    import direct26,editorial28
    row=direct26.FORMAT['observations'][0]
    fields={'role','meaning','line','pressure','feeling'}
    facts={k:v for k,v in row.items() if k not in fields}
    reading={k:v for k,v in row.items() if k in fields or k=='id'}
    reading['cue']='从对应 seen 摘取至少两字的可见依据'
    idea=dict(topic='短选题',viewer='观众也经历过的具体瞬间',tension='矛盾',turn='转折',ending='收获',
              arc='情绪走向',readings=[reading])
    import resonance264
    guide=''
    if resonance264.enabled(req['intent26']):
        idea['connection']=resonance264.FORMAT
        guide=resonance264.GUIDE
    return dict(intent26=req['intent26'],format26=dict(facts=[facts],ideas=[idea]),
                guide='先看所有观察图，寻找动作前后、同一细节的变化、反差或空白。facts 只写一次。'
                'ideas 从不同证据提出两三个不同观众处境，每个角度仅引用相关事实，分别给出读法。'
                '证据只够一个就只交一个，完全不够就停下说明。尊重用户原意，不虚构年龄、关系、经历、地点。'
                '每个角度的开头、转折、结尾各选不同的可见依据。'+(direct26.GUIDE.replace('，可交备选','') if guide else direct26.GUIDE)+guide+
                editorial28.GUIDE+'备选只放 readings 正文，开场仍用 connection.alternatives。',
                next='一次 compose 交 facts 和 ideas。候选只是文字假设，不输出多版。')

def similarity(a,b):
    x,y=words(a),words(b)
    return 1 if a==b else len(x&y)/max(1,len(x|y))

def visual(plan,cards,brief):
    from vlog23_motion import selections
    notes={n['id']:n for n in brief['observations']}
    fields={k:n['motion'] for k,n in notes.items() if 'motion' in n}
    blocked=plan['intent26']['avoid']
    out=[]
    for shot in plan['shots']:
        k=shot['id']
        note=notes[k]
        motion=fields.get(k)
        candidate='hold'
        plates=[]
        if note['beat']['pressure'] and cards[k].get('intrusion',0)<=.18:
            if motion and motion['kind']!='scene':
                if 'exchange' not in blocked:
                    plates=selections(plan,cards,fields,shot,motion,set())
                if len(plates)>=2:candidate='exchange'
                elif 'detail' not in blocked:candidate='detail'
            elif 'space' not in blocked and note.get('visual') and any(
                other['id']!=k and notes[other['id']].get('visual') and
                notes[other['id']]['motif']==note['motif'] and distance(cards[k],cards[other['id']])>=12
                for other in plan['shots']):
                candidate='space'
        out.append(dict(id=k,candidate=candidate,backgrounds=plates,detail=note['seen']))
    return out

def _evaluate(req,cards,facts,idea):
    import direct26
    if not isinstance(idea,dict) or set(idea)!={'topic','viewer','tension','turn','ending','arc','readings'}:
        raise ValueError('按 format26 提交完整选题')
    topic=text(idea['topic'],48)
    viewer=text(idea['viewer'])
    rows=idea['readings']
    if not isinstance(rows,list) or not 3<=len(rows)<=36:raise ValueError('缺少三处独立依据')
    notes=[];cues={}
    for r in rows:
        if not isinstance(r,dict) or set(r)-{'id','role','meaning','line','pressure','feeling','cue','options28'}:
            raise ValueError('读法不能改写观察或指定手法')
        if r.get('role')=='hook' and 'options28' in r:
            raise ValueError('开放选题的开场备选只放 connection.alternatives')
        k=text(r.get('id'),48)
        cue=text(r.get('cue'),32)
        if k not in facts or cue not in facts[k]['seen'] or not witnessed(cue,facts[k]['seen']):
            raise ValueError('可见依据不足 '+k)
        cues[k]=cue
        notes.append(dict(facts[k],**{j:v for j,v in r.items() if j!='cue'}))
    args={k:idea[k] for k in ('tension','turn','ending','arc')}
    if not isinstance(idea['arc'],str) or any(not isinstance(r.get('role'),str) for r in notes):raise ValueError('无效情绪或叙事功能')
    brief=direct26.compile_facts(req,cards,dict(args,observations=notes))
    plan=compose(req,cards,brief)
    shots=plan['shots']
    core=[s for s in shots if s['role'] in ('hook','pivot','close')]
    evidence={s['id']:cues[s['id']] for s in core}
    if len(set(evidence.values()))<3 or any(distance(cards[a],cards[b])<3 for a in evidence for b in evidence if a<b):
        raise ValueError('开头、转折和收束缺少独立画面证据')
    support=' '.join(facts[k]['seen'] for k in evidence)
    if set(re.findall(r'\d+',topic+viewer))-set(re.findall(r'\d+',support)):
        raise ValueError('选题数字缺少画面支持')
    # Reward a concrete connection between the audience situation and selected visual facts.
    bridge=words(viewer+' '+topic)&words(support)
    if not bridge and not req['intent26'].get('resonance264'):raise ValueError('观众处境或选题至少保留一个可见细节')
    curve=CURVES[plan['arc']]
    qualities=[];fits=[]
    for s in shots:
        card=cards[s['id']]
        qualities.append(card['quality']-card.get('intrusion',0))
        fits.append(1-abs(card['energy']-curve[ROLES.index(s['role'])]))
    if min(qualities)<.18:raise ValueError('关键画面质量不足或遮挡过多')
    parts=dict(clarity=min(qualities),fit=sum(fits)/len(fits),
               grounding=min(1,len(bridge)/3),echo=int(bool(plan['callback'])))
    merit=.42*parts['clarity']+.33*parts['fit']+.17*parts['grounding']+.08*parts['echo']
    return brief,dict(opportunities=visual(plan,cards,brief),topic=topic,viewer=viewer,evidence=evidence,fit=round(merit,5),basis=parts),plan

def evaluate(req,cards,facts,idea):
    import resonance264
    if resonance264.enabled(req['intent26']):
        return resonance264.compare(req,cards,facts,idea,_evaluate)
    return _evaluate(req,cards,facts,idea)[:2]

def choose(req,cards,args):
    import direct26
    if set(args)!={'facts','ideas'} or not isinstance(args['ideas'],list) or not 1<=len(args['ideas'])<=3:
        raise ValueError('提交共享观察和 1–3 个不同选题')
    rows=args['facts']
    if not isinstance(rows,list) or not 3<=len(rows)<=36:raise ValueError('需要 3–36 项实拍观察')
    facts={}
    for row in rows:
        if not isinstance(row,dict) or set(row)-(set(direct26.FORMAT['observations'][0])-{'role','line','pressure','meaning','feeling'}|{'motif'}):
            raise ValueError('共享事实不能预设剪法')
        k=text(row.get('id'),48)
        text(row.get('seen'),45)
        if k not in cards or k in facts:raise ValueError('重复或未知观察 '+k)
        facts[k]=row
    valid=[];declined=[]
    for idx,idea in enumerate(args['ideas']):
        try:valid.append(evaluate(req,cards,facts,idea))
        except ValueError as err:declined.append(dict(index=idx,reason=str(err)))
    if not valid:raise ValueError('沿用原 job 复核观察并重交 compose。'+' / '.join(dict.fromkeys(x['reason'] for x in declined)))
    valid.sort(key=lambda x:(-x[1]['fit'],x[1]['topic'],x[1]['viewer'],
                             x[1].get('resonance264',{}).get('line',''),tuple(x[1]['evidence'])))
    winner,first=valid[0]
    alternatives=[]
    for _,other in valid[1:]:
        if similarity(first['viewer'],other['viewer'])>.75 or first['topic']==other['topic']:
            declined.append(dict(topic=other['topic'],reason='重复角度'))
        else:alternatives.append({k:v for k,v in other.items() if k!='opportunities'})
    return dict(winner,decision263=dict(selected=first,alternatives=alternatives,declined=declined))

def speech(data):
    """Rank excerpts without inventing new dialogue or changing its order."""
    pool=[]
    for k,take in data.get('takes',{}).items():
        for j,(_,__,line) in enumerate(take.get('lines',[])):
            if len(line.strip())<4:continue
            cues=[m for m in take.get('creative_moments',[]) if m.get('sentence_index')==j]
            reasons=[]
            if re.search('没想到|以为|结果|反而|其实|但是|却|原来',line):reasons.append('预期和结果')
            if re.search('每次|总是|好不容易|怎么|为什么|是不是|谁还|有没有|最怕|你也',line):reasons.append('共同处境')
            if any(m.get('has_hand_motion') or m.get('acting_events') for m in cues):reasons.append('动作或反应')
            if reasons:pool.append(dict(take=k,first=j,quote=line,reasons=reasons))
    out=[]
    for p in sorted(pool,key=lambda p:-len(p['reasons'])):
        if all(similarity(p['quote'],q['quote'])<.65 for q in out):out.append(p)
        if len(out)==3:break
    return out
