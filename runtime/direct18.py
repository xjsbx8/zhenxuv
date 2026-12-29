"""M18.8 Performance-Aware Continuous Visual Directing Engine.

Upgrades M18.7 single-point proposals & rigid 3.7s/12-cap limits into:
1. Dense 15fps full-shot acting + hand-product relation tracking (`tracking188` cache)
2. 3-phase acting primitive extraction (`performance18`) & Re-ID object handoff tracking (`relations18`)
3. 8-state emotion & camera motivation gating (`emotion18`)
4. Multi-beat causal ChoreographyChain synthesis (`choreo18`) & organic whole-film breathing scheduling
All times are relative to the final audio cut. Sound effects remain strictly muted.
"""
from __future__ import annotations
from pathlib import Path
import hashlib
import json
import math
import os
import re
import subprocess
import numpy as np
from pulse18 import norm, profile

RATE = 15


def clamp(x: float, l: float, h: float) -> float:
    return max(l, min(x, h))


def dist(a, b) -> float:
    return math.hypot(float(a[0]) - float(b[0]), (float(a[1]) - float(b[1])) * 16.0 / 9.0)


def track_shot(path: str | Path, e: dict, cache: Path, suite) -> dict:
    """Decode the full edited shot at 15fps (270x480) to capture complete 3-phase gestures & product trajectories."""
    import cv2 as cv
    import performance18
    import relations18
    import scene18

    dur = max(0.25, round((e['end'] - e['start']) / 30.0, 4))
    src_start = round((e.get('picture_start', e['start'])) / 30.0, 4)
    path = Path(path)
    st = path.stat()
    key=(str(path.resolve()),st.st_size,st.st_mtime_ns,st.st_ctime_ns)
    memo=getattr(suite,'_source_digest20',None)
    if memo is None:
        memo={}
        suite._source_digest20=memo
    if key not in memo:
        with path.open('rb') as f:memo[key]=hashlib.file_digest(f,'sha256').hexdigest()
    sig = ['M22-interaction-v2',bool(e.get('_motion20')),e.get('intent') in ('product','demonstrate'),memo[key],src_start,dur,RATE]
    dest = cache / (hashlib.sha256(json.dumps(sig).encode()).hexdigest() + '.json')
    if dest.is_file():
        try:
            e['_tracking_cache20']='hit'
            return json.loads(dest.read_text('utf8'))
        except Exception:
            pass

    e['_tracking_cache20']='miss'
    cmd = [
        'ffmpeg', '-nostdin', '-v', 'error', '-threads', '2',
        '-ss', str(src_start), '-i', str(path), '-an', '-t', str(dur),
        '-vf', f'fps={RATE},scale=270:480:flags=area,format=bgr24',
        '-f', 'rawvideo', '-',
    ]
    import frames207
    hw=frames207.options()
    raw=None
    if hw:
        try:
            data=subprocess.check_output(cmd[:6]+hw+cmd[6:],timeout=45,stderr=subprocess.PIPE)
            if data and len(data)%(480*270*3)==0 and abs(len(data)/(480*270*3)-RATE*dur)<=1:raw=data
        except subprocess.SubprocessError:pass
    if raw is None:raw = subprocess.check_output(cmd, timeout=45, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    frames = np.frombuffer(raw, np.uint8).reshape(-1, 480, 270, 3)

    rows = []
    hand_flat = []
    face_flat = []
    obj_dets = []
    import interaction19
    for j, bgr in enumerate(frames):
        t_rel = round(j / RATE, 4)
        rgb = cv.cvtColor(bgr, cv.COLOR_BGR2RGB)
        face = scene18._analyze_face_frame(suite, rgb)
        hands = scene18._analyze_hands_frame(suite, rgb, face['box'] if face else None)
        objs = []
        # Probe handheld objects at 7.5fps (every 2nd frame) whenever hands are visible or on product/demo shots
        if (j % 2 == 0) and (hands or e.get('intent') in ('product', 'demonstrate')):
            objs = relations18.detect_held_objects(suite, bgr, rgb, face['box'] if face else None, hands)
            for ob in objs:
                obj_dets.append({**ob, 't': round(src_start + t_rel, 4), 'rel_t': t_rel})

        if face:
            face_flat.append({**face, 't': round(src_start + t_rel, 4)})
        for hd in hands:
            hand_flat.append({**hd, 't': round(src_start + t_rel, 4)})
        rows.append({'t': t_rel, 'face': face, 'hands': hands, 'objects': [{k: v for k, v in o.items() if k != 'signature'} for o in objs]})

        import performance214
        performance214.observe(bgr,rows[-1])
        if j and cv.absdiff(bgr[::5,::5],frames[j-1,::5,::5]).mean()>36:
            rows[-1]['cut22']=True
        if j%3==0: rows[-1]['_hits']=interaction19.sample(suite,rgb)
    import interaction22
    if rows:rows[0]['source_text22']=interaction22.source_text(frames,local=True)
    interaction19.link(rows)
    acting_events = performance18.detect_performance_events(rows)
    shot_objects, shot_relations = relations18.link_and_track_relations(obj_dets, hand_flat, face_flat)
    bundle = {
        'rows': rows,
        'acting_events': acting_events,
        'shot_objects': shot_objects,
        'shot_relations': shot_relations,
    }
    if e.get('_motion20'):
        import motion20
        bundle['motion20']=motion20.scan(frames,RATE)
    cache.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(f'.{os.getpid()}.{id(dest)}.tmp')
    tmp.write_text(json.dumps(bundle, ensure_ascii=False), 'utf8')
    tmp.replace(dest)
    return bundle


def focal(e: dict, acting_events: list[dict] | tuple = (), shot_objects: list[dict] | tuple = ()) -> tuple[str, float, float] | None:
    """Locate spoken anchor onset inside the edited shot, or fall back to verified acting/product apex when anchor is omitted."""
    dur = (e['end'] - e['start']) / 30.0
    chars = e.get('_phrase') or []
    phrase = ''.join(c[0] for c in chars)
    explicit_anchor = norm(e.get('anchor') or '')
    word = explicit_anchor
    if not word:
        m = re.search(
            r'\d+分钟|\d+个|小贵|心甘情愿|真爱粉|这一套|面霜|身体乳|没想到|结果|但是|居然|反复|竟然|终于|真的|原来',
            phrase,
        )
        word = m[0] if m else ''

    i = phrase.find(word) if word else -1
    if i >= 0 and chars:
        reliable = [(j, c[1]) for j, c in enumerate(chars[i:i + len(word)]) if c[2]]
        at = reliable[0][1] if reliable else chars[i][1]
        cut = e['start'] / 30.0
        if i == 0 and at < cut and reliable:
            edge = chars[len(word)][1] if len(chars) > len(word) else e['end'] / 30.0
            if edge > cut:
                at = cut
        rel = round(at - cut, 4)
        if 0.0 <= rel < dur:
            return word, rel, len(reliable) / max(1, len(word))

    if explicit_anchor:
        return None

    # Fallback when no explicit anchor word was specified, ONLY if real acting or product showcase peak exists!
    kw = (e.get('keyword') or '').strip()
    if acting_events:
        primary = max(acting_events, key=lambda a: float(a.get('confidence', 0.5)))
        return (kw or word or primary['kind'])[:8], clamp(float(primary['apex_t']), 0.08, max(0.1, dur - 0.25)), 0.78
    if shot_objects:
        ob = shot_objects[0]
        rel_p = clamp(float(ob['lifecycle'].get('raised_peak_t', ob['lifecycle']['showcase_peak_t'])) - e['start'] / 30.0, 0.12, max(0.15, dur - 0.30))
        return (kw or word)[:8], round(rel_p, 4), 0.76
    if kw and e.get('intent') in ('introduce', 'result', 'contrast') and chars:
        return kw[:8], round(min(dur * 0.38, 0.45), 4), 0.65
    return None


def movement(rows: list[dict], cue: float) -> dict:
    """Face-relative continuous hand movement verifier (backward-compatible helper)."""
    picks = []
    faces = [r['face'] for r in rows if r.get('face')]
    for i in range(1, len(rows) - 1):
        r = rows[i]
        if abs(r['t'] - cue) > 1.12 or not r.get('face'):
            continue
        for h in (r.get('hands') or []):
            chain = []
            for j in (i - 1, i, i + 1):
                v = rows[j]
                if not v.get('face') or not v.get('hands'):
                    break
                k = min(v['hands'], key=lambda u: dist(h['wrist'], u['wrist']) + dist(h['index'], u['index']))
                if dist(k['index'], h['index']) > 0.24 or dist(k['wrist'], h['wrist']) > 0.22:
                    break
                chain.append((k['index'], v['face']['center']))
            if len(chain) != 3:
                continue
            rel = [(x - u, y - v) for (x, y), (u, v) in chain]
            mot = dist(rel[0], rel[-1])
            if mot < 0.044 or dist(chain[0][0], chain[2][0]) < 0.025:
                continue
            score = min(0.24, mot) - 0.21 * abs(r['t'] - cue) + 0.035 * (h.get('gesture') != 'open_gesture')
            picks.append((score, i, h, mot))
    out = {'samples': len(rows), 'faces': len(faces), 'hands': sum(bool(r.get('hands')) for r in rows)}
    if faces:
        face = min((r for r in rows if r.get('face')), key=lambda r: abs(r['t'] - cue))['face']
        out.update(
            box=face['box'],
            expression=face.get('expression', 'neutral'),
            yaw_range=round(max(f.get('pose', {}).get('yaw', 0) for f in faces) - min(f.get('pose', {}).get('yaw', 0) for f in faces), 1),
            body_shift=round(dist(faces[0]['center'], faces[-1]['center']), 3),
        )
    if picks:
        _, i, h, m = max(picks, key=lambda p: p[0])
        tip = np.median([min(rows[j]['hands'], key=lambda u: dist(h['index'], u['index']))['index'] for j in (i - 1, i, i + 1)], axis=0)
        out.update(tip=tip.round(4).tolist(), gesture=h.get('gesture', 'pointing'), peak=rows[i]['t'], travel=round(m, 4))
    return out


def blocked(x: float, y: float, w: float, h: float, boxes: list) -> bool:
    return any(x + w / 2 > u and x - w / 2 < u + s and y + h / 2 > v and y - h / 2 < v + t for u, v, s, t in boxes)


def caption(text: str, x: float, y: float, sz: int, a: float, b: float, style: str, angle: float = 0, behind: bool = False) -> dict:
    return dict(
        op='type', style=style, text=text, a=a, b=b, size=sz,
        color='#FFE9AC' if style in ('aside', 'emphasis') else '#FFFDF7',
        behind=behind, keys=[[0, round(x, 4), round(y, 4), 1, angle, 1]],
    )


def layout(rows: list[dict], ev: dict, a: float, b: float, text: str, mode: str, boxes: list) -> list[dict]:
    vis = [r for r in rows if a - 0.04 <= r['t'] <= b + 0.04]
    occupied = list(boxes)
    for r in vis:
        if r.get('face'):
            occupied.extend(r['face'].get('all_boxes', [r['face']['box']]))
        occupied.extend(h['box'] for h in (r.get('hands') or []))
    x, y, w, h = ev['box']
    length = len(text)
    if not length or length > 9:
        return []
    if mode == 'verdict' and length == 4 and text.isalnum():
        points = [(0.14, 0.157), (0.86, 0.157), (0.14, 0.616), (0.86, 0.616)]
        if all(not blocked(u, v, 0.163, 0.107, occupied) for u, v in points):
            return [caption(c, u, v, 126, a, b, 'corner') for c, (u, v) in zip(text, points)]
    tx, ty = ev.get('target', ev.get('tip', [x + w / 2, y + h / 2]))
    side = -1 if tx < 0.5 else 1
    for sz in (102, 90, 78, 65):
        tw = (length + 0.33) * sz / 1080
        if tw > 0.84:
            continue
        locs = [(tx, ty - 0.11), (tx, ty + 0.11), (tx + side * (tw / 2 + 0.115), ty), (0.5, y - 0.16), (0.5, 0.604), (0.5, 0.102)]
        for px, py in locs:
            px = clamp(px, 0.064 + tw / 2, 0.936 - tw / 2)
            if not 0.083 < py < 0.635 or blocked(px, py, tw, (sz + 32) / 1920, occupied):
                continue
            return [caption(text, px, py, sz, a, b, 'emphasis' if mode != 'product' else 'product')]
    return []


def proposals(e: dict, sc: dict, rows: list[dict], word: str, cue: float, quality: float, index: int) -> list[dict]:
    import choreo18, emotion18, performance18
    sem = (e.get('pulse') or {}).get('intent') or e.get('intent', 'explain')
    if sem in ('reaction', 'pause') or quality < 0.48:
        return []
    faces = [r['face'] for r in rows if r.get('face')]
    if not faces:
        return []
    acts = performance18.detect_performance_events(rows)
    emo = emotion18.classify_shot_emotion(e, sc, rows, acts, index, max(1, index + 1))
    gate = emotion18.verify_camera_motivation(emo, acts, False, faces[0]['box'])
    e.setdefault('at', 0)
    return choreo18.build_choreography_candidates(e, sc, rows, acts, [], {}, emo, gate, word, cue, quality, index)


def select(groups: list[list[dict]], duration: float) -> list[dict]:
    """Compatibility wrapper for unit scheduling checks without artificial 12-cap ceiling."""
    from functools import lru_cache
    candidates = [x for g in groups for x in g]
    if not candidates:
        return []
    @lru_cache(None)
    def best(i: int, prev: int):
        if i >= len(groups):
            return (0.0, ())
        score, plan = best(i + 1, prev)
        for opt in groups[i]:
            extra = float(opt['weight'])
            if prev >= 0:
                last = candidates[prev]
                gap = float(opt['at']) - float(last['end'])
                if gap < 0.25 or (opt.get('style') == last.get('style') and gap < 2.2 and opt.get('style') != 'multi_product_handoff'):
                    continue
                if gap < 0.85:
                    extra -= 0.45
            k = candidates.index(opt)
            val, path = best(i + 1, k)
            if val + extra > score:
                score, plan = val + extra, (k,) + path
        return score, plan
    return [candidates[k] for k in best(0, -1)[1]]


def _merge_objects(shot_objects: list[dict], scene_objects: list[dict], shot_lo_s: float, shot_hi_s: float) -> list[dict]:
    """Enrich dense shot-level object tracks with take-level OCR labels & cross-cut Re-ID continuity."""
    import relations18
    merged = [dict(o) for o in shot_objects]
    votes={}
    for sc_o in scene_objects:
        lc = sc_o.get('lifecycle') or {}
        if float(lc.get('first_seen_t', 999)) > shot_hi_s + 0.35 or float(lc.get('handoff_or_exit_t', -1)) < shot_lo_s - 0.35:
            continue
        # Transfer OCR labels to matching dense track, or add take-level track if missed
        # A shared hand alone cannot establish that two products are identical.
        matches = []
        for mo in merged:
            owner = mo.get('hand_owner')
            if owner and sc_o.get('hand_owner') and owner!=sc_o['hand_owner']:
                continue
            ml = mo.get('lifecycle') or {}
            if max(ml.get('first_seen_t',shot_lo_s),lc.get('first_seen_t',shot_lo_s)) > min(
                    ml.get('handoff_or_exit_t',shot_hi_s),lc.get('handoff_or_exit_t',shot_hi_s)):
                continue
            if mo.get('category')!=sc_o.get('category'):continue
            if relations18.appearance_similarity(mo.get('appearance20'),sc_o.get('appearance20'))<.86:continue
            nearest=[(p,q) for p in mo.get('trajectory',[]) for q in sc_o.get('trajectory',[])
                     if abs(p[0]-q[0])<=.09 and shot_lo_s<=p[0]<shot_hi_s
                     and not any(a<p[0]<b for o in (mo,sc_o) for a,b in o.get('occlusion_gaps',[]))]
            if not nearest:continue
            def box(p):return [p[1]-p[3]/2,p[2]-p[4]/2,p[3],p[4]]
            if np.median([relations18._iou(box(p),box(q)) for p,q in nearest])>=.45:
                matches.append(mo)
        if len(matches)==1:
            votes.setdefault(matches[0]['track_id'],[]).append(sc_o)
    for item in merged:
        options=votes.get(item['track_id'],[])
        if len(options)==1 and options[0].get('ocr_labels') and not item.get('ocr_labels'):
            item['ocr_labels']=options[0]['ocr_labels']
            item['label_source20']=options[0]['track_id']
    return merged[:4]


def direct(events: list[dict], scenes: dict, files: dict, cache: Path) -> None:
    import choreo18
    import emotion18
    import scene18

    groups: list[list[dict]] = []
    suite = scene18._VisionSuite()
    total_shots = len(events)
    from concurrent.futures import ThreadPoolExecutor
    candidates=[e for e in events if (e.get('direction207') or e.get('direction208')) and not any(e.get(k) for k in ('proof19','evidence_take','motion20','actions','layers','picture_take')) and e.get('auto_direct') is not False]
    if len(candidates)>1 and os.getenv('ZX_TRACK_SERIAL')!='1':
        def probe(batch):
            vision=scene18._VisionSuite()
            try:
                for event in batch:
                    try:event['_dense207']=track_shot(files[event['take']],event,cache,vision)
                    except (ImportError,RuntimeError,OSError,ValueError,subprocess.SubprocessError):pass
            finally:vision.close()
        buckets=[[],[]]
        for event in sorted(candidates,key=lambda e:e['start']-e['end']):
            min(buckets,key=lambda batch:sum(ev['end']-ev['start'] for ev in batch)).append(event)
        with ThreadPoolExecutor(2) as workers:list(workers.map(probe,buckets))

    try:
        for i, e in enumerate(events):
            groups.append([])
            # Always disable synthesized SFX in automatic M18.8 directing
            e.update(sound_cues=[], cue='none')
            if ((isinstance(e.get('proof19'),list) and e['proof19'] or e.get('choices212'))
                and not e.get('document_context') and e.get('presentation','auto')=='auto' and e.get('auto_direct') is not False):
                try:
                    tracked=track_shot(files[e['take']],e,cache,suite)
                    e['_tracking_rows']=tracked['rows']
                    e['_acting_events']=tracked['acting_events']
                except (ImportError,RuntimeError,OSError,ValueError,subprocess.SubprocessError):
                    e['_tracking_rows']=[]
            if (
                e.get('focus') != 'compose'
                or e.get('proof19')
                or e.get('auto_direct') is False
                or e.get('actions')
                or e.get('layers')
                or e.get('layers_json') not in (None, '[]')
            ):
                continue

            sc = scenes.get(e['take'], {})
            shot_lo = e['start'] / 30.0
            shot_hi = e['end'] / 30.0
            p = e['pulse'] = profile(sc, shot_lo, shot_hi)
            sem = e.get('intent') or ('product' if sc.get('has_verified_object') else ('demonstrate' if p['hand'] else 'explain'))
            p.update(
                design='natural',
                intent=sem,
                version='M18.8',
                level='release' if sem in ('reaction', 'pause') else ('accent' if sem in ('contrast', 'result', 'introduce', 'product') else 'flow'),
                bed=0.25 if sem in ('reaction', 'pause') else 0.64,
            )

            e['intent'] = sem
            cutaway(e, scenes, files, cache, suite)
            pic_take = e.get('picture_take', e['take'])
            pic_sc = scenes.get(pic_take, sc)

            try:
                bundle = e.pop('_dense207',None) or track_shot(files[pic_take], e, cache, suite)
            except (ImportError, RuntimeError, OSError, ValueError, subprocess.SubprocessError) as exc:
                p['note'] = 'tracking unavailable: ' + str(exc)[:140]
                continue

            if e.get('_motion20'):
                import motion20
                if not motion20.verify(e,bundle.get('motion20',[])):
                    e.pop('_motion20')
                    e.pop('picture_take')
                    e.pop('picture_start')
                    e['declined20']='精查未确认同步动作，撤掉辅助画面'
                    pic_take=e['take']
                    pic_sc=sc
                    bundle=track_shot(files[pic_take],e,cache,suite)
                else:
                    p.update(design='evidence',picture_source=pic_take,picture_start=e['picture_start'])
            rows = bundle['rows']
            acting_events = bundle['acting_events']
            pic_lo = e.get('picture_start',e['start']) / 30.0
            shot_objects = _merge_objects(bundle['shot_objects'], pic_sc.get('objects') or [], pic_lo, pic_lo+shot_hi-shot_lo)
            # Only dense evidence can bind IDs for this particular interval.
            shot_relations = bundle['shot_relations']

            # Cache in-memory on event for zero-decode dynamic visual review (M18.8.6)!
            e['_tracking_rows'] = rows
            e['_acting_events'] = acting_events
            e['_shot_objects'] = shot_objects
            e['_shot_relations'] = shot_relations

            emo_info = emotion18.classify_shot_emotion(e, pic_sc, rows, acting_events, i, total_shots)
            faces = [r['face'] for r in rows if r.get('face')]
            primary_face = faces[len(faces) // 2]['box'] if faces else pic_sc.get('person', {}).get('primary_face_box')
            cam_gate = emotion18.verify_camera_motivation(emo_info, acting_events, bool(shot_objects), primary_face)

            p['emotion_profile'] = emo_info
            p['camera_gate'] = cam_gate
            p['acting_events'] = [
                {'kind': a['kind'], 'side': a['side'], 'onset': a['onset_t'], 'apex': a['apex_t'], 'release': a['release_t']}
                for a in acting_events[:5]
            ]
            p['tracked_objects'] = [
                {'id': o['track_id'], 'owner': o.get('hand_owner'), 'raised_peak_t': o['lifecycle'].get('raised_peak_t')}
                for o in shot_objects[:3]
            ]

            if e.get('picture_take'):
                # Keep the original take's own evidence available if a cutaway fails.
                if not rows or sum(bool(row.get('face') or (row.get('hands') and row.get('objects'))) for row in rows) < .35*len(rows):
                    original = {k:v for k,v in e.items() if k not in ('picture_start','picture_take')}
                    try:
                        e['_fallback_bundle'] = track_shot(files[e['take']],original,cache,suite)
                    except (ImportError, RuntimeError, OSError, ValueError, subprocess.SubprocessError):
                        p['note'] = 'original tracking unavailable'
                # Cutaway B-roll stays clean visual demonstration without floating talking-head text clutter
                continue

            if e.get('performance215') or sem in ('reaction','pause','hold') or e.get('declined20') or e.get('screen212'):continue
            if e.get('arc'):
                import interaction19
                p['version']='M18.10'
                p['arc']=e['arc']
                p['evidence_labels']=sorted({o['label'] for row in rows for o in row.get('subjects',[])})
                groups[-1]=interaction19.propose(e,rows,i,pic_sc,focal(e))
                p['choices']=[o['archetype'] for o in groups[-1]]
                if not e.get('anchor') or e.get('intent')=='reaction':continue
            if not faces or len(faces) < max(3, int(len(rows) * 0.48)):
                p['note'] = 'no sustained face evidence'
                continue

            cue_res = focal(e, acting_events, shot_objects)
            if not cue_res:
                p['note'] = 'no in-cut anchor or acting peak'
                continue
            word, cue_t, quality = cue_res
            p.update(anchor=word, relative_s=cue_t, match=round(quality, 2))

            if sem in ('reaction', 'pause') or quality < 0.48:
                p['note'] = 'reserve natural reaction or uncertain word timing'
                continue

            groups[-1] += choreo18.build_choreography_candidates(
                e, pic_sc, rows, acting_events, shot_objects, shot_relations,
                emo_info, cam_gate, word, cue_t, quality, i,
            )
            p['choices'] = [o['archetype'] for o in groups[-1]]
            if not p.get('note'):
                p['note'] = 'scheduled_breathing' if groups[-1] else 'no safe visual choreography'
    finally:
        suite.close()

    # Schedule across the whole film using emotion-driven dynamic phrase-cluster & breathing scheduler
    if any(e.get('arc') for e in events):
        import interaction19
        chosen=interaction19.schedule(groups,events)
    else:
        chosen = emotion18.schedule_choreography_chains(groups, events)
    for opt in chosen:
        e = events[opt['i']]
        p = e['pulse']
        p.pop('note', None)
        p.update(
            design=opt['archetype'],
            choreography_beats=opt.get('beats', []),
            beat_count=opt.get('beat_count', 1),
            window=[opt['l'], opt['r']],
            global_s=round(opt['at'], 3),
        )
        e['layers'] = opt['layers']
        e['layers_json'] = json.dumps(e['layers'], ensure_ascii=False)


def cutaway(e: dict, scenes: dict, files: dict, cache: Path, suite) -> None:
    """Select a verified human/product demonstration interval from a silent take (strictly rejecting ceiling/wall frames!)."""
    take = e.get('evidence_take')
    if e.get('document_context'):return
    if not take or take == e['take'] or e.get('intent') != 'demonstrate':
        return
    sc = scenes.get(take, {})
    if e.get('motion20'):
        import motion20
        motion20.choose(e,sc,files)
        return
    sig = sc.get('beat_features', {})
    fps = sig.get('fps', 0)
    curve = sig.get('motion', [])
    if not fps or sc.get('creative_moments') or len(curve) < 4:
        return
    n = e['end'] - e['start']
    length = max(2, math.ceil(n * fps / 30))
    try:
        active = activity(files[take], cache, suite, min(180, len(curve) / fps))
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError, ImportError):
        active = []
    windows = []
    req_samples = math.ceil(n * 4 / 30) + 1
    for i in range(1, len(curve) - length):
        w = np.array(curve[i:i + length], float)
        if np.max(w) > 38 or np.mean(w) < 0.55:
            continue
        score = float(np.percentile(w, 35) - 0.33 * np.std(w) - 0.12 * (w[0] + w[-1]))
        k = round(i * 4 / fps)
        region = active[k:k + req_samples]
        if len(region) < req_samples or not all(region):
            continue
        if max(dist(row[0], region[0][0]) for row in region) > 0.18:
            continue
        change = float(np.median([v[1] for v in region[1:]]))
        if change < 1.5:
            continue
        windows.append((score + change * 0.76, i, change))
    if windows:
        _, i, change = max(windows)
        e['pulse']['local_change'] = round(change, 2)
        e['pulse']['verified_face_samples'] = req_samples
        e['picture_take'] = take
        e['picture_start'] = round(i * 30 / fps)
        e['pulse']['design'] = 'evidence'
        e['pulse']['note'] = 'linked verified demonstration; kept speech timing'
        e['pulse']['picture_source'] = take
        e['pulse']['picture_start'] = e['picture_start']
    else:
        e['pulse']['proof_rejected'] = True


def activity(path: str | Path, cache: Path, suite, total: float) -> list:
    """Face-stabilized local activity verifier for silent portrait demonstrations (blocks ceiling/empty room selects)."""
    import cv2 as cv
    import scene18

    path = Path(path)
    sig = ('face-region-v2.8', str(path.resolve()), path.stat().st_size, path.stat().st_mtime_ns, total)
    fn = cache / (hashlib.sha256(repr(sig).encode()).hexdigest() + '.json')
    if fn.is_file():
        return json.loads(fn.read_text('utf8'))
    data = subprocess.check_output(
        ['ffmpeg', '-v', 'error', '-nostdin', '-threads', '2', '-i', str(path), '-t', str(total),
         '-vf', 'fps=4,scale=216:384:flags=area,format=rgb24', '-an', '-f', 'rawvideo', '-'],
        timeout=90,
        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
    )
    rows = []
    prev = None
    for frame in np.frombuffer(data, np.uint8).reshape(-1, 384, 216, 3):
        face = scene18._analyze_face_frame(suite, frame)
        if not face or face['box'][2] < 0.22:
            rows.append(None)
            prev = None
            continue
        x, y, w, h = face['box']
        part = frame[int(y * 384):int((y + h) * 384), int(x * 216):int((x + w) * 216)]
        if part.size < 120:
            rows.append(None)
            prev = None
            continue
        g = cv.cvtColor(cv.resize(part, (112, 128)), cv.COLOR_RGB2GRAY)
        val = 0.0
        if prev is not None:
            diff = cv.absdiff(g, prev).astype(float)
            grid = diff[24:104, 8:104].reshape(5, 16, 6, 16).mean(axis=(1, 3))
            val = float(np.percentile(grid, 94) - np.median(grid))
        rows.append([face['center'], round(val, 3)])
        prev = g
    cache.mkdir(parents=True, exist_ok=True)
    temp = fn.with_suffix(f'.{os.getpid()}.{id(fn)}.tmp')
    temp.write_text(json.dumps(rows), 'utf8')
    temp.replace(fn)
    return rows

