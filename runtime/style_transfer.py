"""M12.2. Match only host-reviewed intentions. No reference media or copy on the timeline."""
from statistics import median
import math
from cut_reason import MOVES

def rank(v, values):
    return (sum(x<v for x in values)+.5*values.count(v))/max(1,len(values))

def learn(profile,items,shots):
    rules=profile['intent_map']['rules']
    motion=[shots[r['shot']-1]['change'] for r in rules]
    for r,m in zip(rules,motion):
        r['motion_rank']=round(rank(m,motion),3)
    # A recurring narrow band of coloured strokes is a hint, not OCR or an identity.
    marks=[items[r['shot']-1]['visual'].get('strokes') for r in rules]
    marks=[m for m in marks if m]
    style=dict(usable=len(rules),samples=0)
    if marks:
        def support(x):
            return [m for m in marks if abs(m['y']-x['y'])<.03 and min(abs(m['h']-x['h']),180-abs(m['h']-x['h']))<=9]
        group=max(map(support,marks),key=len)
        if len(group)>=max(3,math.ceil(.55*len(rules))):
            rgb=[median(m['rgb'][i] for m in group) for i in range(3)]
            # Keep type legible over a dark outline even if the reference has saturated type.
            tone='#'+''.join('%02X'%round(v*.6+102) for v in rgb)
            style.update(samples=len(group),tone=tone,baseline=round(median(m['y'] for m in group),3))
    profile['visual_style']=style

def eligible(profile):
    im=profile.get('intent_map',{})
    if not im.get('checked'):return []
    return [r for r in im.get('rules',[]) if r['shot'] not in im.get('withheld',[]) and r['move'] in MOVES and r['move']!='omit']

def match(rules,move,pos,duration,previous=None,next_move=None):
    choices=[]
    for i,r in enumerate(rules):
        if r['move']!=move:continue
        if move=='verify' and previous not in ('guide','demonstrate'):continue
        gap=abs(math.log(max(.1,r['seconds'])/duration))
        score=gap+.8*abs(i/max(1,len(rules)-1)-pos)
        if previous and i and rules[i-1]['move']==previous and rules[i-1]['shot']+1==r['shot']:score-=.55
        if next_move and i+1<len(rules) and rules[i+1]['move']==next_move and rules[i+1]['shot']==r['shot']+1:score-=.4
        if r.get('hold') and duration>2:score-=.15
        choices.append((score,r['shot'],r))
    return min(choices,key=lambda x:x[:2])[2] if choices else None

def action_window(events,index,observations,rule):
    e=events[index];n=e['end']-e['start']
    target=max(.24,min(.76,rule['peak']))
    pool=[r for r in observations.values() if r['kind']=='action']
    for r in pool:
        # Only retime a confirmed action within its own observation; never substitute another claim.
        if r['id']!=e['window']:continue
        lo=max(r['first'],min(r['last']-n,r['peak']-round(n*target)))
        if lo<r['first'] or lo+n>r['last']:continue
        if any(j!=index and b['ref']==r['ref'] and lo<b['inpoint']+b['end']-b['start'] and b['inpoint']<lo+n for j,b in enumerate(events)):continue
        before=abs((r['peak']-e['inpoint'])/n-target)
        after=abs((r['peak']-lo)/n-target)
        if after<before and min(r['peak']-lo,lo+n-r['peak'])>=min(6,n//5):
            e['inpoint']=lo
        return dict(peak_frame=r['peak']-e['inpoint'],target=round(n*target),inside=e['inpoint']<=r['peak']<e['inpoint']+n)

def apply(plan,profile,observations,style):
    rules=eligible(profile)
    if not rules:return
    events=plan['events'];end=events[-1]['end']
    moves=[]
    for i,e in enumerate(events):
        move={'operation':'guide','human':'respond','detail':'inspect','action':'demonstrate'}.get(e['kind'])
        if e['kind']=='result':
            move='preview' if e['start']<60 else 'verify'
        moves.append(move)
    trail=[];issues=[];deviation=[];visual=profile.get('visual_style',{})
    for i,(e,move) in enumerate(zip(events,moves)):
        n=e['end']-e['start'];prev=moves[i-1] if i else None
        nxt=moves[i+1] if i+1<len(events) else None
        pos=e['start']/max(1,end-n)
        link=match(rules,move,pos,n/30,prev,nxt)
        if not link and i==len(events)-1 and e['kind'] in ('human','result'):
            link=match(rules,'settle',1,n/30,prev)
        if i and events[i-1]['ref']==e['ref'] and events[i-1]['layout']==e['layout'] and e['inpoint']!=events[i-1]['inpoint']+events[i-1]['end']-events[i-1]['start']:
            issues.append('第%d镜同构图跳切'%(i+1))
        if not link:continue
        item=dict(event=i+1,reference=link['shot'],move=link['move'],reason=MOVES[link['move']][0],evidence=e.get('seen','本人同期声'),seconds=round(n/30,2),reference_seconds=link['seconds'])
        if move=='demonstrate':
            old=e['inpoint']
            result=action_window(events,i,observations,link)
            if result:
                item.update(result,inpoint_shift=e['inpoint']-old)
                if not result['inside']:issues.append('第%d镜动作峰值未入镜'%(i+1))
        if link.get('hold') and n<min(39,link['seconds']*15):issues.append('第%d镜停留偏短'%(i+1))
        deviation.append(min(1,abs(math.log((n/30)/link['seconds']))))
        trail.append(item)
    plan['transfer']=trail
    if not trail:return
    layout={}
    if visual.get('samples',0)>=3 and visual.get('tone'):
        layout['tone']=visual['tone']
    for e in events:
        if e['layout']!='card':continue
        row=observations[e['window']]
        costs=row.get('bands',{})
        if not costs:continue
        # One fixed area for the whole shot. Leave space for single-line speech at 71/74%.
        centers=[.20,.29,.55,.60] if style.get('height')=='raised' else [.20,.29,.55,.60,.63]
        center=min(centers,key=lambda c:costs[str(c)]+abs(c-min(.74,visual.get('baseline',.74)))*.22)
        e['text_center']=center
        layout.update(center=center,clutter=round(costs[str(center)],3),middle=round(costs['0.55'],3))
    plan['aesthetics']=dict(layout=layout,issues=issues,matched=len(trail),cadence_error=round(median(deviation),3))

def return_candidates(plans):
    return [(p,i) for p in plans for i,e in enumerate(p['events']) if i and e['kind']=='human'
            and p['events'][i-1]['kind'] in ('detail','result') and p['events'][i-1]['layout']=='full']

def apply_returns(candidates,shifts,anchor,rows):
    for plan,i in candidates:
        events=plan['events']
        a,b=events[i-1:i+1]
        old=b['start']
        delta=shifts.get(str(anchor+old),0)
        if not 0<delta<=8 or b['end']-old-delta<24:continue
        end=a['inpoint']+a['end']-a['start']
        if end+delta>rows[a['window']]['last']:continue
        if any(other is not a and other['ref']==a['ref'] and other['inpoint']<end+delta and
               end<other['inpoint']+other['end']-other['start'] for other in events):continue
        a['end']+=delta
        b['start']+=delta
        b['inpoint']+=delta
        plan.setdefault('return_cuts',[]).append(dict(event=i+1,original=old,adjusted=b['start'],reason='切点附近双眼短暂失检，待连续检出后回到真人'))

def penalty(plan):
    review=plan.get('aesthetics')
    if not review:return 0
    return round(min(4,len(review['issues'])*1.5+max(0,review['cadence_error']-.32)*2),1)
