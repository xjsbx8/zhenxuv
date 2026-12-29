"""Blind take ranking and non-verbal sequences. No filename or topic cues."""
from collections import defaultdict
from difflib import SequenceMatcher
import math,re,statistics as stats

def visual(t,j):
    q=t.get('visual206',{}).get('quality',[])
    m=next((x for x in t.get('creative_moments',[]) if x['sentence_index']==j),{})
    a,b,_=t['lines'][j]
    acts=[u for u in m.get('acting_events',[]) if a<=u.get('apex_t',-1)<b and u.get('confidence',0)>=.55]
    objects=[v for v in m.get('active_objects',[]) if v.get('verified206') and v.get('category')!='handheld_product' and a<=v.get('showcase_t',-1)<b]
    if j>=len(q):return .5,[],[]
    v=q[j]
    # Missing detection is uncertainty, not a negative face observation.
    face=(v['visibility']*(.64+.36*v['gaze'])) if v['sampled'] else .45
    picture=min(1,math.log1p(v['detail'])/5.6)*.6+.4*v['exposure']
    stable=max(0,1-v['drift']*9-max(0,v['motion']-15)/26)
    activity=min(1,.65*bool(acts)+.25*bool(m.get('has_hand_motion'))+.7*bool(objects))
    return .31*face+.26*picture+.18*stable+.25*activity,acts,objects

def select(data,pool,limit):
    candidates=defaultdict(list)
    for x in pool:candidates[x['take']].append(x)
    if not candidates:return None,{}
    scripts={k:''.join(x['t'] for x in rows) for k,rows in candidates.items()}
    # A take with missing sentences or an over-budget tail must not replace a complete take.
    valid={k:v for k,v in candidates.items() if len(v)==len(data['takes'][k]['lines']) and sum(x['cost'] for x in v)<=limit}
    if not valid:return None,{}
    def sim(a,b):return SequenceMatcher(None,a,b,autojunk=False).ratio()
    longest=max(map(len,scripts.values()))
    if len(scripts)>1 and min(sim(a,b) for a in scripts.values() for b in scripts.values())<.50:return None,{}
    rankings={}
    for k,rows in valid.items():
        text=scripts[k];take=data['takes'][k]
        if len(text)<.78*longest:continue
        sims=[sim(text,s) for s in scripts.values()]
        scores=[visual(take,r['j'])[0] for r in rows]
        wordp=[w[3] for group in take.get('words',[]) for w in group if len(w)>3]
        certainty=stats.mean(wordp) if wordp else .5
        cover=stats.mean(sims)*.5+.5*len(text)/longest
        score=.62*stats.mean(scores)+.12*min(scores)+.18*cover+.08*certainty
        rankings[k]=dict(total=round(score,5),visual=round(stats.mean(scores),4),coverage=round(cover,4),
                         certainty=round(certainty,4),per_line=[round(q,4) for q in scores])
    if not rankings:return None,{}
    k=max(rankings,key=lambda t:(rankings[t]['total'],scripts[t],str(data['takes'][t].get('visual206',{}))))
    return valid[k],rankings

def role(take,x):
    strength,acts,obj=visual(take,x['j'])
    if obj and strength>.42 and re.search('看|这|拿|那|件|展示|用',x['t']):return 'detail'
    if acts and strength>.50 and not re.search('只要|接着|然后|第一步|下一步|操作',x['t']):
        if re.search('frown|tilt|widen|surprise|smile|laugh|nod',acts[0]['kind']):return 'payoff'
    return 'flow'

def silent_plan(data,budget):
    from story19 import transfer
    chain=data.get('relay223',[])
    links=[]
    for item in chain:
        k=item['take']
        b=next(b for b in data['takes'][k]['visual206']['beats'] if b['id']==item['id'])
        if sum(q['visual_span']['end']-q['visual_span']['start'] for q in links)+b['end']-b['start']>budget*30:break
        links.append(dict(take=k,first=-1,last=-1,captions=[],focus='compose',intent='hold',
            arc='observation',cue='none',visual_span=dict(id=b['id'],start=b['start'],end=b['end']),
            demo=None,reason=None,seen='切点画面有共同局部纹理',why='保留同位置视觉细节，环境变化仅作并列，不宣称同一物体或先后因果'))
    if len(links)>=2 and data.get('reference223',{}).get('intent')=='anchor_cut':
        return dict(version='22.3',strategy='matched_detail',shots=links,eligible=len(chain),
          estimated_s=round(sum(q['visual_span']['end']-q['visual_span']['start'] for q in links)/30,3),
          target_s=budget,privacy_review_required=True)
    proposals=[]
    for k,t in data['takes'].items():
        if t.get('lines') or t.get('audio206',{}).get('state') not in ('no_track','digital_silence','no_speech_detected'):continue
        pool=t.get('visual206',{}).get('beats',[])
        # Never invent a chronology between files lacking proven continuity.
        if pool:proposals.append((sum(sorted((b['score'] for b in pool),reverse=True)[:3]),k,pool))
    if not proposals:raise ValueError('无可靠语句或连续可见变化，需复核素材')
    _,k,beats=max(proposals,key=lambda r:r[0])
    picked=[];remaining=int(budget*30)
    for b in sorted(beats,key=lambda x:-(x['score']+.6*x['settled'])):
        if remaining<45:break
        start,end=b['start'],b['end']
        if end-start>remaining:
            # An action needs context on both sides. Avoid claiming an unavailable outcome.
            start=max(start,min(end-remaining,b['peak']-remaining//2))
            end=start+remaining
        if min(b['peak']-start,end-b['peak'])<4:continue
        if any(start<hi and end>lo for lo,hi,_ in picked):continue
        picked.append((start,end,b));remaining-=end-start
    if not picked:raise ValueError('变化点前后缺少可读画面')
    shots=[]
    for start,end,b in sorted(picked):
        settle=b['settled'] and end>=b['end']
        ref=(dict(demo=None,reason=None,seen='无教学示范对应，仅使用可核实的实拍变化') if data.get('reference223') and
             not any(not c.get('pedagogical_only') and c.get('replay_of') is None for c in data.get('measured',[]))
             else transfer(data,'payoff' if settle else 'flow'))
        ref['why']='保留变化前的环境、实际变化及'+('停稳画面' if settle else '后续动态')+'，不推断操作成败'
        shots.append(dict(take=k,first=-1,last=-1,captions=[],focus='compose',intent='hold' if settle else 'overview',
            arc='observation',cue='none',visual_span=dict(id=b['id'],start=start,end=end),**ref))
    return dict(version='20.6',strategy='observed_change',shots=shots,eligible=len(beats),
        estimated_s=round((int(budget*30)-remaining)/30,3),target_s=budget,privacy_review_required=True)

def silent_events(data,shots):
    events=[];last=-1
    multi=len({s['take'] for s in shots})>1
    if multi and (data.get('reference223',{}).get('intent')!='anchor_cut' or
        [dict(take=s['take'],id=s['visual_span']['id']) for s in shots]!=data.get('relay223',[])[:len(shots)]):
        raise ValueError('跨素材切点没有共同视觉细节证据')
    for shot in shots:
        k=shot['take'];t=data['takes'][k];v=shot['visual_span']
        b=next((x for x in t['visual206']['beats'] if x['id']==v['id']),None)
        a,z=v['start'],v['end']
        if (t['lines'] or not b or type(a)!=int or type(z)!=int or
            t.get('audio206',{}).get('state') not in ('no_track','digital_silence','no_speech_detected') or
            (multi and (a!=b['start'] or z!=b['end'])) or
            not last<=a or not 0<=b['start']<=a<=b['peak']<z<=b['end']<=int(t['duration']*30)
            or z-a<30 or shot.get('captions') or shot.get('cue')!='none' or shot.get('focus')!='compose'
            or any(shot.get(q) for q in ('actions','layers','layers_json','picture_take','proof19','motion20'))):
            raise ValueError('无对白分镜来源、时间或图层已改变')
        last=-1 if multi else z
        e={key:shot[key] for key in ('take','visual_span','focus','intent','arc','first','last','captions','demo','reason','seen','why','cue')}
        e.update(start=a,end=z,lines=[],layers=[],layers_json='[]',auto_direct=False,beat206=b,relay223=multi)
        events.append(e)
    return events

def visual_context(e,uid,before,after,position):
    b=e['beat206']
    e['_narrative20']=dict(id=uid(e),previous=uid(before),following=uid(after),position=position,
       original='',remember='',intent=e['intent'],anchor=dict(frame=b['peak']-e['start'],kind='visual_change'),
       hold=e['intent']=='hold',emphasis=False,repeated=False,question='变化前后能否看清同一现场？',
       simpler='原景连续展示',initial=[],beat206=b)

