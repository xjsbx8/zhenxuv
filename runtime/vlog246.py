"""Choose how much to leave for the viewer. Never generate pretend comments."""
import re
import vlog244 as voice
import vlog247 as signals
from vlog23_plan import text

GUIDE=('参考 strategy_notes 里同类作品的匿名反馈，遇到不匹配的情境跳过。为每个角度想清楚，观众在哪个动作上能想起自己的事，看完即使不留言能得到什么。'
       '可选填 resonance，按 resonance_format 写。优先让镜头自己回应。能被接着说下去的一句话不必带问号。'
       '只有观众能用具体小事接话时才试开放问题。不给观众预设答案，不征集隐私，不把创作者访谈问题放进字幕。'
       '不要写假评论、模拟统计或要求点赞转发。')
FORMAT=dict(room='观众能补充哪类经历，含 entry',gift='看完获得的感受或可做的小事，含 answer',
            invitation='可留空，若提问须含 last 或 answer，不能与 question 相同')
PUSH=re.compile(r'评论区(?:见|留|说|聊|告|打|扣|等|发)|(?:欢迎|快来|记得|请|给我|大家|来|一起|不妨)(?:留言|点赞|双击|转发|评论)|扣个?[一1]|打个?[一1]|求赞|点个赞|双击(?:屏幕|小红心|支持|爱心|点赞)|点赞(?:关注|转发|收藏|支持)|点关注|关注我|赞同的|敢不敢|不服来|留下你的|来报到|来打卡|接龙|私信我|(?:留下|发我|告诉我|说出)(?:你的)?(?:地址|手机号|身份证|联系方式|住哪)|你是不是也|有没有和我一样|你呢[？?]?$')
PRIVATE=re.compile(r'住哪|住在|住址|地址|联系方式|身份证|微信号|手机号|电话号码|真实姓名|学校全名|公司全名|家庭收入')
OPEN=re.compile(r'如何|怎么|谁|什么|哪|多久|多长|几次|多远|多大|何时|多少')
def pressure(s):
    t=voice.key(s)
    return bool(PUSH.search(t) or re.search(r'(?:都来|来|到|去|在)评论区(?:$|里?分享|里?回复)|(?:点赞|求关注|求转发|欢迎留言)$',t) or voice.BAIT.search(s))
def question(line,idea):
    v=idea['voice']
    return (bool(OPEN.search(line)) and line.endswith(('？','?')) and len(re.findall('[？?]',line))==1
            and not re.search('评论区|留言|点赞|关注我|求转发',line) and not pressure(line) and not PRIVATE.search(voice.key(line)) and not voice.FILLER.search(line)
            and any(voice.contains(v[k],line) for k in ('last','answer'))
            and voice.key(line) not in {voice.key(idea[k]) for k in ('question','hook')}
            and not set(re.findall(r'\d+',line))-set(re.findall(r'\d+',idea['ending']))
            and voice.frames(line)<=90)

def design(idea,raw,history):
    v=idea['voice'];link=idea['transfer']
    if pressure(idea['hook']) and not v['selected']['user_text']:
        raise ValueError('开头需要真实处境，请删掉互动要求')
    if raw is not None:
        if not isinstance(raw,dict) or set(raw)!=set(FORMAT):raise ValueError('请按 resonance_format 表达，不能提交模拟反馈')
        room=text(raw['room']);gift=text(raw['gift'])
        if v['entry'] not in room or not voice.contains(v['answer'],gift) or pressure(room) or pressure(gift):
            raise ValueError('参与空间与情绪收获须对应处境和结尾')
        prompt=raw['invitation']
        if not isinstance(prompt,str):raise ValueError('请用空串留白')
        prompt=text(prompt,26) if prompt else ''
    else:
        room=idea['viewer'];gift=idea['ending'];prompt=''
    opening=signals.method(idea)
    # A pivot or an answered question already gives the audience a way in.
    open_hook=bool(re.search(r'[？?]',idea['hook']))
    allow=bool(prompt and not open_hook and idea['arc']!='quiet' and question(prompt,idea))
    choices=['silent','statement']
    if allow:choices.append('invitation')
    if idea['arc']=='quiet':
        preferred='silent';choices=['silent']
    elif allow:preferred='invitation'
    elif v['last']!=v['first'] and (open_hook or v['last'] in v['point']):preferred='silent'
    else:preferred='statement'
    recommendations=signals.advice(history,link['domain'],signals.family(link),opening,preferred,choices)
    avoid=[]
    if any(x['signal'] in ('pressure','unpaid') for x in recommendations['observations']):
        if recommendations['close']=='invitation':
            avoid=recommendations['observations']
            recommendations=signals.advice(history,link['domain'],signals.family(link),opening,'silent',['silent'])
            allow=False
    if avoid:recommendations['observations'].extend(avoid)
    close=recommendations['close']
    return dict(room=room,gift=gift,opening=opening,close=close,
                invitation=prompt if close=='invitation' else '',
                dropped_question=bool(prompt and close!='invitation'),
                cue=v['last'],learning=recommendations,
                status='创作假设，未经观众验证')

def instruction(spec):
    if not spec:return ''
    ending={'silent':'让末镜的动作回答，建议 line 留空。','statement':'把收获落在末镜具体动作上，最多一句。','invitation':'只有确有价值才用已核对的 invitation，亦可留白。'}[spec['close']]
    return ('参考 angle.participation 的 room 与 gift，不代替观众发言。'+ending+
            '不索取互动。'+''.join(x['tip'] for x in spec['learning']['observations']))

def check(angle,seq):
    spec=angle.get('participation')
    if not spec:return
    end=seq[-1];line=end['line']
    for s in seq[1:]:
        if pressure(s['line']):raise ValueError('请删除强制互动或隐私征集')
        if s['line'] and voice.key(s['line'])==voice.key(angle['question']):
            raise ValueError('向创作者提问的内容不能作观众字幕')
    if not voice.contains(spec['cue'],end['seen']):raise ValueError('收尾缺少承接情绪的可见细节')
    finish='silent' if not line else 'statement'
    if re.search('[?？]',line):
        if not spec['invitation'] or line!=spec['invitation'] or not question(line,angle):
            raise ValueError('未核对的收尾问题，请回到具体细节或留白')
        finish='invitation'
    return dict(opening=spec['opening'],close=finish,recommended=spec['close'],evidence=end['id'])

