"""Narrative decisions in output order. Only observed facts are eligible for visual claims."""
import re
from copy import deepcopy
import brief11

def clean(s):
    return ''.join(c.lower() for c in s if c.isalnum())

def outcome(s):
    # Only explicit, unambiguous verdicts. Do not infer intent from the topic.
    parts=re.findall(r'(?:并不|并未|不是|没有|没能|未能|没|未|不)?(?:成功|失败)',clean(s))
    if not parts:return None
    if len(parts)>1 or re.search('是否|能否|如果|希望|可能|也许|[?？]|成功吗|失败吗',s):return 'ambiguous'
    if parts[0]=='成功':return 'success'
    if parts[0]=='失败' or parts[0] in ('没有成功','没能成功','未能成功','没成功','未成功','不成功'):return 'failure'
    return 'ambiguous'

def timing(e):
    n=e['end']-e['start']
    base=e['start']/30
    query=clean(e.get('quote20') or e.get('anchor') or e.get('keyword') or '')
    tokens=e.get('_phrase',[])
    string=''.join(t[0] for t in tokens)
    pos=string.find(query) if query else -1
    if pos>=0 and string.find(query,pos+1)<0 and all(t[2] for t in tokens[pos:pos+len(query)]):
        t,kind=tokens[pos][1],'word'
    else:
        match=[row for row in e.get('lines',[]) if query and query in clean(row[2])]
        t,kind=(match[0][0] if len(match)==1 else e['lines'][0][0]),'sentence'
    if e.get('action20') is not None:
        if e.get('picture_take'):raise ValueError('口播动作锚点不可套用到另一条拍次')
        action=e['action20']
        if not isinstance(action,dict) or action.get('take')!=e['take'] or type(action.get('source_ms')) is not int:
            raise ValueError('动作源与当前口播不符')
        t=action['source_ms']/1000
        if not base<=t<e['end']/30:raise ValueError('动作已移出剪口')
        measured=[a for a in e.get('_acting_events',[]) if a['kind']==action.get('kind') and abs(base+a['apex_t']-t)<=.12]
        if len(measured)!=1:raise ValueError('动作峰值缺失或不唯一')
        t=base+measured[0]['apex_t']
        if not base<=t<e['end']/30:raise ValueError('实测动作峰值已移出剪口')
        kind='action'
    start=max(0,min(n-1,round((t-base)*30)))
    return dict(kind=kind,source=e['take'],source_ms=round(t*1000),frame=start,
                offset_ms=round((base+start/30-t)*1000),output_frame=e['at']+start)

def context(events):
    for i,e in enumerate(events):
        if e.get('focus')!='compose':continue
        before=events[i-1] if i else None
        after=events[i+1] if i+1<len(events) else None
        uid=lambda r:f"{r['take']}:{r['start']}-{r['end']}" if r else None
        if 'visual_span' in e:
            from editor206 import visual_context
            visual_context(e,uid,before,after,'opening' if not before else 'closing' if not after else 'body')
            continue
        phrase=e.get('quote20') or e.get('keyword') or e['lines'][0][2]
        text=''.join(s for _,_,s in e['lines'])
        if clean(phrase) not in clean(text):phrase=e['lines'][0][2]
        if e.get('quote20'):
            q=clean(e['quote20'])
            if not q or clean(text).find(q)<0 or clean(text).find(q,clean(text).find(q)+1)>=0:
                raise ValueError('引用已变化，重新核对唯一原话')
        intent=e.get('intent','explain')
        hold=intent in ('pause','reaction','hold') or e.get('arc')=='payoff'
        allow=brief11.enabled(e) and not e.get('document_context')
        conflict=any(l.get('op')=='privacy' for l in e['layers'])
        repeat=bool(before and clean(phrase) and clean(phrase) in clean(''.join(x[2] for x in before['lines'])))
        initial=[l.get('op') for l in e['layers']]
        if allow and hold and not conflict:
            e.update(layers=[],layers_json='[]')
            if e.get('proof19'):
                e['declined20']='保留人物反应，跳过附图'
                e.pop('proof19')
                e.pop('heading19',None)
        position='opening' if not before and not e['at'] else 'closing' if before and not after else 'body'
        cue=timing(e)
        if e.get('declined20'):allow=False
        wanted=allow and not (hold or conflict or repeat or e.get('picture_take')) and (
            intent in ('introduce','result','contrast','product') or
            (intent=='explain' and (e.get('anchor') or e.get('keyword') or position=='opening')))
        e['_narrative20']=dict(id=uid(e),previous=uid(before),following=uid(after),position=position,
          original=text,remember=phrase,intent=intent,anchor=cue,hold=hold,
          emphasis=bool(wanted),repeated=repeat,
          question=e.get('question20') or {
            'introduce':f'为什么此时要提到「{phrase}」？',
            'overview':'这些对象有什么联系？','contrast':'哪一点发生了变化？','demonstrate':'动作产生了什么结果？',
            'detail':'需要注意哪个局部？','return':'这处细节属于哪里？','reaction':'人物如何回应？',
            'result':'结果有可见依据吗？','pause':'观众是否有时间看清？'}.get(intent,'这句话的重点是什么？'),
          simpler='保留原景和单行字幕',initial=initial)

def contains(parent,child):
    if parent['digest']!=child['digest']:return False
    x,y,w,h=parent['rect']
    l,t,a,b=child['rect']
    return l>=x and t>=y and l+a<=x+w+1e-8 and t+b<=y+h+1e-8

def finish(events):
    import continuity20
    history=[]
    for i,e in enumerate(events):
        if '_narrative20' not in e:continue
        d=e['_narrative20']
        meta=e['layout19']
        fx=meta.get('presenter11',{})
        n=e['end']-e['start']
        objects=e.get('objects20',[])
        relation=e.get('relation20')
        space=e.get('space20')
        simple=('原景','当前没有足以改变理解的额外视觉依据')
        if e.get('declined20'):
            choice,why=('留白' if d['hold'] else '原景'),e['declined20']
        elif space:
            choice,why=space['method'],space['reason']
        elif relation:
            choice,why=dict(change=('前后对比','同一对象的两个可验证状态'),sequence=('过程展示','展示已经核对的中间状态'),
                 peers=('并列对照','相同维度，不暗示先后'),single=('局部引导' if fx.get('line') else '展示证据','呈现真实画面'))[relation]
        elif fx.get('title'):
            choice,why='人物强调','原话短词与稳定单人脸同时成立'
        elif e.get('picture_take'):
            choice,why='实拍切入','关联演示素材已通过主体检查'
        elif e['layers']:
            choice,why='保留图层','已有编排或隐私保护优先'
        elif d['hold']:
            choice,why='留白','保留反应与阅读时间'
        else:choice,why=simple
        checks=[]
        prior=[]
        shown=[r for r in objects if not space or space['method']!='single' or space['focus']==r['id']]
        for r in shown:
            match=continuity20.prior(history,r,d['intent']=='return')
            if match:prior.append(match)
        if d['intent']=='return':
            if prior and len(prior)==len(shown):
                choice,why='回到上下文','同一对象或同一原图的已核验区域，切回真实来源'
            else:
                checks.append('未核对前镜归属，禁止模拟回收')
        if e.get('motion20'):
            d.pop('motion',None)
            if e.get('picture_take') and e.get('_motion20'):
                d['motion']=deepcopy(e['_motion20'])
                why='选中已核对的动作区间，复查局部变化与原话的偏移'
            else:
                checks.append('未能核实无口播动作，保留原景')
        geometry=e.get('_geometry20',[])
        claim=outcome(d['original'])
        terminal=next((r for r in shown if r['role']=='after'),None)
        d['correspondence']=geometry
        d['claim']=claim
        d['outcome_basis']=('host_after' if terminal else 'no_visible_outcome')
        if d['intent'] in ('contrast','result','demonstrate') or claim:
            if not shown and not e.get('picture_take'):
                checks.append('口播声称，未核对可见结果')
            elif (d['intent']=='result' or claim) and not terminal:
                checks.append('可见动作或主体不能证明结果')
        if shown:
            phrase=d['remember']
            d['focus_objects']=[space['focus']] if space and space.get('focus') and space.get('direction')!='out' else [o['id'] for o in shown]
            if not e.get('question20'):
                if geometry:d['question']=f"「{phrase}」对应的变化，从哪两个状态看得出来？"
                elif relation=='peers':d['question']=f"比较「{phrase}」时，两者有什么区别？"
                elif len(shown)==1:d['question']=f"「{phrase}」在画面的哪个地方？"
        if geometry and any(g['order']=='declared_role' for g in geometry):
            d['order_basis']='先后由宿主登记，几何匹配仅核实共同结构'
        if e.get('proof19') and not objects:checks.append('旧静帧未核对身份')
        title=fx.get('title',{})
        hold=space['read'] if space else [title.get('start',0),title.get('end',n)]
        d.update(version='M20-dev',objects=shown,prior=prior,
            evidence='host_visible' if shown else 'visible_action' if e.get('picture_take') else 'source_take',source_range=[e['start'],e['end']],
            output_range=[e['at'],e['at']+n],chosen=choice,benefit=why,
            rejected=e.get('declined20') or ('保留原景会遗漏可见依据' if relation else '取消无依据装饰' if choice in ('原景','留白') else '减少重复说明或视觉冲突'),
            read=hold,exit='阅读结束后回到原景' if title else '随镜头切出',
            review_frames=sorted({0,n//2,n-1,hold[0],hold[1]-1,d['anchor']['frame']}),
            risks=checks+[note for note in meta.get('notes',[]) if '复核' in note or '冲突' in note and '人物短词' not in note],cache=e.get('_tracking_cache20','unmeasured'))
        if e.get('beat206'):
            d.update(chosen='连续观察',benefit=e['why'],evidence='source_change',simpler='保留现场原景',rejected='无依据不添加旁白或结果声明')
            d['review_frames']=sorted(set(d['review_frames']+[max(0,min(n-1,e['beat206'][k]-e['start'])) for k in ('before','after')]))
        elif e.get('analysis206'):
            d['analysis206']=e['analysis206']
            if d['analysis206']['check_words']:d['risks'].append('低置信词，先回听原声核对字幕')
        fx207=meta.get('direction207')
        if fx207 and not e.get('declined20'):
            d['director207']=fx207
            if fx207['mode']!='原景':
                d.update(chosen=fx207['mode'],benefit=e['why'])
                d['review_frames']=sorted(set(d['review_frames']+[fx207['cue']]+[fx207['camera'][k] for k in ('peak','start','end') if 'camera' in fx207]))
            if fx207.get('beat')=='method' and not shown and not e.get('picture_take'):d['risks'].append('只有方法口述，无实操依据')
        if e.get('direction208'):
            d['direction208']=e['direction208']
            fx208=meta.get('interaction208')
            if fx208 and not e.get('declined20'):
                d.update(chosen=fx208['mode'],benefit=e['why'],interaction208=fx208)
                d['review_frames']=sorted(set(d['review_frames']+[fx208['start'],(fx208['start']+fx208['end'])//2,fx208['end']]))
        g209=meta.get('acting209')
        if g209 and not e.get('declined20'):
            d.update(chosen=g209['label'],acting209=g209,benefit=e['why'])
            if g209['mode']=='pair':d['benefit']='同一原片的真实接触帧与当前连续画面并置，只表示时间先后'
            elif g209['mode']=='detail':d['benefit']='展示同一时刻的局部变化，只放大真实画面，不作效果承诺'
            d['review_frames']=sorted(set(d['review_frames']+[g209['start'],g209.get('cue',(g209['start']+g209['end'])//2),g209['end']]))
        import ensemble212
        ensemble212.finish(e,d)
        d['needs_review']=bool(d['risks'])
        if d.get('motion') and 'output_frame' in d['motion']:
            hit=d['motion']['output_frame']-e['at']
            d['review_frames']=sorted(set(d['review_frames'])|{max(0,hit-2),hit,min(n-1,hit+2)})
        if not title:d.pop('title',None)
        if not space:d.pop('space',None)
        if title:d['title']=title
        if space:
            d['space']=space
            if space['method']=='space':
                mid=space.get('travel',{}).get('peak_frame',space['shift']+space['enter']//2)
                d['review_frames']=sorted(set(d['review_frames'])|{mid,space['shift'],space['read'][0]-1})
                d['exit']='停稳在原图范围' if 'window' in space else '停稳交给下一镜'
                d['simpler']='直接切到同一已核准画面'
                if space.get('tail20'):
                    t=space['tail20']
                    d['exit']='读完细节，沿原路径回到同一组画面'
                    d['review_frames']=sorted(set(d['review_frames'])|{t['start'],t['travel']['peak_frame'],n-2})
        e['decision20']=deepcopy(d)
        history.append(e['decision20'])
    continuity20.finish(events)
