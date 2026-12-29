"""Ground alternative audience hooks in one observation set, before choosing cuts."""
import re
import render_book as book
from vlog23_plan import text,wrap,CURVES

GUIDE=('默认先 phase=ideas，使用原 job 和 skill_path。根据观察图提出 2–3 个不同的观众共鸣点。'
 'topic 已明确时沿用原题，从不同生活经验切入。先想谁会在心里接下一句，写下他会想到的具体小事。'
 '第一句话让人想到自己，末尾用真实细节改变对开头的理解。不要揣测路人的经历和身份。'
 '只问一个能改变剪法、没有预设答案的问题。证据仅够一个方向或用户已定稿可直接 compose。')
FORMAT={'ideas':[dict(viewer='观众会想起哪件自己的事',hook='给观众的第一句话',opening='候选编号',
 detail='开场可见事实',turn='情绪变化及其画面依据',ending='能回应开头的具体细节',closing='候选编号',
 arc='reflect / release / quiet',question='给创作者的一个开放问题？')]}
def words(s):
    s=re.sub(r'[^\w]','',s.casefold())
    return {s[i:i+2] for i in range(len(s)-1)}

def distance(a,b):
    return sum(abs(x-y) for x,y in zip(a['signature'],b['signature']))/len(a['signature'])

def follows(a,b):
    return (a['take']!=b['take'] or a['end']<=b['start']+.001) and distance(a,b)>=3

def pitch(req,cards,args,allow_single=False):
    if set(args)!={'ideas'} or not isinstance(args['ideas'],list) or not (1 if allow_single else 2)<=len(args['ideas'])<=3:
        raise ValueError('提交两到三个有画面支撑的不同角度')
    ranked=[]
    for idea in args['ideas']:
        if not isinstance(idea,dict) or set(idea)!=set(FORMAT['ideas'][0]):
            raise ValueError('请按给出的完整结构提交角度')
        d={k:text(v,26 if k=='hook' else 90) for k,v in idea.items()}
        if d['arc'] not in CURVES or d['opening'] not in cards or d['closing'] not in cards:
            raise ValueError('情绪走向或候选编号无效')
        if len(re.findall('[?？]',d['question']))!=1 or not d['question'].endswith(('?','？')):
            raise ValueError('请只问一个问题')
        wrap(d['hook'])
        if set(re.findall(r'\d+',d['hook']))-set(re.findall(r'\d+',req['topic']+' '+d['detail'])):
            raise ValueError('开场数字缺少依据')
        for prev in ranked:
            for key in ('hook','viewer'):
                x,y=words(d[key]),words(prev[key])
                if d[key]==prev[key] or len(x&y)>.78*max(1,len(x|y)):
                    raise ValueError('换一个观众会想到的具体经历，不能只改措辞')
        a,b=cards[d['opening']],cards[d['closing']]
        if a is b or not any(follows(a,c) and follows(c,b) for c in cards.values()):
            raise ValueError('开头和收尾之间没有可顺接的转折镜头')
        curve=CURVES[d['arc']]
        # Estimate feasibility, never represent this as an audience reaction score.
        speed=min(1,max(30/a['fps'],.54+curve[0]*.48))
        needed=max(37,round(30*(.52+len(d['hook'])/6.2)))+5
        if (a['end']-a['start']-.1)*30/speed<needed:
            raise ValueError('首镜不够读完这句话，请缩短')
        score=a['quality']+b['quality']-abs(a['energy']-curve[0])-abs(b['energy']-curve[-1])
        ranked.append(dict(d,fit=round(score,4)))
    ranked.sort(key=lambda d:(-d['fit'],d['hook']))
    return dict(ideas=ranked,revision=book.key([req['topic'],req['stamps'],ranked]))

def decide(pitches,args,reply):
    if set(args)!={'revision','choice','mode'} or args['revision']!=pitches['revision']:
        raise ValueError('角度已变化，请重新核对')
    i=args['choice']
    if type(i)!=int or not 1<=i<=len(pitches['ideas']):raise ValueError('请按当前排序从 1 开始选择')
    mode=args['mode']
    if mode not in ('personal','skip'):raise ValueError('明确是否有用户补充')
    if mode=='skip' and reply:raise ValueError('跳过时不传答复')
    if mode=='personal':
        reply=text(' '.join(reply.split()),400)
        if len(reply)<4 or reply in ('直接剪吧','不用问了','同意导出','自由发挥','你来决定'):
            raise ValueError('未提供个人细节，请改为 skip')
    return dict(choice=i,angle=pitches['ideas'][i-1],mode=mode,revision=pitches['revision'],
                response=reply)

def bind(req,brief):
    ctx=req.get('dialogue')
    if not ctx:return brief
    if brief.get('selection')!=book.key(ctx):raise ValueError('须使用本次最新选题选择')
    d=ctx['angle']
    if brief.get('arc')!=d['arc']:raise ValueError('情绪走向变化请重新选题')
    notes=brief.get('observations')
    if not isinstance(notes,list) or not all(isinstance(x,dict) for x in notes):raise ValueError('缺少观察')
    def evidence(key,role):
        item=next((x for x in notes if x.get('id')==key and x.get('role')==role),None)
        if item is None:raise ValueError('须体现选定的首尾画面')
        return item
    if evidence(d['opening'],'hook').get('line')!=d['hook']:raise ValueError('未使用选定的第一句')
    evidence(d['closing'],'close')
    if d.get('transfer'):
        from vlog23_transfer import matches
        hit=d['transfer']['evidence']
        role=d['transfer']['role']
        note=evidence(hit['id'],role)
        if not list(matches(re.escape(hit['cue']),str(note.get('seen','')))):
            raise ValueError('切入点的可见依据已变化，请重新核对或改选')
    pivots=[x for x in notes if x.get('role')=='pivot']
    if ctx['mode']=='personal':
        anchor=text(brief.get('anchor'),40)
        if len(anchor)<2 or anchor not in ctx['response']:raise ValueError('转折依据须来自用户本次原话')
        if not pivots or any(anchor not in str(x.get('meaning','')) for x in pivots):
            raise ValueError('转折镜头须解释与用户细节的联系')
        if any(anchor in str(x.get('line','')) for x in notes):
            raise ValueError('个人细节只作编导依据，字幕请用画面转述')
    elif 'anchor' in brief:raise ValueError('跳过时不能添加个人经历')
    return {k:v for k,v in brief.items() if k not in ('selection','anchor')}
