"""One continuous speaker track. Learn techniques from spoken lessons, ground each cue in a target frame."""
import time,secrets,re,json
from pathlib import Path
import taste,autocut,variants,tutorial,shot_intent,variant_media as vm,live_media as lm,media_color as mc,director_access as access,render_book as book
def install(e):
    S,N=e.S,e.N
    box=e.obj(dict(x=N,y=N,w=N,h=N),['x','y','w','h'])
    beat=e.obj(dict(quote=S,text=S,role=e.enum('hook','talk','name','action','detail','reaction','urge','reveal','sincere','close'),
         cue=S,seen=S,box=box,check=S),['quote','role'])
    e.tool('performance','竖屏真人、电商、娱乐单条实拍。prepare 传 file 或 project+source、用户 Skill 和参考片 reference。读 lessons，逐排看图。render 传原附件、project、token、citations、rationale、beats 按顺序覆盖原话。quote 原文，text 仅校字，首句 hook。cue 为句内唯一触发原词，seen 写实见动作，box 为该词画面中商品或手的归一化左上角和宽高。没把握保留原景，不跟脸。口播承诺与画面不一致时在 check 写明缺失证据。真心话 sincere。未提供独立授权 music 不加音乐。仅本条用 style，revise 修改当前风格。只出审片版。',
        dict(action=e.enum('prepare','render','revise','status'),project=S,file=S,source=S,reference=S,skill_path=S,token=S,
             citations=e.array_of(S),rationale=S,beats=e.array_of(beat),style=taste.schema(e,taste.SHOW),
             music=S,quality=e.enum('preview','final')),['action'])
def time_of(job,beat,used):
    norm=variants.norm
    phrase=norm(beat.get('cue',''))
    q=norm(beat['quote'])
    if not phrase:return None
    if q.count(phrase)!=1:raise ValueError('触发词须在该句原话中只出现一次')
    return round(job['ticks'][used+q.index(phrase)]*30)

def direct(j,beats):
    if not beats:raise ValueError('需要覆盖整条口播的 beats')
    lines=variants.lines(j,beats)
    style=j['style'];enabled={x['id'] for x in j['lessons']}
    events=[];used=0
    for i,(line,b) in enumerate(zip(lines,beats)):
        role=b['role']
        n=time_of(j,b,used);used+=len(variants.norm(b['quote']))
        if n is None:n=line['start']
        if not line['start']<=n<line['end']:raise ValueError('触发词超出本句')
        event=dict(line=i+1,at=n,stop=line['end'],role=role,mode='hold',reason='原景保留语气和动作')
        box=b.get('box')
        if box and (min(box['x'],box['y'])<0 or min(box['w'],box['h'])<.045 or
                    box['x']+box['w']>1 or box['y']+box['h']>1 or box['w']*box['h']>.64):
            raise ValueError('目标区域不可靠，第%d句'%(i+1))
        seen=b.get('seen','').strip()
        if role=='sincere':event.update(reason='真心话回到正常景别')
        elif not b.get('cue') or len(seen)<2 or re.search('看不清|未出现|猜测|不确定|没看到|无法确认',seen):
            event.update(reason='缺少可核实触发点，不加动作')
        elif role in ('hook','name','action','detail','close') and box:
            follow=style['follow']!='off' and bool(enabled & {'gesture','switch','name'})
            edge=role in ('close','detail') and style['outline']!='off' and 'edge' in enabled
            if follow or edge:
                event.update(mode='target',follow=follow,edge=edge,box=box,reason=seen[:80])
                if .59<box['y']+box['h'] and box['y']<.79:
                    if box['y']>.50:line['y']=.42
                    elif role=='close' and style['height']=='normal':line['y']=.765
        elif role in ('reaction','urge','reveal') and style['energy']!='calm':
            rule={'reaction':'arc','urge':'urge','reveal':'parallax'}[role]
            if rule in enabled:event.update(mode=rule,reason=seen[:80])
        if b.get('check'):event.update(mode='hold',reason='缺少画面证据，待核实')
        events.append(event)
    # Never stack events. Leave a minimum of 12 frames for smooth entrance and return.
    for i,event in enumerate(events):
        if event['mode']=='hold':continue
        n=event['at'];end=event['stop']
        if event['mode']=='target' and i+1<len(events) and events[i+1]['role']=='talk':
            end=min(end+9,events[i+1]['stop'])
        event['stop']=min(n+42,end)
        if event['stop']-n<12:event.update(mode='hold',reason='没有足够时间完成自然回落')
    import editorial_arc
    editorial_arc.pacing(lines,beats,events,style['energy'])
    for line,event in zip(lines,events):
        if event['mode']=='hold':
            line.pop('y',None)
    for i,line in enumerate(lines[:-1]):
        if line.get('y')==.42 and lines[i+1]['role']=='talk':
            lines[i+1]['y']=.42
    return lines,events

def command(env,a):
    op=a['action']
    if op!='status' and not a.get('skill_path'):raise ValueError(access.LOCKED)
    if op=='prepare' and a.get('file'):
        env.execute('frame_open',dict(files=[a['file']],show=False,brief=True,fresh=True))
        p=env.STORE
    else:p=env.bind_project(a.get('project',''))
    root=p.folder/'Performance';root.mkdir(exist_ok=True)
    with book.lease(root):
        return run(env,p,root,a)

def run(env,p,root,a):
    t=time.monotonic();op=a['action'];path=root/'last.json'
    if op=='prepare':
        host=a.get('source','A01');m=p.pool[host]
        if not m['audio'] or not m['w'] or abs(m['w']/m['h']-9/16)>.012 or not 2<m['duration']<=90:
            raise ValueError('仅支持含人声的9:16实拍，2到90秒')
        if m['color']['state'] not in ('ready','confirmed'):raise ValueError('先核对色彩 frame_color，project='+p.key)
        if not a.get('reference'):raise ValueError('请附讲解型参考片')
        receipt=access.manage(p,dict(action='upload',skill_path=a['skill_path']))
        ref=lm.media(a['reference'])
        if mc.sha256(ref)==m['sha256']:raise ValueError('请分别提供讲解参考片和待剪原片')
        lessons=shot_intent.resolve(ref).get('lessons',[])
        if not lessons:raise ValueError('没有识别到讲解式剪辑方法，请先用 frame_reference 核对字幕或口播')
        paths=vm.samples(p,[host]);scan=vm.checked(p,paths)
        if scan['excluded'][host]:raise ValueError('请先复核隐私区域')
        words=autocut.narration(p,host,'small')['words']
        if not words:raise ValueError('缺少口播')
        cfg=dict(**scan,host=host,folder=str(root),regions={})
        duration=round(m['duration']*30)
        ticks=[r['start'] for r in words for c in variants.norm(r['text'])]
        snap=taste.snapshot(taste.SHOW)
        j=dict(project=p.key,token=secrets.token_hex(12),status='prepared',skill=p._director_upload['sha'],source=m['sha256'],
          key=m['media_key'],cfg=cfg,hashes={host:mc.sha256(Path(scan['paths'][host]))},anchor=0,duration=duration,
          taste=snap,style=taste.resolve(snap,taste.SHOW,a.get('style')),words=words,ticks=ticks,lessons=lessons)
        result=vm.run(dict(cfg,op='beats',duration=duration))
        book.store(path,j)
        return tutorial.message(dict(project=p.key,token=j['token'],status='prepared',style=j['style'],lessons=lessons,
            transcript=''.join(x['text'] for x in words),words=[[x['text'],round(x['start'],2)] for x in words],
            skill=[dict(id=r['id'],text=r['text'][:200]) for r in receipt['excerpts']],seconds=round(time.monotonic()-t,2),
            next='看图后传连续原文及角色。仅对有依据的词给 cue、seen 和可见实物框。没有依据不动。'),
            [(root/f'beats{i}.jpg').read_bytes() for i in range(result['pages'])])
    if not book.valid(path):raise ValueError('请先 prepare')
    j=book.read(path)
    if j['taste']['profile']!=taste.owner():raise ValueError('当前个人配置不同，请重新 prepare')
    if op=='status':return {k:j[k] for k in ('project','status','token','lessons','style','events','result') if k in j}
    if a.get('token')!=j['token']:raise ValueError('请使用最新任务 token')
    cfg=j['cfg'];host=cfg['host'];m=p.pool[host]
    if m['media_key']!=j['key'] or mc.sha256(lm.verified(m))!=j['source'] or mc.sha256(Path(cfg['paths'][host]))!=j['hashes'][host]:
        raise ValueError('素材或颜色发生变化，请重新分析')
    if op=='render':
        if not a.get('citations') or not a.get('rationale'):raise ValueError('请先给出 Skill 条目和编导依据')
        j['direction']=dict(citations=a['citations'],rationale=a['rationale'])
        j['beats']=a.get('beats',[])
    elif not j.get('result') or not a.get('style') or a.get('beats'):raise ValueError('revise 仅调整已渲染版本的 style')
    tutorial.activate(p,dict(a,**j['direction']),j)
    profile=access.active_profile(p)['profile']
    prev=j['style'];j['style']={**prev,**a.get('style',{})}
    lines,events=direct(j,j['beats'])
    if j['duration']/30>profile.get('max_seconds',14400) or any(w and w.lower() in ''.join(c['text'] for c in lines).lower() for w in profile.get('avoid',[])):raise ValueError('请核对 Skill 时长与避用词')
    if op=='revise':j['edits']=taste.changes(j,j['source'],prev,j['style'])
    j['events']=events
    if a.get('music'):
        music=lm.media(a['music'],{'.mp3','.m4a','.wav','.flac','.aac'})
        j['music']=dict(path=str(music),sha=mc.sha256(music))
    music=j.get('music') if j['style']['music']!='off' and any(x['id']=='quiet' for x in j['lessons']) else None
    if music and mc.sha256(Path(music['path']))!=music['sha']:raise ValueError('配乐文件已变化')
    seconds=next((x['start']/30 for x in lines if x['role']!='hook'),j['duration']/30)
    width=1080 if a.get('quality',j.get('quality','preview'))=='final' else 540
    j['quality']='final' if width==1080 else 'preview'
    dest=root/('review-'+secrets.token_hex(6)+'.mp4')
    plan=dict(events=[dict(ref=host,inpoint=0,start=0,end=j['duration'],layout='full')])
    metrics=vm.run(dict(cfg,op='compose',plan=plan,style=j['style'],performance=events,file=str(dest),hashes=j['hashes'],
            identity=lm.render_identity(),font=lm.font_info()['path'],width=width,lines=lines,anchor=0,duration=j['duration'],
            bed=music,hook_s=seconds,example=[]))
    checks=variants.technical(metrics)
    checks.extend('第%d句 '%(i+1)+b['check'][:120] for i,b in enumerate(j['beats']) if b.get('check'))
    checks.extend('第%d句 '%q['line']+q['skip'] for q in metrics['performed'] if q.get('skip'))
    outcomes=[]
    for rule in j['lessons']:
        code=rule['id']
        hits=[r['line'] for r in metrics['performed'] if (
            (code=='gesture' and r['tracked'] and r['peak']>1) or
            (code=='name' and r['tracked'] and r['peak']>1 and events[r['line']-1]['role'] in ('name','hook')) or
            (code=='edge' and r['outline']) or
            (code=='parallax' and r.get('matte')) or
            (code==r['mode'] and r['peak']>1))]
        if code=='hook':hits=[1]
        if code=='settle':hits=[e['line'] for e in events if e['role']=='sincere' and e['mode']=='hold']
        if code=='quiet' and music and seconds<j['duration']/30:hits=[1]
        if code=='switch':
            targets=[e for e in events if e['mode']=='target' and e['follow'] and e['role']=='name']
            hits=[b['line'] for a,b in zip(targets,targets[1:]) if b['line']==a['line']+1 and abs(a['box']['x']-b['box']['x'])>.22]
        state='应用' if hits else '按偏好不变声或加音效' if rule['mode'].startswith('no_') else '未加独立配乐' if code=='quiet' else '未触发'
        outcomes.append(dict(id=code,reference_s=rule['at'],state=state,lines=hits))
    out=dict(file=str(dest),proof_only=True,issues=checks,lesson_log=outcomes,metrics=metrics,style=j['style'],events=events,
        music_start=round(seconds,3) if music else None,seconds=round(time.monotonic()-t,2),next='仅供审片，逐项看商品跟随、实际动作、情绪与口播是否吻合，复核隐私、转写及原音。')
    j.update(result=out,token=secrets.token_hex(12),status='rendered')
    book.store(path,j)
    return tutorial.message(dict(out,project=p.key,token=j['token']),[dest.with_suffix('.jpg').read_bytes()])
