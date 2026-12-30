"""Measure compositor-added changes, trial a local edit, and verify on identical frames."""
import copy
import cv2 as cv
import numpy as np

LABELS={'faint22':'缩至手机预览后动作提示过弱','jump':'运镜变化过急','pulse':'短促闪动或反复跳变','chroma':'高饱和装饰大面积抢占画面',
        'crowd':'多个分散区域同时强调','collision':'装饰与字幕争抢同一区域',
        'rush':'相邻强调过密','break':'连续原景在剪口被效果打断'}

def small(im):
    return cv.resize(im,(144,256),interpolation=cv.INTER_AREA)

def baseline(e,im):
    # A constant safety reframe is part of the underlying geometry.
    rise=e['layout19'].get('rise208',0)
    if rise:
        from compose18 import rise_frame
        im=rise_frame(im,rise)
    return small(im)

def mae(a,b):
    return float(cv.norm(a,b,cv.NORM_L1)/a.size)

def camera(e):
    return (e.get('layout19',{}).get('direction207') or {}).get('camera')

def samples(e):
    """Short runs on both sides of an effect edge; no per-frame pass for preview."""
    n=e['end']-e['start']
    frames={0,1,n-2,n-1}
    s=e.get('stack212') or {}
    cam=camera(e)
    points=set()
    if cam:
        points.update(cam[k] for k in ('start','peak','hold','end'))
        points.update([(cam['start']+cam['peak'])//2,(cam['end']+cam['hold'])//2])
        # Include the alternative curve's steepest points before making any changes.
        points.update([(max(0,min(cam['start'],cam['peak']-12))+cam['peak'])//2,
                       (min(n-1,max(cam['end'],cam['hold']+12))+cam['hold'])//2])
    if s.get('mode') not in ('mixed','document','declined'):
        for l in s.get('layers',[]):
            if l['op'] not in ('privacy','spoken_accent'):
                points.update([l['start'],(l['start']+l['end'])//2,l['end']-1])
        if 'anchor' in s:points.add(s['anchor'])
        for l in e.get('layers',[]):
            if l['op']!='privacy':points.update([round(l['a']*30),round(l['b']*30)-1])
        title=(e.get('layout19',{}).get('presenter11') or {}).get('title')
        if title:points.update([title['start'],title['end']-1])
    pts=sorted(int(t) for t in points if 0<=t<n)
    for j in np.linspace(0,len(pts)-1,min(len(pts),10),dtype=int):
        frames.update(range(pts[j]-1,pts[j]+2))
    # Keep trial boundaries in both samples even when the preview budget is saturated.
    for key,value in timing(e).values():
        edge=value if key=='start' else value-1
        frames.update(range(edge-1,edge+2))
    return sorted(t for t in frames if 0<=t<n)

def observable(e):
    import rhythm217
    return bool(e.get('rhythm217') and not rhythm217.inspect(e)['locked'])

def optional(e):
    import rhythm217
    meta=e.get('rhythm217') or {}
    if meta.get('choice') not in ('accent','trace'):return False
    if e.get('relation20') or e.get('objects20') or e.get('transition') or e.get('space20'):return False
    return not rhythm217.inspect(e)['locked']

def record(src,art,final):
    changed=cv.absdiff(art,src).max(axis=2)>30
    letters=cv.absdiff(final,art).max(axis=2)>22
    saturation=lambda a:cv.cvtColor(a,cv.COLOR_BGR2HSV)[:,:,1]
    neon=changed & (saturation(art)>204) & (saturation(src)<130)
    # Count separated new marks; a single large object is not visual clutter.
    blob=cv.dilate(changed.astype('uint8'),np.ones((5,5),np.uint8))
    stats=cv.connectedComponentsWithStats(blob,8)[2][1:]
    regions=sum(int(area>=200 and w>=9 and h>=8) for x,y,w,h,area in stats)
    return dict(source=src,art=art,energy=mae(src,art),area=float(changed.mean()),
                neon=float(neon.mean()),regions=regions,
                cross=float((changed&letters).sum()/max(80,int(letters.sum()))))

def scan(e,frames):
    """Compare motion on consecutive samples only. Never treat a source cut as a zoom."""
    found={}
    def add(k,t,x):
        if k not in found or x>found[k]['metric']:
            found[k]=dict(code=k,frame=int(t),output_frame=int(e['at']+t),metric=round(float(x),4))
    s=e.get('stack212') or {}
    cam=camera(e)
    if cam:
        import director207
    active=[]
    for i,r in sorted(frames.items()):
        a,b=frames.get(i-1),frames.get(i+1)
        if r['energy']>3 or r['area']>.035:active.append(i)
        if r['neon']>.082:add('chroma',i,r['neon'])
        if not cam and r['regions']>=4 and .045<r['area']<.42:add('crowd',i,r['regions'])
        if not cam and r['cross']>.42 and r['area']<.36:add('collision',i,r['cross'])
        if a is None:continue
        raw=mae(a['source'],r['source'])
        extra=mae(a['art'],r['art'])-raw
        if cam:
            step=abs(director207.amount(cam,i)-director207.amount(cam,i-1))
            if step>.012 and extra>2.2:add('jump',i,step)
        if extra>16 and raw<10 and (cam or any(l.get('op') in ('focus','zoom','depth') for l in e.get('layers',[]))):
            add('jump',i,extra/100)
        if b is not None and extra>8 and mae(b['art'],r['art'])-mae(b['source'],r['source'])>8:
            if mae(a['art'],b['art'])<6 and abs(r['energy']-(a['energy']+b['energy'])/2)>6:
                add('pulse',i,extra)
    if s.get('interaction22') and s['end']-s['start']>=11 and len(frames)>3:
        # Count changed pixels near the actual peak at 144 px display width.
        central=[(r['area']*144*256,t) for t,r in frames.items()
                 if s['start']+3<=t<s['end']-3]
        if central:
            size,t=max(central)
            needed=48 if s.get('kind')=='shape' else 23
            if size<needed:add('faint22',t,needed-size)
    if active and s.get('mode')=='native':
        for l in s.get('layers',[]):
            if l['op'] in ('type','ring','zoom','focus','depth','camera207') and l['end']-l['start']<7:
                visible=[i for i in active if l['start']<=i<l['end']]
                if visible:add('pulse',visible[0],7-l['end']+l['start'])
    return dict(findings=list(found.values()),span=[min(active),max(active)] if active else [],
                count=len(frames),first=frames[min(frames)],last=frames[max(frames)])

def joins(events,results):
    issues=[]
    for i in range(1,len(events)):
        p,e=events[i-1:i+1]
        left,right=results[i-1:i+1]
        if not left.get('count') or not right.get('count') or (e.get('stack212') or {}).get('carry'):continue
        a,b=left['last'],right['first']
        baseline=mae(a['source'],b['source'])
        spike=mae(a['art'],b['art'])-baseline
        if baseline<7 and spike>12 and p['take']==e['take'] and abs(p['end']-e['start'])<4:
            fix=i-1 if a['energy']>b['energy'] else i
            issues.append(dict(code='break',cut=i,owner=fix,metric=round(spike,3),output_frame=e['at']))
        if left['span'] and right['span']:
            gap=e['at']+right['span'][0]-p['at']-left['span'][1]
            if gap<7 and min(p['end']-p['start'],e['end']-e['start'])<26:
                fix=min([i-1,i],key=lambda j:events[j]['rhythm217'].get('value',0))
                issues.append(dict(code='rush',cut=i,owner=fix,metric=gap,output_frame=e['at']))
    return issues

def alternative(e):
    import ensemble212 as en
    stack=e.get('stack212') or {}
    if stack.get('mode') not in ('object','extracted'):return
    alt=stack.get('alternate253')
    if not alt or not stack.get('path') or not e.get('_tracking_rows'):return
    box=alt['box']
    lo,hi=stack['start'],stack['end']
    if box[2:]!=stack['box'][2:] or not en._clear(e,box,lo,hi):return
    if any(en.rects(box,c['box'],22) for c in e['layout19']['captions']):return
    if any(en.rects(box,[x-w/2,y-w/2,w,w],34) for _,x,y,w in stack['path']):return
    for row in e['_tracking_rows']:
        if lo<=round(row['t']*30)<hi:
            if any(en.rects(box,[x*1080-12,y*1920-12,24,24],10) for h in row.get('hands',[])
                   for x,y,*_ in h.get('landmarks',[])):return
    return alt


def change(e,action):
    import rhythm217,ensemble212
    if not optional(e):raise ValueError('禁止返修锁定画面')
    s=e.get('stack212') or {}
    if action=='relocate' and alternative(e):
        alt=s.pop('alternate253')
        s.update(box=alt['box'],placement_cost=alt['cost'])
        for layer in s['layers']:
            if layer['op'] in ('live_detail','isolated_subject'):layer['box']=alt['box']
    elif action in ('enter_later','exit_earlier') and action in timing(e):
        key,value=timing(e)[action]
        s[key]=value
        for layer in s['layers']:
            if layer['op'] in ('live_detail','isolated_subject'):layer[key]=value
        s['review']=sorted({s['start'],s['start']+5,s['anchor'],s['end']-6,s['end']-1})
    elif action=='clarify22' and s.get('interaction22'):
        s['interaction22']['weight']=1.38
    elif action=='tint':
        import json
        for layer in e['layers']:
            if layer['op'] not in ('type','ring'):continue
            color=layer.get('color')
            if not isinstance(color,str) or len(color)!=7 or not color.startswith('#'):continue
            try:rgb=bytes.fromhex(color[1:])
            except ValueError:continue
            if len(rgb)==3:
                layer['color']='#'+''.join(f'{round(.5*(c+max(rgb))):02X}' for c in rgb)
        e['layers_json']=json.dumps(e['layers'],ensure_ascii=False)
    elif action=='smooth' and camera(e):
        cam=camera(e)
        cam['amount']=min(.038,cam['amount']*.42)
        cam['start']=max(0,min(cam['start'],cam['peak']-12))
        cam['end']=min(e['end']-e['start']-1,max(cam['end'],cam['hold']+12))
        if s.get('mode')=='native':s['layers']=ensemble212._base_layers(e)
    elif action=='trace' and (s.get('impact216') or {}).get('style')=='settle':
        s['impact216'].update(style='trace',gain=0.,reserve=14,reason='合成后减少主体运动')
        e['rhythm217']['choice']='trace'
    elif action=='rest':
        rhythm217.rest(e)
        e['rhythm217'].update(choice='rest',reason='合成复审后让位于原景',linked=False)
    else:raise ValueError('返修条件已变化')
    e['rhythm217']['repair218']=action
    for k in ('_draw212','_pixels21','_used21','_approved_caption20','_accent212'):e.pop(k,None)
    for k in ('director207','interaction208','acting209','composition212'):
        e.get('_narrative20',{}).pop(k,None)

def clone(e):
    # Keep large read-only frame buffers and detector inputs shared.
    return {**e,**copy.deepcopy({k:v for k,v in e.items() if k in (
        'decision20','_narrative20','layout19','pulse','layers','stack212','rhythm217','degraded_notes')})}

def timing(e):
    # Only optional overlays may yield to an adjacent shot. Never move the speech cue.
    s=e.get('stack212') or {}
    if s.get('mode') not in ('object','extracted') or not s.get('path'):return {}
    lo,hi,p=s['start'],s['end'],s['anchor']
    out={}
    if hi-lo>=32:
        if p-lo>=17:out['enter_later']=('start',lo+8)
        if hi-p>=17:out['exit_earlier']=('end',hi-8)
    return out


def options(events,i,issues):
    e=events[i]
    if not optional(e):return []
    out=[]
    if issues=={'faint22'} and (e.get('stack212') or {}).get('interaction22'):
        return ['clarify22']
    if issues & {'collision','crowd'} and alternative(e):out.append('relocate')
    if issues & {'rush','break'}:out.extend(timing(e))
    if camera(e) and 'jump' in issues:out.append('smooth')
    if 'chroma' in issues and any(l['op'] in ('type','ring') and l.get('color') for l in e['layers']):out.append('tint')
    if ((e.get('stack212') or {}).get('impact216') or {}).get('style')=='settle':out.append('trace')
    if i+1==len(events) or not (events[i+1].get('stack212') or {}).get('carry'):out.append('rest')
    return out

def replay(events,actions):
    for i,action in actions:
        if not 0<=i<len(events) or action not in options(events,i,{'faint22'} if action=='clarify22' else {'jump','chroma','collision','rush'}):
            raise ValueError('返修镜头关系变化，请重新预审')
        change(events[i],action)

def recheck(events,scenes):
    import review20
    return review20.review(events,scenes)


def check_trial(e):
    import cut20,ensemble212
    fix=cut20.caption_check(e)
    return (not fix or fix['verified']) and not ensemble212.validate(e)

def plan(events,results,render):
    """One bounded pass. Preserve the original if a local trial creates another fault."""
    before=joins(events,results)
    attempts=[]
    actions=[]
    work=events[:]
    shots=results[:]
    for i,old in enumerate(results):
        if not old:continue
        edges=joins(work,shots)
        targeted=[v for v in edges if v['owner']==i]
        flags=old['findings']+targeted
        if not flags:continue
        for action in options(work,i,{r['code'] for r in flags}):
            if action in ('enter_later','exit_earlier') and not any(
                edge['cut']==i+(action=='exit_earlier') for edge in targeted):continue
            trial=clone(work[i])
            change(trial,action)
            attempt=dict(shot=i+1,action=action,verified=False)
            attempts.append(attempt)
            if not check_trial(trial):
                attempt['reason']='安全区或图层核对失败'
                continue
            result=render(i,trial,old['indices'])
            new=shots[:];new[i]=result
            candidate=work[:];candidate[i]=trial
            problems=joins(candidate,new)
            attempt['remaining']=result['findings']
            if (result['indices']!=old['indices'] or result['findings'] or
                any(x not in edges or x in targeted for x in problems)):
                attempt['reason']='同帧复核未消除问题或引入新问题'
                continue
            attempt.update(verified=True,reason='相同原帧与相邻切点复核通过')
            work[i]=trial
            shots=new
            actions.append([i,action])
            break
    return work,shots,actions,dict(attempts=attempts,joins_before=before,
        before=[dict(shot=i+1,**x) for i,r in enumerate(results) if r for x in r['findings']])

def review(events,scenes,audit,render,folder=None):
    import approval188
    original=[render(i,e,None) for i,e in enumerate(events)]
    work,shots,actions,report=plan(events,original,render)
    if actions:
        # Rebuild from pre-trial decisions so preview and approval replay are identical.
        rebuilt=[clone(e) for e in events]
        replay(rebuilt,actions)
        checked=recheck(rebuilt,scenes)
        def key(e):
            return approval188.visual_key([{**e,'decision20':None}])
        if checked.get('passed') and all(key(a)==key(b) for a,b in zip(work,rebuilt)):
            for a,b in zip(work,rebuilt):
                for field in ('_draw212','_used21','_pixels21'):
                    if field in a:b[field]=a[field]
            events[:]=rebuilt
            audit=checked
        else:
            actions=[];shots=original
            report['rollback']='全片复核未通过或与局部预览不一致，保留原编排'
            for x in report['attempts']:
                if x['verified']:x.update(verified=False,reason=report['rollback'])
    report.update(actions=actions,samples=sum(r['count'] for r in shots),
                  pending=[dict(shot=i+1,**x) for i,r in enumerate(shots) for x in r['findings']]+
                    [dict(shot=x['owner']+1,**x) for x in joins(events,shots)])
    for item in report['pending']:
        i=item['shot']-1
        why=LABELS[item['code']]+'，请复核第 '+str(item['output_frame'])+' 帧'
        audit['issues'].append(dict(shot_index=i,take=events[i]['take'],dimension='visual218',severity='warn',detail=why))
    if actions:
        for i,action in actions:
            audit['repairs'].append(dict(shot_index=i,take=events[i]['take'],dimension='visual218',action=action,verified=True))
        audit['auto_repairs_applied']=sum(bool(r.get('verified')) for r in audit['repairs'])
    if folder is not None:proof_sheet(folder,events,original,shots,report)
    audit['visual218']=report
    return shots,audit,actions

class Encoded:
    """Full clock comparison on the decoded master. No silent changes after approval."""
    def __init__(self,events):
        self.cuts={e['at'] for e in events}
        self.expected=[]
        self.recent=[]
        self.errors=[]
        self.warnings=[]
        self.total=0
        self.window={}
        self.issues={}
        self.compared=0
    @staticmethod
    def thumb(im):
        return cv.cvtColor(cv.resize(im,(72,128),interpolation=cv.INTER_AREA),cv.COLOR_BGR2GRAY)
    def expect(self,im,e=None,rel=None,src=None,art=None):
        if src is not None:
            if e['at']+rel!=len(self.expected):raise ValueError('合成时间轴不连续')
            if rel==0:self.window.clear()
            self.window[rel]=record(src,art,small(im))
            self.window.pop(rel-3,None)
            self.compared+=1
            for mark in scan(e,self.window)['findings']:
                key=(e['at'],mark['code'])
                if key not in self.issues or self.issues[key]['metric']<mark['metric']:
                    self.issues[key]=dict(code=mark['code'],frame=mark['output_frame'],
                                          metric=mark['metric'],reason=LABELS[mark['code']])
        self.expected.append(self.thumb(im))
    def add(self,i,im):
        if i!=self.total or i>=len(self.expected):raise ValueError('编码帧序与核准时间轴不一致')
        self.total+=1
        pic=self.thumb(im)
        err=mae(self.expected[i],pic)
        if err>12:self.errors.append(dict(frame=i,mae=round(err,2),reason='编码画面偏离合成帧'))
        if i in self.cuts:self.recent.clear()
        self.recent.append(pic)
        if len(self.recent)>3:self.recent.pop(0)
        if len(self.recent)==3:
            a,b,c=self.recent
            if mae(a,c)<5 and min(mae(a,b),mae(b,c))>24:
                self.warnings.append(dict(frame=i-1,reason='镜内单帧突变，请核实实拍闪光或装饰跳变'))
    def finish(self):
        if self.total!=len(self.expected):self.errors.append(dict(frame=self.total,reason='编码帧不足'))
        warnings=sorted([*self.issues.values(),*self.warnings],key=lambda w:w['frame'])
        return dict(frames=self.total,compared=self.compared,errors=self.errors,warnings=warnings,passed=not self.errors)


def proof_sheet(folder,events,original,shots,report):
    """Show only composited pixels including captions. Never expose the raw source."""
    fixes=dict(report['actions'])
    panels=[]
    seen=set()
    links=[]
    for issue in report['pending']+report['before']+report['joins_before']:
        if len(panels)>=6:break
        f=issue['output_frame']
        i=issue['owner'] if 'owner' in issue else issue['shot']-1
        if (i,f) in seen:continue
        seen.add((i,f))
        if 'cut' in issue:
            right=issue['cut']
            left=right-1
            n=events[left]['end']-events[left]['start']
            keys=[(left,n-1),(right,0)]
            if n>1:keys.insert(0,(left,n-2))
        else:
            t=issue['frame']
            keys=[(i,j) for j in range(t-1,t+2) if j in original[i].get('proof',{})]
        if not keys:continue
        indices=[events[k]['at']+j for k,j in keys]
        rows=[]
        groups=[('Before',original),('After / '+fixes[i],shots)] if i in fixes else [('Review',shots)]
        for title,group in groups:
            row=np.full((286,432,3),20,np.uint8)
            for col,(k,j) in enumerate(keys):
                row[30:,144*col:144*(col+1)]=group[k]['proof'][j]
            label=f"S{i+1}  F{f}  {issue['code']}   {title}"
            cv.putText(row,label,(7,21),cv.FONT_HERSHEY_SIMPLEX,.48,(230,236,240),1,cv.LINE_AA)
            rows.append(row)
        links.append(dict(shot=i+1,code=issue['code'],frames=indices,action=fixes.get(i)))
        panels.append(np.vstack(rows))
    if panels:
        name='visual218.jpg'
        (folder/name).write_bytes(cv.imencode('.jpg',np.vstack(panels),[cv.IMWRITE_JPEG_QUALITY,92])[1])
        report['proof']=dict(file=name,panels=links)

