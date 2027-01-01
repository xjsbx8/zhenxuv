"""M18 Doubao Work Weak-Model Adapter (MiniMax M4 / DeepSeek V4.1 Flash / Kimi 3.2 Flash).

Keeps full creative freedom within 3-5 main MCP calls via `frame_flash`:
1. `m18_observe`: Indexes speakers + reference tutorial, pre-computes scene18 objects/hands/gaze/safe-zones,
   reverse-engineers tutorial techniques, and pre-filters executable_actions (with async `wait` safety).
2. `m18_preview`: Compiles semantic `actions` + `keyword` locally (zero pixel/keyframe math for Flash model!),
   renders keyframe storyboard `preview.jpg`, and returns 4-way aesthetic/occlusion check.
3. `m18_perform`: Renders the single final 1080x1920 master MP4 + true 10-layer 1.3.11 editable Visual Project.
"""
from __future__ import annotations
from pathlib import Path
import json
import shutil
import time
import commerce_skill as commerce
import director_access as access
import library18
import live_media as lm
import media_color as mc
import render_book as book
import teach_bridge
import approval188


def validate_request(env, a: dict, base: Path) -> tuple[dict, list]:
    op = a['action']
    skill = Path(a['skill_path'])
    if not skill.is_absolute() or str(skill).startswith('\\\\') or not skill.is_file():
        raise ValueError('需要本机有效 Skill 文件')

    if op == 'm18_observe':
        speakers = a.get('speakers') or []
        if not 1 <= len(speakers) <= 24:
            raise ValueError('m18_observe 需提供 1-24 条口播或无对白实拍 speakers')
        if 'reference' in a and not a['reference']:
            raise ValueError('m18_observe 需提供教学或示范参考片 reference 绝对路径')
        ref = env.media(a['reference'], {'.mp4', '.mov', '.mkv'}) if 'reference' in a else None
        paths = [env.media(x) for x in speakers]
        extras=a.get('screens') or []
        if not isinstance(extras,list) or len(extras)>24:raise ValueError('最多 24 份辅助证据')
        proofs, recordings = [], []
        for s in extras:
            if Path(s).suffix.lower() in {'.jpg','.jpeg','.png'}:
                proofs.append(env.media(s,{'.jpg','.jpeg','.png'}))
            else:
                recordings.append(env.media(s,{'.mp4','.mov','.mkv','.webm','.m4v','.avi'}))
        inputs = ([ref] if ref else []) + paths + recordings + proofs
        if len(set(inputs)) != len(inputs):
            raise ValueError('参考片、实拍与辅助素材不能重复')
        params = {
            'action': op,
            'speakers': [str(p) for p in paths],
            'reference': str(ref) if ref else None,
            'recordings': {f'S{i+1:02d}':str(p) for i,p in enumerate(recordings)},
            'proofs': {f'P{i+1:02d}':str(p) for i,p in enumerate(proofs)},
        }
        sig = [(str(p), p.stat().st_size, p.stat().st_mtime_ns) for p in inputs]
        return params, [*sig, 'M22.3-observe-v2']

    parent = base / _clean_job(a.get('job', ''))
    prior = book.read(parent / 'result.json')
    if not prior or prior.get('lane') != '18':
        raise ValueError('请传入 m18_observe 或 m18_preview 返回的 M18 job')
    shots = a.get('shots')
    if isinstance(shots, str):
        shots = json.loads(shots)
    story = None
    if op=='m18_perform' and shots is None:
        story=prior.get('auto_story') or {}
        shots=story.get('shots')
    if op=='m18_perform':
        if not isinstance(shots,list) or not shots:raise ValueError('需要通过预审的分镜')
        approval188.verify(prior,shots)
    if not book.valid(parent/'result.json'):
        raise ValueError('任务记录不完整，请重新预审')
    obs = base/_clean_job(prior.get('observe_job',parent.name))
    sess = book.read(obs/'m18_session.json')
    if not book.valid(obs/'m18_session.json') or not sess.get('source_hashes'):
        raise ValueError('缺少新版素材记录，请重新观察素材')
    import screen212
    screen212.verify_index(sess)
    if sess.get('source_only21') and 'shots' in a:
        raise ValueError('无参考片时请省略 shots，使用自动预审与原分镜续接')
    if sess.get('skill_hash') != mc.sha256(skill):
        raise ValueError('编导 Skill 已变，请重新观察素材')
    if (shots is not None or op!='m18_preview') and (a.get('brief') is not None or a.get('brief_json') is not None):raise ValueError('brief 仅用于省略 shots 的自动预审')
    if op=='m18_preview' and shots is None:
        import story19
        directory=Path(sess['studio_dir'])
        brief=a.get('brief') or json.loads(a.get('brief_json') or '{}')
        if not isinstance(brief,dict) or set(brief)-{'corrections','seconds','evidence','presentation','motion20','choices21','screens212','observations284'}:raise ValueError('请核对自动编导参数')
        import narrative284
        original=json.loads((directory/'index.json').read_text('utf8'))
        source=narrative284.speech_sources(original,brief,sess.get('intent26'))
        if sess.get('intent26'):
            import direct26
            brief=direct26.live_brief(brief,sess['intent26'])
        story=story19.plan(source,brief,sess.get('intent26'))
        import brief11
        brief11.bind(story,brief,a.get('objects20',[]))
        if 'choices21' in brief:
            import creative21
            creative21.attach(source,story['shots'],brief['choices21'])
        screen212.bind(source,story,brief,editorial=bool((sess.get('intent26') or {}).get('editorial28')))
        if sess.get('intent26') and 'choices21' not in brief:
            story['review26']=direct26.live_decide(source,story['shots'],sess['intent26'])
        narrative284.arrange(original,story,brief,sess.get('intent26'))
        shots=story['shots']
    if not isinstance(shots,list) or not shots:
        raise ValueError('没有可核实的分镜，请补充素材或提交 shots')
    if story is None and any('screen212' in x or 'insert284' in x or 'spine284' in x for x in shots):
        raise ValueError('录屏绑定只能由核验后的自动预审产生')
    if op=='m18_perform':
        screen212.check_color(sess,shots)
    objects=a.get('objects20',[]) if op=='m18_preview' else prior.get('objects20',[])
    if op=='m18_perform' and 'objects20' in a and a['objects20']!=objects:raise ValueError('对象变化须重新预审')
    cfg = dict(files=sess['files'], chains=sess['chains'], font=lm.font_info()['path'], shots=shots,objects20=objects)
    dep = approval188.inputs(cfg,Path(sess['studio_dir']))
    if op=='m18_perform' and dep!=prior['approval']['inputs']:
        raise ValueError('预览依赖已变化，请重新预审')
    for name,h in sess['source_hashes'].items():
        if mc.sha256(Path(name)) != h:
            raise ValueError('素材或参考片已变化，请重新观察素材')
    if op == 'm18_preview':
        return {
            'action': op,
            'parent_job': prior.get('observe_job', parent.name),
            'shots': shots,
            'objects20': objects,
            'auto_story': story,
            'brief284':brief if (story or {}).get('narrative284') else None,
        }, [mc.sha256(parent / 'result.json'),dep]

    if op == 'm18_perform':
        if a.get('approved') is not True:
            raise ValueError('m18_perform 需核对预览后传 approved=true')
        inputs = [mc.sha256(parent / 'result.json')]
        music = None
        if a.get('music_path'):
            mp = env.media(a['music_path'], {'.wav', '.mp3', '.m4a'})
            music = str(mp)
            inputs.append((str(mp), mp.stat().st_size, mp.stat().st_mtime_ns))
        return {
            'action': op,
            'parent_job': prior.get('observe_job', parent.name),
            'shots': shots,
            'objects20': objects,
            'approval': prior['approval'],
            'music_path': music,
            'remember': bool(a.get('remember', not sess.get('source_only21'))),
            'approved': True,
        }, inputs

    raise ValueError('未知 M18 Flash 动作: ' + str(op))


def _clean_job(job: str) -> str:
    import flash
    return flash.clean_id(job)


def _completed_previews(obs_root: Path) -> int:
    """Count completed preview jobs for this observation, ignoring unrelated runs."""
    count = 0
    for path in obs_root.parent.glob('*/result.json'):
        try:
            record = json.loads(path.read_text(encoding='utf-8-sig'))
        except (OSError, ValueError):
            continue
        if (isinstance(record, dict) and record.get('observe_job') == obs_root.name
                and record.get('status') in ('preview_ready', 'm18_preview_ready')):
            count += 1
    return count


def execute(env, params: dict, root: Path, progress) -> tuple[dict, list[bytes]]:
    op = params['action']
    t0 = time.monotonic()

    if op == 'm18_observe':
        progress(0, 3, '建立工程并激活编导 Skill')
        env.call('frame_open', {'files': params['speakers'], 'fresh': True, 'show': False})
        p = env.STORE
        receipt = access.manage(p, {'action': 'upload', 'skill_path': params['skill_path'], 'query': '前后对比 视觉冲击 情绪 画面感'},native26=params.get('intent26',{}).get('native',False))
        cites = [x['id'] for x in receipt['excerpts'][:2]]
        access.manage(p, {
            'action': 'activate',
            'upload_id': receipt['upload_id'],
            'citations': cites,
            'opening': 'preserve',
            'rationale': '依据真实实拍素材与参考片技法进行多图层因果创作，不虚构商品效果。' if params['reference'] else '仅依据本轮实拍中的动作、原声与可核对的画面编排，保留自然留白。',
        })
        files = {k: str(lm.verified(m)) for k, m in p.pool.items()}
        chains = {k: mc.filter_for(p.pool[k]['color']) for k in files}
        studio_dir = root / 'studio'
        studio_dir.mkdir(exist_ok=True)
        progress(1, 3, '运行两级多对象场景理解与教学参考片逆向拆解' if params['reference'] else '分析原片人物、动作和可见证据')
        extension=(params.get('intent26') or {}).get('narrative284')
        teach_bridge.run(studio_dir, op='observe', reference=params['reference'], files=files, chains=chains, proofs=params.get('proofs',{}), recordings=params.get('recordings',{}),
                         extend284=bool(extension and not extension['off'] and not params['reference']))
        data = json.loads((studio_dir / 'index.json').read_text('utf8'))

        progress(2, 3, '生成弱模型紧凑创作简报与可执行动作菜单')
        corpus = ''.join(x[2] for v in data['takes'].values() for x in v['lines'])
        patterns = library18.recall(env.PROJECTS, corpus, limit=5)

        compact_takes = {}
        for k, v in data['takes'].items():
            compact_takes[k] = {
                'duration': v['duration'],
                'lines': [[i, s[2], round(s[1] - s[0], 2)] for i, s in enumerate(v['lines'])],
                'scene': v['scene_summary'],
                'listen212':{'uncertain':v.get('audio206',{}).get('low',[]),
                             'restarts':v.get('audio206',{}).get('restarts212',[])},

                'audio206':v.get('audio206',{}),
                'beats206':v.get('visual206',{}).get('beats',[])[:12],
                'moments': v['creative_moments'],
                'silent20':v.get('silent20',[]),
            }

        # Keep visual payload <= 10 sheets so Flash models process fast without context overflow
        imgs = sorted((studio_dir / 'teacher').glob('lessons*.jpg'))[:2] + [studio_dir / f'{k}.jpg' for k in list(files.keys())[:8]]
        if params.get('proofs'):
            sheet=studio_dir/'proofs19.jpg'
            imgs=imgs[:9]+[sheet]
        import screen212
        screen_sheet=studio_dir/'screen212.jpg'
        if screen_sheet.is_file():
            # Reserve slots for both evidence sheets.
            if len(imgs)>=10:imgs.pop(8)
            imgs.append(screen_sheet)
        for key,v in compact_takes.items():
            if v.get('silent20'):
                page=studio_dir/(key+'.motion.jpg')
                original=studio_dir/(key+'.jpg')
                if page.is_file() and original in imgs:
                    imgs[imgs.index(original)]=page
                else:
                    v['silent20']=[]
                    v['note20']='缺少可核对的事件图，不能猜测动作'
        files.update(params.get('proofs',{}))
        files.update(params.get('recordings',{}))
        for name,item in data.get('screens212',{}).items():
            chains[name]=item['chain']
        meta = {
            'observation212':screen212.fingerprint(studio_dir),
            'source_hashes': approval188.sources(files, params['reference']),
            'intent26':params.get('intent26'),
            'skill_hash': mc.sha256(params['skill_path']),
            'source_only21':data.get('source_only21',False),
            'studio_dir': str(studio_dir),
            'files': files,
            'chains': chains,
            'project': p.key,
            'observe_started': time.time() - (time.monotonic() - t0),
            'citations': cites,
        }
        book.store(root / 'm18_session.json', meta)

        payload = {
            'lane': '18',
            'status': 'm18_indexed',
            'observe_job': root.name,
            'project': p.key,
            'skill_citations': cites,
            'screens212':screen212.summary(data),
            'digests20':{k:meta['source_hashes'][str(v)] for k,v in params.get('proofs',{}).items()},
            'proofs19':{k:Path(v).name for k,v in params.get('proofs',{}).items()},
            'design19':dict(profiles=len(data.get('design19',[])),current=sum(r['origin']=='reference' for r in data.get('design19',[]))),
            'reference223':data.get('reference223'),
            'anchor_matches':max(0,len(data.get('relay223',[]))-1),
            'orientation223':data.get('orientation223',[]),
            'measured_demos': [m for m in data['measured'] if not m.get('pedagogical_only')],
            'excluded_pedagogical_demos': [m['id'] for m in data['measured'] if m.get('pedagogical_only')],
            'teacher_lines': [[i, r[2]] for i, r in enumerate(data['teacher'])],
            'techniques': [
                {
                    'slug': c['slug'],
                    'name': c['name'],
                    'intent': c['intent'],
                    'when': c['when_applicable'],
                    'actions': c['choreography'].get('actions', []),
                    'forbidden': c['forbidden_when'].get('description', ''),
                    'fallback': c['fallback_plan'].get('actions', []),
                }
                for c in patterns
            ],
            'creative_potential': data.get('creative_potential', {}),
            'takes': compact_takes,
            'seconds': round(time.monotonic() - t0, 3),
            'next': (
                'M20.6 无口播也可省略 shots 预审，按实拍状态变化编排，无字幕，需查隐私和因果。先看图。无口播素材的 silent20 只代表局部变化，先核对发生了什么，自动预审 brief.motion20 可给 [{quote,source,event,seen,privacy}]，event 填核实的事件 id。预审顶层 objects20 每项填 id/source/digest(见 digests20)/subject(身份)/aspect(共同维度)/role(before,step,after 或 peer 或 member 或 detail)/seen/visible/ privacy，确认无隐私才填 clear。裁切 rect 与引用一致。同一主体和维度的唯一一组状态按不同 quote 自动跨镜，多个过程用 chain20 区分，依次提供 before、可见 step、after，多步骤需同一 origin 与 source_ms。context 可回到同图核准范围。终态 after 出现明确成败时填 outcome=success 或 failure。对比标签取自 label。可按事实登记同一句唯一原话 quote，自动绑定，不同时传相应 brief.evidence。集合还需共同 context，可传 intent=overview 或 detail 与 focus20 对象编号。先看图核对来源；自动预审可用 brief.evidence=[{quote:唯一口播原话,proof19:[{source:P01,object_id:已核实编号}]}]，三图依次为原图、过程、结果。无证据保留原声原景。screens 传入的静帧可在分镜 proof19 中按 source=P01 引用，单张可选 rect 和相对 highlight，双张按先后对照。首选 m18_preview(job) 自动选片、编排与预审，brief.corrections 可传原声错词到校对词的映射。核对后 m18_perform(job=预审job,approved=true)，两步均省略shots。手动流程可选。1) 先参考 creative_potential.ranked_takes 与 retake_clusters 选择表演最丰富、手势/人品同框最佳的拍次；'
                '2) 为每镜填写语义字段 intent (introduce/product/demonstrate/explain/contrast/result/reaction/pause)、anchor (句内锚词)、'
                'keyword (主创意短词)、可选 sub_keyword (双商品第二件名称)、可选 group_keyword (双商品共同品牌/统称)、可选 emotion；'
                '不传手工图层时引擎自动围绕手势起势-峰值-扫出、双品交替举高与犹豫/反转情绪生成连续多步编排链，并在平实讲述句主动保留原景呼吸；'
                '3) 调用 frame_flash(action="m18_preview", job=本job, shots=[...]) 执行九维连续动态审片与局部自动返修，确认后调用一次 m18_perform(approved=true)。音效默认关闭。'
            ),
        }
        payload['source_only21']=not bool(params['reference'])
        if payload['source_only21']:
            payload['next']='本轮无参考片。先核图和原声，m18_preview 省略 shots，证据静帧用 objects20 登记，禁止猜测。无口播保留原景无字幕。核准预审结果后再 m18_perform。'
        if not any(t['lines'] for t in compact_takes.values()):
            payload['next']='无对白。核对 reference223 与实拍，m18_preview 省略 shots。无连续证据保留原景，不逐刀硬套。核对方向、隐私和切点后才可批准 m18_perform。'
        if payload['orientation223']:
            payload['next']='orientation223 中的旋转标记与其他实拍相反，请核对是否倒置。'+payload['next']
        if payload['screens212']:
            payload['next']='核对 screen212 三帧图与原声。m18_preview 省略 shots，自主匹配真实变化。无法确定则保留原构图。若有同分候选可用 brief.screens212=[{take,line,event,seen,privacy}]，line 为零起句号，seen 为该变化区域确实可读的短语，确认隐私后才填 clear。'+payload['next']
        if params.get('intent26'):
            import editorial28
            payload['intent26']=params['intent26']
            if params['intent26'].get('discover263'):
                import potential263
                payload['potential263']=potential263.speech(data)
                if params['intent26'].get('resonance264'):
                    import resonance264
                    payload['dialogue264']=resonance264.dialogue(data)
                    payload['next']=resonance264.LIVE_GUIDE+payload['next']
                payload['next']='从原话和动作中找观众熟悉的处境，用后续真实结果核对，potential263 仅供参考。'+payload['next']
            payload['next']='核实实拍、动作与结果，省略 shots 走自动预审。'+('无需 skill_path。' if params['intent26'].get('native') else '')+payload['next']
            if params['intent26'].get('editorial28'):
                payload['next']=editorial28.live_guide(payload,any(t['lines'] for t in compact_takes.values()))
                import narrative284
                offer=narrative284.overview(data,params['intent26'])
                if offer:
                    payload['narrative284']=offer
                    payload['next']=offer['guide']+'核对原声与预审图，获同意后才可导出。'
        return payload, [x.read_bytes() for x in imgs if x.is_file()]

    obs_root = root.parent / params['parent_job']
    sess = book.read(obs_root / 'm18_session.json')
    if not sess:
        raise ValueError('找不到 m18_observe 会话记录，请重新扫描')
    studio_dir = Path(sess['studio_dir'])
    with book.lease(studio_dir):
        if not book.valid(obs_root/'m18_session.json') or sess['skill_hash']!=mc.sha256(params['skill_path']):
            raise ValueError('编导会话已变化')
        import screen212
        screen212.verify_index(sess)
        for name,h in sess['source_hashes'].items():
            if mc.sha256(Path(name))!=h:
                raise ValueError('原始素材已变化，请重新观察')
        return _process(env,params,root,progress,obs_root,sess,studio_dir)


def _process(env,params,root,progress,obs_root,sess,studio_dir):
    t0=time.monotonic()
    op=params['action']
    p = env.bind_project(sess['project'])

    # Normalize shots so Flash models never need to specify focus='compose'
    norm_shots = []
    for s in params['shots']:
        row = dict(s)
        row.setdefault('focus', 'compose')
        norm_shots.append(row)

    if op == 'm18_preview':
        progress(1, 2, '本地编译多图层关键帧并执行构图/遮挡/节奏九项审片')
        def preflight(shots):
            teach_bridge.run(studio_dir,op='preview',files=sess['files'],chains=sess['chains'],
                shots=shots,objects20=params['objects20'],font=lm.font_info()['path'],limit=300)
            return json.loads((studio_dir / 'preview.json').read_text('utf8'))
        prev=preflight(norm_shots)
        if params.get('brief284') is not None:
            import narrative284
            retry=narrative284.repair(book.read(studio_dir/'index.json'),params['auto_story'],
                                      prev,params['brief284'],sess['intent26'])
            if retry:
                progress(1,2,'原任务内换用同一内容的备用画面，重新核对全片')
                prev=preflight([{'focus':'compose',**s} for s in retry['shots']])
                params=dict(params,auto_story=retry,shots=retry['shots'])
        payload = {
            'lane': '18',
            'observe_job': obs_root.name,
            'project': p.key,
            **prev,
            'status':'m18_preview_ready',
            'auto_story':params.get('auto_story'),
            'objects20':params['objects20'],
            'next': (
                '核对预览图与 aesthetic_audit。若无遮挡/节奏问题，第3步调用 frame_flash(action="m18_perform", '
                'job=本次预览job, approved=true, 自动编导时省略shots，手动则传原分镜, music_path=可选配乐) 完成唯一正式成片与 1.3.11 多图层工程导出。'
            ),
        }
        payload['review206']=[dict(shot=c['shot'],risks=c['decision20']['risks']) for c in prev.get('compiled_shots',[]) if (c.get('decision20') or {}).get('needs_review')]
        source=book.read(studio_dir/'index.json')
        suspect=source.get('orientation223',[])
        for row in prev.get('compiled_shots',[]):
            if row['take'] in suspect:
                payload['review206'].append(dict(shot=row['shot'],risks=['旋转标记与同批素材相反，核对正立方向，倒置不得交付']))
            if (row.get('layout19') or {}).get('steady223'):
                row['layout19']['steady223'].pop('shifts',None)
        for finding in prev.get('aesthetic_audit',{}).get('visual218',{}).get('pending',[]):
            payload['review206'].append(dict(shot=finding['shot'],risks=[f"视觉复核 {finding['code']} 第{finding['output_frame']}帧"]))
        if payload['review206']:
            payload['next']='先核对 review206 的原声、可见信息和风险。未确认不得批准交付。'+payload['next']
        if params.get('auto_story',{}):
            import ensemble212
            payload['screen_review212']=ensemble212.reconcile(params['auto_story'].get('screen_review212',[]),prev['compiled_shots'])
            payload['auto_story']=dict(payload['auto_story'],screen_review212=payload['screen_review212'])
            if (sess.get('intent26') or {}).get('editorial28'):
                import editorial28
                report=editorial28.live_report(source,params['auto_story']['shots'],payload['screen_review212'])
                payload['auto_story']['review28']=report
                payload['review28']=editorial28.summary(report)
                if report['check']:payload['next']='先看 review28.focus，仅复核对应镜头与上下文。'+payload['next']
            if payload['screen_review212']:
                payload['next']='核对录屏变化前后、字幕与隐私。候选不能证明操作成功。'+payload['next']
        if (payload.get('auto_story') or {}).get('narrative284'):
            import narrative284
            payload['review284']=narrative284.review(payload['auto_story'],payload)
            payload['next']=payload['review284']['next']+payload['next']
        if payload.get('review284',{}).get('missing'):
            payload['next']=payload['review284']['next']
        elif not prev.get('aesthetic_audit',{}).get('passed'):
            payload['next']='审片未通过，请根据 issues 修改分镜并重新调用 m18_preview。'
        images=[(studio_dir / 'preview.jpg').read_bytes()]
        if prev.get('aesthetic_audit',{}).get('visual218',{}).get('proof'):
            images.append((studio_dir / 'visual218.jpg').read_bytes())
            payload['next']+=' 请查看第二张图，Before 和 After 为相同帧返修前后，Review 为待核对画面。'
        return payload,images

    # m18_perform: Single final master render + 1.3.11 Visual Hyperframes project
    progress(1, 3, '正式合成 1080x1920 多图层成片与独立分层工程')
    teach_bridge.run(
        studio_dir,
        op='perform',
        approval=params['approval'],
        files=sess['files'],
        chains=sess['chains'],
        shots=norm_shots,
        objects20=params['objects20'],
        music=params.get('music_path'),
        font=lm.font_info()['path'],
        limit=300,
        observe_started=sess.get('observe_started', time.time()),
        preview_rounds=_completed_previews(obs_root),
    )
    rep = json.loads((studio_dir / 'report.json').read_text('utf8'))
    dest_mp4 = root / '口播精剪.mp4'
    shutil.copy2(rep['file'], dest_mp4)
    book.seal(dest_mp4)

    pub = library18.publish(env.PROJECTS, studio_dir, rep['events'], save=params.get('remember', True))
    # Also register under Projects/Visual/<job> so frame_flash(action='editor', job=...) opens it directly!
    vis_job_dir = env.PROJECTS / 'Visual' / root.name
    if (studio_dir / 'visual' / 'seed.json').is_file():
        if vis_job_dir.exists():
            shutil.rmtree(vis_job_dir)
        shutil.copytree(studio_dir / 'visual', vis_job_dir)

    payload = {
        'lane': '15',  # Compatible with wait() sealed MP4 delivery & frame_flash(action="editor")!
        'm18_mode': True,
        'status': 'review',
        'observe_job': obs_root.name,
        'project': p.key,
        'file': str(dest_mp4),
        'editor': str(vis_job_dir if vis_job_dir.exists() else pub.get('editor', '')),
        'decision_record': rep.get('decision_record'),
        'usage21':rep.get('usage21'),
        'trace21':rep.get('trace21',[]),
        'duration': rep['duration'],
        'frames': rep['frames'],
        'aesthetic_audit': rep.get('aesthetic_audit'),
        'techniques_saved': pub.get('techniques_saved', False),
        'worker_seconds': round(time.monotonic() - t0, 3),
        'next': '唯一正式成片与 1.3.11 多图层独立可编辑工程已就绪。可用 frame_flash(action="editor", job=本job, show=true) 继续在可视化编辑器调整任意图层。',
    }
    warnings=rep.get('aesthetic_audit',{}).get('visual218',{}).get('encoded',{}).get('warnings',[])
    if warnings:payload['next']='成片视觉复审有待确认项，请先核对 visual218.encoded.warnings。'+payload['next']
    return payload, [(studio_dir / 'check.jpg').read_bytes()]
