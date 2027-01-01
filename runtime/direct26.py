"""M26.2. Turn observations into bounded candidates for the native decision engine."""
import re
from pathlib import Path
import hashlib
import work254
import editorial28

RULE='从可核实的动作和结果组织故事。保留表达观点的原声、人物反应和动作因果。只有真实证据才能对比或重组。以观众能读懂的细节为先，无法核实就保留现场。'
EXCERPT=dict(id='native26',text=RULE)
GUIDE=('直接用原 job 进入 compose。根据观察图一次提交叙事意图和无序事实，不指定镜头顺序、特效、时间或坐标。'
       'tension 写观众熟悉的处境，turn 写可见变化，ending 写收获，arc 选 reflect/release/quiet。'
       '每项 seen 限45字，写清动作前后与接触物，subject 和 gesture 必须逐字来自 seen。'
       'role 指叙事作用，至少 hook、pivot、close 各一条，可交备选。rest 无字。line 最多26字。'
       'kind 选 person/held/object/scene/record，保留现场或不确定用 record。只有无隐私且可艺术重组才标 safe=true。'
       '可关联的不同视角共享 thread。能看到的安全空景另交 role=setting，注明地面和障碍；无依据就省略。'
       'pressure 0–3 表示情绪张力，0 保留原镜。motif 可选，必须在 seen 可见。只写事实，不编造个人经历。')
FORMAT=dict(tension='处境',turn='转折依据',ending='余韵',arc='情绪走向', observations=[
    dict(id='候选编号',seen='画面事实',meaning='表达价值',feeling='观众感受',role='hook/build/pivot/rest/close/setting',
         line='字幕或空串',sample='first/middle/last',pressure='整数',kind='可核实的对象类别',
         subject='主体原词',gesture='动作原词，静态省略',thread='共同经历',safe='布尔值')])
def observe(req,cards):
    if req['intent26'].get('discover263'):
        import potential263
        return potential263.observe(req,cards)
    return dict(intent26=req['intent26'],guide=GUIDE+editorial28.GUIDE+'非定稿开场也可给 options28。',format26=FORMAT,
                next='核对观察图，phase=compose 交事实。无需 Skill。'+
                ('当前候选少，优先讲清楚，不强拼环境。' if len(cards)<5 else '同时看动作、细节、静止时刻与不同环境。'))

def compile_facts(req,cards,args):
    import vlog23_story as story
    import vlog23_motion as dyn
    from vlog23_plan import text
    from vlog24 import witnessed
    if set(args)!={'tension','turn','ending','arc','observations'}:raise ValueError('只交 format26 里的意图与观察，不传手法或分镜参数')
    rows=args['observations']
    if not isinstance(rows,list) or not 3<=len(rows)<=36:raise ValueError('请交 3–36 条不同画面观察')
    allowed=set(FORMAT['observations'][0])|{'motif'}
    notes=[];ids=set();policy=req['intent26']
    changes=[]
    if 'editorial28' in policy:
        if not all(isinstance(row,dict) for row in rows):raise ValueError('每条观察须为对象')
        rows,changes=editorial28.revise(rows,req['topic'],policy['editorial28'])
    for row in rows:
        if not isinstance(row,dict) or set(row)-allowed:raise ValueError('观察只收画面事实和叙事意图')
        k=text(row.get('id'),48)
        if k not in cards or k in ids:raise ValueError('重复或不存在的候选 '+k)
        ids.add(k)
        role=row.get('role')
        setting=role=='setting'
        kind=row.get('kind','record')
        if kind not in ('person','held','scene','object','record'):raise ValueError('主体类别无效 '+k)
        safe=row.get('safe',False)
        if type(safe) is not bool:raise ValueError('安全判断须为布尔值 '+k)
        seen=text(row.get('seen'),45)
        detail=text(row.get('meaning'),45)
        gesture=row.get('gesture')
        b=dict(detail=seen,pressure=row.get('pressure',0),feeling=row.get('feeling',detail),sample=row.get('sample','middle'))
        if gesture:b['gesture']=gesture
        n=dict(id=k,seen=seen,meaning=detail,role='build' if setting else role,
               line=row.get('line',''),beat=b,motif=row.get('motif',''))
        story.verify(n)
        if setting and (kind!='scene' or gesture or n['line']):raise ValueError('备用环境必须为空景，不承载字幕与主体动作')
        c=cards[k]
        trusted=(safe and kind!='record' and c['quality']>=.38 and c.get('intrusion',0)<=.18)
        if setting and (not trusted or 'exchange' in policy['avoid']):continue
        subject=row.get('subject')
        if subject and (text(subject,30) not in seen or (len(subject)>1 and not witnessed(subject,seen))):raise ValueError('主体必须能从画面确认 '+k)
        if not setting and (not trusted or role=='rest' or not b['pressure'] or
                            (policy['ending']=='breathe' and role=='close')):
            n['beat']['pressure']=0
        elif setting or (subject and gesture and kind!='scene' and witnessed(gesture,seen)):
            if not subject:raise ValueError('缺少可见主体 '+k)
            thread=row.get('thread')
            if thread and text(thread,30).startswith('@'):raise ValueError('请使用真实的共同经历')
            if setting and not thread:raise ValueError('备用环境需要共同经历 '+k)
            # Unlinked gestures may earn local focus only. Never invent a common thread.
            n['motion']=dict(kind=kind,subject=subject,safe=True,thread=text(thread,30) if thread else '@'+k)
            dyn.validate(n)
        elif n['motif'] and len(n['motif'])>=2 and witnessed(n['motif'],seen):
            n['visual']=dict(purpose='relate',safe=True,cue=n['motif'],why=detail)
        notes.append(n)
    return dict(args,observations=sorted(notes,key=lambda x:x['id']),topic=req['topic'],cite=EXCERPT['id'],
                **({'choices28':changes} if changes else {}))

def score(x,policy):
    if not policy:return 0.
    b=x.get('beat',{})
    if x['role']=='hook':
        value=(.35*bool(b.get('gesture'))+.12*b.get('pressure',0))*x['card']['quality']
        return value if policy['opening']=='impact' else -value if policy['opening']=='gentle' else 0.
    if x['role']=='close' and policy['ending']=='breathe':return .35*(1-x['card']['energy'])
    return 0.

def select(paths,policy):
    if not policy or not policy['seconds']:return paths[0]
    target=30*policy['seconds']
    def merit(row):
        score,_,n=row
        return (not policy['ceiling'] or n<=target,score-abs(n-target)/35)
    return max(paths,key=merit)

def options(s,plan,options,load):
    p=plan.get('intent26')
    if not p:return options
    omit=set(p['avoid'])
    if s['role']=='hook' and p['opening']=='gentle':return []
    if s['role']=='close' and p['ending']=='breathe':return []
    if p['restrained'] and load>.85:omit.update(('space','detail','accent'))
    return [k for k in options if k not in omit]

def issues(plan):
    p=plan.get('intent26')
    if not p:return []
    out=[]
    n=p['seconds']
    if n and p['ceiling'] and plan['frames']>30*n:out.append('超过指定时长上限，请缩短文案或更换候选')
    elif n and not p['ceiling'] and abs(plan['frames']-30*n)>max(45,n*4.5):
        out.append('与目标时长相差较大，请沿用原任务调整观察及字幕量')
    for s in plan['shots']:
        method=s.get('visual',{}).get('method')
        method={'push':'detail','isolate':'detail'}.get(method,method)
        if s.get('motion'):method='exchange'
        if method and method!='hold' and not options(s,plan,[method],0):
            out.append(s['id']+' 与用户要求冲突，请保留原镜')
    return out

NATIVE=Path(__file__).resolve().parents[1]/'skills'/'production26.md'
DIGEST='304d6f5ad7aa3e334a4610e09a31d5682b10d4fda5a9c4c8a380c4e449f0df30'

def profile():
    import editorial_profiles
    raw=NATIVE.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=DIGEST:raise ValueError('实拍编导规则已变化，请核对安装包')
    body=raw.decode('utf8')
    info=editorial_profiles.parse(body,'production26')
    info['id']='native26-'+DIGEST[:16]
    return info,DIGEST,{'SKILL.md':body}

def live_brief(brief,policy):
    result=dict(brief)
    if policy.get('seconds'):result['seconds']=policy['seconds']
    if len(policy.get('avoid',()))==4:result['presentation']='classic'
    return result

def live_decide(data,shots,policy):
    '''Compete only on uncommitted speech beats, using the current sentence's evidence.'''
    import creative21
    from actions18 import verified_targets212
    report=[];pool=[]
    import potential263
    anchors={(p['take'],p['first']) for p in potential263.speech(data) if len(p['reasons'])>=2} if policy.get('discover263') else set()
    if policy.get('resonance264'):
        import resonance264
        for pair in resonance264.dialogue(data):
            anchors.update((pair['take'],j) for j in pair['action_lines'])
    for i,s in enumerate(shots):
        k,j=s.get('take'),s.get('first')
        report.append(dict(take=k,first=j,decision='preserve'))
        beat=editorial28.speech_beat(data,s) if 'editorial28' in policy else {}
        if (s.get('document_context') or s.get('analysis206',{}).get('check_words')
                or s.get('intent') in ('hold','pause','reaction') or s.get('visual_span')
                or s.get('actions') or s.get('screen212') or s.get('proof19')
                or s.get('presentation')=='classic' or s.get('auto_direct') is False
                or (not i and policy['opening']=='gentle')
                or (i+1==len(shots) and policy['ending']=='breathe')):continue
        take=data['takes'].get(k,{})
        hits=[m for m in take.get('creative_moments',[]) if m.get('sentence_index')==j]
        if len(hits)!=1:continue
        m=hits[0]
        span=m.get('span')
        if not span or len(span)!=2 or span[1]-span[0]<.75:continue
        targets=verified_targets212(m)
        hand=m.get('has_hand_motion')
        acted=m.get('acting_events')
        showing=s.get('intent') in ('product','demonstrate','result')
        token=s.get('keyword') or ''
        ranked={}
        if showing and targets:
            ranked.update(object_extract=3.4,object_showcase=3.6,evidence_magnify=2.7)
            if len(targets)>1:ranked['multi_object_array']=4
        if hand and (targets or s.get('intent')=='demonstrate'):
            ranked['action_follow']=3.9 if showing else 2.3
        if acted and not showing:
            ranked['person_isolate']=2.7
            ranked['person_outline']=2.4
        if not beat.get('quiet') and 2<=len(token)<=7 and token in ''.join(s.get('captions',[])) and (acted or hand):
            ranked['token_emphasis']=2.2
        for action,value in ranked.items():
            if action not in m.get('executable_actions',[]):continue
            category='accent' if action=='token_emphasis' else 'space' if action=='multi_object_array' else 'detail'
            if category in policy['avoid']:continue
            value+=.6*(not i and policy['opening']=='impact')+.15*min(2,span[1]-span[0])
            if (k,j) in anchors:value+=.65
            pool.append((value,i,action))
    selected=[]
    for value,i,action in sorted(pool,key=lambda t:-t[0]):
        if any(abs(i-j)<=(2 if policy['restrained'] else 1) or
               (abs(i-j)<4 and action==a) for j,a in selected):continue
        row=report[i]
        choice=dict(take=row['take'],first=row['first'],action=action)
        try:creative21.attach(data,shots,[choice])
        except ValueError as err:
            row['declined']=str(err)
            continue
        row.update(decision=action,reason='本句动作和已核实目标' if action.startswith(('object','multi','evidence')) else '本句可执行的表演或手势')
        selected.append((i,action))
    return report
