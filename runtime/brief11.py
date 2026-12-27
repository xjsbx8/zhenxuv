"""Resolve evidence in the host before loading the separate visual runtime."""
import re

def enabled(e):
    mode=e.get('presentation','auto')
    if mode not in ('auto','classic'):raise ValueError('presentation 仅允许 auto 或 classic')
    return mode=='auto' and not e.get('_manual19') and e.get('auto_direct') is not False

def focus_request(text,rows):
    # Only bind a single explicitly named subject; broad references stay collective.
    canon=lambda s:re.sub(r'[^\w%]','',str(s or '')).lower()
    q=canon(text)
    mentioned=[row for row in rows if len(canon(row.get('subject')))>=2 and canon(row['subject']) in q]
    if len(mentioned)!=1:return {}
    if re.search(r'不看|别看|不要看|不用看|忽略|除外|除了|跳过|不是',q):return dict(intent='hold')
    broad=bool(re.search(r'全部|所有|一起|一共|整体|这些|其中|里面',q))
    t=mentioned[0]
    return dict(intent='overview' if broad else 'detail',focus20=t.get('id'))

def sequences20(objects):
    # Unique state pairs spanning different statements. Ambiguous alternatives
    # require an explicit chain; order is checked against the actual cut later.
    by_scope={}
    for o in objects:
        if not isinstance(o,dict) or not o.get('quote') or o.get('chain20') or o.get('role') not in ('before','step','after'):continue
        key=tuple(o.get(k) for k in ('subject','aspect','context'))
        if all(isinstance(t,str) and t.strip() for t in key[:2]) and (key[2] is None or isinstance(key[2],str)):
            by_scope.setdefault(key,[]).append(o)
    for key,rows in by_scope.items():
        roles=[r['role'] for r in rows]
        quotes=[r['quote'] for r in rows]
        if (roles.count('before')==roles.count('after')==1 and all(isinstance(q,str) for q in quotes)
                and len(set(quotes))==len(rows)):
            yield key,rows

def fact_groups(objects):
    # A quote identifies a statement, never a shot index or a prescribed effect.
    groups={}
    for obj in objects:
        if not isinstance(obj,dict):raise ValueError('对象登记项应为字典')
        if 'quote' not in obj:continue
        text=obj['quote']
        if not isinstance(text,str) or not text.strip():raise ValueError('需要有效原话')
        groups.setdefault(text,[]).append(obj)
    linked={id(r) for key,seq in sequences20(objects) for r in seq}
    for q,rows in groups.items():
        roles=[r.get('role') for r in rows]
        bundle=dict(quote=q)
        if len(rows)==1 and (rows[0].get('chain20') or id(rows[0]) in linked) and roles[0] in ('before','step','after'):
            bundle['intent']={'before':'detail','step':'demonstrate','after':'result'}[roles[0]]
        elif roles==['after'] and rows[0].get('outcome') in ('success','failure'):
            bundle['intent']='result'
        elif 'before' in roles or 'after' in roles or 'step' in roles:
            if not all(isinstance(r,str) for r in roles) or sorted(roles) not in (['after','before'],['after','before','step']):
                raise ValueError('变化证据不完整，撤下变化说明后再预审')
            rows=sorted(rows,key=lambda r:('before','step','after').index(r['role']))
            bundle['intent']='contrast' if len(rows)==2 else 'demonstrate'
            if rows[0].get('label') and rows[-1].get('label'):
                bundle['heading19']=[rows[0]['label'],rows[-1]['label']]
        elif roles==['peer','peer']:bundle['intent']='contrast'
        elif len(rows)>=3 and set(roles)=={'member'}:
            bundle['intent']='overview'
            bundle.update(focus_request(q,rows))
        elif len(rows)==1:bundle['intent']='return' if roles[0]=='context' else 'detail'
        else:raise ValueError('对象关系不足，无法自动选择画面')
        bundle['proof19']=[dict(source=r.get('source'),object_id=r.get('id'),rect=r.get('rect',[0,0,1,1])) for r in rows]
        yield bundle

def bind(story,brief,objects=()):
    """A host can attach verified pictures by a unique spoken quote without timing shots."""
    shots=story['shots']
    mode=brief.get('presentation','auto')
    enabled(dict(presentation=mode))
    items=brief.get('evidence',[])
    if not isinstance(items,list) or len(items)>24:raise ValueError('evidence 最多 24 组')
    if not isinstance(objects,(list,tuple)) or len(objects)>96:raise ValueError('对象登记表格式错误')
    items=items+list(fact_groups(objects))
    if len(items)>24:raise ValueError('最多绑定 24 组证据')
    for shot in shots:shot['presentation']=mode
    clean=lambda x:re.sub(r'[^\w%]','',x)
    assigned=set()
    for item in items:
        if not isinstance(item,dict) or set(item)-{'quote','proof19','heading19','focus20','action20','question20','intent'}:
            raise ValueError('请检查证据字段')
        q=item.get('quote')
        if not isinstance(q,str) or len(clean(q))<2 or not isinstance(item.get('proof19'),list) or not item['proof19']:
            raise ValueError('请附唯一口播原话和已核对的证据图片')
        quote=clean(q)
        matches=[]
        for s in shots:
            text=clean(''.join(s['captions']))
            start=text.find(quote)
            if start>=0:
                matches.append(s)
                if text.find(quote,start+1)>=0:raise ValueError('口播重复，无法唯一定位')
        if len(matches)!=1 or matches[0].get('proof19') or id(matches[0]) in assigned:
            raise ValueError('口播未入选、重复或已绑定，不能猜测证据位置，请核对 '+q)
        s=matches[0]
        assigned.add(id(s))
        if s.get('document_context'):raise ValueError('隐私镜头不可绑定图片')
        if s.get('intent') in ('pause','hold','reaction') or s.get('arc')=='payoff':
            s['declined20']='口播处于人物反应或停顿，保留原景'
            continue
        if item.get('intent')=='hold':
            s.update(intent='hold',declined20='原话没有要求展示该对象，保留上下文')
            continue
        s.update({k:v for k,v in item.items() if k!='quote'})
        # A comparison is a whole-shot decision. Never splice pictures at an invented word time.
        s['quote20']=q
        if 'intent' not in item and len(item['proof19'])>1 and s.get('intent')!='result':s['intent']='contrast'
    movements=brief.get('motion20',[])
    if not isinstance(movements,list) or len(movements)>24:raise ValueError('动作记录最多 24 组')
    for ob in movements:
        if not isinstance(ob,dict) or set(ob)-{'source','quote','event','seen','privacy'} or not all(
             isinstance(ob.get(k),str) and ob[k].strip() for k in ('source','quote','seen')) or ob.get('privacy')!='clear':
            raise ValueError('请核对动作、原话、素材与隐私')
        q=clean(ob['quote'])
        targets=[s for s in shots if q in clean(''.join(s['captions']))]
        text=clean(''.join(targets[0]['captions'])) if len(targets)==1 else ''
        if len(q)<2 or len(targets)!=1 or text.find(q,text.find(q)+1)>=0:
            raise ValueError('动作原话不唯一或未入选')
        s=targets[0]
        if id(s) in assigned or s.get('document_context') or s.get('proof19') or not enabled(s):
            raise ValueError('已有证据、手动内容或隐私保护，不能覆盖')
        assigned.add(id(s))
        if s.get('intent') in ('pause','reaction','hold') or s.get('arc')=='payoff':continue
        s.update(quote20=ob['quote'],motion20=ob,evidence_take=ob['source'],intent='demonstrate')
    return story

