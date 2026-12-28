"""Checks after legacy repair. Keep the first plan, independent of preview vs render."""
import copy
import numpy as np
import narrative20
import space20,travel20,surface20

def cv_quad(pts):
    import cv2
    return cv2.isContourConvex(pts) and cv2.contourArea(pts,oriented=True)>1

def review(events,scenes):
    import review188
    first=[copy.deepcopy(e.get('decision20')) for e in events]
    privacy=lambda e:[l for l in e.get('layers',[]) if l.get('op')=='privacy']
    locked=[copy.deepcopy(privacy(e)) for e in events]
    audit=review188.review_and_repair(events,scenes,auto_repair=True)
    import cut20
    for i,e in enumerate(events):
        if not e.get('decision20'):continue
        fix=cut20.caption_check(e)
        if fix and fix['verified']:
            audit['repairs'].append(dict(shot_index=i,take=e['take'],dimension='caption20',**fix))
            e['_approved_caption20']=audit['repairs'][-1]
        elif fix:
            audit['passed']=False
            audit['issues'].append(dict(shot_index=i,take=e['take'],dimension='caption20',severity='error',detail=fix['action']))
        elif e.get('_approved_caption20'):audit['repairs'].append(e['_approved_caption20'])
    audit['auto_repairs_applied']=sum(bool(item.get('verified')) for item in audit['repairs'])
    narrative20.finish(events)
    audit['initial20']=first
    audit['joins20']=[]
    for i,e in enumerate(events):
        d=e.get('decision20')
        def block(reason):
            audit['passed']=False
            audit['issues'].append(dict(shot_index=i,take=e['take'],dimension='continuity20',severity='error',detail=reason))
        import ensemble212
        for reason in ensemble212.validate(e):block(reason)
        import impact216
        problem=impact216.check_join(events,i)
        if problem:block(problem)
        if not d:continue
        if d['hold'] and e.get('_proof19') is not None:block('反应镜头意外展示了外部证据')
        if d['intent']=='return' and d['objects'] and len(d['prior'])!=len(d['objects']):block('返回的证据无法追溯到前镜')
        if e.get('picture_take') and e.get('motion20'):
            motion=d.get('motion') or {}
            if (motion.get('voice')!=d['anchor'] or motion.get('take')!=e['picture_take'] or abs(motion.get('delta_ms',999))>120
                or motion.get('source_range')!=[e['picture_start'],e['picture_start']+e['end']-e['start']]
                or motion.get('privacy')!='clear' or not motion.get('measured')):
                block('动作来源、同步或可见依据变化')
        if locked[i]!=privacy(e):block('隐私遮挡发生变化')
        if e.get('document_context') and e.get('proof19'):block('证据与文档保护冲突')
        n=e['end']-e['start']
        if i:
            prev=events[i-1]
            if prev['at']+prev['end']-prev['start']!=e['at']:block('相邻镜头时间不连续')
            audit['joins20'].append(dict(cut=e['at'],left=e['at']-1,right=e['at'],
                                     tracks=d['track_join20'],states=d['links20'],common=prev.get('decision20',{}).get('handoff',[])))
        if d['anchor']['frame']>=n or d['read'][1]>n or d['read'][0]>=d['read'][1]:
            block('可读区间或动作锚点已越界')
        fx=e['layout19'].get('presenter11',{})
        for s in e['layout19']['captions']:
            x,y,w,h=s['box']
            if s.get('headline_only'):
                if s['text']!=fx.get('title',{}).get('text'):block('标题无法完整替代原句')
                continue
            if min(x,y)<0 or x+w>1080 or y+h>1920:block('字幕超出画面')
            if fx.get('inset') and x-16<round((1920-max(e['_bottom11']+8,1096))*9/16):block('讲解人物与字幕冲突')
        space=e.get('space20')
        if space and space['method']!='original':
            target=space['selected']
            start,end=space['read']
            if (not 0<=target<len(space['ids']) or (space.get('focus') is not None and space['ids'][target]!=space['focus'])
                or space['ids']!=[obj['id'] for obj in e['objects20']]):
                block('焦点编号与证据对象不符')
                continue
            rig=space['camera']
            document=rig['medium']=='document'
            if document and (rig['yaw'] or rig['aperture']):block('文字证据不可倾斜或离焦')
            if space['method']=='space':
                if end-start<(34 if document else 28):block('阅读时间不足')
                if start!=space['shift']+space['enter'] or space['enter']<1:
                    block('运动和阅读段未对齐')
                    continue
                measured=travel20.metrics(space)
                if not travel20.within(measured,document):block('目标运动过快、反向或未平稳落位')
                if measured!=space.get('travel'):block('核准后的目标轨迹已变化')
                if measured['peak_frame'] not in d['review_frames']:block('未抽核运动峰值')
            if i and events[i-1].get('space20',{}).get('method') in ('grid','single','space'):
                prev=events[i-1]
                common={o['digest'] for o in prev['decision20']['objects']} & {o['digest'] for o in d['objects']}
                if common and prev['space20']['camera']['light']!=rig['light']:block('同源相邻镜头光向突变')
            join=space.get('join20',{})
            if join.get('seam'):
                left=events[i-1] if i else {}
                prev=left.get('space20') or {}
                if (not prev or join['previous']!=left['at'] or join['source']!=prev['focus']
                    or join['target']!=space['focus'] or prev['ids']!=space['ids']
                    or (join['kind']=='regroup')!=bool(prev.get('tail20'))
                    or (join['kind']=='hold')!=(space['focus']==prev['focus'])):
                    block('连续编排的目标或前镜发生变化')
                else:
                    out_frame=left['end']-left['start']-1
                    boundary=space20.render(prev,left['_gallery20'],out_frame,540,960)
                    landing=space20.render(space,e['_gallery20'],0,540,960)
                    verified=np.array_equal(boundary,landing)
                    audit['joins20'][-1].update(arrangement=join,verified=verified)
                    if not verified:block('连续编排切点的两侧画面不一致')
                    if join['kind']=='hold' and (space['method']!='single' or space['read']!=[0,n]):
                        block('同焦点没有完整延续')
            elif join and i:audit['joins20'][-1].update(arrangement=join)
            tail=space.get('tail20')
            if tail:
                following=events[i+1].get('space20',{}).get('join20',{}) if i+1<len(events) else {}
                if (tail['start']!=end-1 or tail['enter']!=space['enter'] or end+tail['enter']!=n
                    or tail['original_end']!=n or following.get('kind')!='regroup' or not following.get('seam')
                    or end-start<max(34 if document else 28,round(.32*n))):
                    block('退场侵占阅读时间或缺少接续镜头')
                    continue
                actual=travel20.outgoing(space)
                if actual!=tail['travel'] or not travel20.within(actual,document) or actual['peak_frame'] not in d['review_frames']:
                    block('退场轨迹未通过复核')
            if space['method']=='space' and space['direction']=='out':
                if not i or '_gallery20' not in events[i-1]:
                    block('退场缺少前镜依据')
                else:
                    old=events[i-1]
                    prev=old['space20']
                    boundary=space20.render(prev,old['_gallery20'],prev['read'][1]-1,540,960)
                    landing=space20.render(space,e['_gallery20'],0,540,960)
                    if not np.array_equal(boundary,landing):block('回收首帧与前镜焦点不一致')
                    if 'window' in space and not any(p['id']==space['from_id'] and p['via']=='source_rect'
                            and p['from_frame']==old['at'] for p in d['prior']):
                        block('原图局部缺少相邻来源')
            steady=None
            for j in [*range(start+1),*range(end,n)]:
                poses=list(space20.poses(space,j,1080,1920))
                if any((not np.isfinite(o['points']).all()) or o['depth']<=0 for o in poses):
                    block('投影深度无效')
                    break
                focus=next((o for o in poses if o['index']==target),None)
                if not focus or any(not cv_quad(o['points']) for o in poses):
                    block('摄影机焦点丢失或投影翻转')
                    break
                if surface20.blur_radius(rig,focus,1080,1920)>.001 or focus['alpha']<1.:
                    block('目标被离焦或半透明处理')
                    break
                if j==start and any(o['defocus']>.00001 or abs(o['angle'])>.00001 or o['alpha']<1. for o in poses):
                    block('停稳帧未恢复可读状态')
                    break
                if any(o['depth']<focus['depth'] for o in poses if o is not focus and j>space['shift'] and space['method']=='space' and space['direction']=='in'):
                    block('目标被前景遮挡')
                    break
                active=[o for o in poses if o['index']==target or o['alpha']==1.]
                if any(o['points'][:,0].min()<0 or o['points'][:,0].max()>1080 or o['points'][:,1].min()<0 or
                    o['points'][:,1].max()>min((s['box'][1] for s in e['layout19']['captions'] if not s.get('headline_only')),default=1920)-16 for o in active):
                    block('可见内容越界或与字幕相交')
                    break
                if j==start:
                    steady=next(o['points'] for o in poses if o['index']==target)
            if steady is not None:
                drift=max(float(abs(next(o['points'] for o in space20.poses(space,j,1080,1920) if o['index']==target)-steady).max()) for j in range(start,end))
                d['projected_drift_px']=drift
                if drift>2 or steady[:,1].max()>min((s['box'][1] for s in e['layout19']['captions'] if not s.get('headline_only')),default=1920)-16:block('阅读段运动或遮挡')
        d['repairs']=[x for x in audit['repairs'] if x['shot_index']==i]
        d['risks'] += [x['detail'] for x in audit['issues'] if x['shot_index']==i]
        d['needs_review']=bool(d['risks'])
    return audit
