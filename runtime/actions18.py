"""M18.1 Composable Editing Actions Compiler & 4-Way Aesthetic Self-Checker.

Implements all 8 categories x 4 actions (32 composable operators):
- 人物 (person):   person_freeze, person_isolate, person_outline, person_advance
- 空间 (space):    bg_pullback, parallax_drift, space_expand, local_dof
- 商品 (product):  object_extract, object_showcase, hand_follow_pop, multi_object_array
- 文字 (type):     behind_giant_type, along_object_type, occluded_interleave, token_emphasis
- 镜头 (camera):   action_follow, gaze_lead, detail_focus, emotion_push_pull
- 转场 (bridge):   action_match_cut, occlusion_wipe, gesture_wipe, object_relay
- 情绪 (emotion):  sudden_freeze, rhythm_break, contrast_drop, reaction_hold
- 信息 (info):     before_after_split, multi_view_grid, evidence_magnify

Causal Guardrail:
Actions requiring real gestures, physical objects, or prior attempts automatically verify scene18
evidence; if absent in raw footage, they degrade gracefully instead of fabricating motion/assets.
"""
from __future__ import annotations
import json
import math
import re
from tokens18 import EDITORIAL_PALETTES

ACTION_CATALOG = {
    # 1. 人物
    'person_freeze':       {'category': 'person',     'label': '人物定格',     'needs': 'person'},
    'person_isolate':      {'category': 'person',     'label': '人物抽离',     'needs': 'matte'},
    'person_outline':      {'category': 'person',     'label': '轮廓强调',     'needs': 'matte_or_object'},
    'person_advance':      {'category': 'person',     'label': '人物前移',     'needs': 'matte'},
    # 2. 空间
    'bg_pullback':         {'category': 'space',      'label': '背景后退',     'needs': 'matte'},
    'parallax_drift':      {'category': 'space',      'label': '视差运动',     'needs': 'matte'},
    'space_expand':        {'category': 'space',      'label': '空间展开',     'needs': 'matte'},
    'local_dof':           {'category': 'space',      'label': '局部景深',     'needs': 'matte'},
    # 3. 商品
    'object_extract':      {'category': 'product',    'label': '实物提取',     'needs': 'object'},
    'object_showcase':     {'category': 'product',    'label': '独立陈列',     'needs': 'object'},
    'hand_follow_pop':     {'category': 'product',    'label': '跟手出现',     'needs': 'hand'},
    'multi_object_array':  {'category': 'product',    'label': '多商品排列',   'needs': 'multi_object'},
    # 4. 文字
    'behind_giant_type':   {'category': 'typography', 'label': '人物背后大字', 'needs': 'matte'},
    'along_object_type':   {'category': 'typography', 'label': '沿物体排版',   'needs': 'object'},
    'occluded_interleave': {'category': 'typography', 'label': '遮挡穿插',     'needs': 'matte'},
    'token_emphasis':      {'category': 'typography', 'label': '分词强调',     'needs': 'voice'},
    # 5. 镜头
    'action_follow':       {'category': 'camera',     'label': '动作跟随',     'needs': 'hand_or_object'},
    'gaze_lead':           {'category': 'camera',     'label': '视线引导',     'needs': 'person'},
    'detail_focus':        {'category': 'camera',     'label': '局部聚焦',     'needs': 'any'},
    'emotion_push_pull':   {'category': 'camera',     'label': '情绪推拉',     'needs': 'person'},
    # 6. 转场
    'action_match_cut':    {'category': 'transition', 'label': '动作匹配',     'needs': 'any'},
    'occlusion_wipe':      {'category': 'transition', 'label': '遮挡转场',     'needs': 'any'},
    'gesture_wipe':        {'category': 'transition', 'label': '手势擦除',     'needs': 'hand'},
    'object_relay':        {'category': 'transition', 'label': '对象接力',     'needs': 'object'},
    # 7. 情绪
    'sudden_freeze':       {'category': 'emotion',    'label': '突然静止',     'needs': 'any'},
    'rhythm_break':        {'category': 'emotion',    'label': '节奏中断',     'needs': 'voice'},
    'contrast_drop':       {'category': 'emotion',    'label': '反差回落',     'needs': 'any'},
    'reaction_hold':       {'category': 'emotion',    'label': '反应镜头',     'needs': 'person'},
    # 8. 信息
    'before_after_split':  {'category': 'info',       'label': '前后对照',     'needs': 'comparison'},
    'multi_view_grid':     {'category': 'info',       'label': '多画面并列',   'needs': 'multi_moment'},
    'evidence_magnify':    {'category': 'info',       'label': '局部证据放大', 'needs': 'object_or_roi'},
}


def filter_executable_actions(moment: dict, scene_info: dict) -> list[str]:
    """Pre-filter actions that have genuine visual/audio evidence in this moment (for Weak-Model safety)."""
    matte_ok = 0.12 <= float(moment.get('matte_coverage', scene_info.get('person', {}).get('matte_coverage', 0.0))) <= 0.90
    has_person = bool(scene_info.get('person', {}).get('present', True))
    has_obj = bool(moment.get('has_verified_object') or scene_info.get('has_verified_object'))
    multi_obj = len(scene_info.get('objects', [])) >= 2
    has_hand = bool(moment.get('has_hand_motion') or scene_info.get('has_hand_motion'))

    allowed = []
    for name, meta in ACTION_CATALOG.items():
        need = meta['needs']
        ok = (
            need in ('any', 'voice')
            or (need == 'person' and has_person)
            or (need == 'matte' and matte_ok)
            or (need == 'matte_or_object' and (matte_ok or has_obj))
            or (need == 'object' and has_obj)
            or (need == 'multi_object' and multi_obj)
            or (need == 'hand' and has_hand)
            or (need == 'hand_or_object' and (has_hand or has_obj))
            or (need == 'object_or_roi' and (has_obj or has_hand))
            or (need == 'comparison' and float(scene_info.get('duration', 0)) >= 3.0)
            or (need == 'multi_moment' and len(scene_info.get('creative_moments', [])) >= 2)
        )
        if ok:
            allowed.append(name)
    return allowed


def _extract_short_keyword(shot: dict, lines: list[list]) -> str:
    explicit = (shot.get('keyword') or shot.get('word') or '').strip()
    if explicit:
        return explicit[:10]
    joined = ''.join(x[2] for x in lines)
    m_num = re.search(r'(¥?\d+(?:\.\d+)?\s*(?:折|元|块|个|种|次|分钟|小时)?)', joined)
    if m_num:
        return m_num.group(1).strip()[:8]
    for pat in ('心甘情愿', '反复回购', '实在没招', '真爱粉', '进货', '真香', '离谱', '居然', '重点'):
        if pat in joined:
            return pat
    # Take punchiest final clause token (2-4 chars)
    clean = re.sub(r'[^\u4e00-\u9fffa-zA-Z0-9]', '', lines[-1][2] if lines else '')
    tail = clean[-4:] if len(clean) >= 4 else clean
    tail = re.sub(r'^[种个款件张条的了是用把去在和]+', '', tail)
    return tail or clean[-3:]


def compile_shot_actions(shot: dict, scene_info: dict | None, all_scenes: dict | None = None) -> tuple[list[dict], list[str], list[dict]]:
    """Compile high-level composable `actions` (plus any explicit `layers`) into concrete Z-ordered layers.

    Returns: (compiled_layers, degraded_notes, sound_cues)
    """
    existing = []
    if shot.get('layers_json'):
        existing = json.loads(shot['layers_json']) if isinstance(shot['layers_json'], str) else list(shot['layers_json'])
    elif shot.get('layers'):
        existing = list(shot['layers'])

    requested = list(shot.get('actions') or [])
    if not requested:
        return existing, [], []

    lines = shot.get('lines') or []
    shot_start_s = float(lines[0][0]) if lines else 0.0
    shot_end_s = float(lines[-1][1]) if lines else (shot_start_s + 2.5)
    dur = max(0.6, round(shot_end_s - shot_start_s, 3))

    scene_info = scene_info or {}
    pal_name = scene_info.get('environment', {}).get('editorial_palette_name', 'warm_studio')
    pal = EDITORIAL_PALETTES.get(pal_name, EDITORIAL_PALETTES['warm_studio'])

    # Locate matching creative moment for causal anchors & safe zones
    first_idx = int(shot.get('first', 0))
    moments = scene_info.get('creative_moments', [])
    moment = next((m for m in moments if m.get('sentence_index') == first_idx), moments[0] if moments else {})
    safe = moment.get('safe_zones') or scene_info.get('environment', {}).get('depth_planes', {}).get('default_safe_zones') or {}
    behind_band = safe.get('behind_head_band', {})
    top_touch = bool(safe.get('edge_flags', {}).get('top_touch', False))
    matte_cov = float(scene_info.get('person', {}).get('matte_coverage', 0.48))
    matte_ok = 0.10 <= matte_cov <= 0.92

    active_objs = moment.get('active_objects') or [
        {
            'track_id': o['track_id'],
            'category': o['category'],
            'box': o['best_box'],
            'showcase_t': o['lifecycle']['showcase_peak_t'],
            'ocr_labels': o.get('ocr_labels', []),
        }
        for o in scene_info.get('objects', [])
        if o['lifecycle']['first_seen_t'] <= shot_end_s + 0.3 and o['lifecycle']['handoff_or_exit_t'] >= shot_start_s - 0.3
    ]
    hand_pt = moment.get('hand_anchor')
    gaze_vec = scene_info.get('person', {}).get('gaze', {}).get('vector', [0.0, 0.0])

    layers = list(existing)
    notes = []
    sound_cues = []
    emitted_fg_texts = {l.get('text') for l in layers if l.get('op') == 'type' and not l.get('behind')}
    placed_crop_centers: list[tuple[float, float]] = []
    kw = _extract_short_keyword(shot, lines)
    secondary_kw = (shot.get('sub_keyword') or '').strip()[:12]
    easing_default = shot.get('easing') or 'emphasized_decel'
    ecu_no_behind_void = matte_cov > 0.78 and max(
        float(behind_band.get('left_shoulder_void', 0.0)),
        float(behind_band.get('right_shoulder_void', 0.0)),
    ) < 0.34
    # In ECU selfies where curly hair fills top rows, 2-char giant type still fits cleanly in neck-shoulder lateral voids (y ~ 0.46)!
    ecu_neck_split_ok = ecu_no_behind_void and matte_cov <= 0.93 and len(kw) == 2

    # Coalesce spatial / depth layer if any person/space separation action is requested
    depth_actions = {'person_isolate', 'person_advance', 'bg_pullback', 'parallax_drift', 'space_expand', 'local_dof', 'behind_giant_type', 'occluded_interleave'}
    wants_depth = bool(depth_actions.intersection(requested))
    wants_outline = 'person_outline' in requested

    if wants_depth:
        if not matte_ok:
            notes.append('人物抠像占比不在安全区间，自动退化为轻微光学景别推进，避免边缘崩坏')
            if 'detail_focus' not in requested:
                requested.append('detail_focus')
        elif not any(l.get('op') == 'depth' for l in layers):
            bg_from = 1.30 if 'bg_pullback' in requested else (1.14 if 'parallax_drift' in requested else 1.06)
            bg_to = 1.00
            bg_blur = 25 if 'local_dof' in requested else 19
            # CRITICAL VFX RULE: if top of head touches top border, NEVER shrink < 1.0 (avoids flat cut line!)
            if 'person_advance' in requested:
                subj_from, subj_to = 1.00, 1.07
            elif top_touch:
                subj_from, subj_to = 1.00, 1.02
            else:
                rec_s = float(behind_band.get('recommended_subject_scale', 0.94))
                subj_from, subj_to = 1.00, max(0.88, min(1.02, rec_s))
            dx = -0.025 if 'parallax_drift' in requested else 0.0
            a_t = min(0.18, dur * 0.1)
            b_t = max(a_t + 0.45, dur - 0.08)
            layers.append({
                'op': 'depth',
                'z_role': 'L01_L02_L05',
                'a': round(a_t, 3),
                'b': round(b_t, 3),
                'subject': round(subj_to, 3),
                'subject_from': round(subj_from, 3),
                'bg_blur': bg_blur,
                'edge': wants_outline,
                'outline_style': shot.get('outline_style', 'glow'),
                'hand_foreground': 'occluded_interleave' in requested,
                'easing': 'expo_punch' if 'bg_pullback' in requested else easing_default,
                'keys': [
                    [0.0, 0.5, 0.5, bg_from, 0.0, 1.0],
                    [min(0.42, (b_t - a_t) * 0.45), round(0.5 + dx, 3), 0.5, bg_to, 0.0, 1.0],
                ],
            })
            if 'bg_pullback' in requested:
                sound_cues.append({'kind': 'air', 'offset': round(a_t, 3), 'gain': 0.85})

    if wants_outline and not wants_depth and matte_ok and not any(l.get('op') == 'depth' for l in layers):
        layers.append({
            'op': 'depth',
            'z_role': 'L05_L06',
            'a': 0.08,
            'b': round(max(0.6, dur - 0.08), 3),
            'subject': 1.0,
            'subject_from': 1.0,
            'bg_blur': 9,
            'dim': 0.76,
            'edge': True,
            'outline_style': shot.get('outline_style', 'solid'),
            'easing': 'emphasized_decel',
            'keys': [[0.0, 0.5, 0.5, 1.03, 0.0, 1.0], [0.28, 0.5, 0.5, 1.0, 0.0, 1.0]],
        })

    # Typography: behind_giant_type / occluded_interleave (with ECU >=60% glyph legibility guard!)
    if ('behind_giant_type' in requested or 'occluded_interleave' in requested) and matte_ok and kw:
        if ecu_no_behind_void and not ecu_neck_split_ok:
            notes.append(f'极特写主体占比 {matte_cov:.2f} 偏满，背后留白不足以保持长词可读，自动转为瑞士网格边角强调排版')
            if 'token_emphasis' not in requested:
                requested.append('token_emphasis')
        else:
            # Delay punchline behind-type until second half if shot is a contrast setup ("本来...但是...")
            joined_txt = ''.join(x[2] for x in lines)
            punch_delay = round(dur * 0.48, 3) if ('本来' in joined_txt or '但是' in joined_txt) and dur >= 2.8 else min(0.24, dur * 0.14)
            a_t = punch_delay
            b_t = max(a_t + 0.5, dur - 0.08)
            interleave = 'occluded_interleave' in requested
            if ecu_neck_split_ok:
                for idx, (ch, cx, cy) in enumerate([(kw[0], 0.17, 0.45), (kw[1], 0.83, 0.45)]):
                    layers.append({
                        'op': 'type',
                        'z_role': 'L03_env_text',
                        'text': ch,
                        'size': 218,
                        'a': round(a_t + idx * 0.09, 3),
                        'b': round(b_t, 3),
                        'color': pal['primary'] if idx == 0 else pal['accent'],
                        'behind': True,
                        'hand_occlude': interleave,
                        'easing': 'expo_punch',
                        'keys': [[0.0, cx, round(cy + 0.03, 3), 0.84, -3.0 if idx == 0 else 3.0, 0.0], [0.22, cx, cy, 1.0, 0.0, 1.0]],
                    })
            elif len(kw) == 4 and re.fullmatch(r'[\u4e00-\u9fff]{4}', kw):
                coords = [(0.20, 0.17), (0.80, 0.17), (0.19, 0.54), (0.81, 0.54)]
                for idx, ch in enumerate(kw):
                    cx, cy = coords[idx]
                    st = round(a_t + idx * 0.07, 3)
                    if st >= b_t - 0.18:
                        break
                    layers.append({
                        'op': 'type',
                        'z_role': 'L03_env_text',
                        'text': ch,
                        'size': 210,
                        'a': st,
                        'b': round(b_t, 3),
                        'color': pal['accent'] if idx >= 2 else pal['primary'],
                        'behind': True,
                        'hand_occlude': interleave,
                        'easing': 'expo_punch',
                        'keys': [[0.0, cx, round(cy + 0.03, 3), 0.84, -3.0 if idx % 2 == 0 else 3.0, 0.0], [0.20, cx, cy, 1.0, 0.0, 1.0]],
                    })
            elif (top_touch or behind_band.get('mode') == 'split_shoulder_grid') and len(kw) == 2:
                lx, ly = behind_band.get('left_anchor', [0.24, 0.21])
                rx, ry = behind_band.get('right_anchor', [0.76, 0.21])
                for idx, (ch, cx, cy) in enumerate([(kw[0], lx, ly), (kw[1], rx, ry)]):
                    layers.append({
                        'op': 'type',
                        'z_role': 'L03_env_text',
                        'text': ch,
                        'size': 226,
                        'a': round(a_t + idx * 0.09, 3),
                        'b': round(b_t, 3),
                        'color': pal['primary'] if idx == 0 else pal['accent'],
                        'behind': True,
                        'hand_occlude': interleave,
                        'easing': 'expo_punch',
                        'keys': [[0.0, cx, round(cy + 0.028, 3), 0.86, -2.0, 0.0], [0.22, cx, cy, 1.0, 0.0, 1.0]],
                    })
            else:
                cy = 0.22 if top_touch else float(behind_band.get('center_y', 0.165))
                cx = 0.29 if (top_touch and behind_band.get('left_shoulder_void', 0.5) >= behind_band.get('right_shoulder_void', 0.5)) else (0.71 if top_touch else 0.50)
                sz = min(196, max(108, round(720 / max(2.5, len(kw)))))
                mid_t = round(a_t + (b_t - a_t) * 0.52, 3) if secondary_kw and (b_t - a_t) > 1.5 else round(b_t, 3)
                layers.append({
                    'op': 'type',
                    'z_role': 'L03_env_text',
                    'text': kw,
                    'size': sz,
                    'a': round(a_t, 3),
                    'b': mid_t,
                    'color': pal['primary'] if secondary_kw else pal['accent'],
                    'behind': True,
                    'hand_occlude': interleave,
                    'easing': 'emphasized_decel',
                    'keys': [[0.0, cx, round(cy + 0.026, 3), 0.88, -2.0, 0.0], [0.22, cx, cy, 1.0, 0.0, 1.0]],
                })
                if secondary_kw and mid_t < b_t - 0.25:
                    layers.append({
                        'op': 'type',
                        'z_role': 'L03_env_text',
                        'text': secondary_kw,
                        'size': min(204, round(sz * 1.08)),
                        'a': round(mid_t - 0.04, 3),
                        'b': round(b_t, 3),
                        'color': pal['accent'],
                        'behind': True,
                        'hand_occlude': interleave,
                        'easing': 'spring_out',
                        'keys': [[0.0, cx, round(cy + 0.026, 3), 0.86, 2.0, 0.0], [0.22, cx, cy, 1.0, 0.0, 1.0]],
                    })

    # Product & Causal Gesture Actions
    if any(a in requested for a in ('object_extract', 'object_showcase', 'multi_object_array', 'evidence_magnify')):
        if not active_objs:
            notes.append('当前片段无已核实实物检测框，跳过实物抠像展示以防虚构画面')
        else:
            targets = active_objs[:2] if 'multi_object_array' in requested else active_objs[:1]
            for idx, ob in enumerate(targets):
                bx, by, bw, bh = ob['box']
                # Place extracted cutout into clear Swiss side slot without covering face
                slot = safe.get('best_callout_slot', {}).get('rect', [0.58, 0.24, 0.34, 0.24])
                tx = round(slot[0] + slot[2] * 0.5, 3) if len(targets) == 1 else (0.28 if idx == 0 else 0.72)
                ty = round(min(0.62, max(0.24, slot[1] + slot[3] * 0.6 + idx * 0.04)), 3)
                a_t = round(min(dur * 0.45, 0.20 + idx * 0.22), 3)
                b_t = round(max(a_t + 0.55, dur - 0.10), 3)
                is_cutout = ('object_extract' in requested or 'object_showcase' in requested) and ('evidence_magnify' not in requested)
                layers.append({
                    'op': 'crop',
                    'z_role': 'L04_product',
                    'source': shot['take'],
                    'sourceTime': round(float(ob['showcase_t']), 3),
                    'rect': [round(v, 4) for v in [bx, by, bw, bh]],
                    'width': 0.38 if len(targets) > 1 else (0.58 if 'evidence_magnify' in requested else 0.44),
                    'cutout': is_cutout,
                    'smart_segment': is_cutout,
                    'a': a_t,
                    'b': b_t,
                    'easing': 'spring_out',
                    'keys': [
                        [0.0, round(bx + bw * 0.5, 3), round(by + bh * 0.5, 3), 0.62, -5.0, 0.0],
                        [0.26, tx, ty, 1.0, -1.5 if idx == 0 else 2.0, 1.0],
                    ],
                })
                placed_crop_centers.append((tx, ty))
                sound_cues.append({'kind': 'tap', 'offset': a_t, 'gain': 0.72})

    def _safe_fg_pill_pos(px: float, py: float) -> tuple[float, float]:
        py = min(0.63, max(0.15, py))
        px = min(0.80, max(0.20, px))
        for cx0, cy0 in placed_crop_centers:
            if abs(px - cx0) < 0.26 and abs(py - cy0) < 0.16:
                py = round(min(0.63, cy0 + 0.18) if cy0 < 0.44 else max(0.16, cy0 - 0.18), 3)
        return round(px, 3), round(py, 3)

    if 'along_object_type' in requested and kw and kw not in emitted_fg_texts:
        if active_objs:
            bx, by, bw, bh = active_objs[0]['box']
            lx, ly = _safe_fg_pill_pos(
                bx + bw * 0.5 + (0.22 if bx < 0.5 else -0.22),
                by + bh * 0.35,
            )
            layers.append({
                'op': 'type',
                'z_role': 'L08_accent_text',
                'text': kw,
                'size': 82,
                'a': 0.22,
                'b': round(max(0.75, dur - 0.12), 3),
                'color': pal['accent'],
                'pill': True,
                'follow': [round(bx + bw * 0.5, 3), round(by + bh * 0.5, 3)],
                'easing': 'spring_out',
                'keys': [[0.0, lx, round(ly + 0.02, 3), 0.85, -4.0, 0.0], [0.22, lx, ly, 1.0, -2.0, 1.0]],
            })
            emitted_fg_texts.add(kw)
        else:
            notes.append('无实物边界可供沿物排版，自动转为瑞士网格侧栏分词强调')
            if 'token_emphasis' not in requested:
                requested.append('token_emphasis')

    if 'hand_follow_pop' in requested and kw and kw not in emitted_fg_texts:
        if hand_pt:
            hx, hy = hand_pt
            px, py = _safe_fg_pill_pos(hx + (0.16 if hx < 0.5 else -0.16), hy - 0.08)
            layers.append({
                'op': 'type',
                'z_role': 'L08_accent_text',
                'text': kw,
                'size': 86,
                'a': 0.16,
                'b': round(max(0.7, min(dur - 0.1, 2.2)), 3),
                'color': pal['accent'],
                'pill': True,
                'follow': [round(hx, 3), round(hy, 3)],
                'easing': 'spring_out',
                'keys': [[0.0, px, round(py + 0.025, 3), 0.78, -3.0, 0.0], [0.20, px, py, 1.0, 0.0, 1.0]],
            })
            emitted_fg_texts.add(kw)
            sound_cues.append({'kind': 'tap', 'offset': 0.16, 'gain': 0.65})
        else:
            notes.append('未检出显著手部轨迹，取消跟手弹窗以避免悬空假动作')

    if 'token_emphasis' in requested and kw and kw not in emitted_fg_texts:
        slot = safe.get('best_callout_slot', {}).get('rect', [0.60, 0.18, 0.32, 0.12])
        cx, cy = _safe_fg_pill_pos(slot[0] + slot[2] * 0.5, slot[1] + slot[3] * 0.5)
        layers.append({
            'op': 'type',
            'z_role': 'L08_accent_text',
            'text': kw,
            'size': 92,
            'a': round(min(0.30, dur * 0.18), 3),
            'b': round(max(0.80, dur - 0.12), 3),
            'color': pal['accent'],
            'pill': True,
            'easing': 'emphasized_decel',
            'keys': [[0.0, cx, round(cy + 0.022, 3), 0.88, -2.0, 0.0], [0.20, cx, cy, 1.0, 0.0, 1.0]],
        })
        emitted_fg_texts.add(kw)

    # Camera & Rhythm Actions
    if 'action_follow' in requested or 'object_relay' in requested:
        anchor = (
            [round(active_objs[0]['box'][0] + active_objs[0]['box'][2] * 0.5, 3), round(active_objs[0]['box'][1] + active_objs[0]['box'][3] * 0.5, 3)]
            if active_objs else (hand_pt if hand_pt else None)
        )
        if anchor:
            end_t = round(max(0.8, min(dur - 0.08, 2.4)), 3)
            layers.append({
                'op': 'focus',
                'z_role': 'camera',
                'a': 0.06,
                'b': end_t,
                'follow': anchor,
                'easing': 'emphasized_decel',
                'keys': [
                    [0.0, anchor[0], anchor[1], 1.0, 0.0, 1.0],
                    [round(end_t * 0.28, 3), anchor[0], anchor[1], 1.18, 0.0, 1.0],
                    [round(end_t * 0.76, 3), anchor[0], anchor[1], 1.18, 0.0, 1.0],
                    [round(end_t - 0.06, 3), anchor[0], anchor[1], 1.0, 0.0, 1.0],
                ],
            })
        else:
            notes.append('无手势/实物焦点可跟随，保持稳定机位')

    elif 'emotion_push_pull' in requested:
        face_b = scene_info.get('person', {}).get('primary_face_box') or [0.3, 0.22, 0.4, 0.35]
        fx, fy = round(face_b[0] + face_b[2] * 0.5, 3), round(face_b[1] + face_b[3] * 0.48, 3)
        p_start = round(min(dur * 0.32, 0.75), 3)
        p_end = round(min(dur - 0.12, p_start + min(1.35, dur * 0.52)), 3)
        span = max(0.45, p_end - p_start)
        layers.append({
            'op': 'focus',
            'z_role': 'camera',
            'a': p_start,
            'b': p_end,
            'easing': 'expo_punch',
            'keys': [
                [0.0, fx, fy, 1.0, 0.0, 1.0],
                [round(span * 0.18, 3), fx, fy, 1.21, 0.0, 1.0],
                [round(span * 0.74, 3), fx, fy, 1.21, 0.0, 1.0],
                [round(span, 3), fx, fy, 1.0, 0.0, 1.0],
            ],
        })
        sound_cues.append({'kind': 'tap', 'offset': p_start, 'gain': 0.8})

    elif 'detail_focus' in requested or 'gaze_lead' in requested:
        fx = round(0.5 + float(gaze_vec[0]) * 0.14, 3) if 'gaze_lead' in requested else 0.5
        fy = 0.42
        if active_objs and 'detail_focus' in requested:
            b = active_objs[0]['box']
            fx, fy = round(b[0] + b[2] * 0.5, 3), round(b[1] + b[3] * 0.5, 3)
        layers.append({
            'op': 'focus',
            'z_role': 'camera',
            'a': 0.08,
            'b': round(max(0.7, dur - 0.1), 3),
            'easing': 'smooth_in_out',
            'keys': [
                [0.0, fx, fy, 1.0, 0.0, 1.0],
                [0.35, fx, fy, 1.11, 0.0, 1.0],
                [round(max(0.45, dur - 0.35), 3), fx, fy, 1.11, 0.0, 1.0],
                [round(max(0.55, dur - 0.18), 3), fx, fy, 1.0, 0.0, 1.0],
            ],
        })

    # Emotion & Info & Transition Operators
    if 'person_freeze' in requested or 'sudden_freeze' in requested:
        fz_at = round(min(dur * 0.48, max(0.25, dur - 0.65)), 3)
        layers.append({
            'op': 'freeze',
            'z_role': 'emotion',
            'a': fz_at,
            'b': round(min(dur - 0.06, fz_at + 0.28), 3),
            'contrast_boost': 'sudden_freeze' in requested,
        })

    if 'contrast_drop' in requested:
        c_at = round(min(dur * 0.42, 0.8), 3)
        layers.append({
            'op': 'grade_pulse',
            'z_role': 'emotion',
            'a': c_at,
            'b': round(min(dur - 0.08, c_at + 0.75), 3),
            'desaturate': 0.55,
        })

    if 'rhythm_break' in requested:
        sound_cues.append({'kind': 'bgm_duck_void', 'offset': 0.0, 'duration': round(min(dur, 2.6), 3)})

    if 'before_after_split' in requested and float(scene_info.get('duration', 0)) >= 2.5:
        ref_t = max(0.2, round(shot_start_s * 0.35, 3)) if shot_start_s > 1.5 else round(min(float(scene_info.get('duration', 3.0)) - 0.3, shot_end_s - 0.25), 3)
        if abs(ref_t - shot_start_s) >= 0.6:
            layers.append({
                'op': 'crop',
                'z_role': 'L04_product',
                'source': shot['take'],
                'sourceTime': ref_t,
                'rect': [0.18, 0.14, 0.64, 0.52],
                'width': 0.40,
                'cutout': False,
                'a': 0.24,
                'b': round(max(0.85, min(dur - 0.12, 2.3)), 3),
                'easing': 'emphasized_decel',
                'keys': [[0.0, 0.25, 0.40, 0.78, -2.0, 0.0], [0.24, 0.25, 0.37, 1.0, 0.0, 1.0]],
            })
        else:
            notes.append('同镜头前后状态间隔过短，省略强行前后分屏')

    if 'multi_view_grid' in requested:
        other_moments = [m for m in moments if abs(m['mid_t'] - moment.get('mid_t', -9)) > 1.4]
        if len(other_moments) >= 2:
            for gi, om in enumerate(other_moments[:2]):
                layers.append({
                    'op': 'crop',
                    'z_role': 'L04_product',
                    'source': shot['take'],
                    'sourceTime': round(float(om['mid_t']), 3),
                    'rect': [0.16, 0.12, 0.68, 0.56],
                    'width': 0.34,
                    'cutout': False,
                    'a': round(0.12 + gi * 0.14, 3),
                    'b': round(min(dur - 0.15, 1.45), 3),
                    'easing': 'spring_out',
                    'keys': [[0.0, 0.24 + gi * 0.52, 0.36, 0.72, -3.0 + gi * 6.0, 0.0], [0.20, 0.24 + gi * 0.52, 0.33, 1.0, 0.0, 1.0]],
                })
        else:
            notes.append('素材中不存在多次真实尝试片段，严禁虚构失败过程，已取消多画面并列')

    for wipe_act, wipe_dir in (('occlusion_wipe', 'occlusion'), ('gesture_wipe', 'gesture'), ('action_match_cut', 'match')):
        if wipe_act in requested:
            if wipe_act == 'gesture_wipe' and not hand_pt:
                notes.append('无手势挥动证据，手势擦除自动降级为干净切镜')
                continue
            layers.append({
                'op': 'transition',
                'z_role': 'transition',
                'kind': wipe_dir,
                'a': 0.0,
                'b': min(0.32, dur * 0.25),
                'direction': 'left' if (hand_pt and hand_pt[0] < 0.5) else 'right',
            })

    return layers, notes, sound_cues


def audit_aesthetics(events: list[dict], scenes_by_take: dict) -> dict:
    """4-Way Aesthetic, Occlusion, Composition & Rhythm Validator before final master render."""
    issues = []
    shot_reports = []
    dense_consecutive = 0

    for idx, e in enumerate(events):
        if e.get('evidence_take') and not e.get('picture_take'):
            issues.append(dict(shot_index=idx,take=e['take'],dimension='evidence',severity='warn',
                               detail='补画面缺少连续动作证据，保留原口播，请核对'))
        take_scene = scenes_by_take.get(e.get('picture_take',e['take']), {})
        face_box = take_scene.get('person', {}).get('primary_face_box')
        layers = e.get('layers', [])
        dur = (e['end'] - e['start']) / 30.0

        fg_overlays = [l for l in layers if l.get('op') in ('type', 'crop') and not l.get('behind')]
        if len(fg_overlays) >= 2 or any(l.get('op') == 'depth' for l in layers):
            dense_consecutive += 1
        else:
            dense_consecutive = 0

        face_collisions = []
        caption_collisions = []
        for j, l in enumerate(layers):
            if l.get('behind') or l.get('op') not in ('type', 'crop'):
                continue
            ks = l.get('keys') or [[0, l.get('x', 0.5), l.get('y', 0.5), 1, 0, 1]]
            _, lx, ly, *_ = ks[-1]
            lw = float(l.get('width', 0.28 if l.get('op') == 'type' else 0.45))
            lh = 0.10 if l.get('op') == 'type' else lw * 0.75
            lbox = [lx - lw * 0.5, ly - lh * 0.5, lw, lh]
            if face_box:
                fx, fy, fw, fh = face_box
                # Inner facial features core (eyes/nose/mouth)
                core = [fx + fw * 0.12, fy + fh * 0.15, fw * 0.76, fh * 0.72]
                ix0, iy0 = max(lbox[0], core[0]), max(lbox[1], core[1])
                ix1, iy1 = min(lbox[0] + lbox[2], core[0] + core[2]), min(lbox[1] + lbox[3], core[1] + core[3])
                if ix1 > ix0 and iy1 > iy0 and ((ix1 - ix0) * (iy1 - iy0)) / max(1e-4, core[2] * core[3]) > 0.18:
                    face_collisions.append(j)
            if 0.69 <= ly <= 0.81:
                caption_collisions.append(j)

        if face_collisions:
            issues.append({
                'shot_index': idx,
                'take': e['take'],
                'dimension': 'occlusion',
                'severity': 'warn',
                'detail': f'前景图层 {face_collisions} 与人物五官核心区重叠偏高，建议移至瑞士网格侧栏或改为 behind=true',
            })
        if caption_collisions:
            issues.append({
                'shot_index': idx,
                'take': e['take'],
                'dimension': 'composition',
                'severity': 'warn',
                'detail': f'图层 {caption_collisions} 落入底部口播字幕带 (y≈0.74)，易产生文字叠压',
            })
        if dense_consecutive >= 4:
            issues.append({
                'shot_index': idx,
                'take': e['take'],
                'dimension': 'rhythm',
                'severity': 'info',
                'detail': '连续 4 镜以上高密度视觉包装，建议在真诚表达句留出呼吸原景以增强反差感',
            })

        shot_reports.append({
            'shot_index': idx,
            'take': e['take'],
            'duration_s': round(dur, 2),
            'layer_count': len(layers),
            'face_clear': not face_collisions,
            'caption_clear': not caption_collisions,
            'degraded_notes': e.get('degraded_notes', []),
        })

    score = max(0, 100 - sum(12 if x['severity'] == 'warn' else 4 for x in issues))
    return {
        'aesthetic_score': score,
        'passed': not any(x['severity'] == 'error' for x in issues),
        'issues': issues,
        'shots': shot_reports,
    }
