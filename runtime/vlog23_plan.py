"""Convert an unordered, host-grounded emotional reading into a bounded montage."""
import re

ROLES=('hook','build','pivot','rest','close')
# Visual energy at the five narrative functions. Functions may be omitted or repeated.
CURVES={'reflect':(.32,.54,.65,.17,.24),'release':(.24,.44,.84,.59,.70),'quiet':(.21,.37,.32,.11,.15)}
def text(x,n=90):
    if not isinstance(x,str) or not x.strip() or len(x)>n or not x.isprintable():raise ValueError('需要简短、非空的观察或创作说明')
    return x.strip()

def wrap(s):
    if len(s)<=14:return [s]
    cuts=[i for i in range(1,len(s)) if max(i,len(s)-i)<=14 and s[i] not in '，。？！、…」”' and not (s[i-1].isascii() and s[i].isascii() and s[i-1].isalnum() and s[i].isalnum())]
    if not cuts:raise ValueError('字幕无法安全断行，请缩短')
    j=min(cuts,key=lambda i:abs(i-len(s)/2)-4*(s[i-1] in '，。？！、'))
    return [s[:j].strip(),s[j:].strip()]

def compose(req,cards,brief):
    import vlog23_dialogue,direct26
    policy=req.get('intent26')
    decision=None
    changes=[]
    if policy and 'editorial28' in policy and 'choices28' in brief:
        brief=brief.copy()
        changes=brief.pop('choices28')
    if policy and policy.get('discover263') and 'decision263' in brief:
        brief=brief.copy()
        decision=brief.pop('decision263')
    ctx=req.get('dialogue')
    anchor=brief.get('anchor','')
    brief=vlog23_dialogue.bind(req,brief)
    angle=ctx['angle'] if ctx else {}
    fields={'topic','tension','turn','ending','arc','observations','cite'}
    if set(brief)!=fields or brief['topic']!=req['topic']:raise ValueError('须围绕当前选题提交完整创作意图')
    if brief['cite'] not in [x['id'] for x in req['excerpts']]:raise ValueError('请引用本次编导附件的段落 ID')
    arc=brief['arc']
    if arc not in CURVES:raise ValueError('未知情绪走向')
    intent={k:text(brief[k],160) for k in ('tension','turn','ending')}
    if len(set(intent.values()))<3:raise ValueError('请区分情绪落差、转折依据和余韵')
    notes=brief['observations']
    if not isinstance(notes,list) or not 3<=len(notes)<=36:raise ValueError('需要 3–36 条画面观察')
    import vlog23_story as story
    expressive=any(isinstance(v,dict) and 'beat' in v for v in notes)
    pool={k:[] for k in ROLES};seen=set()
    for v in notes:
        if not isinstance(v,dict) or set(v)-{'id','seen','meaning','role','line','motif','beat','motion','visual'}:raise ValueError('仅传画面观察，不接收外部素材、剪辑参数或音效')
        if 'visual' in v:
            import vlog245
            vlog245.validate(v)
        if 'motion' in v:
            import vlog23_motion
            vlog23_motion.validate(v)
        key=v.get('id');role=v.get('role')
        if key not in cards or key in seen or role not in ROLES:raise ValueError('候选不存在、重复或叙事功能无效')
        seen.add(key)
        c=cards[key]
        for f in ('seen','meaning'):text(v.get(f))
        line=v.get('line','')
        if line:line=text(line,26)
        elif line!='':raise ValueError('留白请用空串')
        if line:wrap(line)
        if line and any(ord(a)>65535 for a in line):raise ValueError('字幕请使用常用汉字或拉丁文字')
        if role=='rest' and line:raise ValueError('留白镜头无字幕')
        if v.get('motif','')!='':text(v['motif'],24)
        # Do not invent age, date or statistics absent from the topic or evidence.
        tokens=set(re.findall(r'\d+',req['topic']+' '+v['seen']))
        if set(re.findall(r'\d+',line))-tokens:raise ValueError('字幕数字缺少选题或视觉依据')
        if expressive:
            story.verify(v)
            if story.literal(v,line):line=''
        # Spare establishing views have no timing obligation and cannot consume a story beat.
        if role=='build' and not line and v.get('motion',{}).get('kind')=='scene':
            continue
        if ctx and ((role=='hook' and key!=angle['opening']) or (role=='close' and key!=angle['closing'])):continue
        if role=='pivot' and angle.get('voice') and key!=angle['voice']['pivot']:continue
        linked=angle.get('transfer')
        if linked and role==linked['role'] and key!=linked['evidence']['id']:continue
        energy=CURVES[arc][ROLES.index(role)]
        pace=min(1,max(30/c['fps'],.54+energy*.48))
        readable=max(37,round(30*(.52+len(line)/6.2))) if line else 0
        air={'hook':5,'build':6,'pivot':23,'close':14,'rest':0}[role]
        available=int((c['end']-c['start']-.10)*30/pace)
        ideal=round(30*(2.94-energy*1.36+(.55 if role in ('close','pivot') else 0)))
        n=min(available,max(readable+air,ideal))
        if not expressive and n<max(34,readable+air):continue
        start=c['start']+.5*(c['end']-c['start']-n*pace/30)
        lead=3
        tail={'pivot':20,'close':11}.get(role,2)
        if expressive:
            times=story.timing(v,c,arc,pace,readable,ideal)
            if times is None:continue
            n,pace,start,lead,tail=times
        score=c.get('fit',0)+.56*c['quality']-.55*abs(c['energy']-energy)+.12*bool(line)
        if ctx and anchor and role=='pivot':
            terms=vlog23_dialogue.words(anchor)
            visible=vlog23_dialogue.words(v['seen'])
            score+=.32*len(terms&visible)/max(1,len(terms))
        if policy:score+=direct26.score(dict(v,card=c),policy)
        pool[role].append(dict(v,line=line,n=n,pace=pace,start=start,score=score,card=c,lead=lead,tail=tail))
    if any(not pool[r] for r in ('hook','pivot','close')):raise ValueError('缺少足长的开场、转折或收尾证据，请缩短字幕或更换候选')
    # Beam search over distinct sources, ordered callbacks, breathing room and image changes.
    beam=[(0.,[],0)]
    schedule=['hook']+['build']*min(4,len(pool['build']))+['pivot']+['rest']*min(2,len(pool['rest']))+['close']
    for role in schedule:
        options=[]
        for merit,path,total in beam:
            if role in ('rest','build'):options.append((merit,path,total))
            for x in pool[role]:
                c=x['card'];v=x['line']
                if total+x['n']>1200 or any(y['id']==x['id'] or (v and y['line']==v) for y in path):continue
                if any(y['card']['take']==c['take'] and y['card']['end']>c['start']+.001 for y in path):continue
                # Optional details must earn their screen time. Do not repeat an observation
                # or pad a quiet ending just because more usable material exists.
                extra=role in ('rest','build')
                if extra and any(x['seen']==y['seen'] or x['meaning']==y['meaning'] for y in path):continue
                cost=(.14+.12*sum(y['role']==role for y in path)) if extra else -.31
                score=merit+x['score']-cost+story.link(path,x,arc)
                if path:
                    last=path[-1]['card']
                    dist=sum(abs(a-b) for a,b in zip(c['signature'],last['signature']))/len(c['signature'])
                    if dist<3:continue
                    if dist<12:score-=.48
                    if c['take']==last['take']:score-=.2
                    if len(path)>1 and c['take']==last['take']==path[-2]['card']['take']:score-=.28
                    if role=='close' and story.echo(path[0],x):score+=.65
                    if role=='pivot' and abs(last['energy']-c['energy'])>.23:score+=.17
                options.append((score,path+[x],total+x['n']))
        beam=sorted(options,key=lambda y:(-y[0],tuple(r['id'] for r in y[1])))[:64]
    if not beam:raise ValueError('缺少可顺接的画面，不能倒放、复用同段或虚构转折')
    merit,seq,total=direct26.select(beam,policy)
    shots=[];captions=[];at=0
    for x in seq:
        c=x['card'];n=x['n']
        shots.append(dict(at=at,crop=c.get('crop'),take=c['take'],start=x['start'],n=n,speed=x['pace'],id=x['id'],role=x['role'],
                          seen=x['seen'],why=x['meaning'],match=c.get('fit'),motif=x.get('motif','')))
        if expressive:
            shots[-1]['beat']=x['beat']
            point=c['start']+(c['end']-c['start'])*story.POINT[x['beat']['sample']]
            shots[-1]['evidence_frame']=min(n-1,max(0,round((point-x['start'])*30/x['pace'])))
        if x['line']:
            tail=x['tail']
            lines=wrap(x['line'])
            size=min(65 if x['role']=='hook' else 59,920//max(map(len,lines)))
            captions.append([at+x['lead'],at+n-tail,c['cy'],size,lines])
        at+=n
    if any(not s.get('why') for s in shots):raise ValueError('缺少选镜理由')
    if not captions:raise ValueError('至少一句内心独白承载选题')
    connection=dict(viewer=angle['viewer'],mode=ctx['mode'],opening=angle['opening'],closing=angle['closing']) if ctx else None
    if angle.get('voice'):
        import vlog244
        connection['review']=vlog244.review(seq,captions,angle,intent)
        if angle.get('participation'):
            import vlog246
            connection['participation']=vlog246.check(angle,seq)
    plan=dict(**({'decision263':decision} if decision else {}),**({'intent26':policy} if policy else {}),transfer=angle.get('transfer'),connection=connection,topic=req['topic'],intent=intent,arc=arc,cite=brief['cite'],provided=req['provided'],shots=shots,frames=total,
                captions=captions,bpm={'reflect':72,'release':96,'quiet':64}[arc],sfx=False,
                story=story.report(seq,total,captions) if expressive else None,callback=story.echo(seq[0],seq[-1]))
    if policy and 'editorial28' in policy:
        import editorial28
        plan['review28']=editorial28.vlog_report(plan)
        plan['review28']['changes']=[r for r in changes if any(s['id']==r['id'] for s in shots)]
    return plan
