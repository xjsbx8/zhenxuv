"""M28.1–3. Local comparisons over witnessed beats and verbatim speech.

All text originates with the user, the native transcript or the observing host.
Scores rank competing readings of the same material, never predict retention.
"""
import re
import unicodedata
from difflib import SequenceMatcher

VERSION = 'M28.3'
GUIDE = ('从具体麻烦或小愿望切入，找预期和实拍结果的差别。有依据才试轻松说法，'
         '笑点落在自己或处境，不替人编经历。去掉玩笑后仍须指向正文。'
         '画面交代动作和结果，文字补动机、感受或方法，可留白。'
         '正文有更自然的说法时可在该行加 options28 字符串数组，最多两句备选，同次提交。')
LIVE = ('从原话找熟悉处境与真实反应，保留转折和限定。录屏证明操作，'
        '口播保留原因和感受，勿重配台词。复核 review28 的缺证与重复，勿将个人总结当软件输出。')

def capabilities():
    return dict(version=VERSION, narrative284='M28.4', scope=['auto.live','auto.vlog'], extra_calls=0,
                voice='verbatim', text='observed_candidates', sfx=False)

def preferences(request):
    serious = re.search('严肃|庄重|悼念|追悼|灾难|(?:不要|不用|别|避免|不想|不需要|禁止|不要太|不加).{0,4}(?:玩梗|幽默|段子|搞笑|调侃|开玩笑|戏谑)',request)
    playful = re.search('俏皮|幽默|戏谑|自嘲|玩梗|搞笑|有趣',request)
    return dict(tone='plain' if serious else 'light' if playful else 'adaptive',
                steps=bool(re.search('逐步|一步步|每一步|操作指南|逐句讲解|详细教程',request)),
                protect=bool(re.search('逐字保留|一字不改|原文不动|定稿|不要改.{0,2}(?:文案|台词|字幕)',request)))

def clean(s):
    return re.sub(r'[^\w]','',unicodedata.normalize('NFKC',s).lower())

def grams(s):
    s=clean(s)
    return {s[i:i+2] for i in range(len(s)-1)}-set('这个 那个 我们 你们 大家 真的 就是 然后 一个 可以 一下 其实 现在 还是'.split())

LECTURE=re.compile('(?:你们?|大家)(?:都|就|一定|可|也)?(?:必须|应该|得学会|要懂得|要记住|要明白|要学会|赶紧|还不快)|听我一句|记住了|划重点|这告诉我们|教你做人|千万要牢记')
SHAME=re.compile('(?:只有|就是|都是|你是|你才是|不.{1,5}就是)(?:笨蛋|傻子|蠢货|废物|穷鬼)|活该|你连.{1,6}都不会|智商税交少了')
HYPE=re.compile('百分之百|包你.{1,4}成功|稳赚不赔|绝对有效|保证.{0,4}(?:学会|成功|涨粉)|看完.{0,4}人生|都给我买')
PREMISE=re.compile('每次|每回|总是|好不容易|本来|以为|想要|只想|明明|最怕|只打算|原计划|又得|来不及')
CHANGE=re.compile('偏偏|没想到|结果|倒是|反而|原来|居然|却|竟然|才发现|还得|倒先|先把|白忙|倒好')
INNER=re.compile('我(?:也|还|才|本来|以为|想|忍不住|差点|刚|总|只|一直|突然|终于|自己|最怕|最担心|怕|没料到|倒是)|舍不得|松了口气|幸好|好在|有点|没想到|担心|盼着')
STEP=re.compile('点击|点开|选中|按下|拖动|选择|打开|切换|输入|上传|点击发送|拖进|勾选|双击')
SENSITIVE=re.compile('丧亲|去世|葬礼|离世|遇难|重病|确诊|家暴|遇害|受灾|伤亡|急救')
LIMIT=re.compile('没能|不能|未能|还没|不支持|只支持|只能|仅限|无法|需要手动|还得自己|还要自己|还得手动|还需要|还得调|还要调|还得改|还要改|还要手动|还得再|还得我|不是所有|只适合|仅供|(?:自己|手动|人工)(?:再|来|去)?(?:调|改|核对|复核|检查|确认|把关)')
PERSONAL_RECAP=re.compile(r'我.{0,12}(?:概括|总结一下|总结下|复述|说一下后面|浓缩成)|后面.{0,6}我来讲')
GAG=re.compile('笑死|哈哈|绷不住|笑不活|喜提|蚌埠住|破防了|乐死|笑麻了')

def flags(line):
    t=clean(line)
    return [k for k,pattern in [('lecture',LECTURE),('shame',SHAME),('promise',HYPE)] if pattern.search(t)]

def live_guide(payload,spoken):
    """One actionable route. Do not concatenate the legacy manual shot authoring manual."""
    lines=['按 next255 续接，自动预审省略 shots。核对授权素材、原声、隐私和前后因果。']
    if not payload.get('source_only21'):lines.append('核对 reference223，参考只提供意图。')
    if payload.get('orientation223'):lines.append('先核对 orientation223 是否倒置。')
    if payload.get('screens212'):lines.append('对照 screens212 三帧和原声，缺证保留原景。')
    if spoken:
        lines.append(LIVE)
    else:lines.append('无对白，不补台词或虚构字幕，按可见变化取舍。')
    lines.append('按现有入口操作，无需查源码。预审通过并获同意后才可导出。')
    return ''.join(lines)

def new_claim(line,support):
    """High-risk additions. Not a semantic truth classifier."""
    for pattern in (r'(?:我|我的)(?:爸爸|妈妈|父亲|母亲|丈夫|妻子|女儿|儿子|男友|女友|前任|同事|老板|朋友|同学)',
                    r'(?:小时候|那年夏天|失业了|毕业那年|去世了|第一次去|确诊了|赚了|亏了|治好了)',
                    r'[一二三四五六七八九十百千万两]+(?:岁|年|万元|块钱|小时|倍|天|折)'):
        if any(x not in support for x in re.findall(pattern,line)):return True
    return False

def duplication(line,seen):
    """Conservative directional containment. An added motive or negation matters."""
    a,b=clean(line),clean(seen)
    if len(a)<4 or not b or INNER.search(a) or re.search('没有|不敢|还没|并非|为了|因为|免得|才懂|怎么|为什么|怕|别|不要|却',a):
        return False
    if a in b:return True
    if len(a)<6 or set(re.findall(r'\d+',a))!=set(re.findall(r'\d+',b)):return False
    # Do not treat distinct numbers, opposite actions or a reordered list as equal.
    common=SequenceMatcher(None,a,b,autojunk=False).get_matching_blocks()
    return sum(x.size for x in common)>=.9*len(a) and len(grams(a)&grams(b))>=.74*len(grams(a))

def opening(review,idea,facts,prefs):
    """Check whether removing the actual visual turn would weaken this hook."""
    hook,pivot,close=review['ids']
    a,b,c=[facts[k]['seen'] for k in (hook,pivot,close)]
    line=review['line']
    risks=flags(line)
    if risks:raise ValueError(hook+' 开场改用具体处境，避免命令、贬低或承诺效果')
    serious=prefs.get('tone')=='plain' or SENSITIVE.search(a+b+c+idea['viewer']+idea['turn'])
    if serious and (review['association'] or GAG.search(line)):
        raise ValueError(hook+' 当前语境优先直述')
    # Common subject words and the required entry cannot prove a turn by themselves.
    extra=grams(line.replace(review['entry'],''))
    setup=extra&grams(a)
    changed=extra&(grams(b)-grams(a))
    other=set().union(*(grams(v['seen']) for k,v in facts.items() if k not in (hook,pivot)))
    shift=bool(changed-other)
    mapping=bool(review['association'] and hook in review['distinct'] and pivot in review['distinct'])
    link=bool(setup and (shift or mapping))
    shared=bool(review['viewer_links'] or grams(idea['viewer']) & grams(a))
    payoff=bool(review['signals']['payoff_visible'] or
                grams(review['answer']) & grams(c))
    angle='parallel' if link and mapping else 'reversal' if link else 'direct'
    # Existing M26 feasibility and relevance still dominate. No bonus for a joke alone.
    bonus=.018*shared+.012*payoff+.018*link
    if prefs.get('tone')=='light' and link and (mapping or CHANGE.search(line)):bonus+=.025
    if duplication(line,a):bonus-=.07
    return dict(angle=angle,shared=shared,setup=hook,turn=pivot,return_to=close,
                distinct_change=sorted(changed-other)[:3],payoff_shown=payoff,
                adjustment=round(bonus,4))

def revise(rows,request,prefs):
    """Choose body wording before duration planning. Do not change locked copy."""
    import resonance264
    from vlog23_plan import text,wrap
    out=[];used=set();audit=[]
    serious=prefs.get('tone')=='plain' or SENSITIVE.search(request+' '.join(str(r.get('seen','')) for r in rows))
    # A different order of observations must yield the same choices.
    for row in sorted(rows,key=lambda r:str(r.get('id',''))):
        n=dict(row)
        variants=n.pop('options28',[])
        key=n.get('id','?')
        role=n.get('role')
        if not isinstance(variants,list) or len(variants)>2 or not all(isinstance(v,str) for v in variants):
            raise ValueError('options28 只接受最多两条正文备选')
        if variants and (role not in ('hook','pivot','build','close') or not n.get('line') or prefs.get('protect')):
            raise ValueError('仅为未锁定的非空文案提供 options28')
        out.append(n)
        if role in ('setting','rest') or not n.get('line') or prefs.get('protect'):continue
        seen=text(n.get('seen'),45)
        base=text(n['line'],26)
        choices=[];discard=[]
        for index,v in enumerate([base]+variants):
            try:
                v=text(v,26)
                wrap(v)
                resonance264.check_language(v)
                risks=flags(v)
                if prefs.get('steps') and role!='hook':
                    risks=[risk for risk in risks if risk!='lecture']
                if risks:raise ValueError(','.join(risks))
                if serious and GAG.search(v):raise ValueError('tone')
                if new_claim(v,request+' '+seen):raise ValueError('unverified_claim')
                if set(re.findall(r'\d+',v))-set(re.findall(r'\d+',request+' '+seen)):
                    raise ValueError('number')
                if any(ord(x)>65535 for x in v):raise ValueError('charset')
                if index and not grams(v)&grams(seen+' '+str(n.get('meaning',''))+' '+base):
                    raise ValueError('unlinked')
                if index and LIMIT.search(base) and not LIMIT.search(v):
                    raise ValueError('lost_qualification')
                repeat=duplication(v,seen)
                merit=(.22*bool(INNER.search(v))+.16*bool(grams(v)&grams(str(n.get('meaning',''))))
                       -.82*repeat-.55*(clean(v) in used)-.18*bool(STEP.search(v) and not prefs.get('steps')))
                if role=='hook':
                    merit+=.22*bool(PREMISE.search(v))+.20*bool(grams(v)&grams(seen))
                    merit-=.25*bool(len(clean(v))>15)
                choices.append((merit,-index,v,repeat))
            except ValueError as err:
                discard.append([index,str(err)[:60]])
        if not choices:
            stage='开场' if role=='hook' else '正文'
            raise ValueError(str(key)+' '+stage+' 请在原任务改为有依据的感受或具体办法，核对 '+str(discard))
        _,idx,v,repeat=max(choices)
        # Keep central turns and user-requested instructions. Only optional visual restatements can go.
        mute=role=='build' and repeat and not prefs.get('steps') and not re.search(r'\d',v) and not LIMIT.search(v)
        n['line']='' if mute else v
        if n['line']:used.add(clean(v))
        if idx or mute or discard or variants:
            audit.append(dict(id=key,choice='visual' if mute else -idx,rejected=discard))
    return out,audit

def vlog_report(plan):
    """Audit actual surviving text and timing, including locked lines."""
    rows=[];prior=set()
    for shot in plan['shots']:
        at=shot['at']
        line=''.join(''.join(cap[-1]) for cap in plan['captions'] if at<=cap[0]<at+shot['n'])
        risk=flags(line)
        if line and clean(line) in prior:risk.append('repeat')
        if duplication(line,shot.get('seen','')):risk.append('literal')
        if line:prior.add(clean(line))
        rows.append(dict(id=shot['id'],role=shot['role'],channel='picture' if not line else
                         'motive' if INNER.search(line) else 'method' if STEP.search(line) else 'context',
                         risks=risk))
    return dict(version=VERSION,beats=rows,check=[r['id'] for r in rows if r['risks']])


def annotate(pool,data,prefs):
    """Attach bounded weights to eligible ASR rows only. Never add new source text."""
    if prefs is None or prefs.get('protect'):return
    by={(x['take'],x['j']):x for x in pool}
    for x in pool:
        k,j=x['take'],x['j']
        take=data['takes'][k]
        raw=take['lines'][j][2]
        if j in take.get('audio206',{}).get('low',[]):continue
        # Corrections must not manufacture a reversal.
        y=by.get((k,j+1))
        setup=bool(PREMISE.search(raw) and PREMISE.search(x['text']))
        pair=bool(setup and y and -.12<=y['lo']-x['hi']<=1.32 and
                  j+1 not in take.get('audio206',{}).get('low',[]) and
                  CHANGE.search(take['lines'][j+1][2]) and CHANGE.search(y['text']))
        reaction=bool(INNER.search(raw) and not STEP.search(raw))
        risk=flags(raw)+flags(x['text'])
        if prefs.get('steps'):risk=[r for r in risk if r!='lecture']
        value=.22*setup+.32*reaction+.65*pair-.9*bool(risk)
        if pair and prefs.get('tone')=='light' and not SENSITIVE.search(raw+y['text']):value+=.18
        x['editorial28']=dict(weight=round(value,3),pair=pair,personal=reaction,
                              risks=sorted(set(risk)),steps=prefs.get('steps',False))

def context_edges(seq,pool,budget,data):
    """Reinstate a contiguous personal aside around demonstrated steps if it fits."""
    by={(x['take'],x['j']):x for x in pool}
    candidates=[]
    # At most one missing sentence between two witnessed blocks, never cross a take.
    slots=[(0,seq[0],-1,None),(len(seq),seq[-1],1,None)]
    slots.extend((i,a,1,b) for i,(a,b) in enumerate(zip(seq,seq[1:]),1)
                 if a['take']==b['take'] and b['j']==a['j']+2)
    for pos,edge,d,following in slots:
        x=by.get((edge['take'],edge['j']+d))
        info=(x or {}).get('editorial28',{})
        qualification=bool(x and d>0 and LIMIT.search(x['text']))
        if not info or info['risks'] or (not qualification and (info['steps'] or not info['personal'])):continue
        lo,hi=(x,edge) if d<0 else (edge,x)
        if not -.1<=hi['lo']-lo['hi']<=1.15:continue
        raw=data['takes'][x['take']]['lines'][x['j']][2]
        if following and not -.1<=following['lo']-x['hi']<=1.15:continue
        if re.search('^(?:所以|然后|这个|接着|要是|如果)|(?:因为|要是|的话|然后|但是|的时候|结果)$',clean(raw)):continue
        if clean(raw).startswith('但是') and not qualification:continue
        if re.search(r'合同|证件|签名|单据|身份证|保证|百分之|一定能|只需|已经成功|二维码|电话|\d{7}',raw+x['text']):continue
        if STEP.search(raw) or flags(raw) or SENSITIVE.search(raw) or PERSONAL_RECAP.search(clean(raw)):continue
        # Require shared context or an adjacent setup/turn. Do not borrow an unrelated anecdote.
        words=grams(raw)&grams(edge['text'])
        if following:words|=grams(raw)&grams(following['text'])
        if not words and not lo.get('editorial28',{}).get('pair') and not (
            qualification and LIMIT.search(raw) and re.match('但|不过|只是|细节|后面|剩下|还得|还要|还需要',clean(raw))):continue
        if any(duplication(raw,s['text']) or duplication(s['text'],raw) for s in seq):continue
        candidates.append((info['weight']+.1*min(3,len(words))+3*qualification,pos,x))
    picks={}
    for _,pos,x in sorted(candidates,key=lambda t:-t[0]):
        if x['cost']>budget or any(clean(x['t'])==clean(r['t']) for r in [*seq,*picks.values()]):continue
        picks[pos]=dict(x,top=None)
        budget-=x['cost']
    result=list(seq)
    for pos in sorted(picks,reverse=True):result.insert(pos,picks[pos])
    return result

def personal_recap(raw):
    t=clean(raw)
    return bool(PERSONAL_RECAP.search(t) and not re.search('帮我|替我|让我看看|给我|我让|我请|我叫|让它|请它|叫它|输入|粘贴|发给|发送指令',t))

def speech_beat(data,shot):
    take=data.get('takes',{}).get(shot.get('take'),{})
    start=shot.get('first',0)
    stop=shot.get('last',start)
    lines=take.get('lines',[])
    if type(start)!=int or type(stop)!=int or not 0<=start<=stop<len(lines):
        return dict(voice='none',risks=[],quiet=True)
    raw=''.join(x[2] for x in lines[start:stop+1])
    low=any(j in take.get('audio206',{}).get('low',[]) for j in range(start,stop+1))
    risks=flags(raw)+(['verify_asr'] if low else [])
    mode=('personal_recap' if personal_recap(raw) else 'boundary' if LIMIT.search(raw) else
          'reaction' if shot.get('intent') in ('pause','reaction','hold') else
          'method' if STEP.search(raw) else 'motive' if INNER.search(raw) else
          'turn' if CHANGE.search(raw) else 'situation' if PREMISE.search(raw) else 'context')
    return dict(voice=mode,risks=risks,quiet=bool(risks or mode in ('reaction','method','personal_recap','boundary') or
                shot.get('screen212') or shot.get('proof19') or SENSITIVE.search(raw)))

def live_report(data,shots,events):
    """Only composed screen events count. Never return transcript or OCR to the adapter."""
    by={}
    for e in events:by.setdefault(e['shot'],[]).append(e)
    rows=[];used=set()
    included={(s['take'],j) for s in shots if type(s.get('first'))==int and type(s.get('last',s['first']))==int
              for j in range(s['first'],s.get('last',s['first'])+1)}
    for i,s in enumerate(shots,1):
        beat=speech_beat(data,s)
        src=data.get('takes',{}).get(s.get('take'),{}).get('lines',[])
        end=s.get('last',s.get('first'))
        if type(end)==int and 0<=end<len(src)-1 and (s['take'],end+1) not in included:
            left,right=src[end],src[end+1]
            if -.12<=right[0]-left[1]<=1.32 and (
                    LIMIT.search(right[2]) or PREMISE.search(left[2]) and CHANGE.search(right[2])):
                beat['risks'].append('lost_context')
        channel='display' if s.get('insert284') else 'source'
        for event in by.get(i,[]):
            if event['status']=='composed' and event.get('sample_count',0)>0:
                channel='screen'
                k=event['event']
                if k in used:beat['risks'].append('repeat_proof')
                used.add(k)
            else:beat['risks'].append('check_proof')
        if s.get('screen212') and channel!='screen':beat['risks'].append('check_proof')
        if channel=='screen' and beat['voice']=='personal_recap':
            beat['risks'].append('recap_attribution')
        if channel=='screen' and beat['voice']=='method':
            beat['risks'].append('avoid_extra_label')
        rows.append(dict(shot=i,voice=beat['voice'],picture=channel,risks=sorted(set(beat['risks']))))
    return dict(version=VERSION,beats=rows,check=[r['shot'] for r in rows if r['risks']],
                shown_events=len(used))

def summary(report):
    """A bounded, actionable first screen. Keep hard QA and consent outside this summary."""
    hints={'lecture':'优先保留具体经历，原声不改词','shame':'核对是否把观众当成笑点',
           'recap_attribution':'区分创作者的概括与原始交付，核对是否误示为软件输出',
           'lost_context':'复听同一拍次紧接的原话，核对转折或限制条件是否被截掉',
           'promise':'核对效果承诺','literal':'核对重复说明','repeat':'核对重复字幕',
           'check_proof':'操作未证实，核对录屏或保留原景','repeat_proof':'核对重复展示',
           'verify_asr':'复听原句','avoid_extra_label':'保留听障字幕，避免叠加操作大字'}
    groups={}
    for r in report['beats']:
        for problem in r['risks']:
            groups.setdefault(problem,[]).append(r.get('shot',r.get('id')))
    return dict(version=VERSION,count=len(report['beats']),check=report['check'],
                focus=[dict(reason=k,at=v,advice=hints.get(k,'复核原镜')) for k,v in groups.items()],
                changes=len(report.get('changes',[])))
