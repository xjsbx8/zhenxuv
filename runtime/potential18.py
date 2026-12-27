"""M18.8 Pre-Edit Creative Potential Analyzer & Multi-Take Performance Selector.

Evaluates raw takes BEFORE editing so the Agent actively prioritizes expressive performances:
- Expressive facial takes (瞪眼、挑眉、歪头吐槽、笑意转折)
- Complete 3-phase hand gesture arcs (捏手、扫手、画圈、双手托举、指认)
- Clear simultaneous person + physical product framing
- Prosodic & emotional inflection in speech
- Real demonstration / humorous contrast moments
- Clean RVM matting & negative-space composition canvas

When multiple takes record the same or similar spoken line, ranks retakes by total performance
quality rather than transcript text alone.
"""
from __future__ import annotations
import difflib
import re
import numpy as np

EMOTION_TURN_RE = re.compile(
    r'(哎|诶|唉|哇|天哪|居然|竟然|结果|但是|其实|没想到|哪怕|小贵|心甘情愿|戒不掉|真爱|离谱|绝了|救命|后悔|千万别|一定要)'
)


def _norm_zh(text: str) -> str:
    return ''.join(ch for ch in str(text) if '\u4e00' <= ch <= '\u9fff' or ch.isalnum()).lower()


def score_take_potential(take_id: str, lines: list[list], scene_info: dict) -> dict:
    """Compute 6-dimension creative potential profile (0..100) for a single take and each of its sentences."""
    person = scene_info.get('person') or {}
    matte = float(person.get('matte_coverage', 0.0))
    hands_sum = person.get('hands_summary') or {}
    objects = scene_info.get('objects') or []
    moments = scene_info.get('creative_moments') or []
    acting_events = scene_info.get('performance_events') or []
    beat = scene_info.get('beat_features') or {}
    voice_curve = beat.get('voice') or []
    motion_curve = beat.get('motion') or []

    # 1. Expression richness (0..100)
    arousals = [float(m.get('expression_arousal', 0.18)) for m in moments] or [0.18]
    non_neutral = sum(1 for m in moments if m.get('expression') not in (None, 'neutral', 'speaking_active'))
    face_acts = sum(1 for e in acting_events if e.get('kind') in ('sudden_eye_widen', 'head_tilt_frown', 'reach_down_reveal'))
    expr_score = min(100.0, 22.0 + max(arousals) * 42.0 + (np.std(arousals) * 95.0) + non_neutral * 9.0 + face_acts * 11.0)

    # 2. Complete hand gesture arcs (0..100)
    hand_acts = [e for e in acting_events if e.get('side') in ('viewer_left', 'viewer_right', 'both')]
    linked_combos = sum(1 for e in hand_acts if e.get('linked_sweep'))
    gest_kinds = len({e['kind'] for e in hand_acts})
    base_hand = 28.0 if hands_sum.get('has_motion') else 8.0
    gesture_score = min(100.0, base_hand + len(hand_acts) * 14.0 + gest_kinds * 12.0 + linked_combos * 18.0)

    # 3. Simultaneous Person + Product clarity (0..100)
    verified_objs = [o for o in objects if o.get('samples', 0) >= 2 or o.get('confidence', 0) >= 0.52]
    dual_obj_bonus = 24.0 if len(verified_objs) >= 2 else 0.0
    ocr_bonus = 10.0 if any(o.get('ocr_labels') for o in verified_objs) else 0.0
    hand_bound_bonus = 14.0 if any(o.get('hand_owner') not in (None, 'unheld') for o in verified_objs) else 0.0
    if verified_objs and person.get('present'):
        product_score = min(100.0, 42.0 + len(verified_objs) * 14.0 + dual_obj_bonus + ocr_bonus + hand_bound_bonus)
    elif verified_objs:
        product_score = min(78.0, 35.0 + len(verified_objs) * 12.0)
    else:
        product_score = 12.0

    # 4. Emotional & prosodic inflection (0..100)
    corpus = ' '.join(str(x[2]) for x in lines)
    turn_hits = len(EMOTION_TURN_RE.findall(corpus))
    v_dyn = float(np.percentile(voice_curve, 92) - np.percentile(voice_curve, 20)) if len(voice_curve) >= 4 else 0.25
    # Inter-sentence dramatic pauses (0.18s..0.95s)
    pauses = sum(1 for a, b in zip(lines, lines[1:]) if 0.18 <= (float(b[0]) - float(a[1])) <= 0.95)
    emotion_score = min(100.0, 20.0 + turn_hits * 11.5 + min(32.0, v_dyn * 36.0) + min(18.0, pauses * 5.5))

    # 5. Authentic demonstration / humorous contrast (0..100)
    has_apply = any('face_touch_apply' in (m.get('active_gestures') or []) for m in moments)
    has_handoff = bool((scene_info.get('object_relations') or {}).get('handoff_events'))
    m_dyn = float(np.percentile(motion_curve, 90)) if len(motion_curve) >= 4 else 2.0
    demo_score = min(100.0, 18.0 + (28.0 if has_apply else 0.0) + (30.0 if has_handoff else 0.0) + min(24.0, m_dyn * 1.8))

    # 6. Matting & Spatial Negative-Space Canvas Suitability (0..100)
    safe = (scene_info.get('environment') or {}).get('depth_planes', {}).get('default_safe_zones') or {}
    bh = safe.get('behind_head_band') or {}
    void_max = max(float(bh.get('left_shoulder_void', 0.0)), float(bh.get('right_shoulder_void', 0.0)))
    top_touch = bool((safe.get('edge_flags') or {}).get('top_touch', False))
    if 0.20 <= matte <= 0.68:
        matte_fit = 55.0
    elif 0.12 <= matte <= 0.82:
        matte_fit = 36.0
    else:
        matte_fit = 14.0
    spatial_score = min(100.0, matte_fit + void_max * 38.0 + (12.0 if not top_touch else 0.0))

    overall = round(
        0.22 * expr_score
        + 0.24 * gesture_score
        + 0.20 * product_score
        + 0.14 * emotion_score
        + 0.10 * demo_score
        + 0.10 * spatial_score,
        1,
    )

    # Per-sentence acting score so multi-take retakes pick the best single sentence performance
    sentence_scores = []
    for idx, (la, lb, txt) in enumerate(lines):
        la, lb = float(la), float(lb)
        m = next((x for x in moments if x.get('sentence_index') == idx), {})
        ev_in = [
            e for e in acting_events
            if min(lb + 0.25, float(e['release_t'])) - max(la - 0.20, float(e['onset_t'])) > 0.02
        ]
        s_expr = float(m.get('expression_arousal', 0.2)) * 40.0 + (12.0 if m.get('expression') not in (None, 'neutral', 'speaking_active') else 0.0)
        s_gest = min(36.0, len(ev_in) * 14.0 + (12.0 if any(e.get('linked_sweep') for e in ev_in) else 0.0))
        s_obj = 18.0 if m.get('has_verified_object') else 0.0
        s_turn = min(16.0, len(EMOTION_TURN_RE.findall(str(txt))) * 8.0)
        s_total = round(min(100.0, 14.0 + s_expr + s_gest + s_obj + s_turn + spatial_score * 0.15), 1)
        sentence_scores.append({
            'sentence_index': idx,
            'text': txt,
            'span': [round(la, 2), round(lb, 2)],
            'performance_score': s_total,
            'acting_primitives': [e['kind'] for e in ev_in],
            'has_object': bool(m.get('has_verified_object')),
            'expression': m.get('expression', 'neutral'),
        })

    tier = 'high_expressive' if overall >= 68 else ('moderate_usable' if overall >= 46 else 'constrained_talking_head')
    strengths = []
    if gesture_score >= 60:
        strengths.append('手势弧线完整')
    if product_score >= 60:
        strengths.append('人品同框清晰')
    if expr_score >= 58:
        strengths.append('微表情丰富')
    if emotion_score >= 55:
        strengths.append('语调情绪有转折')
    if spatial_score >= 62:
        strengths.append('抠像与空间留白充足')

    return {
        'take': take_id,
        'overall_score': overall,
        'tier': tier,
        'dimensions': {
            'expression': round(expr_score, 1),
            'gesture_completeness': round(gesture_score, 1),
            'person_product_clarity': round(product_score, 1),
            'emotional_inflection': round(emotion_score, 1),
            'authentic_demo': round(demo_score, 1),
            'spatial_canvas': round(spatial_score, 1),
        },
        'strengths': strengths,
        'sentences': sentence_scores,
    }


def analyze_pool_potential(takes_lines: dict[str, list[list]], scenes_by_take: dict[str, dict]) -> dict:
    """Rank all takes in a project and cluster repeated takes of the same line by acting quality."""
    by_take = {}
    all_utterances = []
    for tk, lines in takes_lines.items():
        prof = score_take_potential(tk, lines, scenes_by_take.get(tk, {}))
        by_take[tk] = prof
        for s in prof['sentences']:
            norm = _norm_zh(s['text'])
            if len(norm) >= 4:
                all_utterances.append({
                    'take': tk,
                    'sentence_index': s['sentence_index'],
                    'text': s['text'],
                    'norm': norm,
                    'score': s['performance_score'],
                    'take_score': prof['overall_score'],
                    'acting_primitives': s['acting_primitives'],
                    'has_object': s['has_object'],
                    'expression': s['expression'],
                })

    # Cluster retakes of the same spoken sentence across takes
    assigned = [False] * len(all_utterances)
    retake_clusters = []
    for i, u in enumerate(all_utterances):
        if assigned[i]:
            continue
        group = [u]
        assigned[i] = True
        for j in range(i + 1, len(all_utterances)):
            if assigned[j] or all_utterances[j]['take'] == u['take']:
                continue
            v = all_utterances[j]
            ratio = difflib.SequenceMatcher(None, u['norm'], v['norm']).ratio()
            if ratio >= 0.68:
                group.append(v)
                assigned[j] = True
        if len(group) >= 2:
            ranked = sorted(group, key=lambda x: (-x['score'], -x['take_score']))
            best = ranked[0]
            runner = ranked[1]
            reasons = []
            if best['acting_primitives'] and not runner['acting_primitives']:
                reasons.append(f"具备完整手势/神态动作 ({','.join(best['acting_primitives'][:2])})")
            if best['has_object'] and not runner['has_object']:
                reasons.append('商品与人物同时清晰入画')
            if best['expression'] not in ('neutral', 'speaking_active') and best['expression'] != runner['expression']:
                reasons.append(f"表情更具表现力 ({best['expression']})")
            if not reasons:
                reasons.append(f"表演综合得分更高 ({best['score']} vs {runner['score']})")
            retake_clusters.append({
                'representative_line': best['text'],
                'recommended': {
                    'take': best['take'],
                    'sentence_index': best['sentence_index'],
                    'performance_score': best['score'],
                    'acting_primitives': best['acting_primitives'],
                },
                'alternatives': [
                    {
                        'take': alt['take'],
                        'sentence_index': alt['sentence_index'],
                        'performance_score': alt['score'],
                    }
                    for alt in ranked[1:4]
                ],
                'reason': '；'.join(reasons),
            })

    ranked_takes = sorted(by_take.values(), key=lambda x: -x['overall_score'])
    return {
        'ranked_takes': [
            {
                'take': r['take'],
                'overall_score': r['overall_score'],
                'tier': r['tier'],
                'strengths': r['strengths'],
                'dimensions': r['dimensions'],
            }
            for r in ranked_takes
        ],
        'by_take': by_take,
        'retake_clusters': retake_clusters,
        'pool_summary': {
            'high_expressive_takes': [r['take'] for r in ranked_takes if r['tier'] == 'high_expressive'],
            'multi_product_takes': [
                tk for tk, sc in scenes_by_take.items() if len(sc.get('objects') or []) >= 2
            ],
            'retake_groups_found': len(retake_clusters),
        },
    }
