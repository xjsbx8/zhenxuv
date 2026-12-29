"""M23.4/5. Score a beat in context. Never make a missing shot or personal memory."""
import re

GUIDE=('新创作每条观察附 beat。detail 摘自 seen 的可见细节，sample 是该细节最清楚的前、中、后帧之一 first/middle/last。'
 'feeling 用短语写此时观众的感受，pressure 取整数 0–3 表示心理张力，不能用运镜快慢推断情绪。'
 '若相同事物再次出现，motif 写两处 seen 都有的具体词，让细节和感受发生变化。无依据就留空。'
 '不同物件如有相同可见动作，可在两条 beat 中各加 gesture 关键词，原文须出现在各自 detail 里。meaning 写两处不同含义，不强行配对。'
 '让画面接住前一句，别给物件硬加寓意。能用细节回答开头，结尾 line 可空。')
FORMAT=dict(detail='seen 的连续原文',sample='first / middle / last',feeling='观众此刻的感受',pressure='0 到 3 的整数')
POINT={'first':1/6,'middle':.5,'last':5/6}

def verify(note):
    beat=note.get('beat')
    if not isinstance(beat,dict) or set(beat)-{'gesture'}!=set(FORMAT):raise ValueError('每条观察均需完整 beat')
    for key in ('detail','feeling'):
        value=beat[key]
        if not isinstance(value,str) or not 1<=len(value.strip())<=45 or not value.isprintable():
            raise ValueError('请给出简短的可见细节和观众感受')
    if beat['detail'] not in note['seen'] or beat['sample'] not in POINT:
        raise ValueError('细节必须来自本镜 seen，采样位置须为 first、middle 或 last')
    if 'gesture' in beat:
        g=beat['gesture']
        if not isinstance(g,str) or not 2<=len(g.strip())<=12 or g not in beat['detail'] or g==beat['detail']:
            raise ValueError('动作须为细节中可见的具体动词短语')
    if type(beat['pressure'])!=int or not 0<=beat['pressure']<=3:raise ValueError('心理张力应为整数 0–3')
    if note.get('motif') and note['motif'] not in note['seen']:raise ValueError('呼应物件必须在当前可见事实中')

def echo(a,b):
    if not a.get('motif') or a['motif']!=b.get('motif'):return False
    if not a.get('beat'):return True
    return all(a['beat'][f]!=b['beat'][f] for f in ('detail','feeling')) and a['meaning']!=b['meaning']

def parallel(a,b):
    one=a.get('beat',{});two=b.get('beat',{})
    return bool(one.get('gesture') and one['gesture']==two.get('gesture')
        and one['detail']!=two['detail'] and a['meaning']!=b['meaning']
        and one['feeling']!=two['feeling'] and not echo(a,b))

def literal(note,line):
    def clean(s):return re.sub(r'[^\w]','',s)
    return (note['role']!='hook' and bool(clean(line)) and
            clean(line) in {clean(note['seen']),clean(note['beat']['detail'])})

def timing(v,c,arc,pace,readable,ideal):
    b=v['beat'];p=b['pressure'];role=v['role']
    last=role=='close'
    lead=3 if role=='hook' else (12 if last else 8 if role=='pivot' else 5)
    tail=({'reflect':34,'release':24,'quiet':41}[arc] if last else
          23 if role=='pivot' else 3)
    if not readable:lead=tail=0
    pace=min(1,max(30/c['fps'],pace+.04*(p-1)))
    ideal+=round((1.5-p)*6)+(17 if last else 0)
    n=min(int((c['end']-c['start']-.10)*30/pace),max(ideal,readable+lead+tail))
    if n<max(34,readable+lead+tail):return None
    point=c['start']+(c['end']-c['start'])*POINT[b['sample']]
    span=n*pace/30
    start=max(c['start'],min(c['end']-span-.05,point-span*(.35 if last else .5)))
    return n,pace,start,lead,tail

def link(path,x,arc):
    if not path or not x.get('beat'):return 0.
    a=path[-1]['beat'];b=x['beat'];role=x['role']
    delta=b['pressure']-a['pressure']
    match=.31 if parallel(path[-1],x) else 0.
    if role=='build':
        if a['detail']==b['detail'] or (not delta and a['feeling']==b['feeling']):return -.95
        return match+(.14 if delta==1 else -.24*abs(delta-1))
    if role=='pivot':
        return match+(.26 if a['feeling']!=b['feeling'] else -.35)+.10*abs(delta)
    # Resolve the pressure after the turn even if visual motion stays high.
    target=1 if arc=='reflect' else 0
    score=match+.18-.19*abs(b['pressure']-target)-.17*max(0,delta)
    if role=='close':
        if parallel(path[0],x):score+=.43
        if not x['line'] and (echo(path[0],x) or parallel(path[0],x)):score+=.25
        if a['detail']==b['detail']:score-=.4
    return score

def report(seq,frames,captions):
    first,last=seq[0],seq[-1]
    parallels=[dict(pair=[a['id'],b['id']],gesture=a['beat']['gesture'],meaning=[a['meaning'],b['meaning']])
               for a,b in list(zip(seq,seq[1:]))+[(first,last)] if parallel(a,b)]
    return dict(parallels=parallels,curve=[s['beat']['pressure'] for s in seq],
        feelings=[s['beat']['feeling'] for s in seq],
        echo=[first['beat']['detail'],last['beat']['detail']] if echo(first,last) else [],
        end_clear_frames=frames-captions[-1][1],
        picture_only=[s['id'] for s in seq if not s['line']])
