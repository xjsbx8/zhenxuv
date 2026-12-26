"""M18.1 + M18.2 Creative Studio Orchestrator:
Observe (Scene Graph + Meta-Tutorial Reverse + Technique Match)
  -> Preview (Local Keyframes + 4-Way Aesthetic/Occlusion Audit, zero full render)
  -> Perform (Single Master Render + True 10-Layer Editable 1.0.8 Visual Project + Decision Record).
"""
from __future__ import annotations
from pathlib import Path
import hashlib
import json
import math
import secrets
import subprocess as sp
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
ASR_CACHE = ROOT / 'MediaIntelligence' / 'asr18'


def _cached_listen(path: str, out_dir: Path) -> list[list]:
    """Content-addressed Faster-Whisper ASR cache using 16kHz FFmpeg PCM decode."""
    import numpy as np
    from auto_asr import _get_model
    p = Path(path)
    ASR_CACHE.mkdir(parents=True, exist_ok=True)
    sig = hashlib.sha256(f'asr18-v3:{p.resolve()}:{p.stat().st_size}:{p.stat().st_mtime_ns}'.encode()).hexdigest()[:24]
    cf = ASR_CACHE / f'{sig}.json'
    wf = cf.with_suffix('.words.json')
    if cf.is_file() and wf.is_file():
        try:
            units = json.loads(cf.read_text('utf8'))
            (out_dir / 'speech.json').write_text(json.dumps(units, ensure_ascii=False), 'utf8')
            (out_dir / 'words.json').write_bytes(wf.read_bytes())
            return units
        except Exception:
            pass
    raw = sp.check_output(
        ['ffmpeg', '-v', 'error', '-nostdin', '-threads', '2', '-i', str(p), '-vn', '-ac', '1', '-ar', '16000', '-f', 'f32le', '-'],
        creationflags=getattr(sp, 'CREATE_NO_WINDOW', 0),
    )
    pcm = np.frombuffer(raw, dtype=np.float32).copy()
    segs, _ = _get_model('small').transcribe(
        pcm,
        language='zh',
        beam_size=2,
        word_timestamps=True,
        condition_on_previous_text=False,
        initial_prompt='以下是简体中文短视频口播逐字稿。',
    )
    segs = [seg for seg in segs if seg.text.strip()]
    words = [[[round(w.start,3),round(w.end,3),w.word,round(w.probability,3)] for w in (seg.words or [])] for seg in segs]
    (out_dir/'words.json').write_text(json.dumps(words,ensure_ascii=False),'utf8')
    units = [[round(float(s.start), 2), round(float(s.end), 2), s.text.strip()] for s in segs if s.text.strip()]
    (out_dir / 'speech.json').write_text(json.dumps(units, ensure_ascii=False), 'utf8')
    try:
        wf.write_bytes((out_dir/'words.json').read_bytes())
        cf.write_text(json.dumps(units, ensure_ascii=False), 'utf8')
    except Exception:
        pass
    return units


def command(p, a):
    import director_access as access
    import live_media as lm
    import media_color as mc
    import teach_bridge
    import tutorial

    start = time.time()
    act = a['action']
    if act == 'observe':
        p._studio = None
        auth = access.require(p)
        ids = a.get('footage', [])
        if not 1 <= len(ids) <= 24 or not set(ids) <= p.pool.keys() or a.get('choices') or a.get('lessons'):
            raise ValueError('只提供参考片与工程内口播编号')
        ref = lm.media(a['reference'], {'.mp4', '.mov', '.mkv'})
        files = {k: str(lm.verified(p.pool[k])) for k in ids}
        hashes = {str(f): mc.sha256(Path(f)) for f in [ref, *files.values()]}
        if len(set(hashes.values())) != len(ids) + 1:
            raise ValueError('素材重复')
        chains = {k: mc.filter_for(p.pool[k]['color']) for k in files}
        token = secrets.token_hex(10)
        out = p.folder / 'Studio' / token
        out.mkdir(parents=True)
        teach_bridge.run(out, op='observe', reference=str(ref), files=files, chains=chains)
        index = out / 'index.json'
        hashes[str(index)] = mc.sha256(index)
        p._studio = dict(
            director_session=auth['session'],
            hashes=hashes,
            files=files,
            chains=chains,
            out=out,
            token=token,
            start=start,
            preview_count=0,
        )
        data = json.loads(index.read_text('utf8'))
        images = sorted((out / 'teacher').glob('lessons*.jpg')) + [out / (k + '.jpg') for k in files]
        import library18
        corpus = ''.join(x[2] for v in data['takes'].values() for x in v['lines'])
        patterns = library18.recall(p.folder.parent, corpus, limit=6)
        # Compact payload for Host / Flash models: omit heavy raw trajectory arrays already saved in index.json
        compact_takes = {}
        for k, v in data['takes'].items():
            compact_takes[k] = {
                'lines': v['lines'],
                'duration': v['duration'],
                'scene_summary': v.get('scene_summary', {}),
                'creative_moments': v.get('creative_moments', []),
            }
        return tutorial.message(
            dict(
                measured=data['measured'],
                teacher=data['teacher'],
                examples=data['examples'],
                takes=compact_takes,
                patterns=patterns,
                action_catalog_note='可组合动作(actions数组)：person_isolate, person_outline, person_freeze, person_advance, bg_pullback, parallax_drift, space_expand, local_dof, object_extract, object_showcase, hand_follow_pop, multi_object_array, behind_giant_type, along_object_type, occluded_interleave, token_emphasis, action_follow, gaze_lead, detail_focus, emotion_push_pull, action_match_cut, occlusion_wipe, gesture_wipe, object_relay, sudden_freeze, rhythm_break, contrast_drop, reaction_hold, before_after_split, multi_view_grid, evidence_magnify。',
                layer_format='可直接用 focus="compose" + actions=[...] + keyword/sub_keyword 由本地引擎根据瑞士网格和手势实物轨迹自动编译图层；也可传 layers_json 自定义精细关键帧。',
                token=token,
                seconds=round(time.time() - start, 3),
                next='M18 创作流程：1) 结合讲解、示范图及 measured(已自动剥离讲师画中画/后期标注/暂停重播)理解创作目的；2) 依据各条素材 creative_moments 中的实测对象、手势、微表情与 executable_actions 自由组合剪辑动作（无实物证据时不强加商品特效）；3) 先调用 action="preview" 生成局部关键帧预览并核查构图/遮挡/节奏；4) 确认或微调后调用一次 action="perform" 输出最终成片与 1.0.8 多图层可编辑工程。',
            ),
            [x.read_bytes() for x in images],
        )

    st = getattr(p, '_studio', None)
    if not st or st['token'] != a.get('token'):
        raise ValueError('需在本次会话先 observe 并传入同会话 token')
    access.require(p, st)
    for path, h in st['hashes'].items():
        if mc.sha256(Path(path)) != h:
            raise ValueError('证据或素材已变化')
    out = st['out']

    if act == 'preview':
        st['preview_count'] = st.get('preview_count', 0) + 1
        teach_bridge.run(
            out,
            op='preview',
            files=st['files'],
            chains=st['chains'],
            shots=a['shots'],
            font=lm.font_info()['path'],
            limit=access.active_profile(p)['profile'].get('max_seconds', 14400),
        )
        prev_data = json.loads((out / 'preview.json').read_text('utf8'))
        return tutorial.message(
            dict(
                prev_data,
                token=st['token'],
                preview_round=st['preview_count'],
                seconds=round(time.time() - start, 3),
                elapsed=round(time.time() - st['start'], 3),
                next='请检查 preview.jpg 关键帧构图与 aesthetic_audit（人脸遮挡、字幕避让、节奏疏密、因果降级提示）。修正后使用同一 token 与 approved=true 调用 perform 进行唯一正式成片渲染。',
            ),
            [(out / 'preview.jpg').read_bytes()],
        )

    if not a.get('approved'):
        raise ValueError('正式渲染 perform 需先核对并传 approved=true')
    music = str(lm.media(a['music_path'], {'.mp3', '.wav', '.m4a'})) if a.get('music_path') else None
    teach_bridge.run(
        out,
        op='perform',
        files=st['files'],
        chains=st['chains'],
        shots=a['shots'],
        music=music,
        font=lm.font_info()['path'],
        limit=access.active_profile(p)['profile'].get('max_seconds', 14400),
        observe_started=st['start'],
        preview_rounds=st.get('preview_count', 0),
    )
    p._studio = None
    result = json.loads((out / 'report.json').read_text('utf8'))
    import library18
    result.update(library18.publish(p.folder.parent, out, result['events'], a.get('remember') is True))
    return tutorial.message(
        dict(result, seconds=round(time.time() - start, 3), elapsed=round(time.time() - st['start'], 3)),
        [(out / 'check.jpg').read_bytes()],
    )


def _cached_ref_strips(ref_path: str, teacher_dir: Path, lines: list[list]) -> list[dict]:
    """Cache reference contact sheets (ref*.jpg, lessons*.jpg, examples.json) by reference SHA/mtime."""
    import shutil
    from teach import board, strips
    p = Path(ref_path)
    ref_cache = ROOT / 'MediaIntelligence' / 'refboard18'
    ref_cache.mkdir(parents=True, exist_ok=True)
    sig = hashlib.sha256(f'refboard18-v1:{p.resolve()}:{p.stat().st_size}:{p.stat().st_mtime_ns}:{len(lines)}'.encode()).hexdigest()[:24]
    cdir = ref_cache / sig
    if (cdir / 'examples.json').is_file() and any(cdir.glob('lessons*.jpg')):
        for f in cdir.glob('*'):
            if f.is_file():
                shutil.copy2(f, teacher_dir / f.name)
        return json.loads((cdir / 'examples.json').read_text('utf8'))
    examples = strips(teacher_dir, board(ref_path, teacher_dir, 'ref', 0.6), lines)
    cdir.mkdir(parents=True, exist_ok=True)
    for f in list(teacher_dir.glob('ref*.jpg')) + list(teacher_dir.glob('lessons*.jpg')) + [teacher_dir / 'examples.json']:
        if f.is_file():
            shutil.copy2(f, cdir / f.name)
    return examples


def observe(cfg: dict, out: Path) -> dict:
    from teach import board
    import actions18
    import library18
    import scene18
    import study18

    teacher = out / 'teacher'
    teacher.mkdir(exist_ok=True)
    t0 = time.time()
    lines = _cached_listen(cfg['reference'], teacher)
    t1 = time.time()
    examples = _cached_ref_strips(cfg['reference'], teacher, lines)
    measured = study18.learn(teacher, lines, examples, cfg['reference'])
    t2 = time.time()

    from concurrent.futures import ThreadPoolExecutor
    all_cards = library18.ensure_seeded(ROOT / 'Projects')
    takes = {}
    scenes_full = {}
    chains = cfg.get('chains') or {}

    # Step 1: Transcribe takes sequentially (shared CTranslate2 Whisper instance is thread-optimized internally)
    take_pre = {}
    for key, f in cfg['files'].items():
        d = out / key
        d.mkdir(exist_ok=True)
        tags = json.loads(sp.check_output(['ffprobe', '-v', 'error', '-show_format', '-of', 'json', f]))['format']
        if any('aigc' in k.lower() for k in tags.get('tags', {})):
            raise ValueError('排除含生成标记的素材')
        duration = float(tags['duration'])
        if duration > 180:
            raise ValueError('单条限三分钟')
        transcript = _cached_listen(f, d)
        take_pre[key] = (f, d, duration, transcript)

    # Step 2: Parallelize contact-sheet board + single-pass two-tier scene18 across CPU workers!
    def _analyze_one(item):
        key, (f, d, duration, transcript) = item
        step = max(0.45, round(duration / 30, 3))
        board(f, d, 'src', step)
        (out / (key + '.jpg')).write_bytes((d / 'src0.jpg').read_bytes())
        sc = scene18.analyze_take(key, f, transcript, duration, chain=chains.get(key, ''))
        return key, step, duration, transcript, sc

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(_analyze_one, list(take_pre.items())))

    for key, step, duration, transcript, sc in results:
        scenes_full[key] = sc

        # Enrich creative moments with executable_actions & matched techniques for Weak-Model readiness
        compact_moments = []
        for m in sc.get('creative_moments', []):
            exec_acts = actions18.filter_executable_actions(m, sc)
            top_cards = library18.recall(ROOT / 'Projects', m['text'], limit=2)
            evals = [library18.evaluate_applicability(c, m, sc) for c in top_cards]
            compact_moments.append({
                'sentence_index': m['sentence_index'],
                'span': m['span'],
                'text': m['text'],
                'triggers': m['triggers'],
                'expression': m['expression'],
                'has_hand_motion': m['has_hand_motion'],
                'active_gestures': m['active_gestures'],
                'has_verified_object': m['has_verified_object'],
                'active_objects': m['active_objects'],
                'safe_behind_mode': m['safe_zones']['behind_head_band']['mode'],
                'callout_slot': m['safe_zones']['best_callout_slot']['name'],
                'executable_actions': exec_acts,
                'technique_matches': evals,
            })

        takes[key] = {
            'lines': transcript,
            'words': json.loads((out/key/'words.json').read_text('utf8')),
            'step': step,
            'duration': duration,
            'scene_summary': {
                'shot_scale': sc['person']['shot_scale'],
                'shot_scale_label': sc['person']['shot_scale_label'],
                'matte_coverage': sc['person']['matte_coverage'],
                'gaze_zone': sc['person']['gaze']['zone'],
                'dominant_expression': sc['person']['dominant_expression'],
                'hands': sc['person']['hands_summary'],
                'objects_count': len(sc['objects']),
                'objects': [
                    {
                        'track_id': o['track_id'],
                        'category': o['category'],
                        'box': o['best_box'],
                        'lifecycle': o['lifecycle'],
                        'ocr_labels': o.get('ocr_labels', []),
                    }
                    for o in sc['objects']
                ],
                'lighting': sc['environment']['lighting'],
                'palette': sc['environment']['editorial_palette_name'],
            },
            'creative_moments': compact_moments,
        }

    (out / 'scenes18.json').write_text(json.dumps(scenes_full, ensure_ascii=False), 'utf8')
    return dict(
        measured=measured,
        teacher=lines,
        examples=examples,
        takes=takes,
        model_audit=scene18.MODEL_AUDIT,
        technique_count=len(all_cards),
        asr=round(t1 - t0, 3),
        alignment_and_reverse=round(t2 - t1, 3),
        sources_and_scene=round(time.time() - t2, 3),
    )


def decisions(data: dict, shots: list[dict], scenes_by_take: dict | None = None) -> list[dict]:
    import difflib
    import actions18
    from teach import simplified

    scenes_by_take = scenes_by_take or {}
    events = []
    seen = set()
    # Auto-upgrade to compose mode if any shot uses M18 composable `actions` or `layers_json`
    use_compose = any(y.get('focus') == 'compose' or y.get('actions') or y.get('layers_json') for y in shots)

    for x in shots:
        x = dict(x)
        if use_compose and x.get('focus') in (None, 'still'):
            x['focus'] = 'compose'
        src = data['takes'][x['take']]
        a, b = int(x['first']), int(x['last'])
        if not 0 <= a <= b < len(src['lines']) or len(x['captions']) != b - a + 1:
            raise ValueError(f"核对选句编号及字幕数量: {x['take']} [{a}..{b}]")
        if not 0 <= int(x['demo']) < len(data['examples']) or not 0 <= int(x['reason']) < len(data['teacher']):
            raise ValueError('需依据本轮教学示范与讲解编号')
        if len(x['why'].strip()) < 10 or len(x['seen'].strip()) < 5:
            raise ValueError('请完整说明参考片示范观察 (seen) 与迁移创作依据 (why)')
        if use_compose and x['focus'] != 'compose':
            raise ValueError('请统一使用 focus="compose"，自然原景镜头可传空 actions/layers')
        if x['focus'] not in ('still', 'action', 'isolate', 'compose') or x.get('cue', 'none') not in ('none', 'tap', 'air'):
            raise ValueError('未知剪辑模式或音效标记')
        if len(x.get('word', '')) > 10:
            raise ValueError('短标题限十字以内')

        lines = []
        phrase = []
        for i, label_txt in enumerate(x['captions'], a):
            key = (x['take'], i)
            if key in seen:
                raise ValueError(f'重复使用同一句口播: {key}')
            seen.add(key)
            lo, hi, raw = src['lines'][i]
            max_len = 42 if x['focus'] == 'compose' else 18
            if not 1 <= len(label_txt) <= max_len or '\n' in label_txt or difflib.SequenceMatcher(None, simplified(raw), simplified(label_txt)).ratio() < 0.28:
                raise ValueError('需核对字幕与原声一致性: ' + raw)
            pages = [p.strip() for p in label_txt.split('|')] if x['focus'] == 'compose' else [label_txt]
            if any(not page or len(page) > 18 for page in pages):
                raise ValueError('单页字幕不超过 18 字，长句请用 | 分页: ' + label_txt)
            if x['focus']=='compose' and src.get('words'):
                from pulse18 import align
                pages_t, letters = align(pages,src['words'][i],float(lo),float(hi))
                lines.extend(pages_t)
                phrase.extend(letters)
                continue
            at = float(lo)
            total_chars = max(1, sum(map(len, pages)))
            for page in pages:
                until = at + (float(hi) - float(lo)) * len(page) / total_chars
                lines.append([round(at, 4), round(until, 4), page])
                at = until

        e = dict(
            x,
            lines=lines,
            _phrase=phrase,
            lesson=data['teacher'][int(x['reason'])],
            sample=data['examples'][int(x['demo'])],
        )
        if x['focus'] == 'compose':
            compiled_layers, degraded_notes, sound_cues = actions18.compile_shot_actions(
                e, scenes_by_take.get(x['take']), scenes_by_take
            )
            e['layers'] = compiled_layers
            e['layers_json'] = json.dumps(compiled_layers, ensure_ascii=False)
            e['degraded_notes'] = degraded_notes
            e['sound_cues'] = sound_cues
        else:
            if x['focus'] != 'isolate':
                e['edge'] = False
            if x['focus'] == 'still':
                e['cue'] = 'none'

        if a and difflib.SequenceMatcher(None, src['lines'][a - 1][2], src['lines'][a][2]).ratio() > 0.72:
            e['restart'] = True
        events.append(e)

    if not events:
        raise ValueError('无可用镜头')
    return events


def mix(cfg: dict, events: list[dict], out: Path) -> int:
    """Mix voice, causal action SFX, and acoustic-void stepped BGM into separate stems + master mix."""
    import numpy as np

    def decode(path):
        return np.frombuffer(
            sp.check_output(['ffmpeg', '-v', 'error', '-i', str(path), '-vn', '-ar', '48000', '-ac', '1', '-f', 'f32le', '-']),
            np.float32,
        )

    audio = {}
    parts = []
    pos = 0
    for idx, e in enumerate(events):
        k = e['take']
        if k not in audio:
            audio[k] = decode(cfg['files'][k])
        raw = audio[k]
        n = len(raw) // 1600
        power = np.mean(np.abs(raw[:n * 1600].reshape(-1, 1600)), axis=1)

        def bound(t, head):
            at = max(0, min(n - 1, round(t * 30)))
            lo = max(0, at - 6 if head else at)
            hi = min(n, at + 1 if head else at + 6)
            return min(range(lo, hi), key=lambda i: power[i] + abs(i - at + (3 if head else -3)) * 0.00013)

        a = bound(e['lines'][0][0], True)
        b = bound(e['lines'][-1][1], False) + 1
        # ASR may put the boundary in the previous syllable, just ahead of a quiet run.
        first = round(30*e['lines'][0][0])
        last = round(30*e['lines'][-1][1])
        floor = float(np.clip(np.percentile(power,10)*2.4,0.00145,0.003))
        if e['first'] > 0 and power[a] > floor:
            for gap in range(first,min(first+8,b-10)):
                if power[gap:gap+4].max() < floor:
                    a = gap+1
                    break
        # Keep a final voiced syllable through the first sustained quiet interval.
        if n-last < 90 and last < n and np.max(power[max(0,last-2):last+2]) > floor:
            for gap in range(last,min(last+16,n-3)):
                if power[gap:gap+4].max() < floor:
                    b=max(b,min(n,gap+4))
                    break
        if first == 0 and b-a > 24:
            speech = np.flatnonzero(power[:min(24,b)] > max(0.0035,floor*2.25))
            if len(speech) and speech[0] > 7 and np.mean(power[:speech[0]]) < floor*1.3:
                a=int(speech[0])-4
        if e.get('restart'):
            stop = min(n - 2, round((e['lines'][0][1] - 0.9) * 30))
            hits = [i for i in range(a + 15, stop) if power[i:i + 3].mean() > 0.003 and power[i - 9:i].mean() < 0.0025]
            if hits:
                a = hits[-1] - 3
        on = np.flatnonzero(power[a:b] > 0.003)
        if len(on) and on[0] > 9:
            proposed = a + min(int(on[0]) - 5, 35)
            # First syllables can be whispered several dB below the next vowel.
            # Refuse to skip sustained low-level speech above the take's noise.
            if e.get('_phrase') and e['first']==0:
                noise=max(.0001,float(np.percentile(power,8)))
                soft=np.flatnonzero(np.convolve((power[a:proposed]>noise*1.72).astype(float),np.ones(4),'valid')>=3)
                if soft.size: proposed=min(proposed,max(a,a+int(soft[0])-2))
            a=proposed
        if e.get('_phrase') and idx+1<len(events) and events[idx+1]['take']!=k:
            # Prefer a short silent tail to leaking the following take into the cut.
            if last < b and b-a>20:
                quiet=np.flatnonzero(power[max(a,last-3):b]<floor*.63)
                if len(quiet)>=4:b=min(b,max(a,last-3)+int(quiet[3])+1)
        prev = events[idx - 1] if idx else None
        nxt = events[idx + 1] if idx + 1 < len(events) else None
        linked = lambda x, y: x and y and x['take'] == y['take'] and x['last'] + 1 == y['first'] and abs(x['lines'][-1][1] - y['lines'][0][0]) < 0.22
        if linked(prev, e):
            a = prev['end']
        if linked(e, nxt):
            b = min(n, round(15 * (e['lines'][-1][1] + nxt['lines'][0][0])))
        # Hold a final natural response, but never pull a new utterance into the edit.
        if idx==len(events)-1 and e.get('intent')=='reaction':
            for j in range(b,min(n,b+9)):
                if power[j]>max(.003,floor*2):break
                b=j+1
        if b - a < 6:
            raise ValueError('语句过短')
        e.update(start=a, end=b, at=pos)
        w = raw[a * 1600:b * 1600].copy()
        rms = float(np.sqrt((raw * raw).mean())) if (linked(prev, e) or linked(e, nxt)) else float(np.sqrt((w * w).mean()))
        w *= min(12.0, 0.095 / max(0.001, rms))
        if not linked(prev, e):
            w[:450] *= np.linspace(0, 1, 450, dtype=np.float32)
        if not linked(e, nxt):
            w[-600:] *= np.linspace(1, 0, 600, dtype=np.float32)
        parts.append(w)
        pos += b - a

    if pos / 30.0 > cfg['limit']:
        raise ValueError('超过 Skill 时长上限')

    if any(e.get('_phrase') for e in events):
        import pulse18
        from direct18 import direct
        cache_dir=out.parent if out.name=='_preview_audio' else out
        direct(events,cfg.get('scenes',{}),cfg['files'],cache_dir/'tracking187')
    voice_track = np.concatenate(parts).astype(np.float32)
    sfx_track = np.zeros_like(voice_track)
    bgm_track = np.zeros_like(voice_track)

    # A previous explicit mix must not leak stems into a new voice-only project.
    for stale in ('sfx.raw','bgm.raw'):
        (out/stale).unlink(missing_ok=True)
    # Synthesize subtle studio-grade causal SFX cues (air whoosh on pullback, soft tactile pop on object/punch)
    last_sfx_t = -10.0
    for e in events:
        cues = list(e.get('sound_cues') or [])
        if e.get('cue', 'none') != 'none':
            cues.append({'kind': e['cue'], 'offset': 0.0, 'gain': 1.0})
        for c in cues:
            kind = c['kind']
            if kind == 'bgm_duck_void':
                continue
            at_s = e['at'] / 30.0 + float(c.get('offset', 0.0))
            if at_s - last_sfx_t < 1.6 or (at_s < 0.05 and kind != 'air'):
                continue
            idx_sample = min(len(sfx_track) - 1, max(0, round(at_s * 48000)))
            u = np.arange(8400, dtype=np.float32) / 48000.0
            gain = float(c.get('gain', 0.8))
            if kind == 'tap':
                tone = np.sin(2 * np.pi * (690 * u - 460 * u * u)) * np.exp(-36 * u) * (0.058 * gain)
            else:
                noise = np.random.default_rng(47 + int(at_s * 10)).normal(size=len(u)).astype(np.float32)
                tone = np.convolve(noise, np.ones(18, dtype=np.float32) / 18.0, mode='same') * (np.sin(np.pi * np.clip(u / 0.175, 0, 1)) ** 2.6) * (0.052 * gain)
            avail = min(len(tone), len(sfx_track) - idx_sample)
            if avail > 0:
                sfx_track[idx_sample:idx_sample + avail] += tone[:avail]
                e['played'] = kind
                last_sfx_t = at_s

    # Stepped BGM (M18.2 Acoustic Negative Space: starts AFTER Shot 0 hook, ducks on rhythm_break)
    if cfg.get('music') and len(events) >= 2:
        bed = decode(cfg['music'])
        start_sample = events[1]['at'] * 1600
        end_sample = len(voice_track)
        if len(bed) > 48000 and end_sample > start_sample:
            track = bed.copy()
            fade = 24000
            while len(track) < end_sample - start_sample:
                mix_w = np.linspace(0, 1, fade, dtype=np.float32)
                track[-fade:] = track[-fade:] * (1 - mix_w) + bed[:fade] * mix_w
                track = np.concatenate((track, bed[fade:]))
            track = track[:end_sample - start_sample].astype(np.float32)
            u = np.arange(len(track), dtype=np.float32) / 48000.0
            env = np.minimum(1.0, np.minimum(u / 0.28, (len(track) / 48000.0 - u) / 0.55)) * 0.064
            # Apply mid-timeline rhythm_break ducks
            for e in events[1:]:
                for c in e.get('sound_cues', []):
                    if c.get('kind') == 'bgm_duck_void':
                        d0 = max(0, e['at'] * 1600 - start_sample)
                        d1 = min(len(env), d0 + round(float(c.get('duration', 1.5)) * 48000))
                        if d1 > d0:
                            env[d0:d1] *= 0.18
            if any('pulse' in e for e in events):
                env *= pulse18.bed_gain(events,len(env),start_sample)
            bgm_track[start_sample:end_sample] = track * env

    master = np.tanh((voice_track + sfx_track + bgm_track) * 1.22) * 0.94
    np.repeat(master, 2).astype('<f4').tofile(out / 'audio.raw')
    np.repeat(np.tanh(voice_track * 1.18) * 0.94, 2).astype('<f4').tofile(out / 'voice.raw')
    if float(np.abs(sfx_track).max()) > 1e-4:
        np.repeat(sfx_track, 2).astype('<f4').tofile(out / 'sfx.raw')
    if float(np.abs(bgm_track).max()) > 1e-4:
        np.repeat(bgm_track, 2).astype('<f4').tofile(out / 'bgm.raw')
    return pos


def smooth(x: float) -> float:
    x = min(1.0, max(0.0, float(x)))
    return x * x * (3.0 - 2.0 * x)


class Matte:
    def __init__(self):
        import numpy as np
        import onnxruntime as ort
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 3
        self.net = ort.InferenceSession(
            str(Path(__file__).resolve().parents[1] / 'models/rvm_mobilenetv3_fp32.onnx'),
            opts,
            providers=['CPUExecutionProvider'],
        )
        self.states = [np.zeros((1, 1, 1, 1), 'f')] * 4

    def __call__(self, im):
        import cv2 as cv
        import numpy as np
        x = cv.resize(im, (360, 640), interpolation=cv.INTER_AREA)
        inputs = dict(zip(('r1i', 'r2i', 'r3i', 'r4i'), self.states))
        _, a, *self.states = self.net.run(
            None,
            dict(inputs, src=x[:, :, ::-1].transpose(2, 0, 1)[None].astype('f') / 255.0, downsample_ratio=np.array([0.5], 'f')),
        )
        return cv.resize(a[0, 0], (1080, 1920), interpolation=cv.INTER_LINEAR)


def label(text, font, size, color, stroke=2):
    from PIL import Image, ImageDraw, ImageFont
    import numpy as np
    f = ImageFont.truetype(font, size)
    w = round(f.getlength(text)) + 36
    img = Image.new('RGBA', (w, 2 * size))
    draw = ImageDraw.Draw(img)
    draw.text((w // 2, size + 3), text, font=f, fill='#120c0990', anchor='mm', stroke_width=stroke + 2, stroke_fill='#120c0966')
    draw.text((w // 2, size), text, font=f, fill=color, anchor='mm', stroke_width=stroke, stroke_fill='#171210df')
    return np.array(img)[:, :, [2, 1, 0, 3]]


def paste(im, tile, cx, cy, gain=1):
    h, w = tile.shape[:2]
    x = int(cx - w / 2)
    y = int(cy - h / 2)
    dst = im[y:y + h, x:x + w]
    if dst.shape[:2] != (h, w):
        return
    k = tile[:, :, 3:].astype('f') * (gain / 255.0)
    dst[:] = dst * (1 - k) + tile[:, :, :3] * k


def scene(e, font):
    """Legacy 3-mode scene fallback (still / action / isolate) kept for backward compatibility."""
    import cv2 as cv
    import numpy as np
    n = e['end'] - e['start']
    focus = e['focus']
    mask = Matte() if focus == 'isolate' else None
    prev = None
    cx, cy = 0.5, 0.44
    labels = [label(x, font, min(61, round(918 / max(1, len(x)))), '#fffdf6', 3) for _, _, x in e['lines']]
    word = e.get('word', '')
    title = label(word, font, 90 if focus == 'isolate' else 55, '#ffe08c') if word else None
    e.update(matte_frames=0, tracked=0, outline_frames=0)

    def apply(im, i):
        nonlocal prev, cx, cy
        t = i / 30.0
        timeleft = (n - 1 - i) / 30.0
        if mask is not None and t < 1.85:
            a = mask(im)
            coverage = float(a.mean())
            gain = smooth(t / 0.18) * smooth(min(1.85 - t, timeleft) / 0.24) * smooth((coverage - 0.12) * 8) * smooth((0.99 - coverage) * 15)
            if gain > 0.001:
                bg = cv.resize(cv.GaussianBlur(cv.resize(im, (135, 240)), (15, 15), 4), (1080, 1920))
                bg = cv.addWeighted(bg, 0.51, np.full_like(im, (32, 27, 25)), 0.49, 0)
                if e.get('edge'):
                    edge = np.clip(cv.dilate(a, cv.getStructuringElement(cv.MORPH_ELLIPSE, (13, 13))) - a, 0, 1)
                    bg = cv.blendLinear(bg, np.full_like(im, (187, 234, 255)), 1 - edge, edge)
                    e['outline_frames'] += 1
                k = (1 - a) * gain
                im = cv.blendLinear(im, bg, 1 - k, k)
                e['matte_frames'] += 1
        if focus == 'action':
            g = cv.cvtColor(cv.resize(im, (216, 384)), cv.COLOR_BGR2GRAY)
            if prev is not None:
                diff = cv.absdiff(g, prev)
                if 1 < diff.mean() < 23:
                    yy, xx = np.where(diff[65:278, 12:204] > 23)
                    if len(xx) > 125:
                        cx = 0.9 * cx + 0.1 * (np.median(xx) + 12) / 216
                        cy = 0.9 * cy + 0.1 * (np.median(yy) + 65) / 384
                        e['tracked'] += 1
            prev = g
            z = 1 + 0.083 * smooth(t / 0.68) * smooth(timeleft / 0.58) * smooth(e['tracked'] / 6)
            im = cv.warpAffine(im, cv.getRotationMatrix2D((cx * 1080, cy * 1920), 0, z), (1080, 1920))
        if title is not None:
            opacity = smooth(t / 0.13) * smooth((min(n / 30, 2.05) - t) / 0.22)
            if opacity:
                if focus == 'isolate':
                    paste(im, title, 540, 1260, opacity)
                else:
                    paste(im, title, 140 + title.shape[1] // 2, 1224, opacity)
                    cv.line(im, (84, 1226), (84 + int(36 * opacity), 1226), (135, 221, 255), 5, cv.LINE_AA)
        now = (e['start'] + i) / 30.0
        for j, (a, b, _) in enumerate(e['lines']):
            if a - 0.04 <= now < b + 0.04:
                paste(im, labels[j], 540, 1420)
                break
        return im

    return apply


def _load_scenes(out: Path) -> dict:
    sf = Path(out) / 'scenes18.json'
    return json.loads(sf.read_text('utf8')) if sf.is_file() else {}


def preview(cfg: dict, out: Path) -> dict:
    """Render local keyframe storyboard preview (NO full video render!) + 4-way aesthetic/occlusion check."""
    import cv2 as cv
    import numpy as np
    import actions18
    import compose18
    from teach import read

    t0 = time.time()
    index_data = read(out / 'index.json')
    scenes_by_take = _load_scenes(out)
    cfg = dict(cfg, scenes=scenes_by_take)
    events = decisions(index_data, cfg['shots'], scenes_by_take)

    # Compute exact frame bounds via mix into a temp folder without keeping full audio
    tmp = out / '_preview_audio'
    tmp.mkdir(exist_ok=True)
    total_frames = mix(cfg, events, tmp)
    for f in tmp.glob('*.raw'):
        if f.name!='voice.raw':f.unlink(missing_ok=True)

    audit = actions18.audit_aesthetics(events, scenes_by_take)
    tiles = []
    preview_frames_meta = []

    for idx, e in enumerate(events):
        k = e.get('picture_take',e['take'])
        n = e['end'] - e['start']
        dur_s = n / 30.0
        # Pick 2 key creative sample instants per shot (action peak ~0.35 & mid-settle ~0.68)
        sample_rel = sorted({min(n - 1,max(1, round(n * p))) for p in (.15,.34,.68,.85)})
        if e.get('pulse',{}).get('window'):
            a,b=e['pulse']['window']
            sample_rel=sorted(set([sample_rel[0],sample_rel[-1],round((a+.18)*30),round((a+b)*15)]))
        sample_rel=sorted({max(0,min(n-1,j)) for j in sample_rel})
        draw_fn = compose18.scene(e, cfg['font'], cfg) if e['focus'] == 'compose' else scene(e, cfg['font'])
        sub_labels = [
            (round(a * 30) - e['start'], round(b * 30) - e['start'], label(txt, cfg['font'], min(60, 920 // max(1, len(txt))), '#fffdf9', 3))
            for a, b, txt in e['lines']
        ]
        chain = 'scale=1080:1920:flags=lanczos' + (',' + cfg['chains'][k] if cfg.get('chains', {}).get(k) else '')
        for fi in sample_rel:
            ts = (e.get('picture_start',e['start']) + fi) / 30.0
            raw = sp.check_output([
                'ffmpeg', '-v', 'error', '-nostdin', '-ss', f'{ts:.3f}', '-i', cfg['files'][k],
                '-frames:v', '1', '-vf', chain, '-pix_fmt', 'bgr24', '-f', 'rawvideo', '-',
            ])
            im = np.frombuffer(raw, np.uint8).reshape(1920, 1080, 3).copy()
            # Prime 1 earlier frame if optical flow follow is active so preview shows stabilized composition
            im_out = draw_fn(im, fi)
            for sa, sb, slbl in sub_labels:
                if sa <= fi < sb:
                    paste(im_out, slbl, 540, 1420)
                    break
            thumb = cv.resize(im_out, (270, 480), interpolation=cv.INTER_AREA)
            cv.rectangle(thumb, (0, 0), (270, 28), (16, 15, 22), -1)
            cv.putText(thumb, f'S{idx + 1:02d} {k} +{fi / 30:.2f}s', (8, 20), cv.FONT_HERSHEY_SIMPLEX, 0.52, (120, 238, 255), 1, cv.LINE_AA)
            tiles.append(thumb)
            preview_frames_meta.append({'shot': idx + 1, 'take': k, 'rel_s': round(fi / 30.0, 2), 'source_s': round(ts, 2)})

    cols = min(6, max(2, len(tiles)))
    while len(tiles) % cols:
        tiles.append(np.zeros_like(tiles[0]))
    grid = np.vstack([np.hstack(tiles[i:i + cols]) for i in range(0, len(tiles), cols)])
    (out / 'preview.jpg').write_bytes(cv.imencode('.jpg', grid, [int(cv.IMWRITE_JPEG_QUALITY), 91])[1])

    clean_events = [{k: v for k, v in e.items() if not str(k).startswith('_')} for e in events]
    payload = {
        'status': 'preview_ready',
        'estimated_duration_s': round(total_frames / 30.0, 2),
        'estimated_frames': total_frames,
        'aesthetic_audit': audit,
        'preview_keyframes': preview_frames_meta,
        'compiled_shots': [
            {
                'shot': i + 1,
                'take': e['take'],
                'actions': e.get('actions', []),
                'pulse': e.get('pulse', {}),
                'layers_count': len(e.get('layers', [])),
                'degraded_notes': e.get('degraded_notes', []),
            }
            for i, e in enumerate(clean_events)
        ],
        'preview_render_s': round(time.time() - t0, 3),
    }
    (out / 'preview.json').write_text(json.dumps(payload, ensure_ascii=False, indent=2), 'utf8')
    return payload


def perform(cfg: dict, out: Path) -> dict:
    import cv2 as cv
    import numpy as np
    import actions18
    import compose18
    import project18
    from teach import read

    t0 = time.time()
    index_data = read(out / 'index.json')
    scenes_by_take = _load_scenes(out)
    cfg = dict(cfg, scenes=scenes_by_take)
    events = decisions(index_data, cfg['shots'], scenes_by_take)
    total = mix(cfg, events, out)
    aesthetic_audit = actions18.audit_aesthetics(events, scenes_by_take)
    mixed = time.time()
    project = project18.Project(out, cfg['font']) if all(e['focus'] == 'compose' for e in events) else None
    dest = out / 'review.mp4'

    cmd = [
        'ffmpeg', '-v', 'error', '-nostdin', '-y',
        '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-s', '1080x1920', '-r', '30', '-i', 'pipe:0',
        '-f', 'f32le', '-ar', '48000', '-ac', '2', '-i', str(out / 'audio.raw'),
        '-c:v', 'libx264', '-threads', '6', '-preset', 'veryfast', '-crf', '16',
        '-vf', 'scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,setsar=1',
        '-colorspace', 'bt709', '-color_trc', 'bt709', '-color_primaries', 'bt709', '-color_range', 'tv',
        '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart', str(dest),
    ]
    with sp.Popen(cmd, stdin=sp.PIPE) as enc:
        for e in events:
            k = e.get('picture_take',e['take'])
            n = e['end'] - e['start']
            chain = 'fps=30,scale=1080:1920:flags=lanczos,' + cfg['chains'][k] + ',tpad=stop_mode=clone:stop_duration=0.1'
            dec = [
                'ffmpeg', '-v', 'error', '-nostdin', '-threads', '4',
                '-ss', str(e.get('picture_start',e['start']) / 30.0), '-i', cfg['files'][k], '-an',
                '-vf', chain, '-frames:v', str(n), '-pix_fmt', 'bgr24', '-f', 'rawvideo', '-',
            ]
            plane_holder = [None, None]

            def sink(bg_f, fg_bgra):
                plane_holder[0] = bg_f
                plane_holder[1] = fg_bgra

            draw = compose18.scene(e, cfg['font'], cfg, plane_sink=sink if project else None) if e['focus'] == 'compose' else scene(e, cfg['font'])
            if project:
                project.start(e)
            with sp.Popen(dec, stdout=sp.PIPE) as reader:
                for i in range(n):
                    buf = reader.stdout.read(1080 * 1920 * 3)
                    if len(buf) != 1080 * 1920 * 3:
                        raise ValueError('源帧不足 ' + k)
                    im = np.frombuffer(buf, np.uint8).reshape(1920, 1080, 3).copy()
                    im = draw(im, i)
                    if project:
                        project.write_planes(plane_holder[0] if plane_holder[0] is not None else im, plane_holder[1], im)
                        project.draw(im, i)
                    enc.stdin.write(im.tobytes())
                if project:
                    project.close_shot()
                if reader.wait():
                    raise ValueError('解码失败')
        enc.stdin.close()
        if enc.wait():
            raise ValueError('导出失败')

    if project:
        project.finish(total, events)
    encoded = time.time()
    (out / 'audio.raw').unlink(missing_ok=True)

    cap = cv.VideoCapture(str(dest))
    count = 0
    tiles = []
    small = None
    while True:
        ok, im = cap.read()
        if not ok:
            break
        small = cv.resize(im, (162, 288), interpolation=cv.INTER_AREA)
        if small.mean() < 2:
            raise ValueError('检测到黑帧')
        if count % 30 == 12:
            tiles.append(small)
        count += 1
    cap.release()

    duration = float(sp.check_output(['ffprobe', '-v', 'error', '-select_streams', 'a:0', '-show_entries', 'stream=duration', '-of', 'csv=p=0', str(dest)]))
    if count != total or abs(duration - total / 30.0) > 0.05:
        raise ValueError('音画时长不一致')
    if not tiles:
        tiles = [small]
    while len(tiles) % 7:
        tiles.append(tiles[0] * 0)
    (out / 'check.jpg').write_bytes(cv.imencode('.jpg', np.vstack([np.hstack(tiles[i:i + 7]) for i in range(0, len(tiles), 7)]))[1])

    clean_events = [{k: v for k, v in e.items() if not str(k).startswith('_')} for e in events]
    decision_record = {
        'workflow': 'M18.7 Creative Studio',
        'preview_rounds_before_render': cfg.get('preview_rounds', 0),
        'total_wall_seconds': round(time.time() - float(cfg.get('observe_started', t0)), 3),
        'render_stage_seconds': {
            'audio_mix': round(mixed - t0, 3),
            'video_and_multilayer_encode': round(encoded - mixed, 3),
            'qa_verify': round(time.time() - encoded, 3),
        },
        'aesthetic_audit': aesthetic_audit,
        'shots': [
            {
                'shot': idx + 1,
                'take': e['take'],
                'sentences': [e['first'], e['last']],
                'captions': e['captions'],
                'reference_demo_id': e['demo'],
                'teacher_line_id': e['reason'],
                'teacher_quote': e['lesson'][2] if isinstance(e.get('lesson'), list) and len(e['lesson']) >= 3 else '',
                'seen_in_reference': e['seen'],
                'transfer_rationale': e['why'],
                'composable_actions': e.get('actions', []),
                'degraded_or_fallback_notes': e.get('degraded_notes', []),
                'compiled_layers': e.get('layers', []),
                'matte_frames': e.get('matte_frames', 0),
                'tracked_frames': e.get('tracked', 0),
                'outline_frames': e.get('outline_frames', 0),
            }
            for idx, e in enumerate(clean_events)
        ],
    }
    (out / 'decision_record.json').write_text(json.dumps(decision_record, ensure_ascii=False, indent=2), 'utf8')

    return dict(
        file=str(dest),
        decision_record=str(out / 'decision_record.json'),
        frames=count,
        duration=duration,
        aesthetic_audit=aesthetic_audit,
        events=clean_events,
        mix=round(mixed - t0, 3),
        encode=round(encoded - mixed, 3),
        review=round(time.time() - encoded, 3),
    )
