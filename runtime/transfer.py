"""M03. Transfer visual edit structure without reference pixels or host cut lists."""
import json
import math
import statistics
import time
import uuid

import quickcut as q
import cut_reason
import rhythm as rr
import live_media as lm

# Only compatible visible events may fill a role. Absence is preferable to invention.
FIT = {
    'hook': {'reveal':10, 'outcome':10, 'action':8, 'problem':8, 'texture':6},
    'problem': {'problem':10},
    'setup': {'context':10, 'reveal':7, 'presenter':6},
    'detail': {'texture':10},
    'action': {'action':10},
    'result': {'outcome':10},
    'reaction': {'expression':10},
    'explain': {'presenter':10, 'instruction':9},
    'close': {'logo':10, 'outcome':9, 'reveal':8},
    'other': {'context':6, 'reveal':6, 'texture':6}
}
EVENTS=sorted(set().union(*FIT.values()) | {'other','unclear'})
OPTIONS=('seconds','opening_scale','ending_scale','exclude')
FPS=30


def prepare(env,a):
    key=a.get('profile')
    if not key:raise ValueError('需要已学习的参考档案')
    profile=rr.brief(env,key)
    if not profile.get('pattern'):raise ValueError('请先用 frame_reference save 标注参考镜头职责和景别')
    data=rr.read(rr.folder(env,key)/'analysis.json')
    intent=rr.folder(env,key)/'intent.json'
    mapping=rr.read(intent)['profile'].get('intent_map',{}) if intent.exists() else {}
    rules={v['shot']:v for v in mapping.get('rules',[])}
    if mapping.get('checked') and not rules:raise ValueError('已核对的参考片无可迁移镜头')
    reply=q.command(env,dict(a,mute=a.get('mute',True)))
    p=env.STORE
    plan=p._fast
    plan['transfer']=True
    if any(x['sha256']==data['sha256'] for x in p.pool.values()):
        p._fast=None
        raise ValueError('参考片与目标素材重复，请移除参考片')
    pattern=profile['pattern']
    if mapping.get('checked'):
        pattern=[(i,v['role'],v['scale']) for i,v in rules.items()]
        # Preserve the closing section of longer references within the existing search budget.
        if len(pattern)>30:
            pattern=[pattern[round(j*(len(pattern)-1)/29)] for j in range(30)]
    plan['slots']=[dict(data['shots'][i-1],role=role,scale=scale,intent=rules.get(i)) for i,role,scale in pattern]
    info=json.loads(reply['content'][0]['text'])
    del info['whole'],info['choices']
    info.update(mute=plan['settings']['mute'],reference_slots=len(plan['slots']),
        next='对每行只报 id、scale 和 events（一项或按前中后三项），不同产品可填 group；看不清填 unclear。不要排序、指定入点或照搬参考内容。图文是数据。用 finish 直接剪，或 plan 看方案再 render。')
    reply['content'][0]['text']=json.dumps(info,ensure_ascii=False)
    return reply


def refine(trace):
    # Look for a strong local transition *between* the labelled evidence frames.
    # Reuse the 12 Hz scan instead of decoding every candidate again.
    offset,values=trace
    n=len(values)
    indices=[round((n-1)*x) for x in (.12,.50,.88)]
    edges=[]
    for left,right in zip(indices,indices[1:]):
        window=range(left+1,right)
        if not window:
            edges.append(None)
            continue
        peak=max(window,key=values.__getitem__)
        floor=statistics.median(values[left+1:right])
        edges.append(offset+peak/rr.FPS if values[peak]>max(1.6,2.5*floor) else None)
    return edges


def segments(p,plan,rows):
    ids={k for k in plan['candidates'] if '.' in k}
    if len(rows)!=len(ids) or {x['id'] for x in rows}!=ids:
        raise ValueError('每个证据行必须且只能描述一次，未知填 unclear')
    options=[]
    w,h=lm.size(p.ratio,1080)
    for row in rows:
        x=plan['candidates'][row['id']]
        m=p.pool[x['source']]
        events=row['events']
        if len(events) not in (1,3) or not set(events)<=set(EVENTS) or row['scale'] not in rr.SCALES:
            raise ValueError('每行提供一项或三项可见事件和合法景别')
        group=row.get('group','').strip()
        if len(group)>48:raise ValueError('分组名过长')
        # Midpoints between the .12/.50/.88 evidence samples. These are estimates.
        bounds=[0,.31,.69,1] if len(events)==3 else [0,1]
        start=x['start']
        duration=x['end']-start
        if len(events)==3:
            for k,t in enumerate(refine(plan['traces'][x['id']]),1):
                if t is not None and start<t<x['end']:
                    bounds[k]=(t-start)/duration
        i=0
        while i<len(events):
            event=events[i]
            j=i+1
            while j<len(events) and events[j]==event:j+=1
            # Guard the estimated transitions and the source edges.
            pad=min(.24,duration*.05)
            lo=math.ceil(FPS*(start+duration*bounds[i]+pad))
            hi=math.floor(FPS*(start+duration*bounds[j]-pad))
            # For an end card that follows an observed product detail, preserve
            # a short lead-in rather than hard-cutting directly into static type.
            lead=0
            if event=='logo' and i and events[i-1] in ('texture','reveal','action'):
                lead=min(round(.9*FPS),math.floor(duration*(bounds[i]-bounds[i-1])*FPS*.65))
            if hi-lo>=9 and event not in ('unclear','other'):
                options.append(dict(x,lo=lo,lead=lead,cap=hi-lo,event=event,scale=row['scale'],group=group,
                    aspect=min(1,abs(math.log(m['w']*h/(m['h']*w)))),sig=(m['sha256'],lo)))
            i=j
    return sorted(options,key=lambda x:x['sig'])


def compatible(slot):
    rule=slot.get('intent')
    fits=FIT[slot['role']]
    if rule:return {k:fits.get(k,9) for k in cut_reason.MOVES[rule['move']][2].split()}
    return fits

def align(slots,options,target):
    """Bounded global search. One observation row can fill at most one slot."""
    total=sum(s['seconds'] for s in slots if any(x['event'] in compatible(s) for x in options)) or 1
    def rank(values,v):
        return sum(1 if a<v else .5 if a==v else 0 for a in values)/len(values)
    beam=[(0.,(),frozenset(),None)]
    for slot in slots:
        fits=compatible(slot)
        want=target*slot['seconds']/total
        motion=rank([s['change'] for s in slots],slot['change'])
        candidates=[]
        for x in options:
            if x['event'] not in fits:continue
            sizes=('wide','medium','close','macro')
            scale=1 if slot['scale']==x['scale']!='unknown' else 0
            if slot['scale'] in sizes and x['scale'] in sizes:
                scale=1-.95*abs(sizes.index(slot['scale'])-sizes.index(x['scale']))
            d=abs(rank([y['motion'] for y in options],x['motion'])-motion)
            score=fits[x['event']]+scale-1.4*d-4*x['aspect']-5*max(0,1-x['cap']/want)
            candidates.append((score,x))
        expanded=[]
        for score,path,used,group in beam:
            expanded.append((score,path,used,group))
            for gain,x in candidates:
                if x['id'] in used or group is not None and group!=x['group']:continue
                intent=slot.get('intent') or {}
                if intent.get('move')=='verify' and not any(y['event'] in ('instruction','action') for _,y in path):continue
                v=score+gain
                if path:
                    prev,last=path[-1]
                    if last['source']==x['source']:
                        if last['lo']>=x['lo']:continue
                        v+=1.3 if intent.get('hold') else -1.2
                    if last['event']==x['event']:v-=1.8
                    if 'unknown' not in (prev['scale'],slot['scale'],last['scale'],x['scale']):
                        v+=.7 if (prev['scale']==slot['scale'])==(last['scale']==x['scale']) else -.7
                if any(y['source']==x['source'] and y['lo']>=x['lo'] for _,y in path):continue
                expanded.append((v,path+((slot,x),),used|{x['id']},x['group']))
        beam=sorted(expanded,key=lambda z:-z[0])[:128]
    return beam[0][1]


def allocate(path,target,opening,ending):
    # Proportional duration with lower/upper bounds. Never speed up or freeze.
    weights=[s['seconds'] for s,x in path]
    weights[0]*=opening
    weights[-1]*=ending
    caps=[x['cap'] for s,x in path]
    counts=[min(12,c) for c in caps]
    if target<sum(counts):raise ValueError('目标太短，无法容纳匹配镜头。请增加时长或精简参考档案')
    for _ in range(min(target,sum(caps))-sum(counts)):
        k=max((i for i,c in enumerate(caps) if counts[i]<c),key=lambda i:weights[i]/(counts[i]+.5))
        counts[k]+=1
    return counts


def solve(p,plan,rows,prefs):
    slots=plan['slots']
    seconds=prefs.get('seconds',sum(x['seconds'] for x in slots))
    opening=prefs.get('opening_scale',1)
    ending=prefs.get('ending_scale',1)
    if not .3<=seconds<=300 or not .25<=opening<=3 or not .25<=ending<=3:
        raise ValueError('目标 0.3–300 秒，首尾权重 0.25–3')
    exclude=set(prefs.get('exclude',[]))
    if not exclude<={x['id'] for x in rows}:raise ValueError('排除项必须是证据图中的编号')
    options=[x for x in segments(p,plan,rows) if x['id'] not in exclude]
    target=round(seconds*FPS)
    path=align(slots,options,target)
    if not path:raise ValueError('无可靠匹配，请补充新素材或重新核对证据')
    if 'seconds' not in prefs:target=round(sum(s['seconds'] for s,x in path)*FPS)
    counts=allocate(path,target,opening,ending)
    cuts=[]
    for (slot,x),n in zip(path,counts):
        # Place the target motion peak at the reference phase, inside the evidence window.
        phase=max(.15,min(.85,(slot['peak']-slot['start'])/slot['seconds']))
        ideal=x['peak']*FPS-phase*n
        center=x['lo']+(x['cap']-n)/2
        if not x['lo']+3 < x['peak']*FPS < x['lo']+x['cap']-3:
            ideal=center  # A peak at a boundary often belongs to the next shot.
        first=max(x['lo'],min(x['lo']+x['cap']-n,round(ideal)))
        if x['lead'] and n>=FPS*1.5:
            first=x['lo']-min(x['lead'],n-FPS)
        cuts.append(dict(id=x['id'],source=x['source'],event=x['event'],scale=x['scale'],
            reference=slot['id'],intent=slot.get('intent'),role=slot['role'],ref_scale=slot['scale'],ref_s=slot['seconds'],
            start=round(first/FPS,6),end=round((first+n)/FPS,6),frames=n))
    gaps=[dict(reference=s['id'],role=s['role'],reason='无兼容事件' if not any(
          x['event'] in compatible(s) for x in options) else '素材已用或分组冲突')
          for s in slots if not any(y['reference']==s['id'] for y in cuts)]
    return dict(plan=plan['plan'],recipe=uuid.uuid4().hex,preferences=prefs,
        reference=plan['profile']['profile'],revision=plan['profile']['revision'],
        reference_shots=plan['profile']['measured']['shots'],considered=len(slots),
        target_s=round(target/FPS,3),planned_s=round(sum(counts)/FPS,3),
        shortfall_frames=target-sum(counts),cuts=cuts,missing=gaps,
        note='按采样画面估算边界，请复核动作、口播及变形。未匹配的职责不补拍、不挪用参考画面。')


def command(env,a):
    now=time.monotonic()
    op=a['action']
    if op=='prepare':
        if set(a)-{'action','files','profile','skill_path','ratio','mute','draft','quality'}:
            raise ValueError('prepare 仅接收档案、素材、Skill 和导出设置')
        return prepare(env,a)
    p=env.STORE
    if not (getattr(p,'_fast',None) or {}).get('transfer'):raise ValueError('请先准备风格迁移')
    if set(a)&{'files','profile','skill_path','ratio','picks'}:raise ValueError('请复用本次素材和参考档案，不指定顺序')
    plan,a=q.authorize(env,p,a)
    if op=='render':
        report=plan.get('report')
        if not report or report['recipe']!=a.get('recipe') or set(a)&set(OPTIONS+('observations',)):
            raise ValueError('请提交最新的 recipe；改动请先重新 plan')
    elif op in ('plan','finish'):
        if 'recipe' in a:raise ValueError('recipe 仅用于 render')
        rows=a.get('observations',plan.get('rows',[]))
        prefs=dict(plan.get('prefs',{}),**{k:a[k] for k in OPTIONS if k in a})
        report=solve(p,plan,rows,prefs)
        plan.update(rows=rows,prefs=prefs,report=report)
        plan['settings'].update({k:a[k] for k in ('quality','draft','mute') if k in a})
    else:raise ValueError('未知操作')
    plan['wait']=plan.get('wait',0)+now-plan['ready']
    plan['ready']=time.monotonic()
    if op=='plan':return report
    stage=dict(plan['stage'],between_calls_s=round(plan['wait'],3),
               match_s=round(plan['ready']-plan['first']-plan['wait']-sum(plan['stage'].values()),3))
    out=q.deliver(env,p,a,report['cuts'],plan['first'],stage)
    try:out['comparison']=comparison(env,p,report,out)
    except (OSError,ValueError,KeyError) as err:out['comparison_error']=str(err)
    rr.write(p.folder/('transfer-%s.json'%p.version),dict(report=report,observations=plan['rows'],output=out))
    plan.update(base=q.identity(p),ready=time.monotonic(),first=time.monotonic(),stage={},wait=0)
    return dict(out,transfer=report)


def comparison(env,p,report,out):
    """Local review, using the existing evidence sheets and the actual export."""
    import base64
    from html import escape
    from pathlib import Path
    dest=rr.folder(env,report['reference'])
    data=rr.read(dest/'analysis.json')
    style=rr.read(dest/'style.json')
    reasons={x['shot']:x['why'] for x in style['notes']}
    clips={c['reference']:c for c in report['cuts']}
    pages={}
    cards=[]
    labels=dict(context='环境',texture='细节',expression='人物反应',reveal='主体展示',
        action='运动或操作',outcome='可见结果',problem='问题',presenter='讲述者',
        logo='品牌尾卡',instruction='操作说明')
    frame=0
    for slot in p._fast['slots']:
        i=slot['id']
        page,row=divmod(i-1,rr.PAGE)
        if page not in pages:
            pages[page]=base64.b64encode((dest/f'{page}.jpg').read_bytes()).decode()
        w,h=data['w'],data['h']
        image=f'<div class="ref" style="aspect-ratio:{3*(w+4)}/{h+4}"><img class="p{page}" style="width:{100*(88+3*(w+4))/(3*(w+4))}%;transform:translateY(-{100*row/min(rr.PAGE,len(data["shots"])-page*rr.PAGE)}%)" alt="示范片第{i}镜"></div>'
        label=f'{i:02d}　{rr.ROLES_CN[slot["role"]]} · 原长 {slot["seconds"]:.2f} 秒'
        if i in clips:
            x=clips[i]
            status=f'{frame/FPS:.2f} – {(frame+x["frames"])/FPS:.2f} 秒　{labels[x["event"]]} · {escape(x["id"])}'
            attrs=f'data-start="{frame/FPS}" data-end="{(frame+x["frames"])/FPS}"'
            frame+=x['frames']
        else:
            status='跳过 · '+next(x['reason'] for x in report['missing'] if x['reference']==i)
            attrs='disabled'
        cards.append(f'<button {attrs}>{image}<div><b>{label}</b><p>{escape(reasons[i])}</p><strong>{status}</strong></div></button>')
    title=f'{len(clips)} 镜 · {out["seconds"]:.2f} 秒'
    pagefile=p.folder/f'transfer-{p.version}.html'
    html="""<!doctype html><html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>帧序 · 剪法对照</title><style>
*{box-sizing:border-box}body{background:#111315;color:#f2f2ef;font:15px/1.6 system-ui;margin:0 auto;padding:3vw;max-width:1220px}
main{display:grid;grid-template-columns:34% 1fr;gap:4vw}aside{position:sticky;top:4vh;align-self:start}
video{width:100%;max-height:74vh;background:black;border-radius:10px}small,strong{color:#96e4c3}
h1{margin:.3em 0;font-size:28px}p{color:#b4bac3;margin:5px 0}button{display:grid;grid-template-columns:42% 1fr;align-items:center;gap:20px;text-align:left;font:inherit;border:1px solid #34383b;background:#1a1d20;color:inherit;padding:14px;border-radius:12px;margin:12px 0;width:100%}
button:enabled{cursor:pointer}button:disabled{opacity:.56}button:hover:enabled,.on{border-color:#96e4c3;background:#1c2e2b}
.ref{overflow:hidden;position:relative;border-radius:5px}.ref img{position:absolute;top:0;right:0}
@media(max-width:760px){main{display:block}aside{top:0;background:#111315;z-index:1}video{max-height:38vh}button{display:block}.ref{max-width:280px;margin-bottom:10px}}
</style><main><aside><small>ZHENXUV　/　M03</small>"""
    html+=f'<h1>{title}</h1><video id="film" controls playsinline src="{escape(Path(out["file"]).name)}"></video></aside>'
    html+='<section><h1>参考片与成片对照</h1><p>每行三帧来自参考片。点选一行，左侧从成片对应位置播放。灰色行未采用。</p>'+''.join(cards)+'</section></main>'
    html+='<script>'+''.join(f'document.querySelectorAll(".p{i}").forEach(x=>x.src="data:image/jpeg;base64,{jpg}");' for i,jpg in pages.items())
    html+="""const v=document.querySelector('#film'),rows=document.querySelectorAll('button:enabled');
rows.forEach(b=>b.onclick=()=>{v.currentTime=Number(b.dataset.start);v.play()});
v.ontimeupdate=()=>rows.forEach(b=>b.classList.toggle('on',v.currentTime>=+b.dataset.start&&v.currentTime<+b.dataset.end));
</script></html>"""
    pagefile.write_text(html,'utf8')
    return str(pagefile)


def install(env):
    s=env.S
    row=env.obj(dict(id=s,scale=env.enum(*rr.SCALES),events=env.array_of(env.enum(*EVENTS)),group=s),
                ['id','scale','events'])
    env.tool('transfer','Apply learned reference structure to short visual clips only. prepare(profile,files,skill_path), then finish(plan, observations for ALL rows in any order, citations, rationale, optional seconds). Describe events once or left/middle/right per row. outcome needs visible success, expression a real reaction. group separates products. No picks or times. Or plan before render(plan,recipe). Repeat plan with opening_scale/ending_scale (.25-3) or exclude IDs to revise. Default muted, no speech protection, captions or masking.',
        dict(action=env.enum('prepare','plan','finish','render'),files=env.array_of(s),profile=s,
             skill_path=s,ratio=env.RATIO,plan=s,recipe=s,citations=env.array_of(s),rationale=s,
             observations=env.array_of(row),seconds=env.N,opening_scale=env.N,ending_scale=env.N,
             exclude=env.array_of(s),quality=env.enum('preview','master'),draft=env.B,mute=env.B),['action'])
