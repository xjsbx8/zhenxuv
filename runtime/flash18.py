"""M18 Doubao Work Weak-Model Adapter (DeepSeek V4.1 Flash / Kimi 3.2 Flash).

Keeps full creative freedom within 3-5 main MCP calls via `frame_flash`:
1. `m18_observe`: Indexes speakers + reference tutorial, pre-computes scene18 objects/hands/gaze/safe-zones,
   reverse-engineers tutorial techniques, and pre-filters executable_actions (with async `wait` safety).
2. `m18_preview`: Compiles semantic `actions` + `keyword` locally (zero pixel/keyframe math for Flash model!),
   renders keyframe storyboard `preview.jpg`, and returns 4-way aesthetic/occlusion check.
3. `m18_perform`: Renders the single final 1080x1920 master MP4 + true 10-layer 1.0.8 editable Visual Project.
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


def validate_request(env, a: dict, base: Path) -> tuple[dict, list]:
    op = a['action']
    skill = Path(a['skill_path'])
    if not skill.is_absolute() or str(skill).startswith('\\\\') or not skill.is_file():
        raise ValueError('需要本机有效 Skill 文件')

    if op == 'm18_observe':
        speakers = a.get('speakers') or []
        if not 1 <= len(speakers) <= 24:
            raise ValueError('m18_observe 需提供 1-24 条口播实拍 speakers')
        if not a.get('reference'):
            raise ValueError('m18_observe 需提供教学或示范参考片 reference 绝对路径')
        ref = env.media(a['reference'], {'.mp4', '.mov', '.mkv'})
        paths = [env.media(x) for x in speakers]
        if len({str(p) for p in [ref, *paths]}) != len(paths) + 1:
            raise ValueError('参考片与目标实拍素材不能重复')
        params = {
            'action': op,
            'speakers': [str(p) for p in paths],
            'reference': str(ref),
        }
        sig = [(str(p), p.stat().st_size, p.stat().st_mtime_ns) for p in [ref, *paths]]
        return params, sig

    parent = base / _clean_job(a.get('job', ''))
    prior = book.read(parent / 'result.json')
    if not prior or prior.get('lane') != '18':
        raise ValueError('请传入 m18_observe 或 m18_preview 返回的 M18 job')
    shots = a.get('shots')
    if isinstance(shots, str):
        shots = json.loads(shots)
    if not isinstance(shots, list) or not shots:
        raise ValueError('需提交 shots 分镜创作数组')

    if op == 'm18_preview':
        return {
            'action': op,
            'parent_job': prior.get('observe_job', parent.name),
            'shots': shots,
        }, [mc.sha256(parent / 'result.json')]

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
            'music_path': music,
            'remember': bool(a.get('remember', True)),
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
        receipt = access.manage(p, {'action': 'upload', 'skill_path': params['skill_path'], 'query': '前后对比 视觉冲击 情绪 画面感'})
        cites = [x['id'] for x in receipt['excerpts'][:2]]
        access.manage(p, {
            'action': 'activate',
            'upload_id': receipt['upload_id'],
            'citations': cites,
            'opening': 'preserve',
            'rationale': '依据真实实拍素材与参考片技法进行多图层因果创作，不虚构商品效果。',
        })
        files = {k: str(lm.verified(m)) for k, m in p.pool.items()}
        chains = {k: mc.filter_for(p.pool[k]['color']) for k in files}
        studio_dir = root / 'studio'
        studio_dir.mkdir(exist_ok=True)
        progress(1, 3, '运行两级多对象场景理解与教学参考片逆向拆解')
        teach_bridge.run(studio_dir, op='observe', reference=params['reference'], files=files, chains=chains)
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
                'moments': v['creative_moments'],
            }

        # Keep visual payload <= 10 sheets so Flash models process fast without context overflow
        imgs = sorted((studio_dir / 'teacher').glob('lessons*.jpg'))[:2] + [studio_dir / f'{k}.jpg' for k in list(files.keys())[:8]]
        meta = {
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
            'takes': compact_takes,
            'seconds': round(time.monotonic() - t0, 3),
            'next': (
                'M18.3 支持按语义编导。观察后可为每镜填写 intent (introduce/product/demonstrate/explain/contrast/result/reaction/pause)、anchor (逐字对应字幕的短词)、keyword (可选)。不传动作和图层时由全片策略判断是否强调。'
                '第2步调用 frame_flash(action="m18_preview", job=本job, shots=[...])。'
                '每镜填 {take, first, last, demo, reason, seen, why, captions, actions, keyword, sub_keyword}，无需手算像素坐标和关键帧！'
                '优先从各句 moments.executable_actions 中组合动作；长句字幕用 | 分页。'
            ),
        }
        return payload, [x.read_bytes() for x in imgs if x.is_file()]

    obs_root = root.parent / params['parent_job']
    sess = book.read(obs_root / 'm18_session.json')
    if not sess:
        raise ValueError('找不到 m18_observe 会话记录，请重新扫描')
    studio_dir = Path(sess['studio_dir'])
    p = env.bind_project(sess['project'])

    # Normalize shots so Flash models never need to specify focus='compose'
    norm_shots = []
    for s in params['shots']:
        row = dict(s)
        row.setdefault('focus', 'compose')
        norm_shots.append(row)

    if op == 'm18_preview':
        progress(1, 2, '本地编译多图层关键帧并执行构图/遮挡/节奏四维自检')
        teach_bridge.run(
            studio_dir,
            op='preview',
            files=sess['files'],
            chains=sess['chains'],
            shots=norm_shots,
            font=lm.font_info()['path'],
            limit=300,
        )
        prev = json.loads((studio_dir / 'preview.json').read_text('utf8'))
        payload = {
            'lane': '18',
            'status': 'm18_preview_ready',
            'observe_job': obs_root.name,
            'project': p.key,
            **prev,
            'next': (
                '核对预览图与 aesthetic_audit。若无遮挡/节奏问题，第3步调用 frame_flash(action="m18_perform", '
                'job=本job, approved=true, shots=[...], music_path=可选配乐) 完成唯一正式成片与 1.0.8 多图层工程导出。'
            ),
        }
        return payload, [(studio_dir / 'preview.jpg').read_bytes()]

    # m18_perform: Single final master render + 1.0.8 Visual Hyperframes project
    progress(1, 3, '正式合成 1080x1920 多图层成片与独立分层工程')
    teach_bridge.run(
        studio_dir,
        op='perform',
        files=sess['files'],
        chains=sess['chains'],
        shots=norm_shots,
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
        'duration': rep['duration'],
        'frames': rep['frames'],
        'aesthetic_audit': rep.get('aesthetic_audit'),
        'techniques_saved': pub.get('techniques_saved', False),
        'worker_seconds': round(time.monotonic() - t0, 3),
        'next': '唯一正式成片与 1.0.8 多图层独立可编辑工程已就绪。可用 frame_flash(action="editor", job=本job, show=true) 继续在可视化编辑器调整任意图层。',
    }
    return payload, [(studio_dir / 'check.jpg').read_bytes()]
