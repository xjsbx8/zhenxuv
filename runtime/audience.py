"""Viewer checks and conservative repair. Never change the spoken track or the claim."""
import json,re

def canonical(a):
    # A strict JSON list is the only supported string fallback. Never coerce consent flags.
    z=dict(a)
    for key in ('facts','lines','reviews','footage','screens','example','citations'):
        val=z.get(key)
        if isinstance(val,str) and len(val)<100000 and val.lstrip().startswith('['):
            try:data=json.loads(val)
            except ValueError:continue
            if isinstance(data,list):z[key]=data
    for key in ('facts','reviews'):
        if not isinstance(z.get(key),list):continue
        rows=[]
        for row in z[key]:
            if not isinstance(row,dict):rows.append(row);continue
            r=dict(row)
            for k in ('id','window','kind','verdict','observation','seen'):
                if isinstance(r.get(k),str):r[k]=re.sub(r'\s+',' ',r[k]).strip()
            for k in ('hook','logic','clarity'):
                if key=='reviews' and isinstance(r.get(k),str) and re.fullmatch('[0-5]',r[k]):r[k]=int(r[k])
            if key=='facts' and r.get('kind')=='filmed' and isinstance(r.get('box'),str):
                try:r['box']=json.loads(r['box'])
                except ValueError:pass
            rows.append(r)
        z[key]=sorted(rows,key=lambda r:str(r.get('window',r.get('id',''))) if isinstance(r,dict) else '')
    return z

def check_timeline(events,rows,anchor):
    flags=[]
    for i,e in enumerate(events):
        n=e['end']-e['start']
        if n<=0 or e['start']!=(events[i-1]['end'] if i else 0):flags.append('时间轴断裂')
        if e['kind']=='human':
            if e['inpoint']!=anchor+e['start']:flags.append('人物不同步')
            continue
        row=rows[e['window']]
        if e['inpoint']<row['first'] or e['inpoint']+n>row['last']:flags.append('超出核对窗口')
        if e['kind']=='operation':
            peak=e.get('change',e['start']+row['peak']-e['inpoint'])
            if min(peak-e['start'],e['end']-peak)<min(6,n//4):flags.append('操作前后状态不足')
    return flags

def revise(plan,obs,anchor):
    es=plan['events']
    changes=[]
    for i,e in enumerate(es):
        if e['kind'] not in ('operation','action') or e['layout']=='filmed':continue
        n=e['end']-e['start'];row=obs[e['window']]
        peak=row['peak'];pad=min(7,n//4)
        if e['inpoint']+pad<=peak<=e['inpoint']+n-pad:continue
        lo=max(row['first'],peak-n+pad);hi=min(row['last']-n,peak-pad)
        if lo>hi:continue
        new=min(hi,max(lo,e['inpoint']))
        if any(x is not e and x['ref']==e['ref'] and new<x['inpoint']+x['end']-x['start'] and x['inpoint']<new+n for x in es):continue
        changes.append(dict(event=i+1,old=e['inpoint'],new=new,why='动作靠近切点，保留前后状态'))
        e['inpoint']=new
        for t in plan.get('transfer',[]):
            if t['event']==i+1 and 'peak_frame' in t:t.update(peak_frame=peak-new,inside=True)
    if changes and 'aesthetics' in plan:
        removed={'第%d镜动作峰值未入镜'%r['event'] for r in changes}
        report=plan['aesthetics'];report['issues']=[s for s in report['issues'] if s not in removed]
    plan['audience']=dict(changes=changes,blocked=check_timeline(es,obs,anchor))

def first_cross(samples,level):
    return next((i for i,v in enumerate(samples) if v>=level),len(samples))

def choose(plan,profile,places,permitted):
    # Integrate visible change over the target itself. Never grade by elapsed slider time alone.
    if len(profile)<3 or profile[-1]<.98 or any(y+1e-5<x for x,y in zip(profile,profile[1:])):
        raise ValueError('显影状态存在倒退或未完成')
    t1=first_cross(profile,.1)/(len(profile)-1)
    t9=first_cross(profile,.9)/(len(profile)-1)
    hold=plan['hold'];fps=plan['rate'];tr=plan['travel']
    def assess(duration):
        start=round((hold+duration*t1)/fps,3);end=round((hold+duration*t9)/fps,3)
        faults=[]
        if start>1.25:faults.append('首个可见变化偏迟')
        if end>1.90:faults.append('两秒内结果不够完整')
        if end-start<.35:faults.append('对比过快')
        return dict(travel=duration,first10=start,visible90=end,issues=faults)
    first=assess(tr)
    choices=[assess(i) for i in range(round(fps*.65),2*fps+1)]
    best=min(choices+[first],key=lambda x:(len(x['issues']),abs(tr-x['travel'])))
    if best['issues']:raise ValueError('当前素材无法满足对比节奏，请检查前后状态')
    y=min(places,key=places.get)
    show=bool(permitted and places[y]<.8)
    adjusted=dict(plan,travel=best['travel'],badge_y=y,show=show)
    return adjusted,dict(initial=first,chosen=best,revised=first!=best,control_allowed=permitted,
                          control_visible=show,relative_change=round(places[y],3))
