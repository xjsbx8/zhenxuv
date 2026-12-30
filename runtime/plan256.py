"""Script evidence screening, deterministic sequencing and bounded timing."""
import re
import render_book as book

def normalize(args):
    # Tolerate quoted integers from form encoders. Never coerce safety or consent.
    if not isinstance(args.get('observations'),list):return args
    rows=[]
    for row in args['observations']:
        if isinstance(row,dict):
            row=dict(row)
            for name in ('slot','pressure'):
                v=row.get(name)
                if isinstance(v,str) and re.fullmatch(r'0|[1-9][0-9]?',v):row[name]=int(v)
        rows.append(row)
    return dict(args,observations=rows)

def need(line):
    return max(39,round(30*(.38+len(line)/8.2)))+7

def capacity(c):
    return max(0,int((c['end']-c['start']-.1)*30))

def usable(c):
    return c['quality']>=.38 and c.get('intrusion',0)<=.18

def check_lines(topic):
    import work254 as w, vlog23_plan as planner
    lines=w.quotes(topic)
    if not 3<=len(lines)<=16:raise ValueError('请只给 3–16 句定稿，导演说明不要加引号')
    bad=[]
    for i,line in enumerate(lines,1):
        try:
            planner.wrap(planner.text(line,26))
            if any(ord(c)>65535 for c in line):raise ValueError()
        except ValueError:bad.append(i)
    if bad:raise ValueError(f'请核对第 {bad} 句，每句 1–26 字，能排成两行，去掉特殊表情')
    if sum(map(need,lines))>1200:
        raise ValueError('定稿所需最低可读时间超过40秒，请确认缩短文案')
    goal=w.seconds(topic)
    if goal and re.search(r'(?:秒|s)以?内',topic) and sum(map(need,lines))>30*goal:
        raise ValueError('定稿最低可读时间超过上限，请确认放宽时长或缩短文案')

def inventory(topic,cards):
    import work254 as w
    lines=w.quotes(topic)
    pool={key:capacity(c) for key,c in cards.items() if usable(c)}
    needs=[need(line) for line in lines]
    enough=len(pool)>=len(needs) and all(x<=y for x,y in zip(sorted(needs,reverse=True),sorted(pool.values(),reverse=True)))
    return dict(ready=enough,minimum_frames=needs,capacity=pool,
                below_30fps=[k for k in pool if cards[k]['fps']<29.9],
                excluded=sorted(set(cards)-set(pool)),required_slots=sorted(w.target_slots(topic)) if w.exchange_requested(topic) else [],
                exchange=w.exchange_requested(topic),fps=30)

def screen(req,cards,args):
    """Use the exact planning validators, retaining only submitted observations."""
    import work254 as w
    lines,slots,obs,arc=w.header(req,args)
    errors=[];seen=set();valid=[]
    for ix,row in enumerate(obs,1):
        try:
            n=w.observation(row,cards,lines,slots,seen)
            c=cards[n['id']]
            if not usable(c):raise ValueError('清晰度或画面干扰不合格')
            if n['slot'] and capacity(c)<need(n['line']):raise ValueError('画面不足以读完原句')
            valid.append(n)
        except (TypeError,ValueError) as exc:
            key=row.get('id') if isinstance(row,dict) else None
            errors.append(dict(row=ix,id=key if isinstance(key,str) and key in cards else None,reason=str(exc)[:100]))
    missing=sorted(set(slots)-{v['slot'] for v in valid})
    if missing:errors.append(dict(slots=missing,reason='缺少可用主画面，补交候选'))
    if not errors:
        try:
            brief=w.compile_script(req,cards,args)
            w.timeline(req,cards,brief)
        except ValueError as exc:errors.append(dict(reason=str(exc)))
    return errors

def update(root,state,args,cards):
    if 'fix256' not in args:return args
    path=root/'pending256.json'
    if (state.get('status')!='revise' or not state.get('draft256') or
        set(args)!={'fix256','changes'} or args['fix256']!=state['draft256'] or not book.valid(path)):
        raise ValueError('草稿已变化，请核对当前 job 的 draft256')
    draft=book.read(path)
    if book.key(draft)!=args['fix256']:raise ValueError('草稿与修订号不一致')
    rows=args['changes']
    if not isinstance(rows,list) or not rows or len(rows)>36:raise ValueError('changes 请给完整修订行')
    byid={r['id']:r for r in draft['observations']}
    used=set()
    for r in rows:
        key=r.get('id') if isinstance(r,dict) else None
        if not isinstance(key,str) or key not in cards or key in used:raise ValueError('changes 编号无效或重复')
        used.add(key)
        if set(r)=={'id','remove'} and r['remove'] is True:
            byid.pop(key,None)
        else:byid[key]=r
    return dict(draft,observations=list(byid.values()))

def pending(root,args,errors):
    # Keep no invalid rows, paths, untrusted extra parameters or duplicated identifiers.
    bad={e['row'] for e in errors if 'row' in e}
    rows=[r for i,r in enumerate(args['observations'],1) if i not in bad]
    draft=dict(args,observations=rows)
    book.store(root/'pending256.json',draft)
    data=dict(job=root.name,status='revise',step='script',draft256=book.key(draft),
              retained=[r['id'] for r in rows],errors256=errors,
              next='不必重开。仅保留 retained，原 job 用 script 交 fix256=本次 draft256 和 changes 数组，按 id 补充完整行或用 id 与 remove=true 删行。也可重交完整 observations。缺画面则停止。')
    import host255
    host255.hint(data)
    book.store(root/'state.json',data)
    return data

def can_exchange(n,cards,arc):
    m=n.get('motion',{})
    return bool(m.get('safe') and m.get('kind')!='scene' and n['beat']['pressure']>=
                (3 if n['role']=='close' or arc=='quiet' else 1) and cards[n['id']]['fps']>=29.9)

def choose(paths,brief,cards,topic):
    """Test actual eligible, distinct backgrounds before spending time on tracking."""
    import work254 as w,vlog23_motion as motion
    if not w.exchange_requested(topic):return paths[0][1]
    targets=w.target_slots(topic)
    pool={v['id']:v['motion'] for v in brief['observations'] if not v['slot'] and v.get('motion')}
    eligible=set()
    for _,seq in paths:
        plan=dict(shots=[dict(v,take=v['card']['take'],speed=1.) for v in seq])
        hits=set()
        for v in seq:
            if targets and v['slot'] not in targets:continue
            if not can_exchange(v,cards,brief['arc']):continue
            if len(motion.selections(plan,cards,pool,v,v['motion'],set()))>=2:
                hits.add(v['slot'])
        eligible.update(hits)
        if hits and targets<=hits:return seq
    gaps=sorted(targets-eligible)
    raise ValueError(f'连续换景缺少可行组合，核对{gaps or "同组动作"}、pressure、动作证据及同 thread 的两个不同安全空景，均须接近30fps或以上。不要虚构。')

def pace(seq,goal,topic):
    """Use spare frames in the selected evidence only. Never loop, slow or trim words."""
    if not goal or re.search(r'(?:秒|s)以?内',topic):return
    extra=goal*30-sum(v['n'] for v in seq)
    if extra<=0:return
    # Preserve each observed point, camera speed and source order, even on reused takes.
    from vlog23_story import POINT
    room=[]
    for i,v in enumerate(seq):
        c=v['card']
        before=max([c['start']]+[u['start']+u['n']/30 for u in seq[:i] if u['card']['take']==c['take']])
        after=min([c['end']-.05]+[u['start'] for u in seq[i+1:] if u['card']['take']==c['take']])
        # Do not allocate a shared gap to both neighbours.
        if any(u['card']['take']==c['take'] for u in seq[:i]):before=v['start']
        available=min(capacity(c),int((after-before)*30),v['n']+min(24,v['n']//3))
        weight=1+(v['role']=='close')+int(v['beat']['pressure']==0)
        room.append((before,after,available,weight))
    counts=[0]*len(seq)
    for _ in range(extra):
        can=[i for i,r in enumerate(room) if seq[i]['n']+counts[i]<r[2]]
        if not can:break
        counts[min(can,key=lambda i:(counts[i]+1)/room[i][3])]+=1
    for v,(lo,hi,_,_),n in zip(seq,room,counts):
        if not n:continue
        start=v['start'];v['n']+=n
        v['start']=max(lo,min(hi-v['n']/30,start-n/30*POINT[v['beat']['sample']]))
