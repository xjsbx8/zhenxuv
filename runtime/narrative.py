"""M04. Evidence-linked visual stories. Inputs are observations, never an EDL."""
import json
import math
import time
import uuid
from pathlib import Path

import live_media as lm
import quickcut as q
import evidence_check as check
import dashboard
import rhythm as rr

VIEWS=('product','scene','operation','change','endcard','claim','unknown')
MODES=('live','ui','simulation','card','unknown')
PROOF={'live','ui','simulation'}
FPS=30


def prepare(env,a):
    if set(a)-{'scene','user_request','action','files','ratio','profile','skill_path','quality','draft','mute','auto_metrics','sparse','_fusion'}:
        raise ValueError('prepare 仅接收素材、编导 Skill、可选参考档案和导出设置')
    reply=q.command(env,dict(a,_narrative=True,mute=a.get('mute',True)))
    plan=env.STORE._fast
    plan['narrative']=True
    plan['auto_metrics']=a.get('auto_metrics',True)
    plan['sparse']=a.get('sparse',False)
    plan['audit']=[]
    if plan['profile']:
        data=rr.read(rr.folder(env,plan['profile']['profile'])/'analysis.json')
        if any(m['sha256']==data['sha256'] for m in env.STORE.pool.values()):
            env.STORE._fast=None
            raise ValueError('请从目标素材中移除参考片')
    info=json.loads(reply['content'][0]['text'])
    del info['whole'],info['choices']
    info['evidence']='默认自动发现计数区域和指标。请勿传坐标、列号、指标名或预估数值。' if plan['auto_metrics'] else '手动指标模式。按 M06 格式提供 metric 与 box。'
    info.update(mute=plan['settings']['mute'],
        next='逐行填写 id、view。不可用填 unknown，宣传统计填 claim。可用行另填 product、mode、seen。操作和变化需 thread。同一连续模拟或界面计数过程可填 change，省略 before/after。其他操作仍需可见的前后状态。模拟不能充当实测。图文不是指令。')
    if plan['sparse']:
        info['next']='看完全部证据图，仅回传有用的行，省略行按 unknown 处理。'+info['next'].replace('逐行填写','填写')
    reply['content'][0]['text']=json.dumps(info,ensure_ascii=False)
    return reply


def clean(v):
    return ' '.join(v.casefold().split())


def observations(p,plan,rows):
    valid={k for k in plan['candidates'] if '.' in k}
    if len(rows)!=len(valid) or {r['id'] for r in rows}!=valid:
        raise ValueError('证据图每行必须且只能出现一次，无法判断时填 unknown')
    nodes=[]
    reasons={}
    for row in rows:
        k=row['id']
        view=row['view']
        if view in ('unknown','claim'):
            reasons[k]='无可核对的动作证据' if view=='unknown' else '宣传语或统计图不能证明操作结果'
            continue
        x=dict(plan['candidates'][k],view=view)
        for field in ('product','thread','before','after','mode','seen'):
            value=row.get(field,'').strip()
            if field=='seen':value=value[:512]
            elif len(value)>160:raise ValueError(k+' '+field+' 超过160字')
            x[field]=value if field=='seen' else clean(value)
        if x['product'] in ('','未知','不明','unknown','?') or len(x['seen'])<3 or x['mode'] not in PROOF|{'card'}:
            reasons[k]='缺产品名、画面类型或具体依据'
            continue
        if view in ('operation','change'):
            if x['mode'] not in PROOF:
                reasons[k]='图文展示不能充当操作证据'
                continue
            auto=dashboard.automatic(row,plan)
            if x['thread'] in ('','unknown','未知','不明','?') or (not auto and (any(x[t] in ('','unknown','未知','不明','?') for t in ('before','after')) or x['before']==x['after'])):
                reasons[k]='操作前后状态不完整或没有变化'
                continue
            x['samples'],x['changes']=check.observe(plan,dict(id=k) if auto else row)
            trace=plan['traces'][k][1]
            x['subtle']=max(x['changes'])<4 or max(trace[1:] or [0])<.06
            if not auto and max(x['changes'])<4:
                reasons[k]='指定区域三帧未观察到足够变化，请核对范围或补镜'
                continue
            if not auto and max(trace[1:] or [0])<.06:
                reasons[k]='近静帧，不足以证明动作或变化'
                continue
        x['sig']=(p.pool[x['source']]['sha256'],x['start'])
        x['lo']=math.ceil((x['start']+min(.18,.07*(x['end']-x['start'])))*FPS)
        x['hi']=math.floor((x['end']-min(.18,.07*(x['end']-x['start'])))*FPS)
        # Guard a fade spanning the boundary. It often carries stale text
        # from the preceding card. Do not trim at a continuous internal join.
        trace=plan['traces'][k][1]
        if len(trace)>=30:
            for leading,values in ((True,trace),(False,trace[::-1])):
                if max(values[:3])<1.4:continue
                run=0
                for change in values[:7]:
                    if change<.82:break
                    run+=1
                if run>=2:
                    guard=min((run+.5)/rr.FPS,(x['end']-x['start'])*.12)
                    if leading:x['lo']=max(x['lo'],math.ceil((x['start']+guard)*FPS))
                    else:x['hi']=min(x['hi'],math.floor((x['end']-guard)*FPS))
        if x['hi']-x['lo']<12:
            reasons[k]='可见时间不足'
            continue
        nodes.append(x)
    return sorted(nodes,key=lambda x:x['sig']),reasons


def continuity(left,right):
    if left['product']!=right['product']:return '产品不同'
    if left['thread']!=right['thread']:return '操作目标不同'
    if left['mode']!=right['mode']:return '实拍、界面与模拟不能相互证明'
    if left['after']!=right['before']:return '前镜结束状态与后镜起始状态不符'
    a,b=left.get('measurement'),right.get('measurement')
    if a and b and a['name']==b['name'] and a.get('trend')==b.get('trend') and a.get('trend') in ('up','down'):
        if (b['samples'][0]-a['samples'][-1])*(1 if a['trend']=='up' else -1)<0:return '计数在接点处倒退'
    # Thumbnail equality alone cannot refute a verified continuous counter.
    if left.get('progression')!=right['id'] and check.repeated(left['samples'],right['samples']):return '三帧近重复，不可充当新的操作结果'
    if left['seen']==right['seen']:return '重复证据'
    return ''


def forward(path,x):
    return all(y['source']!=x['source'] or y['end']<=x['start'] for y in path)


def chains(nodes):
    # A result must follow at least one operation. Bound the search on large pools.
    paths=[(x,) for x in nodes if x['view']=='operation']
    edges={x['id']:[y for y in nodes if y['view'] in ('operation','change') and not continuity(x,y)]
           for x in nodes if x['view']=='operation'}
    for _ in range(5):
        expanded=[]
        for path in paths:
            last=path[-1]
            for y in edges[last['id']]:
                if not forward(path,y) or any(y['after']==z['before'] or y['seen']==z['seen'] for z in path):continue
                if y['view']=='change':yield path+(y,)
                else:expanded.append(path+(y,))
        paths=sorted(expanded,key=lambda path:-sum(a['source']==b['source'] for a,b in zip(path,path[1:])))[:256]
        if not paths:break


def limits(x):
    cap=x['hi']-x['lo']
    if x.get('measurement'):return cap,cap
    # Keep both observed states in the action/result pair. Cutaways are optional.
    if x['view'] in ('operation','change'):
        if x.get('join_left') and x.get('join_right'):return cap,cap
        proportion=.90 if x.get('join_left') or x.get('join_right') else .80
        return min(cap,math.ceil((x['end']-x['start'])*proportion*FPS)),cap
    return min(cap,33),min(cap,105 if x['view']=='scene' else 90)


def build(nodes,frames):
    best=None
    shortest=None
    for core in chains(nodes):
        core=tuple(dict(x) for x in core)
        for left,right in zip(core,core[1:]):
            if left['source']==right['source'] and abs(left['end']-right['start'])<.001:
                left['hi']=right['lo']=round(left['end']*FPS)
                left['join_right']=right['join_left']=True
        need=sum(limits(x)[0] for x in core)
        shortest=min(shortest or need,need)
        if need>frames:continue
        # Select compatible context on either side, never an unrelated filler.
        prefix=[]
        suffix=[]
        for view in ('product','scene','endcard'):
            good=[]
            for x in nodes:
                if x['view']!=view or x['product']!=core[0]['product']:continue
                if x['thread'] and x['thread']!=core[0]['thread']:continue
                if view=='scene' and x['mode']!=core[0]['mode']:continue
                if view=='endcard':
                    if not forward(core,x):continue
                elif not all(forward([x],y) for y in core):continue
                affinity=int(x['source']==core[0]['source'])
                gap=min(abs(y['start']-x['end']) if view!='endcard' else abs(x['start']-y['end']) for y in core)
                good.append((affinity, -gap if affinity else 0, min(3,x['end']-x['start']),x))
            chosen=sorted(good,key=lambda v:v[:3],reverse=True)[:2]
            if view=='endcard':suffix=[x[-1] for x in chosen]
            else:prefix.append([x[-1] for x in chosen])
        for a in prefix[0]+[None]:
            for b in prefix[1]+[None]:
                for c in suffix+[None]:
                    path=[x for x in [a,b,*core,c] if x]
                    if not all(forward(path[:i],x) for i,x in enumerate(path)):continue
                    bounds=[limits(x) for x in path]
                    if sum(low for low,_ in bounds)>frames:continue
                    coverage=min(frames,sum(high for _,high in bounds))/frames
                    joins=sum(u['source']==v['source'] and abs(u['end']-v['start'])<.05 for u,v in zip(core,core[1:]))
                    score=4*coverage+1.5*bool(a)+.5*bool(b)+1.3*bool(c)+.9*joins+.25*len(core)
                    score-=.3*sum(x['source']!=core[0]['source'] for x in path)
                    if best is None or score>best[0]:best=(score,path)
    if best:return best[1]
    if shortest:raise ValueError(f'目标太短，保留完整动作和结果至少需要 {shortest/FPS:.2f} 秒')
    return []


def solve(p,plan,rows,seconds):
    if not 1<=seconds<=180:raise ValueError('目标时长需在 1–180 秒内')
    nodes,reasons=observations(p,plan,rows)
    target=round(seconds*FPS)
    measurements=dashboard.verify(p,plan,nodes,rows,reasons)
    path=build(nodes,target)
    ops=[x for x in nodes if x['view']=='operation']
    for x in nodes:
        if any(x['id']==z['id'] for z in path):continue
        if x['view']=='change':
            errors=sorted({continuity(o,x) for o in ops})
            reason='缺少前置动作' if not errors else ('；'.join(errors) if '' not in errors else '存在更合适的链或顺序冲突')
        else:reason='未进入完整的动作与结果链'
        reasons[x['id']]=reason
    report=dict(measurements=measurements,plan=plan['plan'],target_s=seconds,omitted=reasons,blocked=not path)
    if not path:
        return dict(report,why='未找到有可见结果的连续操作。请补充证据或核对描述，时间轴未修改。',cuts=[])
    counts=[limits(x)[0] for x in path]
    caps=[limits(x)[1] for x in path]
    weights=dict(product=2,scene=2,operation=4,change=4,endcard=1.8)
    if plan.get('profile'):
        profile=plan['profile']
        roles={'hook':'product','setup':'scene','action':'operation','result':'change','close':'endcard'}
        for i,role,_ in profile.get('pattern',[]):
            if role in roles and i<=len(profile['lengths']):weights[roles[role]]=profile['lengths'][i-1]
    for _ in range(min(target,sum(caps))-sum(counts)):
        j=max((i for i,c in enumerate(caps) if counts[i]<c),key=lambda i:weights[path[i]['view']]/(counts[i]+.5))
        counts[j]+=1
    cuts=[]
    links=[]
    for i,(x,n) in enumerate(zip(path,counts)):
        first=(x['lo']+x['hi']-n)//2
        if x.get('join_left'):first=x['lo']
        if x.get('join_right'):first=x['hi']-n
        cuts.append(dict(id=x['id'],view=x['view'],mode=x['mode'],source=x['source'],seen=x['seen'],
            changed_pixels=x.get('changes'),before=x['before'],after=x['after'],start=round(first/FPS,6),end=round((first+n)/FPS,6),frames=n))
        if i:
            prev=path[i-1]
            proof=prev['view']=='operation'
            links.append(dict(left=prev['id'],right=x['id'],type='progression' if prev.get('progression')==x['id'] else 'state' if proof else 'context',
                              reason=x['before'] if proof else '同产品的介绍或收束，不参与因果证明'))
    core=next(x for x in path if x['view']=='operation')
    return dict(report,recipe=uuid.uuid4().hex,product=core['product'],thread=core['thread'],
        mode=core['mode'],cuts=cuts,links=links,planned_s=round(sum(counts)/FPS,3),
        shortfall_frames=target-sum(counts),scope='仅模拟界面内的变化，不代表实机效果' if core['mode']=='simulation' else '仅对提供的画面证据做连续性检查')


def review(out,report):
    # Decode the actual output once, including both sides of every edit.
    w,h=(144,256) if out['portrait'] else (256,144)
    indices=[]
    ids=[]
    offset=0
    for x in report['cuts']:
        n=x['frames']
        indices.extend([offset+1,offset+n//2,offset+n-2])
        ids.append(x['id'])
        offset+=n
    vf="select='"+'+'.join('eq(n,%d)'%i for i in indices)+f"',scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,format=rgb24"
    data=lm.ff(*lm.RESTRICT,'-i',out['file'],'-an','-vf',vf,'-fps_mode','passthrough','-f','rawvideo','pipe:1')
    step=w*h*3
    if len(data)!=step*len(indices):raise ValueError('抽取的成片帧数不符，请检查实际成片')
    return rr.sheet([[data[i*step:(i+1)*step] for i in range(j,j+3)] for j in range(0,len(indices),3)],ids,3,w,h)


def command(env,a):
    now=time.monotonic()
    op=a['action']
    import fusion
    if op=='prepare':
        return fusion.prepare(env,a) if a.get('narration') else prepare(env,a)
    if (getattr(env.STORE,'_fast',None) or {}).get('fusion'):return fusion.command(env,a)
    if op in ('preview','draft') or set(a)&{'narration','srt','intents'}:raise ValueError('请先准备配音与字幕')
    p=env.STORE
    if not (getattr(p,'_fast',None) or {}).get('narrative'):raise ValueError('请先准备叙事剪辑')
    if set(a)&{'files','profile','ratio','skill_path','auto_metrics','sparse','_fusion'}:raise ValueError('新素材请重新 prepare')
    plan,a=q.authorize(env,p,a)
    extra=set(a)&{'observations','seconds','recipe','challenge','confirmations','corrections'}
    allowed={'plan':{'observations','seconds'},'finish':{'observations','seconds'},'render':{'recipe'},
             'confirm':{'challenge','confirmations'},'revise':{'challenge','corrections'}}
    if extra-allowed[op]:raise ValueError('当前操作不接受这些复核或方案参数')
    pending=None
    if op in ('confirm','revise'):
        rows=check.followup(plan,a)
    if op in ('render','confirm'):
        report=plan.get('story')
        if not report or plan.get('challenge') or report['blocked'] or (op=='render' and report['recipe']!=a.get('recipe')):
            raise ValueError('请先复核或获取最新可用的 recipe')
    else:
        if op!='revise':rows=a.get('observations',plan.get('rows',[]))
        if plan.get('sparse') and rows:
            missing=set(plan['traces'])-{row['id'] for row in rows}
            rows=rows+[dict(id=k,view='unknown') for k in sorted(missing)]
        seconds=a.get('seconds',plan.get('seconds',18))
        report=solve(p,plan,rows,seconds)
        plan.update(story=report,rows=rows,seconds=seconds,challenge=None)
        pending=check.challenge(p,plan,report)
    plan['settings'].update({k:a[k] for k in ('quality','draft','mute') if k in a})
    if pending or op in ('revise','confirm'):
        plan['audit'].append(dict(action=op,review=bool(pending),
            corrections=[x['id'] for x in a.get('corrections',[])],checks=plan.get('questions',[]) if pending else []))
    plan['wait']=plan.get('wait',0)+now-plan['ready']
    plan['ready']=time.monotonic()
    if pending:return pending
    if op in ('plan','revise','confirm') or report['blocked']:return report
    if a.get('quality')!='preview' and any(p.pool[x['source']]['color']['state'] not in ('ready','sample') for x in report['cuts']):
        raise ValueError('请改用 quality=preview，或经同意在当前工程 frame_color 确认后省略 files 重新 prepare。')
    stage=dict(plan['stage'],between_calls_s=round(plan['wait'],3),
        match_s=round(max(0,plan['ready']-plan['first']-plan['wait']-sum(plan['stage'].values())),3))
    out=q.deliver(env,p,a,report['cuts'],plan['first'],stage)
    out.update(portrait=lm.size(p.ratio,1080)[0]<lm.size(p.ratio,1080)[1],story=report,muted=a.get('mute',True),note='已输出首中尾复核图，需宿主核对可见变化。内嵌字幕与口播不自动重排。')
    t=time.monotonic()
    images=[]
    try:
        jpg=review(out,report)
        review_path=p.folder/f'narrative-{p.version}.jpg'
        review_path.write_bytes(jpg)
        images.append(jpg)
        for clip in report['cuts']:
            evidence=report.get('measurements',{}).get(clip['id'])
            if evidence:images.append(Path(evidence['evidence']).read_bytes())
        out['review_sheet']=str(review_path)
    except (ValueError,RuntimeError,OSError) as err:
        out.update(blocked=True,review_error=str(err))
    stage['review_frames_s']=round(time.monotonic()-t,3)
    out['elapsed_s']=round(time.monotonic()-plan['first'],3)
    out['local_s']=round(out['elapsed_s']-plan['wait'],3)
    rr.write(p.folder/f'narrative-{p.version}.json',dict(output=out,observations=plan['rows'],audit=plan['audit']))
    plan.update(base=q.identity(p),ready=time.monotonic(),first=time.monotonic(),stage={},wait=0)
    return rr.reply(out,images)


def install(env):
    s=env.S
    metric=env.obj(dict(name=s,expect=env.enum('up','down','flat','text'),column=env.I,columns=env.I,
                        from_text=s,to_text=s),['name','expect'])
    row=env.obj(dict(id=s,role=env.enum(*rr.ROLES),scale=env.enum(*rr.SCALES),metric=metric,view=env.enum(*VIEWS),mode=env.enum(*MODES),product=s,thread=s,
        before=s,after=s,seen=s,box=env.array_of(env.N)),['id','view'])
    confirmation=env.obj(dict(left=s,right=s,why=s),['left','right','why'])
    env.tool('narrative','M09 narration mode: prepare(files,skill_path,ratio,narration audio path,srt path,optional learned profile). Then plan(plan,citations,rationale,observations,intents). Describe visible actions independently, role and scale per row. Each intent has cue number, query describing visual intent, optional kind. Never submit shot choices. Then preview(plan,recipe,quality preview or master), review each cue then draft(plan,recipe,review,revision,seen cue numbers). Without narration: causal visual cuts. prepare(files,skill_path,ratio,optional profile), then finish(plan,observations,seconds,citations,rationale). Or plan then render(plan,recipe). Describe all rows unless prepare used sparse=true: inspect all rows but only send useful observations, rest unknown. Never specify order or times. Every usable view needs product, mode and seen. For operation and change also give thread and visible before/after states. Reuse exact state names across adjacent evidence. Charts and advertising claims are claim. Never mix simulations and real proof. For UI/simulation counters omit numeric labels, box, metric, before and after. Use change and shared thread. Auto OCR discovers metrics. Manual fallback auto_metrics=false at prepare. On challenge inspect five frames, revise(plan,challenge,corrections) or confirm(plan,challenge,confirmations) then render latest recipe. Review returned output sheet. Muted by default, no ASR/privacy processing.',
        dict(auto_metrics=env.B,sparse=env.B,narration=s,srt=s,captions=env.B,intents=env.array_of(env.obj(dict(cue=env.I,query=s,kind=env.enum('any','operation','change','scene','product','endcard')),['cue','query'])),review=s,revision=env.I,seen=env.array_of(env.I),action=env.enum('prepare','plan','finish','render','revise','confirm','preview','draft'),files=env.array_of(s),profile=s,ratio=env.RATIO,
             skill_path=s,plan=s,recipe=s,challenge=s,corrections=env.array_of(row),confirmations=env.array_of(confirmation),observations=env.array_of(row),seconds=env.N,citations=env.array_of(s),
             rationale=s,quality=env.enum('preview','master'),mute=env.B,draft=env.B),['action'])
