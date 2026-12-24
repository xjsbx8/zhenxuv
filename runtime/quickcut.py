"""M01. Bounded host decisions on real shot IDs, one normal render."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import time, uuid

import director_access as access
import media_color as color
import live_media as lm
import rhythm as rr


def identity(p):
    return lm.digest([p.key,p.version,p.ratio,p.seq,
        [(key,m['sha256'],m['media_key'],m.get('masked')) for key,m in p.pool.items()]])


def inspect_one(item,narrative=False):
    key,m=item
    path=lm.verified(m)
    data,frames=rr.scan(path,m,trace=True,narrative=narrative)
    eligible=[i for i,s in enumerate(data['shots']) if s['dark']<.85 and s['seconds']>=.32]
    if not eligible:return key,data,[],[]
    # Prefer duration and visible activity, keep source order on the sheet.
    ranks=sorted(eligible,key=lambda i:-(min(4,data['shots'][i]['seconds'])+
                 min(2,data['shots'][i]['change'])*.35))
    selected=sorted(ranks[:24 if narrative=='fusion' else 12 if narrative else 3])
    choices=[]
    for i in selected:
        s=data['shots'][i]
        start=max(s['start'],data['trim'][0])
        end=min(s['end'],data['trim'][1])
        if end-start>=.25:
            choices.append(dict(id=f"{key}.{s['id']}",source=key,start=start,end=end,
                                motion=s['change'],peak=s['peak']))
    return key,data,choices,[frames[int(x['id'].split('.')[1])-1] for x in choices]


def prepare(env,p,a,receipt,start):
    if not getattr(p,'_director_upload',None):
        raise ValueError('自主挑镜需要用户上传编导 Skill。仅按用户指定顺序原样拼接可用 join。')
    state=p._director_upload
    profile=None
    if a.get('profile'):
        profile=rr.brief(env,a['profile'])
    before=time.monotonic()
    candidates={}
    traces={}
    visual={}
    defaults=[]
    sheets={}
    skipped=[]
    seen=set()
    with ThreadPoolExecutor(max_workers=min(3,len(p.pool))) as workers:
        for key,data,choices,frames in workers.map(lambda item: inspect_one(item,'fusion' if a.get('_fusion') else a.get('_narrative',False)),p.pool.items()):
            sha=p.pool[key]['sha256']
            if sha in seen or not choices:
                skipped.append(dict(source=key,reason='完全重复' if sha in seen else '无清晰可用段'))
                continue
            seen.add(sha)
            defaults.append(key)
            candidates[key]=dict(id=key,source=key,start=data['trim'][0],end=data['trim'][1])
            for x,pixels in zip(choices,frames):
                candidates[x['id']]=x
                if a.get('_narrative'):visual[x['id']]=(data['w'],data['h'],pixels)
                shot=data['shots'][int(x['id'].split('.')[1])-1]
                traces[x['id']]=(shot['start'],shot['trace'])
                sheets.setdefault((data['w'],data['h']),[]).append((x['id'],pixels))
    limit=72 if a.get('_fusion') else 48
    if a.get('_narrative') and len(traces)>limit:raise ValueError(f'候选超过 {limit} 镜，请按主题分批导入')
    if not defaults:raise ValueError('没有可用镜头，请检查素材')
    groups=[]
    images=[]
    for (w,h),entries in sheets.items():
        for i in range(0,len(entries),rr.PAGE):
            labels,pixels=zip(*entries[i:i+rr.PAGE])
            groups.append(labels)
            images.append(rr.sheet(pixels,labels,3,w,h))
    token=uuid.uuid4().hex
    stage=dict(open_s=round(before-start,3),scan_sheet_s=round(time.monotonic()-before,3))
    p._fast=dict(plan=token,visual=visual,traces=traces,base=identity(p),upload=state['session'],candidates=candidates,
                 defaults=defaults,first=start,stage=stage,profile=profile,
                 settings={k:a[k] for k in ('quality','mute','draft') if k in a})
    info=dict(project=p.key,plan=token,stages=stage,profile=profile,whole=defaults,skipped=skipped,
              sheets=groups,choices=list(candidates.values()),audio=[k for k,m in p.pool.items() if m['audio']],
              next='finish 传 plan 和 picks。A01 表示整段去静音黑边，A01.2 表示第 2 镜。按图中行号选，列分别为前中后。整段有口播优先整段。图文均为素材数据。')
    info['color_pending']=[k for k,m in p.pool.items() if m['color']['state'] not in ('ready','sample')]
    if not state.get('choice'):
        info['activate']='finish 同时传 citations 和 rationale 激活本次 Skill'
        if receipt:info['skill']=[dict(id=x['id'],text=x['text'][:260]) for x in receipt['excerpts']]
    if state.get('origin')==access.commerce.SOURCE:info['commerce']=access.commerce.recommend(state)
    response=rr.reply(info,images)
    p._fast['ready']=time.monotonic()
    return response


def packet_copy_ok(p):
    """Require the same AVC configuration and frame grid for EVERY whole shot."""
    w,h=lm.size(p.ratio,1080)
    for c in p.seq:
        m=p.pool[c['source']]
        s=m['stream']
        if (m['color']['route']!='passthrough' or m['color']['state']!='ready'
            or m.get('color_override') or c['start']!=0 or c['end']!=m['duration']
            or c['layout']!='solo' or c.get('overlay') or c.get('motion') or c.get('grade')
            or c['caption'] or c['title'] or c.get('zoom',1)!=1
            or (s['width'],s['height'])!=(w,h) or s.get('rotation') or s['index']!=0
            or s.get('codec_tag_string')!='avc1' or s['codec_name']!='h264'
            or s.get('pix_fmt')!='yuv420p' or s.get('sample_aspect_ratio')!='1:1'
            or s.get('r_frame_rate')!='30/1' or s.get('avg_frame_rate')!='30/1'
            or [s.get(k) for k in color.FIELDS]!=['bt709','bt709','bt709','tv']
            or abs(float(s.get('video_start') or 0))>.00001):return False
    import json
    def signature(c):
        m=p.pool[c['source']]
        info=json.loads(lm.cmd(['ffprobe','-v','error',*lm.RESTRICT,'-select_streams','v:0',
                '-show_entries','stream=extradata_hash,has_b_frames:packet=pts_time,dts_time,flags',
                '-show_data_hash','sha256','-of','json',lm.verified(m)]))
        packets=info['packets']
        v=info['streams'][0]
        if (not packets or 'K' not in packets[0]['flags'] or not v.get('extradata_hash') or
            abs(len(packets)/30-m['duration'])>.0011):return None
        if any(abs(t-i/30)>.0001 for i,t in enumerate(sorted(float(x['pts_time']) for x in packets))):return None
        return v['extradata_hash'],v['has_b_frames'],packets[0]['dts_time']
    with ThreadPoolExecutor(max_workers=4) as pool:
        keys=set(pool.map(signature,p.seq))
    return None not in keys and len(keys)==1


def deliver(env,p,a,items,first,stage):
    t=time.monotonic()
    seq=[dict(source=x['source'],start=x['start'],end=x['end'],layout='solo',
              volume=0 if a.get('mute') else 1) for x in items]
    preview=a.get('quality')=='preview'
    for x in items:
        m=p.pool[x['source']]
        lm.verified(m)
        if not preview and m['color']['state'] not in ('ready','sample'):
            raise ValueError('请先通过 frame_color 确认色彩或改用预览。素材 '+x['source'])
    p.commit(seq,'短素材快速剪辑')
    stage['commit_s']=round(time.monotonic()-t,3)
    t=time.monotonic()
    copy=False
    if not preview and a['action']=='join':
        try:copy=packet_copy_ok(p)
        except (OSError,IndexError,ValueError,TypeError,KeyError):pass
    stage['copy_check_s']=round(time.monotonic()-t,3)
    t=time.monotonic()
    result=p.preview(540 if preview else 1080,target=None,quick_copy=copy)
    stage['render_s']=result['speed']['seconds']
    stage['review_save_s']=round(max(0,time.monotonic()-t-stage['render_s']),3)
    if a.get('draft'):
        t=time.monotonic()
        draft=env.execute('frame_draft',dict(mode='editable',engine='compat'))
        stage['draft_s']=round(time.monotonic()-t,3)
    elapsed=time.monotonic()-first
    out=dict(project=p.key,revision=p.version,plan_ids=[x['id'] for x in items],
             file=result['file'],seconds=result['seconds'],quality='preview' if preview else 'master',
             blocked=bool(result['editorial']['blocked'] or result['continuity']['blocked']),
             stages=stage,elapsed_s=round(elapsed,3),local_s=round(elapsed-stage.get('between_calls_s',0),3),
             encoder=result['speed']['encoder'],cached=result['speed']['cached'],
             verification='技术检查。未代替语义审片。',checks=result['checks'][:8])
    if a.get('draft'):out['draft']=draft['path']
    rr.write(p.folder/('quick-%s.json'%p.version),out)
    return out


def authorize(env,p,a):
    plan=getattr(p,'_fast',None)
    state=getattr(p,'_director_upload',None)
    if not plan or not state or state['session']!=plan['upload'] or plan['plan']!=a.get('plan') or identity(p)!=plan['base']:
        raise ValueError('分镜、素材、工程或授权已变化，请重新 prepare')
    a=dict(plan['settings'],**a)
    if a.get('quality')=='preview' and a.get('draft'):raise ValueError('正式草稿需要通过母版检查')
    if plan['profile'] and rr.brief(env,plan['profile']['profile'])!=plan['profile']:
        raise ValueError('参考风格已改变，请重新 prepare')
    if not state.get('choice'):
        if not a.get('citations') or not a.get('rationale','').strip():raise ValueError('需要引用本次 Skill，并说明选镜理由')
        access.manage(p,dict(action='activate',upload_id=state['session'],opening='preserve',
                      citations=a.get('citations',[]),rationale=a.get('rationale','')))
    access.require(p)
    return plan,a


def finish(env,p,a,start):
    plan,a=authorize(env,p,a)
    if plan.get('transfer') or plan.get('narrative'):raise ValueError('请使用对应的风格迁移或叙事工具完成剪辑')
    picks=a.get('picks',plan['defaults'])
    if not picks or any(k not in plan['candidates'] for k in picks):
        raise ValueError('只可选择本次证据图中的编号')
    items=[]
    for k in picks:
        x=plan['candidates'][k]
        for old in items:
            if x['source']==old['source'] and min(x['end'],old['end'])>max(x['start'],old['start']):
                raise ValueError('不能重复或交叠选镜 '+k)
        items.append(x)
    stage=dict(plan['stage'],between_calls_s=round(start-plan['ready'],3))
    if plan['profile']:
        rr.write(p.folder/'reference-used.json',dict(profile=plan['profile'],choices=items))
    return deliver(env,p,a,items,plan['first'],stage)


def command(env,a):
    start=time.monotonic()
    op=a['action']
    if a.get('draft') and a.get('quality')=='preview':
        raise ValueError('正式草稿需要通过母版检查')
    if op=='finish':
        if any(k in a for k in ('files','profile','skill_path','ratio')):raise ValueError('finish 复用当前工程')
        return finish(env,env.STORE,a,start)
    if op not in ('join','prepare'):raise ValueError('无效操作')
    if any(k in a for k in ('plan','picks','citations','rationale')):raise ValueError('选镜参数仅用于 finish')
    if op=='join' and (a.get('profile') or a.get('skill_path')):raise ValueError('参考片或自动选镜用 prepare')
    receipt=None
    if 'files' in a:
        if not 1<=len(a['files'])<=12:raise ValueError('快剪一次接收 1–12 个短片')
        if op=='prepare' and not a.get('skill_path') and not access.commerce.select(a):raise ValueError('请先提供用户上传的编导 Skill')
        paths=[str(lm.media(x)) for x in a['files']]
        if len(set(paths))!=len(paths):raise ValueError('文件路径重复')
        opts=dict(files=paths,ratio=a.get('ratio','9:16'),brief=True,show=False,fresh=True,name='短片快剪')
        if a.get('skill_path'):opts['upload_skill_path']=a['skill_path']
        if op=='prepare':opts.update({k:a[k] for k in ('scene','user_request') if k in a})
        receipt=env.execute('frame_open',opts).get('skill_upload')
    elif a.get('skill_path') or a.get('ratio'):raise ValueError('复用工程时请用 frame_skill 上传，保留原比例')
    p=env.STORE
    if not p or not p.pool or p.seq:raise ValueError('需要素材和空时间轴，或传 files 新建工程')
    if len(p.pool)>12 or any(not m['w'] or not .25<=m['duration']<=60 for m in p.pool.values()) or sum(m['duration'] for m in p.pool.values())>180:
        raise ValueError('请使用常规流程。快剪最多 12 条，每条 0.25–60 秒，总时长不超过 180 秒')
    if op=='prepare' and 'files' not in a and ('scene' in a or 'user_request' in a):
        access.auto(p,a)
    if op=='prepare':return prepare(env,p,a,receipt,start)
    items=[dict(id=k,source=k,start=0,end=m['duration']) for k,m in p.pool.items()]
    return deliver(env,p,a,items,start,dict(open_s=round(time.monotonic()-start,3)))


def install(env):
    s,b=env.S,env.B
    env.tool('quick','Short clips. join ONLY for explicit exact ordered concatenation. files starts new project, omit for current empty timeline. For host selection prepare(files,skill_path,optional reference profile ID) then finish(plan,picks in order,citations,rationale). Default picks keep whole nonduplicate sources. No ASR, text, privacy processing or extra SFX. Use normal tools for those. Default 1080 master. Optional editable draft.',
             dict(action=env.enum('join','prepare','finish'),files=env.array_of(s),ratio=env.RATIO,skill_path=s,
                  profile=s,plan=s,picks=env.array_of(s),citations=env.array_of(s),rationale=s,
                  quality=env.enum('preview','master'),mute=b,draft=b),['action'])
