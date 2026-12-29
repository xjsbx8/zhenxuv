"""Evidence-bound topic discovery. The local index contains relations, never titles."""
import re
import render_book as book
from vlog23_plan import text

# Input action, outcome, mechanism, question. Both observations have to match.
PAIRS=[
 ('点击|提交|按下|出发|排队|到站|呼叫|下单|站台|进站','等待|停在|加载|排队|迟迟|倒计时|停住','阻滞','哪一刻明明已经行动，却只能等？'),
 ('开始|尝试|输入|拧紧|拉开|提交|穿上|按下','重新|再试|重做|反复|再次|又一次|重填','重来','哪一点进展又被清零了？'),
 ('两件|并排|挑选|拿起|比较|菜单|试穿','放回|换成|换了|来回|切换|改选','取舍','做选择最费劲的是舍弃什么？'),
 ('递出|伸手|举起|搬起|抬起|递给','接过|接住|扶住|一起抬|回应','接力','谁分担了哪一步？'),
 ('并肩|同行|交谈|相聚|围坐|牵手','离开|挥手|分别|散场|走远','分离','相聚变成分开的分界在哪里？'),
 ('空白|空桌|空荡|零散|散落|杂乱','排满|摆满|整齐|摆好|装满|铺满','积累','什么变化要回头看才明显？'),
 ('拥挤|热闹|人群|满座|排满','空荡|空位|散去|熄灯|空了','消退','喧闹消失后留下了什么？'),
 ('上涨|上升|攀升|领先|冲高','回落|下跌|跌落|反超','逆转','预期在哪一刻被打破？'),
 ('分开|各自|不同方向|分散','汇合|聚在|相遇|集合','协调','哪些分散的行动终于对上了？')]
# Concept, context, shared mechanism, where the analogy stops.
INDEX=[
 ('排位赛','游戏','阻滞 重来 逆转','排队不等于有输赢'),
 ('候补','出行','阻滞 取舍','没有承诺会轮到'),
 ('冷静期','制度','阻滞 取舍','等待未必出于自愿'),
 ('读档','游戏','重来 逆转','真实经历无法撤销'),
 ('返工','生产','重来','不能据此认定失误'),
 ('试镜','表演','取舍 重来','没有真实评委'),
 ('淘汰赛','体育','取舍 逆转','未必存在胜负'),
 ('接力棒','体育','接力 协调','不暗示真实比赛'),
 ('交班','职场','接力 分离','不推断职业'),
 ('换乘','出行','分离 接力','不推断目的地'),
 ('散场','表演','分离 消退','离开不等于永别'),
 ('退潮','自然','消退 分离','无法预言重逢'),
 ('存款','金融','积累','不代表真实资产'),
 ('拼图','游戏','积累 协调','没有唯一正确答案'),
 ('加时赛','体育','阻滞 逆转','不能推断结果'),
 ('会师','历史','协调','不虚构共同任务'),
 ('合奏','音乐','协调 接力','不推断提前排练'),
 ('过山车','游乐','逆转','变化不说明原因'),
 ('断电','生活','消退','不能声称真的停电')]
GUIDE=('从画面中找动作与结果的落差、微小照顾、共同困境。可另交 anchors 数组补充未被词表覆盖的体验，'
       '每项 id、before、after、relation、question。before 和 after 分别逐字摘自同段 early 和 late，'
       'relation 写可迁移的关系，question 写一个观众能想起自身经历的问题。可用新关系。没有依据就省略。')
NEXT=('先看 anchors 与前后证据，剔除动作主体不一致、否定或仅有时间先后的候选，再独立想一个熟悉而跨界的解释。concepts 是联想线索，允许自创新领域。'
      '优先与直述做比较，联想无增益就只用直述。phase=ideas 交 discovery 和 ideas，'
      '联想项沿用普通角度字段，额外填 bridge，省略 thread 和 proof，'
      '将 after 原词放进对应镜头 detail、turn 或 ending。hook 必须同时出现观众熟悉的入口词和概念。'
      '把观点当假设，复查是否只靠谐音、预设身份、虚构原因、暗示真实事件或偏离用户指定主题。'
      '换成无关素材仍然成立的空话应丢弃。不要预测点赞或杜撰评价。')
FORMAT=dict(anchor='anchors 的 key',entry='hook 和 viewer 共有的处境词',concept='联想概念原词',
            field='概念来源领域',mapping='用 after 原词及概念说明共同机制',limit='类比在哪里失效',
            point='去掉比喻后想表达的观点')
def witnessed(s,line):
    from vlog23_transfer import matches
    return len(s)>=2 and not s.startswith(('不','没','未','无')) and not re.search('没有|未曾|并未|无法确认|看不清|似乎|可能|疑似|看不到|并非',s) and any(matches(re.escape(s),line))

def extract(seen,cards,extra):
    from vlog23_transfer import matches,domain
    if not isinstance(extra,list) or len(extra)>12:raise ValueError('最多补充十二个观察关系')
    found={}
    def add(k,a,b,r,q,source):
        v=seen[k]
        if a==b or v['early']==v['late'] or any(re.search('似乎|可能|疑似|无法确认|看不清',v[f]) for f in ('early','late')) or not witnessed(a,v['early']) or not witnessed(b,v['late']):
            if source=='host':raise ValueError('前后证据必须可定位且不同')
            return
        key=book.key([k,a,b,r])[:12]
        if key in found: return
        found[key]=dict(key=key,id=k,before=a,after=b,relation=r,question=q,source=source)
    for k,v in sorted(seen.items()):
        for x,y,r,q in PAIRS:
            a=next(matches(x,v['early']),None);b=next(matches(y,v['late']),None)
            if a and b:add(k,a,b,r,q,'local')
    for z in extra:
        if not isinstance(z,dict) or set(z)!={'id','before','after','relation','question'}:raise ValueError('补充关系格式错误')
        k,a,b,r,q=[text(z[f],n) for f,n in zip(('id','before','after','relation','question'),(16,36,36,18,80))]
        if k not in seen or not q.endswith(('？','?')) or len(r)<2:raise ValueError('观察编号、关系或问题无效')
        add(k,a,b,r,q,'host')
    for z in found.values():
        v=seen[z['id']]
        z['support']=sorted({w['id'] for w in found.values() if w['relation']==z['relation']
                            and w['id']!=z['id'] and seen[w['id']]['late']!=v['late']
                            and cards[w['id']]['take']!=cards[z['id']]['take']})
        z['concepts']=[dict(concept=c,field=f,limit=l) for c,f,rs,l in INDEX
                       if z['relation'] in rs.split() and c not in v['early']+v['late']
                       and f not in DOM.get(domain([v]),())]
    return sorted(found.values(),key=lambda z:(-len(z['support']),-cards[z['id']]['quality'],z['key']))

DOM={'travel':('出行',),'daily':('生活',),'software':('软件',),'data':('数据',),'commerce':('电商',),'conversation':('访谈',)}
def verify(raw,idea,discovery,req):
    from vlog23_transfer import domain
    if not isinstance(raw,dict) or set(raw)!=set(FORMAT):raise ValueError('联想需说明依据、共同机制、边界和观点')
    d={k:text(v,18 if k in ('entry','concept','field','anchor') else 90) for k,v in raw.items()}
    z=next((x for x in discovery.get('anchors',[]) if x['key']==d['anchor']),None)
    if not z:raise ValueError('联想未绑定本轮证据')
    v=discovery['observations'][z['id']]
    e,c=d['entry'],d['concept']
    h=text(idea.get('hook'),26)
    if min(len(e),len(c),len(d['field']))<2 or e in c or c in e or e not in h or c not in h or e not in text(idea.get('viewer')):
        raise ValueError('开头须同时呈现生活入口和意外解释')
    if c in v['early']+v['late'] or any(f in d['field'] for f in DOM.get(domain([v]),())):
        raise ValueError('请换一个有距离的领域')
    known=[(f,rs) for name,f,rs,_ in INDEX if c==name]
    if known and (known[0][0]!=d['field'] or (z['relation'] in {p[2] for p in PAIRS} and z['relation'] not in known[0][1].split())):
        raise ValueError('已知概念的领域或关系不符')
    if c not in d['mapping'] or z['after'] not in d['mapping'] or len(set([d['point'],d['limit'],d['mapping'],h]))<4:
        raise ValueError('解释共同机制并区分观点和类比边界')
    if set(re.findall(r'\d+',h))-set(re.findall(r'\d+',req['topic']+v['early']+v['late'])):
        raise ValueError('联想不能引入额外数字')
    return dict(d,evidence={k:z[k] for k in ('id','before','after','relation','support','source')})

