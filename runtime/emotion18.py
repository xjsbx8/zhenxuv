"""M18.8.5 Emotion-Driven Camera Language & Whole-Film Breathing Rhythm Engine.

Replaces rigid fixed-interval quotas (average 3.7s, max 12 accents, uniform 0.65s gap, 4.0s style lock)
with content- and performance-driven narrative density scheduling:
- Recognizes 8 fine-grained emotional states from prosody pauses, facial blendshapes & spoken semantics:
    hesitation (犹豫), snark_aside (吐槽), rhetorical (反问), self_deprecation (自嘲),
    proud_smug (得意), disdain (嫌弃), reversal_verdict (反转结论), sincere_plain (平实真诚)
- Enforces a strict Camera Motivation Gate: EVERY camera zoom/pan MUST bind to a verified emotional
  or gesture motivation; unmotivated zooms on steady talking heads are hard-vetoed.
- Schedules at the ChoreographyChain unit level: allows 3-5 tightly linked micro-beats within 2 seconds,
  followed by deliberate raw-performance breathing windows where keeping the frame untouched is strongest.
"""
from __future__ import annotations
import re
import numpy as np

HESITATION_RE = re.compile(r'^(哎|诶|唉|嗯|那个|说实话|讲真|其实吧|怎么说呢|本来)')
HESITATION_MID_RE = re.compile(r'(哎|唉|这个钱|本来以为|一开始|犹豫|纠结|有点)')
SNARK_RE = re.compile(r'(哪怕有点|小贵|实在没招|离谱|吐槽|无语|坑|智商税|居然还|服了|谁懂)')
RHETORICAL_RE = re.compile(r'(吗\?|吗？|呢\?|呢？|你猜|是不是|对不对|能行吗|谁能想到|凭什么)')
SELF_DEP_RE = re.compile(r'(真爱粉|冤大头|又买了|囤了|戒不掉|剁手|没出息|认栽|败家)')
PROUD_RE = re.compile(r'(就这一套|绝了|稳稳|直接搞定|超级|太香了|必入|宝藏|神器)')
DISDAIN_RE = re.compile(r'(不要|拒绝|千万别|算了吧|假滑|卡粉|拔干|踩雷|鸡肋|淘汰)')
REVERSAL_RE = re.compile(r'(心甘情愿|但是|结果|没想到|居然|竟然|反而|真香|一下子|瞬间|终于)')


def classify_shot_emotion(
    event: dict,
    scene_info: dict,
    rows: list[dict],
    acting_events: list[dict],
    shot_index: int,
    total_shots: int,
) -> dict:
    """Fuse prosodic pauses, facial blendshape trajectories & spoken text into an 8-state emotion profile."""
    lines = event.get('lines') or []
    joined = ' '.join(str(x[2]) for x in lines).strip()
    intent = (event.get('intent') or '').strip()
    explicit_emotion = (event.get('emotion') or '').strip()

    # 1. Prosodic pause & energy jump inside shot
    internal_pause = 0.0
    pause_at_rel = 0.0
    shot_lo = event['start'] / 30.0
    for a_ln, b_ln in zip(lines, lines[1:]):
        gap = float(b_ln[0]) - float(a_ln[1])
        if gap > internal_pause:
            internal_pause = gap
            pause_at_rel = max(0.0, float(a_ln[1]) - shot_lo)

    # Also detect intra-line hesitation pause from character timestamps (_phrase)
    chars = event.get('_phrase') or []
    for c0, c1 in zip(chars, chars[1:]):
        dt = float(c1[1]) - float(c0[1])
        if dt >= 0.34 and dt > internal_pause:
            internal_pause = round(dt, 3)
            pause_at_rel = max(0.0, round(float(c0[1]) - shot_lo, 3))

    beat = scene_info.get('beat_features') or {}
    fps = float(beat.get('fps', 6.0))
    voice = beat.get('voice') or []
    i0 = max(0, int(shot_lo * fps))
    i1 = min(len(voice), max(i0 + 1, int(np.ceil((event['end'] / 30.0) * fps))))
    v_seg = voice[i0:i1]
    if len(v_seg) >= 4:
        mid = len(v_seg) // 2
        energy_rise = float(np.mean(v_seg[mid:]) - np.mean(v_seg[:mid]))
        peak_voice = float(np.max(v_seg))
    else:
        energy_rise = 0.0
        peak_voice = float(np.mean(v_seg)) if v_seg else 0.45

    # 2. Facial micro-expression evidence from dense shot tracking
    faces = [r['face'] for r in rows if r.get('face')]
    has_widen = any(a['kind'] == 'sudden_eye_widen' for a in acting_events) or any(f.get('expression') == 'surprise_emphasis' for f in faces)
    has_tilt_frown = any(a['kind'] == 'head_tilt_frown' for a in acting_events) or any(f.get('expression') == 'squint_contrast' for f in faces)
    has_smirk = any(f.get('expression') == 'smirk_proud' for f in faces)
    has_smile = any(f.get('expression') == 'smile_amused' for f in faces)
    has_sweep = any(a['kind'] == 'palm_sweep' for a in acting_events)
    has_pinch = any(a['kind'] == 'pinch_emphasis' for a in acting_events)
    max_arousal = max((float(f.get('arousal', 0.2)) for f in faces), default=0.2)

    # 3. Synthesize primary emotion & transition arc (e.g. hesitation -> reversal_verdict!)
    state = 'sincere_plain'
    has_hesitation_lead = bool(HESITATION_RE.search(joined) or (HESITATION_MID_RE.search(joined) and internal_pause >= 0.20))
    has_reversal_tail = bool(REVERSAL_RE.search(joined) or intent == 'result')

    if explicit_emotion in ('hesitation', 'snark_aside', 'rhetorical', 'self_deprecation', 'proud_smug', 'disdain', 'reversal_verdict', 'sincere_plain'):
        state = explicit_emotion
    elif intent in ('reaction', 'pause'):
        state = 'sincere_plain'
    elif has_hesitation_lead and has_reversal_tail:
        state = 'reversal_verdict'
    elif DISDAIN_RE.search(joined) and (has_sweep or has_tilt_frown):
        state = 'disdain'
    elif SNARK_RE.search(joined) or (has_pinch and intent == 'contrast') or (has_tilt_frown and intent == 'contrast'):
        state = 'snark_aside'
    elif SELF_DEP_RE.search(joined):
        state = 'self_deprecation'
    elif RHETORICAL_RE.search(joined):
        state = 'rhetorical'
    elif has_reversal_tail and (has_widen or energy_rise > 0.08 or max_arousal >= 0.36):
        state = 'reversal_verdict'
    elif has_hesitation_lead or (internal_pause >= 0.32 and has_tilt_frown):
        state = 'hesitation'
    elif PROUD_RE.search(joined) or has_smirk or (has_smile and intent in ('product', 'introduce', 'result')):
        state = 'proud_smug'
    elif intent == 'introduce' and shot_index == 0:
        state = 'rhetorical' if '？' in joined or '?' in joined else 'proud_smug'

    # Narrative stage & target visual density (0..5 bars matching M18.8.5 table)
    if shot_index == 0 and intent in ('introduce', 'contrast', 'result'):
        stage = 'opening_hook'
        target_density = 5
    elif shot_index == total_shots - 1 and intent in ('reaction', 'pause', 'explain') and state == 'sincere_plain':
        stage = 'authentic_close'
        target_density = 1
    elif intent == 'product':
        stage = 'product_showcase'
        target_density = 4
    elif intent == 'demonstrate':
        stage = 'live_experience'
        target_density = 2
    elif state in ('reversal_verdict', 'snark_aside', 'disdain', 'self_deprecation'):
        stage = 'pain_or_reversal_climax'
        target_density = 4 if state != 'reversal_verdict' else 5
    elif state in ('hesitation', 'rhetorical', 'proud_smug'):
        stage = 'emotional_turn'
        target_density = 3
    else:
        stage = 'trust_building_plain'
        target_density = 1

    keep_raw_preferred = (
        intent in ('reaction', 'pause')
        or (state == 'sincere_plain' and not any(a['kind'] in ('pinch_emphasis', 'dual_hand_present', 'hand_raise_present', 'circular_loop') for a in acting_events)
            and intent not in ('product', 'introduce', 'result'))
    )

    return {
        'emotion': state,
        'has_hesitation_lead': has_hesitation_lead,
        'has_reversal_tail': has_reversal_tail,
        'internal_pause_s': round(internal_pause, 3),
        'pause_at_rel_s': round(pause_at_rel, 3),
        'energy_rise': round(energy_rise, 3),
        'peak_voice': round(peak_voice, 3),
        'max_face_arousal': round(max_arousal, 3),
        'narrative_stage': stage,
        'target_density': target_density,
        'keep_raw_preferred': keep_raw_preferred,
    }


def verify_camera_motivation(
    emotion_info: dict,
    acting_events: list[dict],
    has_tracked_object: bool,
    face_box: list[float] | None,
) -> dict:
    """Gate EVERY camera push/pull on explicit emotional or physical acting motivation."""
    if not face_box or face_box[2] >= 0.81:
        return {'allowed': False, 'reason': 'tight_framing_or_no_face', 'max_zoom': 1.0}

    emo = emotion_info['emotion']
    headroom_cap = max(1.0, min(1.38, 1.0 + (0.83 - face_box[2]) * 0.78))

    if emotion_info.get('has_hesitation_lead') and emotion_info.get('has_reversal_tail'):
        return {
            'allowed': True,
            'motivation': 'hesitation_push_then_verdict_pullback',
            'max_zoom': round(min(1.34, headroom_cap), 3),
        }
    if emo == 'hesitation' and emotion_info.get('internal_pause_s', 0) >= 0.18:
        return {
            'allowed': True,
            'motivation': 'hesitation_micro_expression_magnify',
            'max_zoom': round(min(1.26, headroom_cap), 3),
        }

    hand_leads = [a for a in acting_events if a['kind'] in ('pinch_emphasis', 'hand_raise_present', 'dual_hand_present', 'point_to_camera', 'circular_loop')]
    if hand_leads:
        return {
            'allowed': True,
            'motivation': f"gesture_follow:{hand_leads[0]['kind']}",
            'max_zoom': round(min(1.18, headroom_cap), 3),
        }

    if has_tracked_object:
        return {
            'allowed': True,
            'motivation': 'product_showcase_focus',
            'max_zoom': round(min(1.15, headroom_cap), 3),
        }

    if emo in ('reversal_verdict', 'snark_aside', 'rhetorical', 'self_deprecation') and any(a['kind'] == 'sudden_eye_widen' for a in acting_events):
        return {
            'allowed': True,
            'motivation': f'emotion_expression_peak:{emo}',
            'max_zoom': round(min(1.16, headroom_cap), 3),
        }

    # Unmotivated zoom on plain steady speech is STRICTLY FORBIDDEN!
    return {'allowed': False, 'reason': 'no_emotional_or_gesture_motivation', 'max_zoom': 1.0}


def schedule_choreography_chains(chain_groups: list[list[dict]], events: list[dict]) -> list[dict]:
    """Dynamic whole-film rhythm scheduler: permits high local beat density within chains while enforcing breathing arcs."""
    if not chain_groups:
        return []

    selected: list[dict] = []
    consecutive_heavy = 0
    recent_archetypes: list[tuple[float, str]] = []

    for idx, options in enumerate(chain_groups):
        e = events[idx]
        emo = (e.get('pulse') or {}).get('emotion_profile') or {}
        if not options:
            consecutive_heavy = 0
            continue

        # Respect deliberate raw performance breathing windows when natural acting is stronger untouched
        if emo.get('keep_raw_preferred') and all(o.get('evidence_tier', 1) < 3 for o in options):
            e['pulse']['note'] = 'deliberate_raw_breathing_hold'
            consecutive_heavy = 0
            continue

        # After 2 consecutive high-density non-product chains, enforce a breathing beat unless this is a verified product/climax chain!
        is_mandatory_climax = emo.get('narrative_stage') in ('opening_hook', 'product_showcase', 'pain_or_reversal_climax')
        if consecutive_heavy >= 2 and not is_mandatory_climax:
            # Prefer a subtle low-density chain (1 beat) or pure raw hold
            subtle = [o for o in options if o.get('beat_count', 1) <= 1 and o['weight'] >= 2.6]
            if not subtle:
                e['pulse']['note'] = 'breathing_space_after_dense_cluster'
                consecutive_heavy = 0
                continue
            options = subtle

        best_opt = None
        best_score = -1e9
        for opt in options:
            sc = float(opt['weight'])
            arch = opt['archetype']
            at_s = float(opt['at'])

            # Diversity penalty against repeating the exact same visual archetype too recently
            for prev_t, prev_arch in recent_archetypes[-3:]:
                if prev_arch == arch:
                    gap = at_s - prev_t
                    if gap < 3.2 and arch != 'multi_product_handoff':
                        sc -= 2.4
                    elif gap < 7.5:
                        sc -= 1.15

            # Reward matching narrative target density (high beat_count on climax/hook/product, restraint on plain)
            td = int(emo.get('target_density', 2))
            bc = int(opt.get('beat_count', 1))
            if td >= 4 and bc >= 3:
                sc += 1.15
            elif td <= 2 and bc >= 3 and arch not in ('multi_product_handoff', 'single_product_track'):
                sc -= 0.95

            if sc > best_score:
                best_score = sc
                best_opt = opt

        if best_opt is not None and best_score >= 1.85:
            selected.append(best_opt)
            recent_archetypes.append((float(best_opt['end']), best_opt['archetype']))
            if int(best_opt.get('beat_count', 1)) >= 2 or any(l.get('op') == 'depth' for l in best_opt['layers']):
                consecutive_heavy += 1
            else:
                consecutive_heavy = max(0, consecutive_heavy - 1)
        else:
            consecutive_heavy = 0

    return selected
