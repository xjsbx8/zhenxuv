"""M23.6. Extract possible shared experiences from host-observed changes.
The host provides visible observations, never a requested category, hook or edit list.
"""
import re
import vlog248,vlog24,vlog244,vlog246,vlog247
from collections import Counter
import render_book as book
from vlog23_plan import text

GUIDE=('先 phase=discover，带 job 与原 skill_path。看本次观察图，args_json 先交 facts 数组，'
 '每项必填 id、early、late，分别用中文写清同段前后能指认的主体和变化。至少三段。'
 '不要提交品类、心理标签、选题答案、剪法、路人身份或听不清的话。跳过无法确认和含隐私的片段。')
GUIDE+=vlog24.GUIDE+vlog248.GUIDE
FORMAT={'facts':[{'id':'候选编号','early':'前面看见什么','late':'后来有什么变化','field':dict(kind='可选观察，person / held / object / scene',subject='画面原词',thread='共享经历',safe='确认可用于重组的布尔值')}]}
# Categories offer context, not a list of allowable emotions. Prefer specific over generic cues.
DOMAINS={
 'software':('软件操作','鼠标|光标|按钮|弹窗|工具栏|对话框|输入框|进度条|报错|文件夹|软件|菜单栏|导出|界面|点击'),
 'commerce':('商品体验','试穿|试用|包装|开箱|商品|标签|价签|瓶盖|材质|面料|尺码|货架|购物车|试色|拉链'),
 'travel':('旅行见闻','行李|旅客|检票口|进站|站台|登机|列车|车站|地铁|航班|车窗|游客|街景|路灯|海边|码头|景区|海岸|山路'),
 'data':('数据观察','折线|柱状|图表|坐标轴|曲线|指标|报表|表格|数据列|散点|峰值|刻度|百分比'),
 'conversation':('人物交流','话筒|麦克风|主持人|受访|访谈|对谈|对坐|两人交谈|发言|采访|递麦|听众'),
 'daily':('日常纪实','厨房|餐桌|早餐|菜场|收摊|摊主|饭盒|洗碗|扫地|灶台|工位|下班|小店|院子|晾衣|店门')}
# A pattern earns its place only through a witnessed cue, irrespective of genre.
LENSES={
 'retry':('重来一次','重新|再试|再次|重试|第二次|反复|又一次|改回|重做|再拉|再拧|再点|重填',
          '哪一次没做成的小事，让人想起自己也多试过一次？','别把重复动作写成已经成功。'),
 'wait':('等待回应','等待|等候|停留|停顿|停住|迟迟|排队|加载|进度条|倒计时|悬停|停在|站着不动',
         '观众也曾在哪几秒钟里盼一个结果？','未出现结果就保留悬念。'),
 'choice':('来回权衡','来回|两件|对比|左右看|并排|切换|比较|放回|换了|换成|选中|挑选',
           '哪两个选项让人想起自己做决定前的犹豫？','不替当事人断言喜欢哪一个。'),
 'company':('有人接住','接过|接住|递给|递出|并肩|牵手|让座|点头|回应|扶住|相视|对视|一起抬',
            '谁做过这样一个不起眼的动作，让观众想起自己被照顾的时刻？','不要给人物安上亲友关系。'),
 'parting':('结束与离开','离开|收摊|熄灯|合上|背影|关门|关上|回头|远去|驶离|挥手|收起|散场|走远',
            '一个日常的结束，在哪个细节上突然变得舍不得？','离开不能证明永别或失去。'),
 'change':('意料之外','突然|转折|反弹|回落|陡升|骤降|峰值|亮起|打开后|出现|竟然|滑落|断开|破裂|溢出',
           '先让人猜接下来会发生什么，再用真实变化回应猜测。','不要从先后变化推断原因或效果。'),
 'care':('容易忽略的小事','擦拭|抹平|摆正|折好|整理|系好|擦干|缝|抚平|拧紧|细节|对齐|调整|拉好',
         '别人没留意的哪一步，观众自己也一直在做？','别替人物杜撰职业、性格或辛苦。')}

def matches(pattern,s):
    # Negative observations must not count as an observed action.
    for m in re.finditer(pattern,s):
        if not re.search(r'(?:没有|并未|不曾|没|未|不|无|看不到|无法确认|并非|并不)[^，。；、]{0,4}$',s[:m.start()]):
            yield m.group()

def domain(rows):
    scores=Counter()
    for v in rows:
        for name,(_,pattern) in DOMAINS.items():
            scores[name]+=len(set(matches(pattern,v['early']+'。'+v['late'])))
    best=scores.most_common(2)
    if not best or not best[0][1]:return 'other'
    return 'mixed' if len(best)>1 and best[1][1]==best[0][1] else best[0][0]

def discover(req,cards,args,history):
    # Host may see a more specific story than any of the known shared experiences.

    from vlog23_feedback import prior
    facts=args.get('facts')
    if set(args)-{'facts','anchors'} or not isinstance(facts,list) or not 3<=len(facts)<=36:
        raise ValueError('只交 3–36 组前后观察 facts')
    seen={}
    for v in facts:
        if not isinstance(v,dict) or set(v)-{'field'}!={'id','early','late'}:raise ValueError('只接收编号、前后观察和可选的 field')
        k=text(v['id'],16)
        if k not in cards or k in seen:raise ValueError('画面未提供或重复')
        seen[k]=dict(id=k,early=text(v['early']),late=text(v['late']))
        if 'field' in v:seen[k]['field']=vlog248.field(v['field'],seen[k])
    scene=domain(seen.values())
    proposals=[]
    for name,(label,rx,prompt,caution) in LENSES.items():
        hits=[]
        for k,v in sorted(seen.items()):
            a,b=[list(matches(rx,v[f])) for f in ('early','late')]
            if not (a or b):continue
            tok=(b or a)[0]
            # Keep one concrete, recheckable phrase, not just an abstract code.
            line=v['late'] if b else v['early']
            proof=next(t for t in re.split('[，。；！？]',line) if tok in t)
            quality=max(0.,min(1.,cards[k]['quality']))
            merit=.40+.2*quality+.15*(bool(b) and v['early']!=v['late'])+.08*bool(b and a)
            hits.append(dict(id=k,cue=tok,detail=proof,weight=round(merit,4)))
        if not hits:continue
        hits.sort(key=lambda h:(-h['weight'],h['id']))
        local=domain([seen[h['id']] for h in hits])
        kind=local if local not in ('other','mixed') else scene
        signal=prior(history,kind,name)
        score=hits[0]['weight']+.04*min(2,len(hits)-1)
        proposals.append(dict(thread=name,domain=kind,label=label,question=prompt,caution=caution,
            evidence=hits[:5],support=round(score,4),feedback=signal,order=round(score+signal['adjustment'],4)))
    proposals.sort(key=lambda item:(-item['order'],item['thread']))
    anchors=vlog24.extract(seen,cards,args.get('anchors',[]))
    pairs={(t['domain'],t['thread']) for t in proposals}
    pairs.update((scene,'relation/'+a['relation']) for a in anchors if a['source']=='local')
    notes=[]
    for kind,theme in sorted(pairs):
        _,tips=vlog247.learnings(history,kind,theme)
        if tips:notes.append(dict(domain=kind,thread=theme,tips=tips[:4]))
    return dict(strategy_notes=notes,resonance_format=vlog246.FORMAT,voice_format=vlog244.FORMAT,domain=scene,anchors=anchors,bridge_format=vlog24.FORMAT,threads=proposals,observations=seen,revision=book.key([req['topic'],req['stamps'],seen,proposals,anchors,notes,req.get("voice_version")]),
        next=vlog246.GUIDE+vlog244.GUIDE+vlog24.NEXT+('选题假设只用于启发，按画面证据和已授权的观众反馈排序。先核图再写不同角度，参考 feedback.tips 区分看不懂和不共鸣。'
              'phase=ideas，args_json 顶层加 discovery 为此 revision，直述项加 thread。选择不同处境。'
              '对应 evidence 的 cue 必须出现在对应 opening 的 detail、closing 的 ending 或中段转折 turn 中。'
              '若只有一个确切处境可只交一项。没有可信切入点就停止，不借用旧经历。'
              if proposals else '没有匹配的常见处境。可 phase=ideas，args_json 顶层加 discovery 为此 revision。')
        +' 可独立推导新处境，使用 thread=original 并附 proof={id, cue}。cue 摘自该段 early 或 late 的连续可见短语，放入对应 detail、turn 或 ending。新处境不套用旧反馈。没有证据就停止。')

def enrich(discovery,raw,req,cards,history=()):
    import vlog23_dialogue as dialogue
    if set(raw)!={'discovery','ideas'} or raw['discovery']!=discovery['revision']:
        raise ValueError('请使用当前观察版本')
    threads={d['thread']:d for d in discovery['threads']}
    ideas=raw['ideas']
    if not isinstance(ideas,list) or not 1<=len(ideas)<=3:raise ValueError('提交 1–3 个有依据的角度')
    clean=[];used=set();assign={}
    voices={};responses={}
    bridges={};concepts=set();points=[]
    for v in ideas:
        if not isinstance(v,dict):raise ValueError('角度应为对象')
        c=dict(v)
        participation=c.pop('resonance',None)
        if participation is not None and 'voice' not in c:raise ValueError('参与设计需先有主旨')
        if 'voice' in c or req.get('voice_version'):
            voice=vlog244.select(c,c.pop('voice',None),discovery,req,cards)
            voices[c['hook']]=voice
            responses[c['hook']]=participation
        name=c.pop('thread',None)
        bridge=None
        if 'bridge' in c:
            if 'thread' in v or 'proof' in c:raise ValueError('联想证据由引擎绑定')
            bridge=vlog24.verify(c.pop('bridge'),c,discovery,req)
            if bridge['concept'] in concepts:raise ValueError('请换一个联想')
            point=dialogue.words(bridge['point'])
            if any(len(point&prev)>.72*max(1,len(point|prev)) for prev in points):
                raise ValueError('换一个观点，仅更换比喻不算新选题')
            points.append(point)
            concepts.add(bridge['concept'])
            bridges[text(c.get('hook'),26)]=bridge
            ref=bridge['evidence']
            name='original'
            c['proof']=dict(id=ref['id'],cue=ref['after'])
        if name=='original':
            proof=c.pop('proof',None)
            if not isinstance(proof,dict) or set(proof)!={'id','cue'}:raise ValueError('新处境需要原画面依据')
            k=text(proof['id'],16);cue=text(proof['cue'],36)
            fact=discovery['observations'].get(k)
            if not fact or len(cue)<2 or not any(list(matches(re.escape(cue),fact[i])) for i in ('early','late')):
                raise ValueError('新处境须来自此次观察')
            d=dict(domain=discovery['domain'],feedback=dict(basis='new',adjustment=0.),
                   evidence=[dict(id=k,cue=cue,detail=cue,weight=.4+.2*cards[k]['quality'])])
            token=(k,cue,bridge['concept'] if bridge else None)
        else:
            if not isinstance(name,str) or name not in threads:raise ValueError('使用实际发现的处境')
            d=threads[name];token=name
        if token in used:raise ValueError('请换一种处境')
        used.add(token)
        op=text(c.get('opening'),16);cl=text(c.get('closing'),16)
        if op not in cards or cl not in cards:raise ValueError('开场或收尾未提供')
        for h in d['evidence']:
            k=h['id']
            selected=voices.get(c['hook'])
            if selected and k not in (op,cl,selected['pivot']):continue
            if op==k:field,role='detail','hook'
            elif cl==k:field,role='ending','close'
            elif dialogue.follows(cards[op],cards[k]) and dialogue.follows(cards[k],cards[cl]):
                field,role='turn','pivot'
            else:continue
            if list(matches(re.escape(h['cue']),str(c.get(field,'')))):
                assign[text(c.get('hook'),26)]=dict(thread=name,domain=d['domain'],evidence=h,role=role,
                    feedback=d['feedback'],discovery=discovery['revision'])
                break
        else:raise ValueError('切入点缺少可顺接的画面依据')
        voice=voices.get(c['hook'])
        if voice and role=='pivot' and k!=voice['pivot']:raise ValueError('主旨和切入点指向不同转折')
        clean.append(c)
    out=dialogue.pitch(req,cards,{'ideas':clean},allow_single=True)
    for idea in out['ideas']:
        z=assign[idea['hook']]
        idea['transfer']=z
        if idea['hook'] in voices:idea['voice']=voices[idea['hook']]
        if idea['hook'] in bridges:
            z['bridge']=bridges[idea['hook']]
            idea['review']='核对两处画面依据和类比边界；联想仅为创作假设。'
        idea['order']=round(idea['fit']+.2*z['evidence']['weight']+z['feedback']['adjustment'],4)
        if 'voice' in idea:
            strategy=vlog246.design(idea,responses[idea['hook']],history)
            idea['participation']=strategy
            idea['order']=round(idea['order']+strategy['learning']['adjustment'],4)
    out['ideas'].sort(key=lambda v:(-v['order'],v['hook']))
    out['revision']=book.key([out['revision'],out['ideas']])
    return out
