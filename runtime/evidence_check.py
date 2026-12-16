"""M05. Local checks on the host's proposed evidence, not object recognition."""
import uuid
from concurrent.futures import ThreadPoolExecutor
import live_media as lm
import rhythm as rr


def region(row):
    box=row.get('box',[0,0,100,100])
    if len(box)!=4:raise ValueError('box 需要百分比 x,y,w,h')
    x,y,w,h=box
    if min(x,y)<0 or min(w,h)<3 or x+w>100 or y+h>100:
        raise ValueError('box 必须位于证据图内，宽高至少 3%')
    return box


def observe(plan,row):
    w,h,frames=plan['visual'][row['id']]
    x,y,bw,bh=region(row)
    # Resample to a fixed grid, so a large moving background outside a
    # specified control cannot pass for a change in that control.
    indices=[3*(int((y+(j+.5)*bh/32)*h/100)*w+int((x+(i+.5)*bw/48)*w/100))
             for j in range(32) for i in range(48)]
    samples=[bytes((f[i]+2*f[i+1]+f[i+2])//4 for i in indices) for f in frames]
    changes=[sum(abs(a-b)>=12 for a,b in zip(u,v)) for u,v in zip(samples,samples[1:])]
    return samples,changes


def repeated(a,b):
    return all(sum(abs(x-y)>8 for x,y in zip(u,v))<=3 for u,v in zip(a,b))


def inspect_links(report,plan):
    if report['blocked']:return []
    checks=[]
    for a,b in zip(report['cuts'],report['cuts'][1:]):
        if a['view']!='operation':continue
        reasons=[]
        if a['source']!=b['source']:reasons.append('跨文件，核对主体身份与状态')
        elif abs(a['end']-b['start'])>.04:reasons.append('源画面不连续')
        left=plan['visual'][a['id']][2][-1]
        right=plan['visual'][b['id']][2][0]
        if len(left)==len(right):
            avg=sum(abs(x-y) for x,y in zip(left[::57],right[::57]))/(len(left[::57]))
            if avg>30:reasons.append('接点画面差异较大')
        if reasons:checks.append(dict(left=a['id'],right=b['id'],state=a['after'],risks=reasons))
    return checks


def detail(p,plan,k,cut):
    x=plan['candidates'][k]
    start,end=(cut['start'],cut['end']) if cut else (x['start'],x['end'])
    m=p.pool[x['source']]
    w,h=(216,384) if m['w']<m['h'] else (384,216)
    # Five evenly spaced, independently decoded frames, inside the proposed cut.
    size=w*h*3
    filters=f'fps={5/(end-start):.9f},scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,format=rgb24'
    data=lm.ff('-threads',2,'-ss',start,*lm.RESTRICT,'-i',lm.verified(m),'-an','-vf',filters,
               '-frames:v',5,'-f','rawvideo','pipe:1')
    if len(data)!=5*size:raise ValueError('复核图帧数不足，请检查源文件 '+k)
    frames=[data[i*size:(i+1)*size] for i in range(5)]
    return rr.sheet([frames],[k],5,w,h)


def challenge(p,plan,report):
    links=inspect_links(report,plan)
    ids=list(dict.fromkeys(k for link in links for k in (link['left'],link['right'])))
    if report['blocked']:
        ids=[x['id'] for x in plan['rows'] if x['view'] in ('operation','change')][:6]
    if not ids:return None
    cuts={x['id']:x for x in report['cuts']}
    token=uuid.uuid4().hex
    response=dict(report,blocked=True,challenge=token,review_ids=ids,checks=links,
        next='逐行核对五帧。用 revise 传 plan、challenge 和 corrections，只重填有误行的完整字段。无法确认改 unknown。仅对有画面依据的风险接点可用 confirm 传逐对 confirmations 含 left,right,why。不要为通过检查编造状态。')
    response.pop('recipe',None)
    plan['challenge']=token
    plan['questions']=links
    with ThreadPoolExecutor(max_workers=2) as pool:
        images=list(pool.map(lambda k:detail(p,plan,k,cuts.get(k)),ids))
    return rr.reply(response,images)


def followup(plan,a):
    if not plan.get('challenge') or a.get('challenge')!=plan['challenge']:
        raise ValueError('复核请求已过期')
    if a['action']=='revise':
        edits=a.get('corrections',[])
        by_id={x['id']:x for x in edits}
        if not edits or len(by_id)!=len(edits) or not by_id.keys()<={x['id'] for x in plan['rows']}:
            raise ValueError('修正行为空、重复或不属于当前素材')
        return [by_id.get(row['id'],row) for row in plan['rows']]
    required={(x['left'],x['right']) for x in plan['questions']}
    answers=a.get('confirmations',[])
    if not required or len(answers)!=len(required) or {(x['left'],x['right']) for x in answers}!=required:
        raise ValueError('必须逐对核实当前全部风险接点；无匹配时只能修正描述')
    if any(len(x['why'].strip())<8 or len(x['why'])>180 for x in answers):
        raise ValueError('每个接点需要 8–180 字的具体画面依据')
    plan['story']['host_checks']=answers
    plan['challenge']=None
    return None
