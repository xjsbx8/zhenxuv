"""Doubao Work: preserve explicitly supplied copy, compile facts once, review results."""
import re,plan256

HELP=('豆包工作用 frame_flow action=vlog。observe 的 speakers 直接传用户给的原片，帧序自动识别旋转信息并抽帧，勿自做候选片或联系表。'
      '按用户指定的多句定稿剪辑时，observe 原样传 user_request 与 speakers，'
      '无需生成 Skill 或自行转码。看图后 phase=script 一次交观察，按编号保留原句，不走选题三轮。'
      '一句话开放创作可用 auto，不需要编导附件。running 只用原 job 加 phase=status、wait_seconds=15。'
      '不要写临时脚本、改内部文件、另起服务或绕过核图。受阻时看 issues254，用原 job 更正。')

def quotes(topic):
    return [m.group(1) or m.group(2) or m.group(3)
            for m in re.finditer(r'「([^「」\n]+)」|“([^“”\n]+)”|"([^"\n]+)"',topic)]

def direct(topic):
    q=quotes(topic)
    return len(q)>=3 and bool(re.search('字幕|文案|原句|开头直接写|旁白|独白|台词',topic))

def guide(topic):
    q=quotes(topic)
    return dict(lines={str(i):line for i,line in enumerate(q,1)},
        next='inventory256 的 minimum_frames 按句编号，capacity 为每个候选可用帧数，excluded 不选，below_30fps 不做换景。required_slots 优先补足动作和同组空景。已给出逐句文案时直接 phase=script，传原 job、已有 skill_path 和 args_json。每句用 slot 对应，备选用同 slot 不同 id。'
             '只用观察板里的事实，不指定切点。每条给 id、slot、seen、meaning、feeling，选填 sample、pressure、gesture、motion。'
             'slot=0 仅提供可重组空景。motion 须含 kind(person/held/object/scene)、subject(画面原词)、thread(共享经历)、safe(安全布尔值)。'
             '动作主体要有 gesture 原词。手持物选 held，点在实物内部，描述手和物体。行人核对脚和路面。空景说明落脚面与障碍。开场快切选动作完整、后续有余量的候选。需换景时给该句真实动作及至少两段同 thread 的不同安全空景，提供有依据的同句备选。'
             '主体和动作词逐字摘自 seen。压力 0 表示留白，2 或 3 用于有依据的情绪变化。目标与空景均须核实，缺少依据就省略。'
             '保留全部引号字幕。多句中含非字幕引语时改用开放编导流程。'
             '失败用同 job 重交 script，或只传 replace 数组以相同 id 替换完整观察。不可自行删减原句、搜索目录或绕行导出。',
        format=dict(arc='reflect 或 release 或 quiet',observations=[dict(id='候选编号',slot=1,seen='可见事实',
          meaning='这句和画面的关系',feeling='感受',sample='first 或 middle 或 last',pressure='0到3整数')]))

def directions(text):
    # Quoted copy describes the film, not permissions, durations or effects.
    return re.sub(r'「[^「」\n]+」|“[^“”\n]+”|"[^"\n]+"',' ',text)

def seconds(text):
    text=directions(text)
    for m in re.finditer(r'(?<![.\d前])(\d{1,2})\s*(?:秒|s)(?:左右|上下|以内|内|钟)?',text,re.I):
        if 6<=int(m[1])<=40:return int(m[1])

def header(req,args):
    import vlog23_plan as planner
    if not direct(req['topic']):raise ValueError('没有明确的多句定稿，使用常规选题流程')
    lines=quotes(req['topic'])
    slots=args.get('slots',list(range(1,len(lines)+1)))
    if (not isinstance(slots,list) or not 3<=len(slots)<=16 or
        any(type(i)!=int for i in slots) or slots!=list(range(1,len(lines)+1))):
        raise ValueError('定稿不可漏句或调整原序，混合引语请先确认逐句文案')
    obs=args.get('observations')
    arc=args.get('arc','reflect')
    if (set(args)-{'slots','arc','observations'} or not isinstance(arc,str) or arc not in planner.CURVES
        or not isinstance(obs,list) or len(obs)>36):raise ValueError('script 请传 observations 和可选 arc、slots')
    return lines,slots,obs,arc

def observation(row,cards,lines,slots,seen):
    import vlog23_story as story, vlog23_plan as planner, vlog23_motion as motion
    if not isinstance(row,dict) or set(row)-{'slot','id','seen','meaning','feeling','gesture','motion','pressure','sample','motif'}:
        raise ValueError('只传画面事实与字幕编号，不传路径、时码或动效')
    key=row.get('id');slot=row.get('slot')
    if not isinstance(key,str) or key not in cards or key in seen:raise ValueError('候选编号不存在或重复 '+str(key))
    seen.add(key)
    if type(slot)!=int or slot not in [0]+slots:raise ValueError(key+' 的 slot 无效')
    line=planner.text(lines[slot-1],26) if slot else ''
    planner.wrap(line)
    if any(ord(c)>65535 for c in line):raise ValueError('原句含字体不支持的字符')
    role='hook' if slot==slots[0] else 'close' if slot==slots[-1] else 'build'
    fact=planner.text(row.get('seen'),45)
    meaning=planner.text(row.get('meaning'))
    beat=dict(detail=fact,sample=row.get('sample','middle'),feeling=planner.text(row.get('feeling'),45),
              pressure=row.get('pressure',1))
    if row.get('gesture'):beat['gesture']=row['gesture']
    note=dict(id=key,slot=slot,line=line,seen=fact,meaning=meaning,beat=beat,role=role)
    if row.get('motif'):note['motif']=planner.text(row['motif'],24)
    try:
        story.verify(note)
        if 'motion' in row:
            note['motion']=row['motion']
            motion.validate(note)
            import vlog23_transfer as transfer
            for word in (note['motion']['subject'],beat.get('gesture')):
                if word and not list(transfer.matches(re.escape(word),fact)):
                    raise ValueError('否定描述不能用作重组依据')
        if not slot and note.get('motion',{}).get('kind')!='scene':raise ValueError('slot=0 只收备用空景')
    except (TypeError,ValueError) as err:raise ValueError(key+' '+str(err)) from err
    return note

def compile_script(req,cards,args):
    lines,slots,obs,arc=header(req,args)
    seen=set()
    notes=[observation(row,cards,lines,slots,seen) for row in obs]
    if req.get('contract256'):
        notes.sort(key=lambda v:v['id'])
        if prohibited(req['topic']):
            for note in notes:note.pop('motion',None)
    missing=[i for i in slots if not any(n['slot']==i for n in notes)]
    if missing:raise ValueError('缺少字幕对应画面 '+str(missing)+'，补充原观察板中有依据的候选')
    middle=max(slots[1:-1],key=lambda i:max(n['beat']['pressure'] for n in notes if n['slot']==i))
    for n in notes:
        if n['slot']==middle:n['role']='pivot'
    return dict(observations=notes,slots=slots,arc=arc)

def timeline(req,cards,brief,avoid=()):
    import vlog23_story as story,vlog23_plan as planner
    slots=brief['slots'];arc=brief['arc']
    paths=[(0.,[])];goal=seconds(req['topic'])
    modern=req.get('contract256')
    targets=target_slots(req['topic']) if modern and exchange_requested(req['topic']) else set()
    for slot in slots:
        nxt=[]
        for v in brief['observations']:
            if v['slot']!=slot or v['id'] in avoid:continue
            c=cards[v['id']];beat=v['beat'];n=plan256.need(v['line'])
            if slot in targets and not plan256.can_exchange(v,cards,arc):continue
            if c['quality']<.38 or c.get('intrusion',0)>.18:continue
            cap=int((c['end']-c['start']-.1)*30)
            if n>cap:continue
            point=c['start']+(c['end']-c['start'])*story.POINT[beat['sample']]
            start=max(c['start'],min(c['end']-n/30-.05,point-n/60))
            if not start<=point<start+n/30:continue
            x=dict(v,card=c,n=n,start=start,point=point)
            for score,path in paths:
                if any(t['card']['take']==c['take'] and t['start']+t['n']/30>start for t in path):continue
                cost=0
                if path:
                    last=path[-1]['card']
                    dist=sum(abs(a-b) for a,b in zip(last['signature'],c['signature']))/len(c['signature'])
                    if dist<3:continue
                    cost=.6*(dist<13)+.4*(last['take']==c['take'])
                merit=c['quality']+c.get('fit',0)+story.link(path,x,arc)-cost
                nxt.append((score+merit,path+[x]))
        paths=sorted(nxt,key=lambda z:-z[0])[:48]
        if not paths and slot in targets:
            raise ValueError(f'第 {slot} 句需连续换景，请核对动作原词、主体、可用帧数、帧率、pressure 和安全依据')
        if not paths:raise ValueError('第 '+str(slot)+' 句缺少足长、不同且可顺接的画面，补交另一条候选，保留原句')
    seq=plan256.choose(paths,brief,cards,req['topic']) if modern else paths[0][1]
    if modern:
        seq=[dict(v) for v in seq]
        plan256.pace(seq,goal,req['topic'])
    at=0;shots=[];caps=[]
    for x in seq:
        n=x['n'];c=x['card']
        shots.append(dict(id=x['id'],slot=x['slot'],n=n,at=at,start=x['start'],speed=1.,take=c['take'],crop=c.get('crop'),
            role=x['role'],seen=x['seen'],why=x['meaning'],motif=x.get('motif',''),beat=x['beat'],
            evidence_frame=min(n-1,round(30*(x['point']-x['start'])))))
        caps.append([at+2,at+n-5,c['cy'],62 if not at else 59,planner.wrap(x['line'])])
        at+=n
    if at>1200:raise ValueError('原句可读时间超过40秒，请确认允许缩短的文案')
    return dict(script254=True,required256=sorted(targets),goal254=goal,provided=req['provided'],topic=req['topic'],shots=shots,frames=at,
                intent=dict(opening=seq[0]['line'],ending=seq[-1]['line']),arc=arc,bpm={'reflect':72,'release':96,'quiet':64}[arc],
                captions=caps,story=story.report(seq,at,caps),callback=story.echo(seq[0],seq[-1]),sfx=False)

def issues(plan):
    topic=plan['topic'];shots=plan['shots'];out=list(plan.get('audit27',{}).get('issues',[]))
    if plan.get('intent26'):
        import direct26
        out.extend(direct26.issues(plan))
    required=exchange_requested(topic) and 'exchange' not in plan.get('intent26',{}).get('avoid',[])
    from continuity258 import urgency
    if urgency(topic) and (required or shots[0].get('motion')):
        m=shots[0].get('motion',{})
        if m.get('first',999)>9 or len(m.get('layers',()))<2:
            out.append('开场要求快切，前0.3秒未实现。请补交动作前置且留有余量的首句候选或同组空景')
    if required:
        hits=[s for s in shots if len(s.get('motion',{}).get('layers',[]))>=2]
        if not hits:out.append('要求连续换景，实际没有采用。检查 visual_review，补交独立主体和同主题安全空景')
        for shot in hits:
            m=shot['motion']
            if m['last']-m['first']-m.get('fade',0)<min(18,round(shot['n']*.3)):
                out.append(shot['id']+' 换景有效动作过短，请换一个更完整的动作')
        if plan.get('script254'):
            targets=target_slots(topic)
            missed=targets-{s['slot'] for s in hits}
            if missed:out.append('定稿中要求换景的句子尚未实现 '+str(sorted(missed))+'，请给同句增加已核实的备选')
    if plan.get('script254'):
        goal=plan.get('goal254')
        if goal and (plan['frames']>goal*30*(1 if re.search(r'(?:秒|s)以?内',topic) else 1.15)):
            out.append('保证字幕可读会超出目标时长，须核对文案或时长')
    elif direct(topic):
        lines=[''.join(c[-1]) for c in plan['captions']]
        q=quotes(topic)
        if [x for x in lines if x in q]!=q:
            out.append('与定稿引号的句序或内容不一致，请核对哪些是字幕，使用 script 按原序绑定')
    last=shots[-1];tail=0
    for s in reversed(shots):
        if s['take']!=last['take']:break
        tail+=s['n']
    if tail>max(135,plan['frames']*.28) and not re.search('长镜头|长停留|长留白|长尾镜头',topic):
        out.append('尾部同一素材连续占比过高，检查是否反复拆分同一段画面')
    return out

EXCHANGE=r'连续换景|快速换景|连续换背景|不同背景|背景.{0,5}(?:切换|在变|连着换)|换景转场|连着换'

def exchange_requested(topic):
    return not prohibited(topic) and any(
        re.search(EXCHANGE,c) and not re.search('可选|酌情|视情况|条件允许|如果合适|有条件|可以尝试',c)
        for c in re.split('[。；\\n]',directions(topic)))

def prohibited(topic):
    return bool(re.search('(?:不要|不用|禁止|取消|无需|不做|别做)[^，。；]{0,5}(?:换景|换背景|背景切换|连续换)',directions(topic)))

def target_slots(topic):
    # Bind only local, explicit requests. General aesthetic directions have no forced quota.
    matches=list(re.finditer(r'「[^「」\n]+」|“[^“”\n]+”|"[^"\n]+"',topic))
    result=set()
    for i,m in enumerate(matches):
        end=matches[i+1].start() if i+1<len(matches) else len(topic)
        clause=topic[m.end():end].lstrip('，,。； ' )
        if exchange_requested(re.split('[。；\n]',clause)[0]):result.add(i+1)
    from continuity258 import urgency
    if matches and urgency(topic) and exchange_requested(topic):result.add(1)
    return result

def direct_plan(req,cards,args,root,read):
    import vlog245
    brief=compile_script(req,cards,args)
    plan=timeline(req,cards,brief)
    def evaluate(p):
        if req.get('engine27'):p['engine27']=req['engine27']
        selected={s['id'] for s in p['shots']}
        notes=[v for v in brief['observations'] if not v['slot'] or v['id'] in selected]
        vlog245.direct(p,cards,dict(observations=notes),root,read,{})
        accent=re.search(r'(?<!不)强调[「“"]?([\w]{2,7})(?=[」”，。；、\s]|$)',req['topic'])
        if accent and not re.search('不.{0,4}强调',req['topic']):
            for s,r in zip(p['shots'],p['visual_review']):
                if s.get('motion') or s.get('visual') or s['beat']['pressure']==0:continue
                a=vlog245.phrase(p,s,dict(selected=dict(twist=accent[1]),answer=accent[1]))
                if a:
                    s['visual']=dict(method='accent',reason='只突出原文指定词',**a)
                    r.update(method='accent',reason='只突出原文指定词')
                    break
    evaluate(plan)
    retries=[]
    # Retry one independently observed alternate for a failed subject, not the same failed recipe.
    rows={v['id']:v for v in brief['observations']}
    from continuity258 import urgency
    def failed(p):
        bad={s['slot'] for s in p['shots'] if s['slot'] in p['required256'] and not s.get('motion')}
        if urgency(p['topic']) and p['shots'][0].get('motion',{}).get('first',999)>9:bad.add(1)
        return bad
    if req.get('engine27'):
        import audit27
        return audit27.alternates(plan,req,cards,brief,evaluate,failed)
    missing={s['id'] for s in plan['shots'] if s['slot'] in failed(plan)}
    for report in sorted(plan['visual_review'],key=lambda r:r['id'] not in missing):
        if not report.get('declined') and report['id'] not in missing:continue
        old=rows[report['id']]
        m=old.get('motion',{})
        if not m.get('safe'):continue
        alternatives=[v for v in rows.values() if v['slot']==old['slot'] and v!=old and
            v.get('motion',{}).get('safe') and all(v['motion'].get(k)==m.get(k) for k in ('kind','subject','thread'))]
        if not alternatives:continue
        keep={s['id'] for s in plan['shots'] if s['id']!=old['id']}
        keep.update(v['id'] for v in alternatives)
        try:trial=timeline(req,cards,brief,set(rows)-keep)
        except ValueError:continue
        evaluate(trial)
        applied=lambda p:{s['slot'] for s in p['shots'] if s.get('motion')}
        accepted=(applied(plan)<applied(trial) or (failed(trial)<failed(plan) and applied(plan)<=applied(trial))) and not (set(issues(trial))-set(issues(plan)))
        retries.append(dict(slot=old['slot'],original=old['id'],reason=report.get('declined','定稿要求的换景缺失'),accepted=accepted))
        if accepted:plan=trial
        break
    plan['alternate254']=retries
    return plan
