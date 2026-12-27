"""Coordinate adjacent verified collections, before their first frame is painted."""
import numpy as np
import travel20


def arrange(e,items,images,p,previous):
    if not previous or e.get('intent')!='overview' or p['method']!='space':
        return p
    old=previous.get('space20') or {}
    n=previous['end']-previous['start']
    if (previous['at']+n!=e['at'] or previous.get('intent')!='overview'
        or old.get('direction')!='in' or old.get('method') not in ('single','space')
        or any(s.get('auto_direct') is False or s.get('heading19') or s.get('_manual19') or s.get('layers') or s.get('document_context') for s in (previous,e))
        or old['ids']!=p['ids'] or previous.get('objects20')!=items
        or 'tail20' in old or old['camera']!=p['camera']
        or len(previous.get('_gallery20',[]))!=len(images)
        or not all(np.array_equal(x,y) for x,y in zip(previous['_gallery20'],images))):
        return p
    # A single-detail cue does not attest to the rest of the collection.
    if old['method']=='single' and old.get('join20',{}).get('kind')!='hold':return p
    meta=p['join20']=dict(previous=previous['at'],source=old['focus'],target=p['focus'],
                        original=dict(shift=p['shift'],enter=p['enter'],read=p['read'][:]))
    if p['focus']==old['focus']:
        meta.update(kind='hold',seam=True)
        p.update(method='single',shift=0,enter=0,read=[0,p['read'][1]],reason='延续同一细节，取消重复推进')
        p.pop('travel',None)
        return p
    # Retrace the actual incoming trajectory. Its speed limits also apply in reverse.
    if old['method']=='space':
        start=n-1-old['enter']
        minimum=max(34 if old['camera']['medium']=='document' else 28,round(.32*n))
        if start>=max(old['read'][0]+minimum-1,previous['_narrative20']['anchor']['frame']+minimum-1):
            old['tail20']=dict(start=start,enter=old['enter'],original_end=n)
            old['read'][1]=start+1
            old['tail20']['travel']=travel20.outgoing(old)
            meta.update(kind='regroup',seam=True)
            return p
    meta.update(kind='cut',seam=False,reason='优先保留上一镜的阅读时间，不加速退场')
    return p

