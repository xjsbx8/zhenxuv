"""Keep continuity of evidence separate from continuity of tracked appearance."""
from collections import defaultdict, Counter
from itertools import pairwise
import math

STATES=('before','step','after')

def register(cfg,events):
    import objects20
    table=objects20.catalog(cfg) if cfg.get('objects20') else {}
    expected=defaultdict(list)
    for k,row in table.items():
        if 'chain20' in row:expected[row['chain20']].append(k)
    import brief11
    for key,rows in brief11.sequences20(table.values()):
        expected[key]=[r['id'] for r in rows]
    for e in events:e.pop('_required20',None)
    if events and expected:events[0]['_required20']=dict(expected)

def link_states(events):
    """An explicit sequence is atomic. Never supply a hidden step or reorder the edit."""
    import correspond20
    groups=defaultdict(list)
    required=events[0].get('_required20',{}) if events else {}
    for i,e in enumerate(events):
        d=e.get('decision20')
        if not d:continue
        d['links20']=[]
        for r in d['objects']:
            if r['role'] not in STATES:continue
            # Independent single shots with a common declared scope also need order checks.
            key=r.get('chain20')
            if not key:
                key=(r['subject'],r['aspect'],r.get('context'))
                if e.get('relation20')!='single' and key not in required:continue
            groups[key].append((i,r))
    for name,ids in required.items():
        if Counter(ids)!=Counter(r['id'] for _,r in groups[name]):
            raise ValueError('跨镜过程缺镜或重复，需重新核对各状态和原话')
    for name,seq in groups.items():
        explicit=isinstance(name,str)
        rows=[r for _,r in seq]
        if not explicit and len(set(r['role'] for r in rows))==1 and rows[0]['role']!='step':continue
        if len({(r['subject'],r['aspect'],r.get('context')) for r in rows})!=1:
            raise ValueError('跨镜过程对象、维度或上下文发生变化')
        roles=[r['role'] for r in rows]
        if len(rows)<2 or roles!=['before']+['step']*(len(rows)-2)+['after']:
            raise ValueError('跨镜状态不完整或顺序颠倒')
        if len(set(r['digest'] for r in rows))!=len(rows) or len({''.join(r['seen'].lower().split()) for r in rows})!=len(rows):
            raise ValueError('跨镜重复画面或缺少可区分的事实')
        if len({r.get('origin') for r in rows})!=1:
            raise ValueError('跨镜采集来源不一致，不能连续推断')
        if rows[0].get('origin'):
            if any(a['source_ms']>=b['source_ms'] for a,b in pairwise(rows)):
                raise ValueError('跨镜源时间倒置或重复')
        elif len(rows)>3:
            raise ValueError('多个中间步骤需要共同来源和采集时间')
        if len(set(i for i,_ in seq))==1:continue
        for i,row in seq:
            if not row.get('quote'):continue
            from narrative20 import clean
            quote=clean(row['quote'])
            if not quote or quote not in clean(events[i]['decision20']['original']):
                raise ValueError('跨镜状态和原话不一致')
        images=[events[i]['_states20'][r['id']] for i,r in seq]
        geom=correspond20.compare(rows,images)
        for ((i,a),(j,b)),g in zip(pairwise(seq),geom):
            if i==j:continue
            prev=events[i]['decision20']
            dest=events[j]['decision20']
            link=dict(**g,from_shot=prev['id'],from_frame=events[i]['at'],to_frame=events[j]['at'],
                      previous=a['seen'],current=b['seen'],subject=a['subject'],aspect=a['aspect'],
                      scope='observed_sequence' if 'step' in roles else 'state_difference',
                      cause_verified=False)
            dest['links20'].append(link)
            dest['prior'].append(dict(id=a['id'],destination=b['id'],from_shot=prev['id'],
                                    from_frame=events[i]['at'],via='state_change'))
            dest['order_basis']='按登记采集时间核对' if a.get('origin') else '按核准角色核对，未实测时间'
            if b['role']=='after':
                dest['benefit']='回看已核对的状态变化，过程存在不代表原因已证实'
                if any(w in dest['original'] for w in ('导致','多亏','正因为','全靠','使得','所以才','因此')):
                    dest['risks'].append('画面可核对先后，因果归因需复核')
                    dest['needs_review']=True

def prior(history,r,returning):
    # Prefer the immediately preceding focus over an older appearance of the whole page.
    from narrative20 import contains
    for d in reversed(history):
        matches=[a for a in d['objects'] if a['id']==r['id']]
        if matches:
            if matches[0]!=r:raise ValueError('跨镜对象来源或范围发生漂移')
            return dict(id=r['id'],via='same_id',from_shot=d['id'],from_frame=d['output_range'][0])
        if returning and r['role']=='context':
            parts=[a for a in d['objects'] if a['id'] in d['focus_objects'] and contains(r,a)
                   and a['rect']!=r['rect'] and a['role'] in ('detail','member')]
            if len(parts)>1:return None
            if parts:
                a=parts[0]
                return dict(id=a['id'],from_shot=d['id'],from_frame=d['output_range'][0],
                            via='source_rect',destination=r['id'],rect=a['rect'])
    return None

def boundary(e,tail):
    if e.get('proof19') or e.get('document_context') or any(l.get('op')=='privacy' for l in e.get('layers',[])):return []
    lo=e.get('picture_start',e['start'])/30
    hi=lo+(e['end']-e['start'])/30
    t=hi if tail else lo
    samples=[]
    for obj in e.get('_shot_objects',[]):
        key=obj.get('track_id','')
        if not key or key.startswith('scene:') or not obj.get('category'):continue
        if not obj.get('ocr_labels') and obj['category'] in ('handheld_product','unknown','person'):continue
        times=[s for s in obj.get('measured20',[]) if lo<=s<hi]
        if len(times)<2 or not obj.get('trajectory'):continue
        stamp=max(times) if tail else min(times)
        if abs(stamp-t)>.135 or any(a<=max(t,stamp) and b>=min(t,stamp) for a,b in obj.get('occlusion_gaps',[])):continue
        p=min(obj['trajectory'],key=lambda v:abs(v[0]-stamp))
        if abs(p[0]-stamp)>.085 or min(p[3:5])<.04:continue
        samples.append((obj,stamp,p))
    return samples

def track_join(left,right):
    import relations18
    take=left.get('picture_take',left['take'])
    if take!=right.get('picture_take',right['take']):return []
    end=left.get('picture_start',left['start'])+left['end']-left['start']
    if not 0<=right.get('picture_start',right['start'])-end<=3:return []
    candidates=[]
    for a,s,x in boundary(left,True):
        for b,t,y in boundary(right,False):
            if not 0<t-s<=.235 or a['category']!=b['category']:continue
            if a.get('hand_owner')!=b.get('hand_owner'):continue
            la,lb=[{str(v).strip().casefold() for v in o.get('ocr_labels',[]) if str(v).strip()} for o in (a,b)]
            if la and lb and la!=lb:continue
            sim=relations18.appearance_similarity(a.get('appearance20'),b.get('appearance20'))
            if not .93<=sim<=1.001:continue
            if any(not .74<=x[k]/y[k]<=1.35 for k in (3,4)):continue
            gap=math.dist(x[1:3],y[1:3])/min(x[3],x[4],y[3],y[4])
            if gap>.33:continue
            candidates.append(dict(left=a['track_id'],right=b['track_id'],take=take,
                      samples=[s,t],similarity=round(float(sim),4),gap=round(gap,4),basis='track_only'))
    counts=[Counter(c[k] for c in candidates) for k in ('left','right')]
    return [c for c in candidates if counts[0][c['left']]==counts[1][c['right']]==1]

def finish(events):
    link_states(events)
    for i,e in enumerate(events):
        d=e.get('decision20')
        if not d:continue
        d['tracks20']={}
        d['track_join20']=[]
        d['handoff']=[]
        if i:
            prev=events[i-1]
            old=prev.get('decision20')
            if old:
                old['handoff']=[p['id'] for p in d['prior'] if p['from_frame']==prev['at']]
                d['track_join20']=track_join(prev,e)
                for match in d['track_join20']:
                    d['tracks20'][match['right']]=old['tracks20'][match['left']]
        for o in e.get('_shot_objects',[]):
            if o.get('track_id'):
                k=o['track_id']
                d['tracks20'].setdefault(k,f"{e['at']}/{k}")

