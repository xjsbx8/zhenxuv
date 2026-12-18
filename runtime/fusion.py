"""M09. Fixed narration clock, host observations, learned shot preferences."""
from pathlib import Path
import json,math,re
import catalog, dashboard, narrative as n, quickcut as q, rhythm, story
import live_media as lm
import editorial_arc as arc


def prepare(env,a):
    if not a.get('files') or not a.get('srt'):raise ValueError('请提供视频 files、独立配音 narration 和同版字幕 srt')
    if set(a)-{'action','files','narration','srt','profile','skill_path','ratio','sparse','auto_metrics','captions'}:
        raise ValueError('配音模式不接收静音、剪辑指令或自动交付')
    sub=lm.media(a['srt'],{'.srt','.vtt'})
    voice=lm.media(a['narration'])
    if str(voice) in [str(lm.media(f)) for f in a['files']]:raise ValueError('配音和候选视频请分开导入')
    cues=story.cues(sub,lm.probe(voice)['duration'])
    if not cues or len(cues)>48:raise ValueError('短片融合需 1–48 句定时字幕')
    args={k:v for k,v in a.items() if k not in ('srt','narration','captions')}
    args['_fusion']=True
    reply=n.prepare(env,args)
    p=env.STORE
    plan=p._fast
    plan['fusion']=True
    key=p.add([str(voice)])[0]
    if not p.pool[key]['audio']:raise ValueError('配音缺少声音')
    plan.update(base=q.identity(p),voice=key,cues=cues,srt=str(sub),sub_hash=catalog.hashfile(sub),
                captions=a.get('captions',True))
    info=json.loads(reply['content'][0]['text'])
    info.pop('mute',None)
    info.update(voice=key,cues=[dict(cue=c['cue'],text=c['text'],frames=c['frames']) for c in cues],
        next='plan 传本次 plan、citations、rationale、observations。独立描述每行可见内容，附 role、scale。相同成品使用一致的 seen 和 result，切换必须说明两个实际状态，上传保留操作界面。可用 intents 按句给视觉检索词 query 和 kind，不得指定镜号或时间。change 必须有相连的 operation。审查匹配后以 recipe 调 preview，逐句审片再 draft。')
    reply['content'][0]['text']=json.dumps(info,ensure_ascii=False)
    return reply


def target(profile,i,total):
    profile=profile or {}
    pattern=profile.get('pattern',[])
    lens=profile.get('lengths',[])
    if not lens:return {}
    u=i/max(1,total-1)
    shot=round(u*(len(lens)-1))+1
    out=dict(shot=shot,seconds=lens[shot-1])
    if pattern:
        idx,role,scale=min(pattern,key=lambda x:abs(x[0]-shot))
        out.update(role=role,scale=scale,role_shot=idx)
    return out


def match(cues,nodes,profile,intents):
    bycue={t['cue']:t for t in intents}
    if len(bycue)!=len(intents) or set(bycue)-{v['cue']for v in cues}:raise ValueError('意图序号重复或超出范围')
    duplicates=set()
    for idx,x in enumerate(nodes):
        for y in nodes[:idx]:
            if x['source']!=y['source'] and 'digest' in x and 'digest' in y and n.check.repeated(x['digest'],y['digest']):
                duplicates.update([(x['id'],y['id']),(y['id'],x['id'])])
    states=[(0,[],[])]
    for i,cue in enumerate(cues):
        intent=bycue.get(i+1,{})
        text=cue['text']
        phase=arc.phase(text)
        query=intent.get('query','').strip() or text
        kind=intent.get('kind','any')
        want=story.terms(query)
        ref=target(profile,i,len(cues))
        choices=[]
        for x in nodes:
            if kind!='any' and kind!=x['view']:continue
            if x['view']=='endcard' and i!=len(cues)-1:continue
            priority=arc.weight(phase,x)
            if priority is None:continue
            evidence=x['seen']+' '+x['after']
            if re.search('失败|未成功|未完成|error|failed',evidence,re.I) and not re.search('失败|未成功|未完成|error|failed',text,re.I):continue
            visible=story.terms(evidence)
            common=sorted(want & visible)
            if not common:continue
            length=cue['frames']
            # A one-frame safety margin on each side of a sampled boundary.
            start=math.ceil(x['start']*30-0.01)+1
            end=math.floor(x['end']*30+0.01)-1
            available=end-start
            if available<length:
                if x['view'] not in ('product','scene') or x['mode']!='live' or available<length*.78:continue
                length=available
            metric=x.get('measurement')
            if metric:
                instants=metric['source_times_s']
                if length<math.ceil(30*(instants[-1]-instants[0]))+1:continue
            # The event center is mandatory for proof; prefer activity for B-roll.
            mid=(start+end)/2
            peak=x.get('peak',mid/30)*30
            center=mid if x['view'] in ('operation','change') else .7*mid+.3*peak
            at=min(end-length,max(start,round(center-length/2)))
            if metric and not (at<=instants[0]*30 and instants[-1]*30<at+length):continue
            gain=priority+8*len(common)/max(1,len(want))+.5*min(4,len(visible & story.terms(text)))
            taste=0
            if ref:
                taste+=.8*(ref.get('role')==x['role']!='other')
                taste+=.55*(ref.get('scale')==x['scale']!='unknown')
                taste+=.4*min(ref['seconds'],x['end']-x['start'])/max(ref['seconds'],x['end']-x['start'])
            choices.append((x,at,gain-(cue['frames']-length)*.045,taste,common,length))
        nxt=[]
        for score,path,rows in states:
            prev=path[-1] if path else None
            opts=[]
            for x,at,gain,taste,common,length in choices:
                if any(z and (z['product']!=x['product'] or z['id']==x['id'] or
                       (z['id'],x['id']) in duplicates or (z['source']==x['source'] and x['start']<z['end'])) for z in path):continue
                if x['view']=='change':
                    if not prev or prev['view'] not in ('operation','change') or n.continuity(prev,x):continue
                    if not n.forward([z for z in path if z and z['thread']==x['thread']],x):continue
                if prev and prev['thread'] and prev['thread']==x['thread'] and x['view']=='operation':
                    if n.continuity(prev,x) or not n.forward([prev],x):continue
                if prev and prev['seen']==x['seen']:continue
                if x['role']=='result' and any(z and z['role']=='result' and
                        arc.norm(z['seen'])==arc.norm(x['seen']) for z in path):continue
                bonus=1 if x['view']=='change' else 0
                opts.append((gain+taste+bonus,x,at,common,taste,length))
            opts.sort(key=lambda v:-v[0])
            for value,x,at,common,taste,length in opts[:12]:
                entry=dict(cue,phase=phase,source_frames=length,rate=round(length/cue['frames'],4),clip=x['id'],at=round(at/30,6),match=common,query=query,
                           seen=x['seen'],view=x['view'],role=x['role'],scale=x['scale'],
                           reference=ref,style_score=round(taste,3),source=x['source'],
                           link=prev['id'] if x['view']=='change' else None,
                           review_at=round((story.frame(cue['left'])+sum(cue['window'])/2)/30,4))
                nxt.append((score+value,path+[x],rows+[entry]))
            nxt.append((score-100,path+[None],rows+[dict(cue,missing='核对可见内容、时长、产品或前置动作',query=query)]))
        states=sorted(nxt,key=lambda s:-s[0])[:80]
    return states[0][2]


def solve(env,a):
    p=env.STORE
    plan,a=q.authorize(env,p,a)
    if set(a)&{'seconds','files','profile','narration','srt','recipe','draft','quality','skill_path','intents_override'}:raise ValueError('配音和参考片变更须重新准备')
    facts=a.get('observations',[])
    if not facts:raise ValueError('需要画面观察')
    if plan.get('sparse'):
        facts=facts+[dict(id=k,view='unknown') for k in sorted(set(plan['traces'])-{x['id']for x in facts})]
    detail={x['id']:x for x in facts}
    nodes,reasons=n.observations(p,plan,facts)
    measurements=dashboard.verify(p,plan,nodes,facts,reasons)
    for x in nodes:
        row=detail[x['id']]
        x['digest']=n.check.observe(plan,dict(id=x['id']))[0]
        x.update(role=row.get('role','other'),scale=row.get('scale','unknown'))
    rows=match(plan['cues'],nodes,plan['profile'],a.get('intents',[]))
    missing=[v['cue']for v in rows if 'missing'in v]
    key=plan['voice']
    selected={x['id']:dict(kind='screen',source=x['source'],sha=p.pool[x['source']]['sha256'])
              for x in nodes if any(y.get('clip')==x['id']for y in rows)}
    obj=dict(options=dict(source=key,captions=plan['captions']),voice_hash=p.pool[key]['sha256'],
             base=story.fingerprint([p.key,p.version,p.ratio,p.seq]),revision=p.version,session=plan['upload'],
             ratio=p.ratio,rows=rows,selected=selected,srt=plan['srt'],sub_hash=plan['sub_hash'],
             fusion=dict(plan=plan['plan'],profile=plan['profile'],measurements=measurements))
    token=story.fingerprint(obj)
    p._story_plan=(token,obj)
    return dict(plan=plan['plan'],recipe=token,rows=rows,missing=missing,blocked=bool(missing),omitted=reasons,
                measurements=measurements,next='修正观察或补片' if missing else 'preview 传 plan 与 recipe，核实动作、结果与字幕')


def command(env,a):
    plan=env.STORE._fast
    if a.get('plan')!=plan['plan']:raise ValueError('非当前配音方案')
    if a['action']=='plan':return solve(env,a)
    if a['action'] not in ('preview','draft'):raise ValueError('配音模式只支持 plan、preview 和 draft')
    if not a.get('recipe'):raise ValueError('缺少 recipe')
    if set(a)-{'plan','recipe','action','seen','revision','review','quality'}:raise ValueError('请单独提交当前方案')
    return story.command(env,dict(a,plan=a.get('recipe')))


def conform(p,key,cue):
    # Only silent illustrative inserts, never action/change or the narration.
    m=p.pool[key]
    if m['color']['state']!='ready' or m['stream'].get('color_transfer')!='bt709':
        raise ValueError('短插镜变速仅支持已标记 SDR BT.709，换用更长画面')
    import uuid
    out=p.folder/('insert-'+uuid.uuid4().hex+'.mp4')
    frames=cue['frames']
    lm.ff('-ss',cue['at'],'-i',lm.verified(m),'-an','-vf',
          f"fps=30,trim=end_frame={cue['source_frames']},setpts=(PTS-STARTPTS)*{frames}/{cue['source_frames']},fps=30,tpad=stop_mode=clone:stop=2",
          '-frames:v',frames,'-c:v','libx264','-crf',15,'-preset','veryfast',out)
    return p.add([str(out)])[0]
