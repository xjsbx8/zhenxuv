"""Aggregate observed responses. Never persist comment text or generated dialogue."""
import re,unicodedata
from collections import defaultdict
from statistics import mean
from vlog24 import PAIRS

# One primary outcome per distinct comment. Conservative lexical cues, not sentiment scores.
OUTCOMES=('experience','continuation','relief','action','unclear','unpaid','pressure','other')
BARRIERS={'unclear','unpaid','pressure'}
POSITIVE={'experience','continuation','relief','action'}
RULES=[
 ('pressure',r'求赞|引战|骗互动|强行互动|诱导评论|硬要我评论|求评论|别再问了'),
 ('unpaid',r'标题党|文不对题|货不对板|结尾.{0,4}(没交代|没回应|跑题|没接住|太突然)|说好的.{1,10}呢|答非所问'),
 ('unclear',r'没看懂|看不懂|想表达什么|什么意思|没明白|不知所云|开头.{0,4}没懂'),
 ('action',r'我(刚|已经|今天|马上|也)?(照着|跟着|试了|学会了|发给了|约了|去试|准备试)|我这就去'),
 ('relief',r'被理解了|终于有人懂|突然释怀|松了[一口]+气|原来不止我|原来不只我|原来我不是一个人|说到我心里'),
 ('experience',r'我(也|还)?(上次|去年|之前|那年|以前|那天|小时候|昨天|读书时|下班时)|我和.{1,8}也|我也(有过|经历过)|让我想起|想起了我'),
 ('continuation',r'我来接|接上句|接个梗|下一句|我来补|横批|上联|下联|续句|建议改成')]
def normalize(val):
    if not isinstance(val,str) or len(val)>300:raise ValueError('单条评论限三百字')
    value=unicodedata.normalize('NFKC',val).casefold()
    if re.search(r'@|https?://|www\.|(?:\d[\s.-]*){7}|微信号|手机号|抖音号|身份证',value):
        raise ValueError('请先移除账号、链接或联系方式')
    return re.sub(r'[\W_]+','',value)

def classify(t,raw):
    ambiguous=bool(re.search(r'反讽|才怪|并非|但是|然而|并没有|没觉得|不觉得|并不|根本没|不是说',t))
    outcome='other'
    for key,rx in RULES:
        hit=re.search(rx,t)
        if not hit:continue
        if re.search(r'(不是|没有|并非|不算|别说|并不|怎么会|不像)$',t[:hit.start()]):break
        if key in POSITIVE and (ambiguous or re.search(r'[?？]|没试|没经历|谈不上|否认|没感到|别再|不认同|不想|没用|无效',raw)):break
        outcome=key
        break
    if outcome=='unclear':return 'confused',outcome
    if outcome=='relief' and '原来我不是一个人' in t:return 'related',outcome
    if re.search('没共鸣|没有共鸣|不共鸣|无感|无法共情|没感觉|没被戳中|不像我|不是我|没代入感',t):
        return 'unrelated','other' if outcome in POSITIVE else outcome
    if outcome=='relief':return 'related',outcome
    if outcome in ('other','experience') and not ambiguous and not re.search(r'不|没|[?？]',raw) and re.search('我也是|我也经历过|我也有过|让我想起|说的就是我|这就是我|太有共鸣|我也一样|被戳中|和我一样',t):
        return 'related',outcome
    return 'other',outcome

def family(link):
    name=link.get('thread')
    if name!='original':return name
    z=link.get('bridge',{}).get('evidence',{})
    if z.get('source')=='local' and z.get('relation') in {p[2] for p in PAIRS}:
        return 'relation/'+z['relation']
    return None

def method(angle):
    if angle['transfer'].get('bridge'):return 'analogy'
    return 'inversion' if angle['voice']['selected']['twist'] else 'direct'

def strategy(angle,plan):
    # Bind to the reviewed cut, never to the recommended ending.
    if 'participation' not in angle:return
    final=(plan.get('connection') or {}).get('participation')
    if not final or final['opening']!=method(angle) or final['close'] not in ('silent','statement','invitation'):
        raise ValueError('缺少本片实际表达记录')
    return dict(opening=final['opening'],close=final['close'])

def eligible(history,domain,thread):
    if not thread or domain in ('other','mixed'):return []
    return [r for r in history if r.get('domain')==domain and r.get('thread')==thread
            and r.get('strategy') and r.get('source')=='comments' and r.get('outcomes')]

def learnings(history,domain,thread):
    groups=defaultdict(list)
    for row in eligible(history,domain,thread):
        o=row['outcomes'];n=sum(o.values())
        if n<8:continue
        # Cap each work. Exclude unclassified comments from directional evidence.
        good=sum(o[k] for k in POSITIVE);bad=sum(o[k] for k in BARRIERS)
        if good+bad<4:continue
        tech=row['strategy']
        groups[tech['opening'],tech['close']].append(((good-bad)/(n+8),o))
    tips=[]
    for (opening,close),works in sorted(groups.items()):
        if len(works)<2:continue
        for key,tip in [
            ('pressure','取消索取互动，让画面自行结束。'),('unpaid','检查末镜是否回答开头，别把问题扔给观众。'),
            ('unclear','先给出场景，检查观众能否看懂动作。'),('experience','尝试保留能让人想起自己经历的日常细节。'),
            ('continuation','有观众自发续写，可让有趣的联想停在半拍。'),('relief','有观众感到被理解，给情绪留一点时间。'),
            ('action','观众提到尝试，保留能看清的实际步骤。')]:
            hits=sum(o[key]>=2 and o[key]*5>=sum(o.values()) for _,o in works)
            if hits>=2:tips.append(dict(opening=opening,close=close,signal=key,works=hits,tip=tip))
    return groups,tips

def compare(groups,opening,close,axis):
    # Hold the other dimension fixed. An isolated hit cannot win a comparison.
    key=(opening,close)
    by={k:[x[0] for x in works] for k,works in groups.items()
        if k[1-axis]==key[1-axis] and len(works)>=2}
    if key not in by or len(by)<2:return 0.
    if any(min(v)<0<max(v) for v in by.values()):return 0.
    delta=mean(by[key])-mean(mean(v) for v in by.values())
    return round(max(-.04,min(.04,delta*.12)),5)

def advice(history,domain,thread,opening,preferred,available):
    groups,tips=learnings(history,domain,thread)
    # Only compare endings already supported by this shot. Never force a question.
    weights={k:compare(groups,opening,k,1) for k in available}
    winner=max(weights,key=weights.get)
    close=winner if weights[winner]>.008 and weights[preferred]<0 else preferred
    score=compare(groups,opening,close,0)
    return dict(close=close,adjustment=score,closing_adjustments=weights,
                comparable_works=len(groups.get((opening,close),[])),
                observations=[v for v in tips if v['opening']==opening and v['close']==close],
                note='同类已确认作品中的关联，仅用于微调。零分也可能是可比反馈不足。')

