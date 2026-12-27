"""Compile and paint only verified planes. No business vocabulary in the renderer."""
import surface20,travel20
import numpy as np
from camera20 import poses,grid,framing


def camera():
    return dict(safe=[.048,.092,.952,.68],focal=1.22,lens_delta=.095,yaw=6.0)

def duration(n,anchor,reverse=False):
    # Allocate a stable read first. Never speed through an anchor near the cut.
    lead=max(anchor,6 if reverse else 18)
    enter=min(26,max(16,round(n*.28)))
    hold=max(28,round(.32*n))
    return lead,enter,lead+enter+hold<=n

def previous_focus(previous):
    if not previous:return None
    old=previous.get('space20') or {}
    if old.get('method') not in ('single','space') or old.get('direction')=='out':return None
    return old['focus']

def decide(e,items,n,images,previous=None):
    focus=e.get('focus20')
    ids=[r['id'] for r in items]
    detail=e.get('intent')=='detail'
    back=e.get('intent')=='return'
    group=e.get('intent')=='overview'
    if back:
        match=previous_focus(previous)
        if not match or match not in ids or (focus and match!=focus):
            raise ValueError('缺少可连续回收的上一镜焦点')
        focus=match
        prev=previous['space20']
        if (prev['method']!='space' and prev.get('join20',{}).get('kind')!='hold') or prev['ids']!=ids:
            raise ValueError('回收的集合成员或排列与原集合不一致')
    if focus is not None and focus not in ids:raise ValueError('目标不在本组已核对对象中')
    if detail and not focus:raise ValueError('需要明确细节所属对象')
    selected=ids.index(focus) if focus else 0
    anchor=e['_narrative20']['anchor']['frame']
    shift,enter,budget=duration(n,anchor,back)
    ratios=[pic.shape[1]/pic.shape[0] for pic in images]
    rig=camera()
    # Keep lighting consistent across shared sources. A single/detail view must
    # not use colour, light or texture statistics from a hidden collection member.
    prev=(previous or {}).get('space20') or {}
    shared={it['digest'] for it in (previous or {}).get('objects20',[])} & {it['digest'] for it in items}
    prior_rig=prev.get('camera') if shared else None
    _,bounds=framing(1080,1920,rig['safe'])
    slots=grid(tuple(ratios),*bounds) if len(ids)<=8 else ()
    readable=bool(slots) and all(min(size)>=64 for _,size in slots)
    active=(group or back) and bool(focus) and readable and budget
    if active:
        method='space'
        reason='从同一焦点退回原集合' if back else '先辨认同组对象，再停稳阅读指定对象'
    elif detail or (focus and not back and (n<42 or not readable)):
        method='single'
        reason='局部为主，或总览会挤压阅读时间'
    elif (group or back) and readable and n>=30:
        method='grid'
        reason='集合已能说明关系，取消多余运镜'
    else:
        method='original'
        reason='缺少明确观看目标、时长或阅读空间，保留实拍'
    if method!='original':
        rig.update(surface20.configure([images[selected]] if method=='single' else images,prior_rig))
    plan=dict(method=method,reason=reason,aspect=float(np.median(ratios)),ratios=ratios,
        direction='out' if back else 'in',camera=rig,ids=ids,focus=ids[selected] if method in ('space','single') else None,
        selected=selected,shift=shift if active else 0,enter=enter if active else 0,read=[shift+enter if active else 0,n])

    if travel20.budget(plan) is None:
        plan.update(method='grid',reason='平稳运镜会挤压阅读时间，直接保留总览',
                    shift=0,enter=0,read=[0,n],focus=None)
    import sequence20
    return sequence20.arrange(e,items,images,plan,previous)

def reveal(e,previous,item,pic,shape):
    """Return from the actual last framing, never an older page or a fabricated album."""
    from narrative20 import contains
    k=previous_focus(previous)
    if not k:return
    old=next((r for r in previous['objects20'] if r['id']==k),None)
    if not old or not contains(item,old) or item['rect']==old['rect']:return
    n=e['end']-e['start']
    shift,enter,ok=duration(n,e['_narrative20']['anchor']['frame'],True)
    if not ok:return
    def pixels(box):
        x,y,w,h=box
        return np.rint(np.array([x,y,x+w,y+h])*np.tile(shape[::-1],2)).astype(int)
    x,y,_,_=pixels(item['rect'])
    l,t,r,b=map(int,pixels(old['rect'])-[x,y,x,y])
    H,W=pic.shape[:2]
    if not (0<=l<r<=W and 0<=t<b<=H):raise ValueError('回收区域超出已核准画面')
    ref=previous['_gallery20'][previous['space20']['selected']]
    if not np.array_equal(pic[t:b,l:r],ref):raise ValueError('回收区域像素和前镜不一致')
    plan=dict(method='space',reason='从已核对的局部退回真实来源',aspect=W/H,ratios=[W/H],direction='out',
        camera=previous['space20']['camera'].copy(),ids=[item['id']],focus=None,selected=0,
        window=[l,t,r,b],pixels=[W,H],from_id=k,shift=shift,enter=enter,read=[shift+enter,n])

    # Keep the original light and surface at the boundary.
    plan['camera']['planes']=[surface20.inspect(pic)]
    return travel20.budget(plan)

def render(plan,images,i,w=1080,h=1920):
    if len(images)!=len(plan['ids']):raise ValueError('空间对象数量已变化')
    return surface20.paint(plan,images,i,w,h,poses(plan,i,w,h))
