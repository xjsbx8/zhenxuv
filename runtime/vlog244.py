"""Compare host-written openings and check what survives the final edit decision."""
import math,re
from vlog23_plan import text,wrap,CURVES
from vlog24 import witnessed

FORMAT=dict(entry='观众自己的处境词，viewer、point 和开头共有',point='一句大白话，联想时沿用 bridge.point',
            first='开场画面原词',pivot='转折候选编号',change='转折画面原词',last='收尾画面原词',
            answer='point 与 ending 共享的回应词，异于 entry',
            alternatives=[dict(line='另一种自然说法',twist='出乎意料的具体原词，直述填空串')],
            twist='hook 中不同于入口的意外解释，直述填空串')
GUIDE=('每项 idea 增加 voice，按 voice_format 填写。先用一句话写观众在什么具体时刻会想到自己，再用另一个真实细节'
       '改变直觉。写一句像发给朋友的话和一至两句不同说法，首选放 hook。开头除入口外也需呼应一个画面或观点原词，联想可用概念代替。联想项备选中允许直述。'
       '去掉比喻仍应说得通。不要替观众宣布感动、许诺结果或杜撰人物关系。读出声，去掉空泛铺垫和结论式说教。'
       'first/change/last 至少两字，分别逐字来自对应观察及 detail/turn/ending。pivot 与中段证据同镜。'
       'answer 要能说明结尾回应了什么。没有可证实的落点就放弃该题。')
BAIT=re.compile(r'震惊|不看后悔|看完.{0,4}震撼|看到最后|最后有惊喜|必看|全网第一|全网都|没人告诉你|绝对能|保证能|包你|一定能|百分之百|唯一真相|所有人都|彻底改变人生|颠覆.{0,3}认知|[!！]{2,}')
FILLER=re.compile(r'在这个[^，。]{0,8}时代|今天带你|你有没有发现|你知道吗|家人们谁懂|让我们一起|原来这就是|人生就像|岁月静好|治愈一切|双向奔赴|生活的意义|赋能|重新定义|(?:不是|并非).{1,10}而是')
def units(s):
    return sum(1 if not x.isascii() else max(1,len(x)*.52) for x in re.findall(r'[a-zA-Z0-9]+|[^\W_]',s))
def frames(s):
    return math.ceil(30*(.52+units(s)/6.2))
def key(s):
    return re.sub(r'[\W_]+','',s.casefold())
def contains(s,f):
    return len(key(s))>=2 and witnessed(s,f) and not re.search(r'(没有|并不|不再|无法|不能|并未|没能|从未|未能)\s*'+re.escape(s),f)
def check(line,twist,voice,idea,req,card,source):
    line=text(line,26)
    locked=line in req['topic'] and len(line)>=4
    if not isinstance(twist,str) or len(twist)>14:raise ValueError('意外解释应摘自开头')
    twist=twist.strip()
    entry=voice['entry']
    if entry not in line:raise ValueError('没有具体处境入口')
    if twist and (twist not in line or len(key(twist))<2 or twist in entry or entry in twist):
        raise ValueError('意外解释与入口没有区分')
    if set(re.findall(r'\d+',line))-set(re.findall(r'\d+',source+req['topic'])):
        raise ValueError('开场数字没有证据')
    if not locked and BAIT.search(line):raise ValueError('夸大或吊胃口')
    wrap(line)
    speed=min(1,max(30/card['fps'],.54+CURVES[idea['arc']][0]*.48))
    available=int((card['end']-card['start']-.1)*30/speed)
    required=max(37,round(30*(.52+len(line)/6.2)))
    if required+6>available:raise ValueError('首镜时长不足')
    read=frames(line)+3
    if read>90 and not locked:raise ValueError('三秒内读不完')
    style=bool(FILLER.search(line))
    if style and not locked:raise ValueError('套话或宣传腔，换成日常细节')
    return dict(line=line,twist=twist,read_frames=read,within_3s=read<=90,
                user_text=locked,review_style=style or bool(BAIT.search(line)))

def select(c,voice,d,req,cards):
    from vlog23_dialogue import follows,words
    if not isinstance(voice,dict) or set(voice)!=set(FORMAT):raise ValueError('请按 voice_format 比较开场')
    v={k:text(value,90 if k=='point' else 36) for k,value in voice.items() if k not in ('alternatives','twist')}
    if c.get('arc') not in CURVES:raise ValueError('情绪走向无效')
    ids=[text(c.get('opening'),16),v['pivot'],text(c.get('closing'),16)]
    obs=d['observations']
    if len(set(ids))!=3 or any(i not in obs for i in ids) or not all(follows(cards[i],cards[j]) for i,j in zip(ids,ids[1:])):
        raise ValueError('缺少顺接的开场、转折或结尾画面')
    for k,name,field in zip(ids,('first','change','last'),('detail','turn','ending')):
        cue=v[name]
        if not any(contains(cue,obs[k][side]) for side in ('early','late')) or not contains(cue,text(c.get(field))):
            raise ValueError('画面依据已变化 '+name)
    if key(v['first'])==key(v['last']) and key(v['change'])==key(v['last']):
        raise ValueError('三个证据没有变化')
    e,a,p=v['entry'],v['answer'],v['point']
    if e not in text(c.get('viewer')) or e not in p or len(key(e))<2 or not contains(a,p) or not contains(a,c['ending']) or a in e or e in a:
        raise ValueError('观众处境、主旨与结尾回应未对齐')
    bridge=c.get('bridge')
    if bridge is not None and (not isinstance(bridge,dict) or bridge.get('point')!=p or bridge.get('entry')!=e):
        raise ValueError('联想与主旨不一致')
    other=voice['alternatives']
    if not isinstance(other,list) or len(other)>2:raise ValueError('最多两条备选')
    original=text(c.get('hook'),26)
    fixed=original in req['topic'] and len(original)>=4
    if not fixed and not other:raise ValueError('请增加一种自然说法')
    accepted=[];rejected=[];seen=set()
    for x in [dict(line=original,twist=voice['twist'])]+other:
        if not isinstance(x,dict) or set(x)!={'line','twist'}:raise ValueError('备选字段错误')
        line=text(x['line'],26)
        if not key(line) or key(line) in seen:continue
        seen.add(key(line))
        try:
            r=check(line,x['twist'],v,c,req,cards[ids[0]],' '.join((obs[ids[0]]['early'],obs[ids[0]]['late'])))
            rest=line.replace(e,'')
            concrete=set()
            for phrase in [v['first'],v['change'],v['last'],p]:
                concrete.update(words(phrase.replace(e,'')))
            if not r['user_text'] and not words(rest)&concrete and not (bridge and text(bridge.get('concept'),18) in rest):
                raise ValueError('处境之外没有画面或主旨支撑')
            if not r['user_text'] and key(line)==key(c['ending']):raise ValueError('结尾复述标题')
            accepted.append(r)
        except ValueError as err:
            rejected.append(str(err))
            if fixed:raise
    if not fixed and len(seen)<2:raise ValueError('备选只改了标点')
    if not accepted:raise ValueError('开头需重写 '+'、'.join(rejected))
    # Keep the host's preferred natural line unless it fails or has no concrete connection.
    def tie(x):
        return (bool(words(x['line']) & words(v['first']+v['change']+v['last']+a)),x['line']==original,-x['read_frames'])
    winner=accepted[0] if fixed else max(accepted,key=tie)
    c['hook']=winner['line']
    if bridge and text(bridge.get('concept'),18) not in c['hook']:
        # A literal alternative must still inherit the witnessed action.
        z=next((z for z in d['anchors'] if z['key']==bridge.get('anchor')),None)
        if not z:raise ValueError('联想依据已变化')
        c.pop('bridge')
        c.update(thread='original',proof=dict(id=z['id'],cue=z['after']))
    return dict(v,selected=winner,rejected=rejected,alternatives=[x for x in accepted if x!=winner])

def review(seq,captions,angle,intent):
    v=angle.get('voice')
    if not v:return None
    lead,pivot,last=[next(s for s in seq if s['role']==role) for role in ('hook','pivot','close')]
    for shot,k in zip((lead,pivot,last),('first','change','last')):
        if not contains(v[k],shot['seen']):raise ValueError('入选画面不再支持主旨 '+k)
    if pivot['id']!=v['pivot'] or not contains(v['change'],intent['turn']):
        raise ValueError('转折已偏离选题')
    if not contains(v['answer'],intent['ending']) or not contains(v['answer'],last['meaning']):
        raise ValueError('结尾未回应开场')
    if not contains(v['entry'],intent['tension']):raise ValueError('处境已偏离原题')
    sel=v['selected']
    start,end,_,_,lines=captions[0]
    if ''.join(lines)!=sel['line'] or start+frames(sel['line'])>min(90,end) and not sel['user_text']:
        raise ValueError('首句或实际可读时长不符')
    for s in seq[1:]:
        line=s['line']
        if BAIT.search(line) or line and key(line)==key(sel['line']):raise ValueError('正文夸大或重复开头')
        if s is last and line and not any(contains(v[x],line) for x in ('last','answer')):
            raise ValueError('末句未回应主旨，可留白')
    return dict(point=v['point'],within_3s=start+frames(sel['line'])<=min(90,end),proof=[s['id'] for s in (lead,pivot,last)])

