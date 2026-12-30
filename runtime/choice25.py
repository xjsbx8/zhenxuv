"""Rank feasible visual treatments. The host supplies observations, never coordinates by default."""
from __future__ import annotations
import math

VERSION='M25.8'
GUIDE=('先看观众需要辨认的细节、动作的前后变化、能证明结果的画面和需要保留的停顿。'
       '操作演示保留触发、反馈与结果，示例指令与实际输入分开，装饰不得遮住反馈。'
       '同伴共同动作如实写在主体与动作观察中，不推测关系。按 proof253 检查有效展示，核对 trials253 与实际采用的手法。'
       '以本次素材为准，不预填特效或指定数量。预审检查 choice25 和 visual_review，'
       '候选不足时只补可核实的观察，避免强行包装。')

def demand(s, direction, card):
    """Expected value before expensive tracking. Time in the film is not a feature."""
    beat=s.get('beat') or {}
    pressure=beat.get('pressure',0)
    change=max(abs(direction.get('pressure_change',0)),abs(direction.get('release',0)))
    quality=min(1,max(0,card.get('quality',.5)))
    evidence=bool(beat.get('gesture') and beat['gesture'] in beat.get('detail',''))
    return round(pressure*.85+min(1,change*.45)+.45*evidence+.6*quality+
                 .65*bool(direction.get('echo'))-2*card.get('intrusion',0),3)

def fatigue(s,active,arc,bpm):
    """Local attention load decays with empty time on either side of the proposed beat."""
    load=0.
    first=s['at'];last=first+s['n']
    for old in active:
        v=old.get('visual',{})
        m=old.get('motion',{})
        a=old['at']+m.get('first',v.get('first',v.get('at',0)))
        b=old['at']+m.get('last',v.get('last',v.get('end',old['n'])))
        gap=max(0,first-b,a-last)
        cost={'accent':.6,'push':.95,'isolate':1.35,'space':2.4}.get(v.get('method'),2.6)
        load+=cost*math.exp(-gap/(1800/bpm*2.4))
    return round(load*{'quiet':1.5,'reflect':1.1,'release':.85}.get(arc,1.),3)

def candidates(s,v,n,d,voice_word):
    """Do not replace a failed identity check with an unrelated zoom or slogan."""
    if d.get('hold') or not v.get('safe') or v.get('purpose')=='hold':return []
    motion=n.get('motion') or {}
    pressure=s.get('beat',{}).get('pressure',0)
    options=[]
    if v.get('purpose')=='relate':
        if d.get('priority',0)>0 and motion.get('safe') and motion.get('kind')!='scene':
            options.append('exchange')
        if s.get('motif') or s.get('beat',{}).get('gesture'):options.append('space')
    elif pressure>=2 and (v.get('point') or motion.get('safe') and motion.get('kind')!='scene'):
        options.append('detail')
    if voice_word and pressure>=2:options.append('accent')
    return options

def protected(e):
    ctx=e.get('_narrative20') or {}
    return (ctx.get('hold') or ctx.get('repeated') or ctx.get('intent') in ('reaction','pause','hold','response')
            or (e.get('layout19',{}).get('presenter11') or {}).get('title')
            or e.get('_proof19') is not None or any(e.get(k) for k in
            ('motion20','space20','proof19','picture_take','document_context','visual_span','declined20')))

def competing_detail(e,index):
    """A verified small object may displace an optional camera, never a user/evidence layer."""
    import ensemble212 as en
    m=e.get('layout19') or {}
    camera=(m.get('direction207') or {}).get('camera')
    if (not camera or m.get('presentation')!='auto' or protected(e) or en._gated(e) or
        e.get('actions') or e.get('choices212') or e.get('layers') or e.get('stack212') or
        e.get('screen212') or e.get('evidence19') or e.get('evidence_take') or
        m.get('manual') or m.get('source_text22') or m.get('interaction208') or
        e.get('arc')=='payoff' or (e.get('analysis206') or {}).get('check_words')):return
    trial=dict(e,layout19=dict(m,direction207={k:v for k,v in m['direction207'].items() if k!='camera'}))
    candidate=en.kinetic(trial,index)
    if not candidate or candidate.get('mode')!='object':return
    ctx=e.get('_narrative20') or {}
    role=ctx.get('intent') or e.get('intent')
    if ctx.get('repeated') or role in ('reaction','pause','hold','response'):return
    magnification=candidate['box'][2]/max(1,candidate['diameter'])
    useful=role in ('product','show','detail','demonstrate','use','result','contrast') or ctx.get('emphasis')
    if magnification < (1.35 if useful else 1.85):return
    # The native lens placement already checked faces, hands, captions and occlusion.
    m['direction207'].pop('camera')
    m['direction207']['mode']='原景'
    e['choice25']=dict(candidates=['camera','object','rest'],reason='已验证的小物体在安全空位中能看清更多细节',
                       magnification=round(magnification,2))
    return candidate

def discover_shape(e,index):
    """Align the actual held contour to the same verified object named on this line."""
    import actions18,ensemble212 as en,sequence215 as story
    m=e.get('layout19') or {}
    rows=e.get('_tracking_rows') or []
    if (e.get('focus')!='compose' or m.get('presentation')!='auto' or m.get('manual')
        or not rows or e.get('first')!=e.get('last') or protected(e) or en._gated(e)
        or any(e.get(k) for k in ['layers','actions','choices212','screen212','performance215',
                                   'stack212','evidence19','evidence_take','_proof19','_manual19'])
        or e.get('intent') not in ('show','product','introduce','result','demonstrate')
        or e.get('arc')=='payoff' or (e.get('_narrative20') or {}).get('repeated')
        or m.get('source_text22') or m.get('acting209') or m.get('interaction208')
        or (m.get('presenter11') or {}).get('kind','speaker')!='speaker'
        or any(c.get('headline_only') or c.get('runs207') for c in m.get('captions',[]))
        or any(r.get('cut22') or r.get('source_text22') for r in rows)
        or (e.get('analysis206') or {}).get('check_words')):return
    take=index.get('takes',{}).get(e.get('take'),{})
    if take.get('source_text22'):return
    matches=[q for q in take.get('creative_moments',[]) if q['sentence_index']==e['first']]
    if len(matches)!=1 or not take.get('lines') or not e.get('captions'):return
    targets=actions18.verified_targets212(matches[0],[e['start']/30,e['end']/30])
    if len(targets)!=1:return
    raw=take['lines'][e['first']][2]
    edited=''.join(e['captions']).replace('|','')
    key=e.get('keyword','')
    if (len(key)<2 or any(x.count(key)!=1 or story.BAD.search(x) or story.BLOCK.search(x)
                           or any(w in x for w in ('纹理','材质','细节','并非','没有','并不','不是'))
                           for x in (raw,edited))):return
    cue=en._voice(e,key,e['first'])
    t=round(targets[0]['showcase_t']*30)-e['start']
    if cue is None or abs(cue-t)>10:return
    x,y,w,h=targets[0]['box']
    if w*h<.015 or w*h>.20:return
    matches=0
    for r in rows:
        if abs(round(r['t']*30)-t)>9:continue
        held=[p for p in r.get('held214',[]) if p.get('grip')]
        if len(held)>1:return
        if held and x<=held[0]['cx']/270<=x+w and y<=held[0]['cy']/480<=y+h:
            matches+=1
    if matches<4:return
    return dict(beat='show',observed=dict(grip=matches),source25=dict(box=list(targets[0]['box']),frame=t))

def bound_shape(group,proof):
    if not proof:return True
    if any(x<=1 or x>=268 or y<=1 or y>=478 for _,_,o in group for x,y in o['poly']):return False
    import relations18
    frame,_,obj=min(group,key=lambda row:abs(row[0]-proof['frame']))
    if abs(frame-proof['frame'])>4 or not obj.get('grip'):return False
    xx,yy=zip(*obj['poly'])
    return relations18._iou([min(xx)/270,min(yy)/480,(max(xx)-min(xx))/270,
                             (max(yy)-min(yy))/480],proof['box'])>=.47

def record(e):
    """Report actual remaining layers following rhythm arbitration, not just the initial proposal."""
    stack=e.get('stack212') or {}
    rhythm=e.get('rhythm217') or {}
    mode=stack.get('mode','native')
    selected=mode if mode not in ('native','declined') else rhythm.get('candidate','native')
    if rhythm.get('choice')=='rest' or mode=='declined':selected='hold'
    if rhythm.get('choice')=='trace':selected='trace'
    data=dict(e.get('choice25') or {})
    data.setdefault('candidates',[selected] if rhythm.get('choice')=='keep' else [rhythm.get('candidate',selected),'hold'])
    data.update(selected=selected,decision=rhythm.get('reason') or '保留已有构图')
    if selected=='performance':data['technique']=stack.get('kind')
    if 'placement_cost' in stack:data['placement_cost']=stack['placement_cost']
    if rhythm.get('repair218'):data['repair253']=rhythm['repair218']
    if stack.get('declined'):data['declined']=stack['declined']
    return data
