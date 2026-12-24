"""Local commercial cut variants. Plans refer to library IDs, never client paths."""
from collections import Counter
from contextlib import closing
import hashlib
import html
import json
import os
from pathlib import Path
import re
import sqlite3
import time
import uuid

import catalog as c
import director_access as access
import library_memory as memory


def snapshot(name):
    with c.database(name) as (db,_):
        memory.ensure(db)
        db.execute('BEGIN')
        rows=c.rows(db)
        memory.attach(db,rows)
    return {x['id']:x for x in rows}


def config(a):
    opts=dict(count=3,max_overlap=.35,max_uses=2,min_quality=45,ratio='9:16',
              audio='source',quality='preview',draft=False,unused=False,
              masked_only=False,unique_people=False,min_seconds=1,max_seconds=90)
    opts.update({k:v for k,v in a.items() if k!='action'})
    if not 1<=opts['count']<=30 or not 1<=opts['max_uses']<=30:
        raise ValueError('版本数和单镜使用上限应为 1–30')
    if not 0<=opts['max_overlap']<=1 or not 0<=opts['min_quality']<=100:
        raise ValueError('重复率须在 0–1，画质下限须在 0–100')
    if not .2<=opts['min_seconds']<=opts['max_seconds']<=300:
        raise ValueError('总时长范围应在 0.2–300 秒')
    for field in ('product','variant'):
        if c.norm(opts.get(field,'')) in ('','?','未知','不明','待确认','未确认','待核对','unknown','unsure','n/a'):
            raise ValueError('需指定确切产品和款式')
    slots=opts.get('slots',[])
    if not 2<=len(slots)<=10:raise ValueError('需要按顺序提供 2–10 个镜头位置，首位为开场')
    if slots[0].get('fixed'):raise ValueError('开场必须独立，不能固定')
    for s in slots:
        if not s['role'].strip() or len(s['role'])>36 or not (s.get('tags') or s.get('kind')):
            raise ValueError('每个位置需要简短用途和具体标签或类别')
        if not .1<=s.get('min',.4)<=s.get('max',60)<=120:raise ValueError('单镜时长范围错误')
        if any(not c.norm(t) for t in s.get('tags',[])):raise ValueError('空标签')
    c.valid_name(opts['library'])
    return opts


def exclude(x,o):
    t=x['labels']
    if c.sku(x)!=(c.norm(o['product']),c.norm(o['variant'])):return '其他产品或款式'
    if not t.get('verified') or not t.get('evidence','').strip():return '未核对'
    if x['protection'] in ('original','check_mask'):return '隐私需复核'
    if not memory.filter_clip(x,o):return '排除、使用历史或打码条件'
    if x.get('duplicate'):return '相似镜头'
    if x['quality']<o['min_quality']:return '画质'
    return ''


def cut(x,s):
    t=x['labels']
    if 'ids' in s and x['id'] not in s['ids']:return
    if s.get('kind') and s['kind']!=t['kind']:return
    words={c.norm(w) for k in ('tags','actions','claims') for w in t.get(k,[])}
    if any(c.norm(w) not in words for w in s.get('tags',[])):return
    lo=t.get('start',x['start'])
    hi=t.get('end',x['end'])
    if not x['start']<=lo<hi<=x['end']:return
    duration=round(hi-lo,5)
    if not s.get('min',.4)<=duration<=s.get('max',60):return
    return dict(id=x['id'],version=x['version'],sha=x['sha'],role=s['role'],
                start=lo,end=hi,duration=duration,person=c.norm(t.get('person','')),
                flags=x['technical'].get('flags',[]),why=t['evidence'][:160])


def seconds(seq):
    return round(sum(x['duration'] for x in seq),5)


def shared(seq,other):
    # Timelines use disjoint source intervals internally, so each shared second counts once.
    return sum(max(0,min(x['end'],y['end'])-max(x['start'],y['start']))
               for x in seq for y in other if x['sha']==y['sha'])


def overlap(seq,other):
    return shared(seq,other)/min(seconds(seq),seconds(other))


def select(rows,o):
    rejects=Counter()
    pools=[[] for s in o['slots']]
    ranks={}
    for x in rows.values():
        reason=exclude(x,o)
        if reason:
            rejects[reason]+=1
            continue
        ranks[x['id']]=c.rank(x)
        for pool,slot in zip(pools,o['slots']):
            candidate=cut(x,slot)
            if candidate:pool.append(candidate)
    uses=Counter()
    plans=[]
    history={}
    lengths=[]
    # Bound search per position. Re-rank after each variant to bring unused shots forward.
    for index in range(o['count']):
        beam=[(0,[],0,{})]
        for pos,pool in enumerate(pools):
            if not pool:
                beam=[]
                break
            if plans and o['slots'][pos].get('fixed'):
                pool=[plans[0][pos]]
            candidates=sorted((x for x in pool if uses[x['id']]<o['max_uses']
                               and (pos or not uses[x['id']])),
                              key=lambda x:(uses[x['id']],ranks[x['id']]))[:96]
            options=[]
            # Each previous timeline has disjoint source ranges. Only touch versions
            # sharing a source with this candidate, instead of rescanning every pair.
            intersections={}
            for x in candidates:
                delta=Counter()
                for number,y in history.get(x['sha'],()):
                    common=min(x['end'],y['end'])-max(x['start'],y['start'])
                    if common>0:delta[number]+=common
                intersections[x['id']]=delta
            for score,seq,elapsed,totals in beam:
                for rank,x in enumerate(candidates):
                    if any(y['sha']==x['sha'] and y['end']>x['start'] for y in seq):continue
                    if o['unique_people'] and x['person'] and any(y['person']==x['person'] for y in seq):continue
                    length=round(elapsed+x['duration'],5)
                    if length>o['max_seconds']:continue
                    delta=intersections[x['id']]
                    updated=totals
                    if delta:
                        updated=totals.copy()
                        for number,value in delta.items():
                            updated[number]=updated.get(number,0)+value
                        if any(updated[n]>o['max_overlap']*lengths[n]+1e-9 for n in delta):continue
                    if pos==len(pools)-1:
                        if length<o['min_seconds']:continue
                        if updated and max(updated.values())>o['max_overlap']*length+1e-9:continue
                    same=sum(y['sha']==x['sha'] for y in seq)
                    options.append((score+rank+uses[x['id']]*120+same*12,seq+[x],length,updated))
            beam=sorted(options,key=lambda v:v[0])[:96]
            if not beam:break
        if not beam:break
        chosen=beam[0][1]
        uses.update(x['id'] for x in chosen)
        plans.append(chosen)
        lengths.append(seconds(chosen))
        for x in chosen:history.setdefault(x['sha'],[]).append((index,x))
    return plans,dict(excluded=dict(rejects),candidates=[dict(role=s['role'],count=len(pool))
                for s,pool in zip(o['slots'],pools)],shortage=o['count']-len(plans))


def digest(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,ensure_ascii=False).encode()).hexdigest()


def write(path,text):
    tmp=path.with_suffix('.'+uuid.uuid4().hex+'.tmp')
    tmp.write_text(text,encoding='utf8')
    os.replace(tmp,path)


def save(folder,job):
    write(folder/'batch.json',json.dumps(job,ensure_ascii=False,indent=2))


def report(folder,job):
    o=job['spec']['options']
    esc=lambda s:html.escape(str(s),quote=True)
    cards=[]
    for entry in job['versions']:
        v=entry['number']
        body=''
        if entry['state']=='review':
            key=entry['project']
            file=entry['video']
            if not re.fullmatch('[a-f0-9]{12}',key) or not re.fullmatch(r'(?:master|preview)-[a-f0-9]+\.mp4',file):
                raise ValueError('无效成片路径')
            body=f'<video controls preload="metadata" src="../../{key}/{file}"></video>'
            if entry.get('draft'):
                draft=Path(entry['draft']).name
                if re.fullmatch(r'(?:zhenxuv|FRAME)-[A-Za-z0-9-]+',draft):
                    body+=f'<p><a style="color:#bcf283" href="../../{key}/Drafts/{draft}/">打开独立草稿目录</a></p>'
        lines=''.join(f'<li>{esc(x["role"])} · {x["start"]:g}–{x["end"]:g}s<br>{esc(x["why"])}<br><small>{esc(x["id"])}　{esc(" / ".join(x["flags"]))}</small></li>' for x in job['spec']['cuts'][v-1])
        state={'review':'待人工审片','failed':'未完成','queued':'等待生成','running':'处理中','changed':'文件已变化','rendered':'待登记'}[entry['state']]
        cards.append(f'<article><h2>V{v:02}　{state}</h2>{body}<p>{entry.get("duration",entry["seconds"]):g} 秒　与前版最高重复 {entry["overlap"]:.1%}</p><p>{esc(entry.get("project",""))} {esc(entry.get("error",""))}</p><ol>{lines}</ol></article>')
    write(folder/'index.html','''<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>zhenxuv · 批量审片</title>
<style>body{background:#121416;color:#e4e7e6;margin:4vw;font:15px/1.65 system-ui,sans-serif}
main{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,330px),1fr));gap:20px}
article{padding:18px;background:#1e2225;border-radius:16px;overflow-wrap:anywhere}h2{margin:0 0 12px;color:#bcf283;font-size:18px}
video{width:100%;max-height:54vh;background:#0a0a0a}small,p{color:#acb5b9}li{margin-bottom:12px}ol{padding-left:20px}</style>'''
        +f'<h1>{esc(o["product"])} · {esc(o["variant"])}</h1><p>{esc(o["ratio"])}　{"静音" if o["audio"]=="mute" else "原声"}　已规划 {len(cards)} / {o["count"]} 条。重复率按共用原片时长计算。原片技术提示需核对使用区间。</p><main>'
        +''.join(cards)+'</main></html>')



def verify(seq,o,rows):
    files={}
    for shot,slot in zip(seq,o['slots'],strict=True):
        x=rows.get(shot['id'])
        if not x:raise ValueError('素材离线或已替换 '+shot['id'])
        reason=exclude(x,o)
        if reason:raise ValueError(shot['id']+' · '+reason)
        if cut(x,slot)!=shot:raise ValueError('标签版本、技术记录或区间已变，请重新规划 '+shot['id'])
        files[x['path']]=shot['sha']
    for path,sha in files.items():
        if c.hashfile(Path(path))!=sha:raise ValueError('文件内容已变，请重新索引')
    return files


def materialize(env,o,seq,rows,entry):
    files=verify(seq,o,rows)
    project=env.Project(name=f'{o["product"]} · {o["variant"]} V{entry["number"]:02}')
    entry['project']=project.key
    project.ratio=o['ratio']
    with env.LOCK:env.UI.update(events=[],stills=[],latest=-1)
    keys=dict(zip(files,project.add(list(files)),strict=True))
    confirmed={m['sha256']:m['color_override'] for m in env.STORE.pool.values()
               if m.get('color_override') and m['color']['state']=='confirmed'}
    for k,m in list(project.pool.items()):
        if m['sha256'] in confirmed:
            env.color_command(project,dict(action='confirm',revision=project.version,source=k,
                              reason='沿用批次父工程的同源文件色彩确认 '+env.STORE.key,
                              **confirmed[m['sha256']]))
    timeline=[]
    for shot in seq:
        key=keys[rows[shot['id']]['path']]
        if project.pool[key]['sha256']!=shot['sha']:raise ValueError('素材在读取过程中变化')
        timeline.append(dict(source=key,start=shot['start'],end=shot['end'],layout='solo',
                             fit='auto',volume=int(o['audio']=='source'),motion=dict(enabled=False)))
    project.commit(timeline,'批量混剪 · '+str(entry['number']))
    result=project.preview(1080 if o['quality']=='proof' else 540,
                           target=None if o['audio']=='mute' else -16,proof=True)
    env.continuity.require_clear(result['continuity'])
    env.editorial.require_clear(project)
    if abs(result['seconds']-seconds(seq))>.15:raise ValueError('成片时长与计划不一致')
    if o['draft']:
        draft=env.execute('frame_draft',dict(_project=project,engine='compat',mode='editable'))
        entry.update(draft=draft['path'],draft_warnings=draft['warnings'])
    entry.update(video=project.video,sha256=c.hashfile(project.folder/project.video),
                 revision=project.version,duration=result['seconds'],checks=result['checks'])
    return project


def intact(env,entry):
    if not re.fullmatch('[a-f0-9]{12}',entry.get('project','')):return False
    if not re.fullmatch(r'(master|preview)-[a-f0-9]+\.mp4',entry.get('video','')):return False
    folder=env.PROJECTS/entry['project']
    try:
        data=json.loads((folder/'session.json').read_text('utf8'))
        if data['version']!=entry['revision'] or data['video']!=entry['video']:return False
        if 'draft' in entry and not (Path(entry['draft'])/'draft_content.json').is_file():return False
        return c.hashfile(folder/entry['video'])==entry['sha256']
    except (KeyError,OSError,ValueError):
        return False


def bind(project,name):
    with c.database(name) as (db,_):
        memory.ensure(db)
        db.execute('BEGIN IMMEDIATE')
        token=memory.sync(db,project.key,project.version,project.pool,project.seq)
    project.library_link=dict(name=name,token=token)
    project.save()
    if getattr(project,'memory_error',''):raise ValueError(project.memory_error)


def run(env,job,folder,limit):
    spec=job['spec']
    o=spec['options']
    if spec['direction']!=access.summary(env.STORE):
        raise ValueError('请在原工程重新激活相同附件和编导选择，或重新规划')
    parent=env.STORE
    saved=dict(env.UI)
    tried=0
    # Completed versions are immutable. Never overwrite a subsequently edited project.
    try:
        queue=zip(job['versions'],spec['cuts'],strict=True)
        for entry,seq in sorted(queue,key=lambda pair:(pair[0]['state']=='failed',pair[0].get('attempts',0))):
            if entry['state']=='review':
                if intact(env,entry):continue
                entry.update(state='changed',error='工程已修改或输出校验失败，请人工核对后另建批次')
                save(folder,job)
                continue
            if entry['state']=='changed':continue
            if tried>=limit:continue
            tried+=1
            entry['attempts']=entry.get('attempts',0)+1
            start=time.monotonic()
            try:
                rows=snapshot(o['library'])
                if o['unused']:
                    # A shared body already rendered in this batch is not older history.
                    own={v['project'] for v in job['versions'] if v['state'] in ('review','rendered') and 'project' in v}
                    if own:
                        with c.database(o['library']) as (db,_):
                            for shot in seq:
                                if shot['id'] not in rows:continue
                                used=db.execute('SELECT DISTINCT project FROM appearances WHERE sha=? AND a<? AND b>?',
                                                (shot['sha'],shot['end'],shot['start']))
                                rows[shot['id']]['memory']['uses']=len({r[0] for r in used}-own)
                if entry['state']=='rendered':
                    verify(seq,o,rows)
                    if not intact(env,entry):raise ValueError('待登记的工程发生变化，需复核')
                    project=env.Project(entry['project'])
                    env.UI['events']=project.events
                else:
                    entry.pop('error',None)
                    entry.update(state='running')
                    save(folder,job)
                    project=materialize(env,o,seq,rows,entry)
                    entry.update(state='rendered')
                    save(folder,job)
                bind(project,o['library'])
                entry.update(state='review')
                entry.pop('error',None)
            except Exception as exc:
                if entry['state']!='rendered':entry['state']='failed'
                entry['error']=str(exc)[:300]
            entry['elapsed']=round(time.monotonic()-start,3)
            save(folder,job)
            report(folder,job)
    finally:
        with env.LOCK:
            env.UI.clear()
            env.UI.update(saved)
            parent.update()


def summary(folder,job):
    spec=job['spec']
    info=dict(job=folder.name[4:],project=spec['parent'],report=str(folder/'index.html'),
              manifest=str(folder/'batch.json'),diagnostics=job['diagnostics'],
              counts=dict(Counter(v['state'] for v in job['versions'])),versions=[])
    for v,seq in zip(job['versions'],spec['cuts'],strict=True):
        item={k:value for k,value in v.items() if k not in ('sha256','checks')}
        item['clips']=[x['id'] for x in seq]
        if v['state']=='review':
            item['file']=str(folder.parent.parent/v['project']/v['video'])
        info['versions'].append(item)
    return info


def command(env,a):
    parent=env.STORE
    if not parent:raise ValueError('请先打开批次所属工程')
    action=a['action']
    if action=='plan':
        direction=access.summary(parent)
        if 'job' in a or 'limit' in a or 'allow_partial' in a:raise ValueError('job、limit 和 allow_partial 仅适用于执行已有计划')
        o=config(a)
        snapshot_rows=snapshot(o['library'])
        plans,diagnostics=select(snapshot_rows,o)
        diagnostics['color_pending']=sorted({x['id'] for seq in plans for x in seq if
                snapshot_rows[x['id']].get('color_state')=='pending' and x['sha'] not in
                {m['sha256'] for m in parent.pool.values() if m.get('color_override')}})
        if not plans:return dict(versions=[],diagnostics=diagnostics,status='insufficient_matches')
        spec=dict(parent=parent.key,options=o,direction=direction,cuts=plans,nonce=uuid.uuid4().hex)
        folder=parent.folder/('mix-'+digest(spec)[:24])
        folder.mkdir()
        job=dict(spec=spec,diagnostics=diagnostics,versions=[
            dict(number=i+1,state='queued',seconds=seconds(seq),
                 overlap=round(max((overlap(seq,y) for y in plans[:i]),default=0),5))
            for i,seq in enumerate(plans)])
        save(folder,job)
        report(folder,job)
        return summary(folder,job)
    if not re.fullmatch('[a-f0-9]{24}',a.get('job','')):raise ValueError('需要有效批次编号')
    folder=parent.folder/('mix-'+a['job'])
    if not folder.is_dir():raise ValueError('批次不在当前工程')
    if set(a)-{'action','job','limit','allow_partial'}:raise ValueError('修改选镜或渲染参数请重新规划')
    with closing(sqlite3.connect(folder/'lock.sqlite',timeout=1)) as lock:
        if action=='run':lock.execute('BEGIN IMMEDIATE')
        job=json.loads((folder/'batch.json').read_text('utf8'))
        if digest(job['spec'])[:24]!=a['job'] or job['spec']['parent']!=parent.key:raise ValueError('计划校验失败')
        if action=='run':
            limit=a.get('limit',3)
            if not 1<=limit<=30:raise ValueError('单轮执行数为 1–30')
            if job['diagnostics']['shortage'] and not a.get('allow_partial'):
                raise ValueError('可用版本不足，调整条件或明确 allow_partial=true')
            run(env,job,folder,limit)
            report(folder,job)
        return summary(folder,job)


def install(env):
    S,B,I,N=env.S,env.B,env.I,env.N
    slot=env.obj(dict(role=S,tags=env.array_of(S),kind=env.enum(*c.KINDS),min=N,max=N,ids=env.array_of(S),fixed=B),['role'])
    env.tool('campaign','Batch commercial edits with an active Skill (built-in for commerce). plan requires library, product, variant, count and ordered slots (role plus exact AND tags or kind). Only verified labeled ranges. Unique openers, max_overlap by shared source seconds. Optional slot ids whitelist. fixed=true locks a non-opening slot across versions, still subject to max_overlap and max_uses. run with job, limit (default 3), allow_partial only for accepted shortage. Repeat to resume. status reads the parent project batch. Each output is a review copy, no publishing or draft installation.',
        dict(action=env.enum('plan','run','status'),library=S,job=S,product=S,variant=S,
             slots=env.array_of(slot),count=I,max_overlap=N,max_uses=I,min_quality=I,
             unique_people=B,min_seconds=N,max_seconds=N,unused=B,masked_only=B,
             ratio=env.enum('9:16','16:9','1:1','3:4'),audio=env.enum('source','mute'),
             quality=env.enum('preview','proof'),draft=B,allow_partial=B,limit=I),['action'])
