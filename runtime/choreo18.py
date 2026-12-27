"""M18.8.3 & M18.8.4 Multi-Action Choreography Compiler & 8 Spatial Interactive Typography Modes.

Transforms a single creative intention / acting event into a causally linked ChoreographyChain
(2 to 6 micro-beats sharing one narrative goal):
- gesture_perch_sweep:   hand rises -> camera shifts/follows -> finger_perch text pops at pinch apex
                         -> scales on eye_widen -> palm_sweep wipes text away -> reaction hold
- multi_product_handoff: dual entry -> optional shared brand ribbon sweep -> raised product A track tag
                         -> elevation crossover -> tag A exits & raised product B track tag enters
- single_product_track:  product lift -> camera focus -> smooth object_track_tag -> coupled exit with product
- hesitation_verdict:    motivated close push-in on hesitation sigh/pause -> close gaze hold
                         -> snap pullback on verdict + 4-corner / radial emotion_scatter_gather
- around_hand_arc:       glyphs sequentially distributed along circular/arc hand gesture trajectory
- depth_interleave:      room_retreat + RVM behind-person typography + L07 21-point foreground hand occlusion
- suspense_reveal_halo:  reach-down space hold -> reveal push -> head-pose-aware expression_halo crown/aside
"""
from __future__ import annotations
import math
import re
import numpy as np


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, float(x)))


def _boxes_overlap(cx: float, cy: float, w: float, h: float, boxes: list[list[float]], pad: float = 0.01) -> bool:
    x0, y0 = cx - w * 0.5 - pad, cy - h * 0.5 - pad
    x1, y1 = cx + w * 0.5 + pad, cy + h * 0.5 + pad
    for bx, by, bw, bh in boxes:
        if x1 > bx and x0 < bx + bw and y1 > by and y0 < by + bh:
            return True
    return False


def _protected_boxes(
    rows: list[dict],
    a: float,
    b: float,
    extra_boxes: list[list[float]] | None = None,
    tight_features_only: bool = False,
) -> list[list[float]]:
    """Collect eyes, mouth, and caption band across [a, b] so creative text never blocks key features."""
    occ = [[0.04, 0.70, 0.92, 0.12]]  # Base spoken subtitle band L09 (strictly protected!)
    if extra_boxes:
        occ.extend(extra_boxes)
    vis = [r for r in rows if a - 0.05 <= float(r['t']) <= b + 0.05]
    for r in vis:
        f = r.get('face')
        if f:
            if f.get('eyes_box'):
                occ.append(f['eyes_box'])
            if f.get('mouth_box'):
                occ.append(f['mouth_box'])
            if not tight_features_only:
                fx, fy, fw, fh = f['box']
                occ.append([fx + fw * 0.16, fy + fh * 0.18, fw * 0.68, fh * 0.64])
    return occ


def _safe_camera_focus(
    face_box: list[float],
    target_xy: list[float],
    max_zoom: float,
    a: float,
    b: float,
    hold_ratio_a: float = 0.28,
    hold_ratio_b: float = 0.72,
    easing: str = 'emphasized_decel',
    motivation: str = 'gesture_follow',
) -> dict | None:
    """Build a framing-safe camera push/shift/pullback layer that keeps face & target inside [0.03..0.97]."""
    span = round(b - a, 3)
    if span < 0.52 or max_zoom <= 1.02:
        return None
    fx, fy, fw, fh = face_box
    f_mid = [fx + fw * 0.5, fy + fh * 0.48]
    z = _clamp(max_zoom, 1.05, 1.36)
    tx = _clamp(0.54 * target_xy[0] + 0.46 * f_mid[0], 0.18, 0.82)
    ty = _clamp(0.50 * target_xy[1] + 0.50 * f_mid[1], 0.18, 0.74)

    # Clamp tx, ty so face bounding box never clips outside screen edges under zoom z
    if z > 1.005:
        lo_tx = max(0.10, (fx + fw - 0.965 / z) * z / (z - 1.0)) if (fx + fw) * z > 0.965 else 0.10
        hi_tx = min(0.90, (fx * z - 0.035) / (z - 1.0)) if fx * z < 0.035 else 0.90
        if lo_tx <= hi_tx:
            tx = _clamp(tx, lo_tx, hi_tx)
        else:
            tx = f_mid[0]
        lo_ty = max(0.14, (fy + fh - 0.94 / z) * z / (z - 1.0)) if (fy + fh) * z > 0.94 else 0.14
        hi_ty = min(0.82, (fy * z - 0.04) / (z - 1.0)) if fy * z < 0.04 else 0.82
        if lo_ty <= hi_ty:
            ty = _clamp(ty, lo_ty, hi_ty)
        else:
            ty = f_mid[1]

    return {
        'op': 'focus',
        'z_role': 'camera',
        'a': round(a, 3),
        'b': round(b, 3),
        'easing': easing,
        'motivation': motivation,
        'keys': [
            [0.0, round(f_mid[0], 4), round(f_mid[1], 4), 1.0, 0.0, 1.0],
            [round(span * hold_ratio_a, 3), round(tx, 4), round(ty, 4), round(z, 4), 0.0, 1.0],
            [round(span * hold_ratio_b, 3), round(tx, 4), round(ty, 4), round(z, 4), 0.0, 1.0],
            [span, round(f_mid[0], 4), round(f_mid[1], 4), 1.0, 0.0, 1.0],
        ],
    }


def _damped_finger_perch_keys(
    rows: list[dict],
    side: str,
    a: float,
    b: float,
    base_px: float,
    base_py: float,
    perch_anchor: list[float],
    widen_peak_rel: float | None,
) -> list[list[float]]:
    """Build damped micro-following keyframes (0.35 spring coupling) + expression-peak scale pop."""
    span = max(0.25, round(b - a, 3))
    vis = [r for r in rows if a <= float(r['t']) <= b and r.get('hands')]
    sample_ts = np.linspace(0.0, span, max(3, min(9, round(span * 6) + 1)))
    keys = []
    for idx, rel_t in enumerate(sample_ts):
        abs_t = a + float(rel_t)
        dx, dy = 0.0, 0.0
        if vis:
            near = min(vis, key=lambda r: abs(float(r['t']) - abs_t))
            same_h = [h for h in near['hands'] if h.get('viewer_side') == side] or near['hands']
            pt = same_h[0].get('pinch_anchor', same_h[0]['index'])
            # Damped 0.34 coupling gives tactile "resting on fingers" feel without jitter!
            dx = _clamp((pt[0] - perch_anchor[0]) * 0.34, -0.055, 0.055)
            dy = _clamp((pt[1] - perch_anchor[1]) * 0.30, -0.045, 0.045)

        px = _clamp(base_px + dx, 0.12, 0.88)
        py = _clamp(base_py + dy, 0.09, 0.65)
        scale = 1.0
        op = 1.0
        if idx == 0:
            scale = 0.76
            op = 0.0
            py = min(0.66, py + 0.018)
        elif widen_peak_rel is not None and abs(float(rel_t) - widen_peak_rel) <= 0.18:
            scale = 1.22
        elif idx == 1:
            scale = 1.04
        keys.append([round(float(rel_t), 3), round(px, 4), round(py, 4), round(scale, 3), 0.0, round(op, 3)])

    # Ensure crisp 0.12s entry pop if first sample spacing was wide
    if len(keys) >= 2 and keys[1][0] > 0.16:
        keys.insert(1, [0.12, keys[1][1], round(keys[0][2] - 0.018, 4), 1.03, 0.0, 1.0])
    return keys


def _object_tag_keys(
    obj_track: dict,
    shot_base_s: float,
    a: float,
    b: float,
    face_box: list[float] | None,
    text_len: int,
    font_size: int,
    coupled_exit: bool = True,
) -> list[list[float]]:
    """Build smooth trajectory-following keyframes anchored just below or beside a held product box."""
    traj = obj_track.get('trajectory') or []
    span = max(0.25, round(b - a, 3))
    tw = (text_len + 0.4) * font_size / 1080.0
    th = (font_size + 28) / 1920.0
    sample_ts = np.linspace(0.0, span, max(3, min(10, round(span * 6) + 1)))
    keys = []

    for idx, rel_t in enumerate(sample_ts):
        src_t = shot_base_s + a + float(rel_t)
        if traj:
            r = min(traj, key=lambda row: abs(float(row[0]) - src_t))
            _, cx, cy, bw, bh = r
        else:
            bx, by, bw, bh = obj_track['best_box']
            cx, cy = bx + bw * 0.5, by + bh * 0.5

        # Prefer clean anchor right below product bottom edge (like 7639.jpg "身体乳"!)
        cand_y = cy + bh * 0.5 + th * 0.58 + 0.018
        cand_x = cx
        if cand_y > 0.665:
            # Product is low near subtitle band -> place on outer side away from face
            f_cx = (face_box[0] + face_box[2] * 0.5) if face_box else 0.5
            side_sign = -1.0 if cx < f_cx else 1.0
            cand_x = cx + side_sign * (bw * 0.5 + tw * 0.52 + 0.025)
            cand_y = _clamp(cy, 0.14, 0.63)
            if not (0.08 + tw * 0.5 <= cand_x <= 0.92 - tw * 0.5):
                cand_x = cx
                cand_y = max(0.11, cy - bh * 0.5 - th * 0.62 - 0.016)

        # Push clear of face core if needed
        if face_box and _boxes_overlap(cand_x, cand_y, tw, th, [face_box], pad=0.008):
            f_cx = face_box[0] + face_box[2] * 0.5
            cand_x = (face_box[0] - tw * 0.55 - 0.02) if cx <= f_cx else (face_box[0] + face_box[2] + tw * 0.55 + 0.02)

        px = _clamp(cand_x, 0.07 + tw * 0.5, 0.93 - tw * 0.5)
        py = _clamp(cand_y, 0.10, 0.665)

        scale = 1.0
        op = 1.0
        if idx == 0:
            scale = 0.74
            op = 0.0
            py = min(0.675, py + 0.022)
        elif idx == len(sample_ts) - 1 and coupled_exit:
            scale = 0.88
            op = 0.0
            py = min(0.685, py + 0.026)
        keys.append([round(float(rel_t), 3), round(px, 4), round(py, 4), round(scale, 3), 0.0, round(op, 3)])

    if len(keys) >= 3 and keys[1][0] > 0.15:
        keys.insert(1, [0.13, keys[1][1], keys[1][2], 1.05, 0.0, 1.0])
    if coupled_exit and len(keys) >= 3 and (span - keys[-2][0]) > 0.18:
        keys.insert(-1, [round(span - 0.14, 3), keys[-2][1], keys[-2][2], 1.0, 0.0, 1.0])
    return keys


def build_choreography_candidates(
    event: dict,
    scene_info: dict,
    rows: list[dict],
    acting_events: list[dict],
    shot_objects: list[dict],
    shot_relations: dict,
    emotion_info: dict,
    cam_gate: dict,
    word: str,
    cue: float,
    quality: float,
    shot_index: int,
) -> list[dict]:
    """Compile rich multi-beat ChoreographyChain options grounded in real acting & product evidence."""
    duration = round((event['end'] - event['start']) / 30.0, 3)
    shot_base_s = event['start'] / 30.0
    faces = [r['face'] for r in rows if r.get('face')]
    if not faces or duration < 0.65:
        return []

    face_at_cue = min((r for r in rows if r.get('face')), key=lambda r: abs(float(r['t']) - cue))['face']
    face_box = face_at_cue['box']
    fx, fy, fw, fh = face_box

    raw_kw = (event.get('keyword') or event.get('anchor') or word or '').strip()
    sub_kw = (event.get('sub_keyword') or '').strip()[:10]
    group_kw = (event.get('group_keyword') or '').strip()[:10]
    spoken_all = ''.join(str(s[2]) for s in (event.get('lines') or []))
    # Never hallucinate unverified numbers
    if any(num not in spoken_all for num in re.findall(r'\d+', raw_kw)):
        raw_kw = word
    kw = raw_kw[:9]

    pal = (scene_info.get('environment') or {}).get('editorial_palette') or {
        'primary': '#FFFDF7',
        'accent': '#FFE156',
        'secondary': '#FF7A45',
    }
    matte_cov = float((scene_info.get('person') or {}).get('matte_coverage', 0.0))
    matte_ok = 0.12 < matte_cov < 0.88 and fw < 0.80

    options: list[dict] = []

    def emit(archetype: str, layers: list[dict], beats: list[str], weight: float, tier: int = 2):
        if not layers:
            return
        l_min = min(float(l['a']) for l in layers)
        r_max = max(float(l['b']) for l in layers)
        if r_max - l_min < 0.36:
            return
        options.append({
            'i': shot_index,
            'style': archetype,
            'archetype': archetype,
            'beats': beats,
            'beat_count': len(beats),
            'evidence_tier': tier,
            'l': round(l_min, 3),
            'r': round(r_max, 3),
            'at': round(event['at'] / 30.0 + l_min, 3),
            'end': round(event['at'] / 30.0 + r_max, 3),
            'weight': round(weight + 0.35 * quality, 3),
            'layers': layers,
        })

    # =========================================================================
    # ARCHETYPE 1: Multi-Product Visual Handoff Chain (Reference 253-255s 双品交替调度)
    # =========================================================================
    objects = {o['track_id']:o for o in shot_objects}
    matches = []
    for switch in shot_relations.get('handoff_events', []):
        src, dst = (objects.get(switch.get(key)) for key in ('from_object','to_object'))
        if not src or not dst or src is dst or switch.get('raise_t') is None:
            continue
        if (src['hand_owner'], dst['hand_owner']) != (switch.get('from_side'),switch.get('to_side')):
            continue
        cross = float(switch['crossover_t']) - shot_base_s
        onset = float(switch['raise_t']) - shot_base_s
        if 0 <= onset < cross-0.33 and cross <= duration-0.44:
            matches.append((abs(onset-cue),onset,cross,src,dst))
    if matches and (event.get('intent') in ('product','demonstrate','introduce','explain') or sub_kw):
        _, lift_rel, cross_rel, obj_a, obj_b = min(matches,key=lambda m:m[0])

        # Derive distinct product names from keyword/sub_keyword, OCR, or split spoken nouns
        label_a = kw
        label_b = sub_kw
        if not label_b and ('和' in kw or '、' in kw or '/' in kw):
            parts = [p.strip() for p in re.split(r'[和、/]', kw) if p.strip()]
            if len(parts) >= 2:
                label_a, label_b = parts[0][:7], parts[1][:7]
        if not label_b:
            # Extract second product noun from spoken text or OCR
            nouns = re.findall(r'([\u4e00-\u9fff]{2,4}(?:面霜|身体乳|精华|眼影|遮瑕|粉底|唇膏|口红|喷雾|水乳|洁面|面膜|软管|刷子))', spoken_all)
            nouns = list(dict.fromkeys(nouns))
            if len(nouns) >= 2:
                label_a, label_b = nouns[0], nouns[1]
            elif obj_b.get('ocr_labels'):
                label_b = str(obj_b['ocr_labels'][0])[:6]

        if label_a and label_b and label_a != label_b:
            chain_layers = []
            beats = ['dual_product_entry']
            t_cursor = 0.14

            # Optional Beat 2: Shared brand/set sweep across chest before individual handoffs
            if group_kw and duration >= 2.2 and cross_rel >= 1.05:
                b_end = round(min(cross_rel - 0.38, 0.82), 3)
                if b_end - t_cursor >= 0.38:
                    chain_layers.append({
                        'op': 'type',
                        'z_role': 'L08_accent_text',
                        'interaction': 'gesture_sweep',
                        'style': 'product',
                        'text': group_kw,
                        'size': 84,
                        'color': '#FFFDF7',
                        'a': round(t_cursor, 3),
                        'b': b_end,
                        'wipe_in': {'direction': 'left_to_right', 'duration': 0.20},
                        'easing': 'emphasized_decel',
                        'keys': [[0.0, 0.50, 0.605, 0.92, 0.0, 0.0], [0.16, 0.50, 0.605, 1.0, 0.0, 1.0]],
                    })
                    beats.append(f'shared_brand_sweep:{group_kw}')
                    t_cursor = b_end + 0.04

            # Beat 3: First raised product tag (tracks obj_a, exits cleanly at crossover_t!)
            a1_start = round(max(t_cursor, lift_rel, 0.08), 3)
            a1_end = round(cross_rel, 3)
            sz_a = min(84, max(62, int(520 / max(2, len(label_a)))))
            chain_layers.append({
                'op': 'type',
                'z_role': 'L08_accent_text',
                'interaction': 'multi_object_handoff',
                'object_track': obj_a['track_id'],
                'hand_owner': obj_a.get('hand_owner'),
                'style': 'product',
                'text': label_a,
                'size': sz_a,
                'color': '#FFFDF7',
                'a': a1_start,
                'b': a1_end,
                'easing': 'spring_out',
                'keys': _object_tag_keys(obj_a, shot_base_s, a1_start, a1_end, face_box, len(label_a), sz_a, coupled_exit=True),
            })
            beats.append(f"raise_{obj_a.get('hand_owner', 'handA')}:{label_a}")

            # Beat 4: Second raised product tag (enters at crossover_t as tag A exits!)
            a2_start = round(cross_rel, 3)
            a2_end = round(min(duration - 0.06, max(a2_start + 0.48, float(obj_b['lifecycle']['handoff_or_exit_t']) - shot_base_s + 0.08)), 3)
            if a2_end - a2_start >= 0.38:
                sz_b = min(84, max(62, int(520 / max(2, len(label_b)))))
                chain_layers.append({
                    'op': 'type',
                    'z_role': 'L08_accent_text',
                    'interaction': 'multi_object_handoff',
                    'object_track': obj_b['track_id'],
                    'hand_owner': obj_b.get('hand_owner'),
                    'style': 'product',
                    'text': label_b,
                    'size': sz_b,
                    'color': pal['accent'],
                    'a': a2_start,
                    'b': a2_end,
                    'easing': 'spring_out',
                    'keys': _object_tag_keys(obj_b, shot_base_s, a2_start, a2_end, face_box, len(label_b), sz_b, coupled_exit=True),
                })
                beats.append(f"handoff_{obj_b.get('hand_owner', 'handB')}:{label_b}")

                # Subtle camera balance follow toward active product handoff if allowed
                if cam_gate.get('allowed'):
                    c_a = obj_a['best_box']
                    c_b = obj_b['best_box']
                    cam_focus = _safe_camera_focus(
                        face_box,
                        [0.5 * (c_a[0] + c_a[2] * 0.5 + c_b[0] + c_b[2] * 0.5), 0.46],
                        min(1.13, cam_gate['max_zoom']),
                        0.08,
                        min(duration - 0.06, a2_end + 0.16),
                        motivation='dual_product_handoff_framing',
                    )
                    if cam_focus:
                        chain_layers.insert(0, cam_focus)
                        beats.append('camera_dual_balance')

                emit('multi_product_handoff', chain_layers, beats, weight=5.6, tier=3)

    # =========================================================================
    # ARCHETYPE 2: Single-Product Continuous Track & Coupled Exit Chain
    # =========================================================================
    if shot_objects and kw and not sub_kw and not shot_relations.get('simultaneous_multi_product') and event.get('intent') in ('product', 'demonstrate', 'introduce', 'explain', 'result'):
        obj = shot_objects[0]
        o_first = max(0.08, float(obj['lifecycle']['first_seen_t']) - shot_base_s)
        o_peak = _clamp(float(obj['lifecycle'].get('raised_peak_t', obj['lifecycle']['showcase_peak_t'])) - shot_base_s, o_first, duration - 0.35)
        o_exit = _clamp(float(obj['lifecycle']['handoff_or_exit_t']) - shot_base_s + 0.10, o_peak + 0.42, duration - 0.06)
        tag_a = round(max(o_first, min(cue - 0.08, o_peak - 0.12)), 3)
        tag_b = round(min(duration - 0.05, max(tag_a + 0.52, o_exit)), 3)
        if tag_b - tag_a >= 0.44:
            sz = min(86, max(62, int(540 / max(2, len(kw)))))
            chain_layers = []
            beats = [f"product_enter:{obj['track_id']}"]
            if cam_gate.get('allowed'):
                obx = obj['best_box']
                cf = _safe_camera_focus(
                    face_box,
                    [obx[0] + obx[2] * 0.5, obx[1] + obx[3] * 0.5],
                    min(1.14, cam_gate['max_zoom']),
                    max(0.0, tag_a - 0.16),
                    min(duration, tag_b + 0.18),
                    motivation='product_showcase_focus',
                )
                if cf:
                    chain_layers.append(cf)
                    beats.append('camera_product_lead')
            chain_layers.append({
                'op': 'type',
                'z_role': 'L08_accent_text',
                'interaction': 'object_track_tag',
                'object_track': obj['track_id'],
                'hand_owner': obj.get('hand_owner'),
                'style': 'product',
                'text': kw,
                'size': sz,
                'color': '#FFFDF7',
                'a': tag_a,
                'b': tag_b,
                'easing': 'spring_out',
                'keys': _object_tag_keys(obj, shot_base_s, tag_a, tag_b, face_box, len(kw), sz, coupled_exit=True),
            })
            beats.extend([f'track_tag:{kw}', 'coupled_product_exit'])
            emit('single_product_track', chain_layers, beats, weight=4.55 if event.get('intent') == 'product' else 3.75, tier=3)

    # =========================================================================
    # ARCHETYPE 3: Gesture Perch -> Expression Scale -> Palm Sweep Chain (Reference 18.03s 小贵)
    # =========================================================================
    pinch_evs = [a for a in acting_events if a['kind'] == 'pinch_emphasis' and abs(float(a['apex_t']) - cue) <= 1.15]
    raise_evs = [a for a in acting_events if a['kind'] in ('hand_raise_present', 'point_to_camera') and abs(float(a['apex_t']) - cue) <= 1.05]
    gest_ev = pinch_evs[0] if pinch_evs else (raise_evs[0] if raise_evs and not shot_objects else None)

    if gest_ev and kw and len(kw) <= 6:
        g_onset = _clamp(float(gest_ev['onset_t']), 0.0, duration - 0.45)
        g_formed = _clamp(float(gest_ev.get('formed_t', gest_ev['apex_t'])), g_onset + 0.04, duration - 0.34)
        g_apex = _clamp(float(gest_ev['apex_t']), g_formed, duration - 0.22)
        sweep = gest_ev.get('linked_sweep')
        if not sweep:
            later_sweeps = [a for a in acting_events if a['kind'] == 'palm_sweep' and -0.05 <= (float(a['onset_t']) - g_apex) <= 1.35]
            if later_sweeps:
                sw0 = later_sweeps[0]
                sweep = {'onset_t': sw0['onset_t'], 'release_t': sw0['release_t'], 'direction': sw0['direction'], 'sweep_vec': sw0['sweep_vec']}

        txt_a = round(max(g_formed, cue - 0.10), 3)  # Appears right as pinch forms!
        if sweep:
            txt_b = round(_clamp(max(float(sweep['release_t']), txt_a + 0.42), txt_a + 0.34, duration - 0.04), 3)
        else:
            txt_b = round(_clamp(max(float(gest_ev['release_t']) + 0.18, txt_a + 0.56 + 0.08 * len(kw)), txt_a + 0.40, duration - 0.04), 3)

        if txt_b - txt_a >= 0.32:
            ax, ay = gest_ev['anchor_xy']
            sz = min(104, max(72, int(440 / max(1.8, len(kw)))))
            tw = (len(kw) + 0.35) * sz / 1080.0
            th = (sz + 28) / 1920.0
            # Protect eyes, mouth, caption band & actual pinch point so text perches cleanly beside/above hair temple (548.jpg!)
            occ = _protected_boxes(rows, txt_a, txt_b, extra_boxes=[[ax - 0.025, ay - 0.01, 0.05, 0.05]], tight_features_only=True)

            side_sign = -1.0 if ax < (fx + fw * 0.5) else 1.0
            cands = [
                (ax, ay - th * 0.65 - 0.022),
                (ax + side_sign * (tw * 0.35 + 0.03), ay - th * 0.55 - 0.018),
                (ax + side_sign * (tw * 0.52 + 0.05), ay - th * 0.20),
                (ax + side_sign * (tw * 0.58 + 0.06), ay + 0.02),
                (ax, ay + th * 0.85 + 0.045),
            ]
            chosen_xy = None
            for cx, cy in cands:
                cx = _clamp(cx, 0.07 + tw * 0.5, 0.93 - tw * 0.5)
                if 0.085 <= cy <= 0.66 and not _boxes_overlap(cx, cy, tw, th, occ, pad=0.006):
                    chosen_xy = (cx, cy)
                    break

            if chosen_xy is not None:
                chain_layers = []
                beats = [f"gesture_onset:{gest_ev['kind']}"]

                # Beat 1 & 5: Camera follows hand & shifts speaker slightly toward opposite side, then settles for reaction hold
                if cam_gate.get('allowed'):
                    cam_a = max(0.0, round(g_onset - 0.08, 3))
                    cam_b = min(duration, round(txt_b + 0.38, 3))
                    cf = _safe_camera_focus(
                        face_box,
                        [ax, ay],
                        min(1.16, cam_gate['max_zoom']),
                        cam_a,
                        cam_b,
                        hold_ratio_a=0.26,
                        hold_ratio_b=0.74,
                        motivation=f"gesture_perch:{gest_ev['kind']}",
                    )
                    if cf:
                        chain_layers.append(cf)
                        beats.append('camera_follow_and_space_shift')

                # Check for synchronized eye_widen peak inside [txt_a, txt_b]
                widen_evs = [a for a in acting_events if a['kind'] == 'sudden_eye_widen' and txt_a - 0.12 <= float(a['apex_t']) <= txt_b + 0.10]
                widen_rel = round(float(widen_evs[0]['apex_t']) - txt_a, 3) if widen_evs else round((txt_b - txt_a) * 0.45, 3)

                type_layer = {
                    'op': 'type',
                    'z_role': 'L08_accent_text',
                    'interaction': 'finger_perch',
                    'style': 'emphasis',
                    'text': kw,
                    'size': sz,
                    'color': '#FFFDF7' if gest_ev['kind'] == 'pinch_emphasis' else pal['accent'],
                    'a': txt_a,
                    'b': txt_b,
                    'easing': 'spring_out',
                    'keys': _damped_finger_perch_keys(rows, gest_ev['side'], txt_a, txt_b, chosen_xy[0], chosen_xy[1], [ax, ay], widen_rel),
                }
                beats.append(f'finger_perch_pop:{kw}')
                if widen_evs:
                    beats.append('expression_widen_scale_peak')

                # Beat 4: Palm sweep directional wipe exit!
                if sweep:
                    sw_start_rel = _clamp(float(sweep['onset_t']) - txt_a, 0.16, max(0.18, (txt_b - txt_a) - 0.12))
                    type_layer['wipe_out'] = {
                        'start_rel': round(sw_start_rel, 3),
                        'direction': sweep['direction'],
                        'feather': 0.08,
                    }
                    beats.append(f"palm_sweep_dismiss:{sweep['direction']}")

                if duration - txt_b >= 0.25:
                    beats.append('reaction_expression_hold')

                chain_layers.append(type_layer)
                emit('gesture_perch_sweep', chain_layers, beats, weight=5.25 if pinch_evs else 4.05, tier=3 if pinch_evs else 2)

    # =========================================================================
    # ARCHETYPE 4: Circular Gesture Around-Hand Arc Typography (M18.8.4 绕手排字)
    # =========================================================================
    circ_evs = [a for a in acting_events if a['kind'] == 'circular_loop']
    if circ_evs and kw and 2 <= len(kw) <= 6:
        cev = circ_evs[0]
        ca = _clamp(max(float(cev['onset_t']), cue - 0.12), 0.06, duration - 0.55)
        cb = _clamp(max(float(cev['release_t']) + 0.32, ca + 0.95), ca + 0.55, duration - 0.06)
        arc_pts = cev.get('arc_points') or []
        occ = _protected_boxes(rows, ca, cb)
        if len(arc_pts) >= 3 and cb - ca >= 0.50:
            # Interpolate glyph positions & tangent angles along measured gesture curve
            pts_arr = np.asarray(arc_pts, dtype=np.float64)
            t_src = np.linspace(0.0, 1.0, len(pts_arr))
            t_dst = np.linspace(0.08, 0.92, len(kw))
            xs = np.interp(t_dst, t_src, pts_arr[:, 0])
            ys = np.interp(t_dst, t_src, pts_arr[:, 1]) - 0.055  # Offset slightly above finger path
            sz = min(88, max(60, int(460 / len(kw))))
            glyph_layers = []
            for gi, ch in enumerate(kw):
                gx = _clamp(float(xs[gi]), 0.10, 0.90)
                gy = _clamp(float(ys[gi]), 0.10, 0.65)
                if _boxes_overlap(gx, gy, 0.09, 0.08, occ, pad=0.004):
                    glyph_layers = []
                    break
                dx_t = (xs[min(len(kw) - 1, gi + 1)] - xs[max(0, gi - 1)])
                dy_t = (ys[min(len(kw) - 1, gi + 1)] - ys[max(0, gi - 1)])
                ang = _clamp(math.degrees(math.atan2(dy_t, max(0.03, abs(dx_t)))) * 0.45, -16.0, 16.0)
                ga = round(ca + gi * 0.065, 3)
                if ga >= cb - 0.20:
                    break
                glyph_layers.append({
                    'op': 'type',
                    'z_role': 'L08_accent_text',
                    'interaction': 'around_hand_arc',
                    'style': 'emphasis',
                    'text': ch,
                    'size': sz,
                    'color': pal['accent'],
                    'a': ga,
                    'b': round(cb, 3),
                    'easing': 'spring_out',
                    'keys': [
                        [0.0, round(gx, 4), round(gy + 0.02, 4), 0.72, round(ang - 6.0, 1), 0.0],
                        [0.16, round(gx, 4), round(gy, 4), 1.0, round(ang, 1), 1.0],
                    ],
                })
            if len(glyph_layers) == len(kw):
                emit('around_hand_arc', glyph_layers, ['hand_circle_onset', f'arc_path_type:{kw}', 'arc_settle'], weight=4.65, tier=3)

    # =========================================================================
    # ARCHETYPE 5: Hesitation Push -> Gaze Hold -> Verdict Pullback & 4-Corner Scatter (Reference 207.8s 心甘情愿)
    # =========================================================================
    if (emotion_info.get('has_hesitation_lead') or emotion_info['emotion'] in ('hesitation', 'reversal_verdict')) and duration >= 1.65 and cue >= 0.55 and cam_gate.get('allowed'):
        z_hes = min(1.32, max(1.16, cam_gate['max_zoom']))
        f_mid = [round(fx + fw * 0.5, 4), round(fy + fh * 0.46, 4)]
        push_end = round(_clamp(cue + 0.14, 0.65, duration - 0.25), 3)
        # Beat 1: Abrupt push-in on leading hesitation ("哎")
        # Beat 2: Hold steady close-up on setup ("这个钱…")
        # Beat 3: Snap pullback to medium shot right at `cue` ("心甘情愿")!
        focus_layer = {
            'op': 'focus',
            'z_role': 'camera',
            'a': 0.03,
            'b': push_end,
            'easing': 'expo_punch',
            'motivation': 'hesitation_push_then_verdict_pullback',
            'keys': [
                [0.0, f_mid[0], f_mid[1], 1.0, 0.0, 1.0],
                [0.14, f_mid[0], f_mid[1], round(z_hes, 3), 0.0, 1.0],
                [round(max(0.28, cue - 0.05), 3), f_mid[0], f_mid[1], round(z_hes, 3), 0.0, 1.0],
                [round(push_end - 0.03, 3), f_mid[0], f_mid[1], 1.0, 0.0, 1.0],
            ],
        }
        chain_layers = [focus_layer]
        beats = ['hesitation_close_push', 'suspense_gaze_hold', 'verdict_medium_pullback']

        verdict_a = round(_clamp(cue - 0.02, 0.35, duration - 0.45), 3)
        verdict_b = round(min(duration - 0.05, max(verdict_a + 0.65, verdict_a + 1.35)), 3)
        occ_v = _protected_boxes(rows, verdict_a, verdict_b)

        if len(kw) == 4 and verdict_b - verdict_a >= 0.45:
            # 4-Corner radial scatter from center on pullback!
            corners = [(0.15, 0.16), (0.85, 0.16), (0.15, 0.605), (0.85, 0.605)]
            if all(not _boxes_overlap(cx, cy, 0.15, 0.10, occ_v, pad=0.002) for cx, cy in corners):
                for idx_c, (ch, (cx, cy)) in enumerate(zip(kw, corners)):
                    sx = round(0.50 + (cx - 0.50) * 0.42, 4)
                    sy = round(0.38 + (cy - 0.38) * 0.42, 4)
                    chain_layers.append({
                        'op': 'type',
                        'z_role': 'L08_accent_text',
                        'interaction': 'emotion_scatter_gather',
                        'style': 'corner',
                        'text': ch,
                        'size': 122,
                        'color': '#FFFDF7' if idx_c < 2 else pal['accent'],
                        'a': round(verdict_a + idx_c * 0.035, 3),
                        'b': verdict_b,
                        'easing': 'expo_punch',
                        'keys': [
                            [0.0, sx, sy, 0.68, -4.0 if idx_c % 2 == 0 else 4.0, 0.0],
                            [0.18, cx, cy, 1.0, 0.0, 1.0],
                        ],
                    })
                beats.append(f'four_corner_scatter:{kw}')
        elif 2 <= len(kw) <= 6 and verdict_b - verdict_a >= 0.45:
            # Scatter-to-gather convergence or dual-wing split
            cy_v = 0.155 if fy > 0.23 else 0.615
            if not _boxes_overlap(0.5, cy_v, 0.55, 0.09, occ_v):
                chain_layers.append({
                    'op': 'type',
                    'z_role': 'L08_accent_text',
                    'interaction': 'emotion_scatter_gather',
                    'style': 'emphasis',
                    'text': kw,
                    'size': min(102, int(620 / len(kw))),
                    'color': pal['accent'],
                    'a': verdict_a,
                    'b': verdict_b,
                    'easing': 'expo_punch',
                    'keys': [[0.0, 0.50, round(cy_v + 0.03, 4), 1.24, 0.0, 0.0], [0.16, 0.50, cy_v, 1.0, 0.0, 1.0]],
                })
                beats.append(f'verdict_converge:{kw}')

        emit('hesitation_verdict_chain', chain_layers, beats, weight=5.15, tier=3)

    # =========================================================================
    # ARCHETYPE 6: Depth Interleave (人物前后景穿插 + 21-Point Foreground Hand Occlusion)
    # =========================================================================
    if matte_ok and kw and 2 <= len(kw) <= 6 and (
        any(a['kind'] == 'point_to_camera' for a in acting_events)
        or event.get('intent') in ('introduce', 'result', 'contrast')
    ):
        da = round(_clamp(cue - 0.10, 0.0, duration - 0.78), 3)
        db = round(_clamp(da + min(1.55, 0.72 + 0.13 * len(kw)), da + 0.72, duration - 0.04), 3)
        if shot_index == 0 and event.get('intent') == 'introduce' and cue < 0.35:
            da, db = 0.0, round(min(duration, 1.95), 3)
        if db - da >= 0.68:
            has_fg_hand = any(r.get('hands') for r in rows if da <= float(r['t']) <= db)
            depth_layer = {
                'op': 'depth',
                'z_role': 'L01_L02_L05',
                'a': da,
                'b': db,
                'room_retreat': 0.115,
                'bg_blur': 8,
                'dim': 0.84,
                'edge': False,
                'hand_foreground': has_fg_hand,
                'easing': 'expo_punch',
            }
            # Place behind-person typography in upper headroom or split shoulder voids, interleaved behind head/shoulders & behind foreground hand!
            cy_b = _clamp(fy - 0.045, 0.135, 0.24) if fy > 0.20 else 0.25
            sz_b = min(168, max(96, int(740 / len(kw))))
            type_b = {
                'op': 'type',
                'z_role': 'L03_env_text',
                'interaction': 'depth_interleave',
                'style': 'headline',
                'text': kw,
                'size': sz_b,
                'color': pal['accent'],
                'behind': True,
                'hand_occlude': has_fg_hand,
                'a': round(da + 0.05, 3),
                'b': db,
                'easing': 'expo_punch',
                'keys': [[0.0, 0.50, round(cy_b + 0.028, 4), 0.86, 0.0, 0.0], [0.20, 0.50, round(cy_b, 4), 1.0, 0.0, 1.0]],
            }
            beats = ['person_rvm_isolate', 'room_retreat_parallax', f'behind_depth_type:{kw}']
            if has_fg_hand:
                beats.append('foreground_hand_interleave_L07')
            emit('depth_interleave_chain', [depth_layer, type_b], beats, weight=4.15 if has_fg_hand else 3.65, tier=2)

    # =========================================================================
    # ARCHETYPE 7: Expression Halo / Suspense Reveal Crown (M18.8.4 表情周围创意排版)
    # =========================================================================
    if kw and 2 <= len(kw) <= 7 and (
        emotion_info['emotion'] in ('snark_aside', 'self_deprecation', 'rhetorical', 'proud_smug', 'reversal_verdict')
        or any(a['kind'] in ('reach_down_reveal', 'head_tilt_frown', 'sudden_eye_widen') for a in acting_events)
    ):
        ha = round(_clamp(cue - 0.06, 0.0, duration - 0.55), 3)
        hb = round(_clamp(ha + min(1.38, 0.56 + 0.13 * len(kw)), ha + 0.48, duration - 0.05), 3)
        occ_h = _protected_boxes(rows, ha, hb)
        roll_deg = float(face_at_cue['pose'].get('roll', 0.0))
        chain_layers = []
        beats = []

        if any(a['kind'] == 'reach_down_reveal' for a in acting_events):
            beats.append('reach_down_suspense_space')
            if cam_gate.get('allowed'):
                cf = _safe_camera_focus(face_box, face_at_cue['center'], min(1.14, cam_gate['max_zoom']), max(0.0, ha - 0.12), min(duration, hb + 0.15), motivation='reveal_rise_focus')
                if cf:
                    chain_layers.append(cf)
                    beats.append('reveal_rise_push')

        if fy >= 0.235 and len(kw) <= 6:
            # Shallow head-pose-aware overhead arc ("真爱粉" crown!)
            sz_h = min(108, int(720 / len(kw)))
            cy_arc = _clamp(fy - 0.125, 0.105, 0.21)
            f_cx = _clamp(fx + fw * 0.5, 0.30, 0.70)
            arc_layers = []
            for gi, ch in enumerate(kw):
                u = gi - (len(kw) - 1) * 0.5
                px = _clamp(f_cx + u * (sz_h * 1.05 / 1080.0), 0.10, 0.90)
                py = cy_arc + 0.036 * ((u / max(0.5, (len(kw) - 1) * 0.5)) ** 2)
                if _boxes_overlap(px, py, 0.12, 0.095, occ_h, pad=0.004):
                    arc_layers = []
                    break
                ang = round(_clamp(-u * 5.2 + roll_deg * 0.25, -18.0, 18.0), 1)
                arc_layers.append({
                    'op': 'type',
                    'z_role': 'L08_accent_text',
                    'interaction': 'expression_halo',
                    'style': 'aside',
                    'text': ch,
                    'size': sz_h,
                    'color': '#FFE9AC' if emotion_info['emotion'] in ('snark_aside', 'rhetorical') else '#FFFDF7',
                    'a': round(ha + gi * 0.03, 3),
                    'b': hb,
                    'easing': 'spring_out',
                    'keys': [[0.0, round(px, 4), round(py + 0.018, 4), 0.78, ang, 0.0], [0.15, round(px, 4), round(py, 4), 1.0, ang, 1.0]],
                })
            if len(arc_layers) == len(kw):
                chain_layers.extend(arc_layers)
                beats.append(f'expression_halo_arc:{kw}')
                emit('expression_halo_chain', chain_layers, beats, weight=3.85, tier=2)

        if not chain_layers or len(beats) <= 1:
            # Cheek-side tilted expression aside (for tight framing where head touches top!)
            sz_s = min(84, max(58, int(380 / max(1.8, len(kw)))))
            tw_s = (len(kw) + 0.35) * sz_s / 1080.0
            side_x = (fx - tw_s * 0.55 - 0.03) if (fx + fw * 0.5) >= 0.5 else (fx + fw + tw_s * 0.55 + 0.03)
            side_x = _clamp(side_x, 0.07 + tw_s * 0.5, 0.93 - tw_s * 0.5)
            side_y = _clamp(fy + fh * 0.36, 0.16, 0.61)
            if not _boxes_overlap(side_x, side_y, tw_s, (sz_s + 26) / 1920.0, occ_h, pad=0.005):
                tilt_ang = round(_clamp(roll_deg * 0.35 + (-4.0 if side_x < 0.5 else 4.0), -12.0, 12.0), 1)
                aside_l = {
                    'op': 'type',
                    'z_role': 'L08_accent_text',
                    'interaction': 'expression_halo',
                    'style': 'aside',
                    'text': kw,
                    'size': sz_s,
                    'color': '#FFE9AC',
                    'a': ha,
                    'b': hb,
                    'easing': 'spring_out',
                    'keys': [[0.0, round(side_x, 4), round(side_y + 0.018, 4), 0.78, tilt_ang, 0.0], [0.15, round(side_x, 4), round(side_y, 4), 1.0, tilt_ang, 1.0]],
                }
                emit('expression_halo_chain', [aside_l], [f'cheek_expression_aside:{kw}'], weight=3.25, tier=2)

    return options
