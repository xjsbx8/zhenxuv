"""M18.8.1 Human Performance & 3-Phase Acting Semantics Engine.

Upgrades isolated midpoint hand/face checks into continuous 12-15fps temporal acting analysis.
Every detected gesture or facial performance carries a 3-phase lifecycle:
    onset_t (动作起势) -> apex_t (表达峰值) -> release_t (收势/扫出)

Recognizes 8 performing primitives as contextual editorial affordances (never mechanical triggers):
1. pinch_emphasis       (两指捏起: 少量、轻微、小贵 -> 指尖托字、局部让位构图)
2. palm_sweep           (手掌向外/横扫: 否定、拒绝、翻篇 -> 文字随手掌轨迹扫出)
3. circular_loop        (单/双手画圈: 重复、循环、持续 -> 文字沿动作弧线排列)
4. dual_hand_present    (双手托起/交替举高: 套装展示、推荐 -> 商品入场与主次交替空间排版)
5. point_to_camera      (手指指向镜头: 强调、提醒观众 -> 人物与背景前后空间分离)
6. sudden_eye_widen     (突然瞪眼: 惊讶、不可思议 -> 表情峰值字号放大/特写留白)
7. head_tilt_frown      (歪头、皱眉: 怀疑、吐槽、内心独白 -> 保留停顿神态与头周短批注)
8. reach_down_reveal    (突然低头探手拿物: 即将揭晓 -> 预留下方悬念与入画空间)
"""
from __future__ import annotations
import math
import numpy as np

ACTING_CATALOG = {
    'pinch_emphasis': {
        'label': '两指捏起',
        'meanings': ['少量', '轻微', '小贵', '精细重点'],
        'candidate_styles': ['finger_perch', 'camera_follow_shift'],
    },
    'palm_sweep': {
        'label': '手掌横扫/外挥',
        'meanings': ['否定', '拒绝', '结束当前话题', '扫除前文'],
        'candidate_styles': ['gesture_sweep', 'clean_exit'],
    },
    'circular_loop': {
        'label': '画圈手势',
        'meanings': ['重复', '循环', '反复折腾'],
        'candidate_styles': ['around_hand_arc'],
    },
    'dual_hand_present': {
        'label': '双手托起展示',
        'meanings': ['套装展示', '对比推荐', '多件同框'],
        'candidate_styles': ['multi_object_handoff', 'object_track_tag'],
    },
    'hand_raise_present': {
        'label': '单手举高展示',
        'meanings': ['单品指认', '举高聚焦'],
        'candidate_styles': ['object_track_tag', 'camera_follow_shift'],
    },
    'point_to_camera': {
        'label': '手指指向镜头',
        'meanings': ['强调重点', '提醒观众注意'],
        'candidate_styles': ['depth_interleave', 'person_bg_retreat'],
    },
    'sudden_eye_widen': {
        'label': '突然瞪眼挑眉',
        'meanings': ['惊讶', '不可思议', '夸张强调'],
        'candidate_styles': ['expression_peak_scale', 'expression_halo'],
    },
    'head_tilt_frown': {
        'label': '歪头/皱眉神态',
        'meanings': ['怀疑', '吐槽', '犹豫', '内心独白'],
        'candidate_styles': ['hesitation_push_hold', 'expression_halo', 'raw_reaction_hold'],
    },
    'reach_down_reveal': {
        'label': '低头探手拿物',
        'meanings': ['即将揭晓', '拿出更多实物'],
        'candidate_styles': ['suspense_space_hold', 'reveal_rise_crown'],
    },
}


def _dist_aspect(a: list[float] | tuple[float, float], b: list[float] | tuple[float, float]) -> float:
    return math.hypot(float(a[0]) - float(b[0]), (float(a[1]) - float(b[1])) * (16.0 / 9.0))


def _landmark_box(lms, indices: tuple[int, ...], pad_x: float = 0.012, pad_y: float = 0.010) -> list[float]:
    xs = [float(lms[i].x) for i in indices if i < len(lms)]
    ys = [float(lms[i].y) for i in indices if i < len(lms)]
    if not xs:
        return [0.0, 0.0, 0.0, 0.0]
    x0 = max(0.0, min(xs) - pad_x)
    y0 = max(0.0, min(ys) - pad_y)
    x1 = min(1.0, max(xs) + pad_x)
    y1 = min(1.0, max(ys) + pad_y)
    return [round(x0, 4), round(y0, 4), round(max(0.005, x1 - x0), 4), round(max(0.005, y1 - y0), 4)]


def analyze_face_rich(suite, rgb: np.ndarray) -> dict | None:
    """Extract 478-point face geometry, exact eye/mouth occlusion boxes, head pose & 52-blendshape acting metrics."""
    fl = suite.get_face()
    if fl is None:
        return None
    mp_im = suite.mp.Image(image_format=suite.mp.ImageFormat.SRGB, data=rgb)
    res = fl.detect(mp_im)
    if not res.face_landmarks:
        return None

    best_idx = 0
    best_area = -1.0
    boxes = []
    for idx, lms in enumerate(res.face_landmarks):
        xs = [p.x for p in lms]
        ys = [p.y for p in lms]
        x0, x1 = max(0.0, min(xs)), min(1.0, max(xs))
        y0, y1 = max(0.0, min(ys)), min(1.0, max(ys))
        area = (x1 - x0) * (y1 - y0)
        boxes.append((x0, y0, x1 - x0, y1 - y0))
        if area > best_area:
            best_area = area
            best_idx = idx

    lms = res.face_landmarks[best_idx]
    x0, y0, bw, bh = boxes[best_idx]
    cx, cy = x0 + bw * 0.5, y0 + bh * 0.5

    nose = lms[1]
    left_cheek, right_cheek = lms[234], lms[454]
    forehead, chin = lms[10], lms[152]
    mid_x = 0.5 * (left_cheek.x + right_cheek.x)
    mid_y = 0.5 * (forehead.y + chin.y)
    yaw = round(float((nose.x - mid_x) / max(0.04, bw)) * 90.0, 1)
    pitch = round(float((nose.y - mid_y) / max(0.04, bh)) * 75.0, 1)
    roll = round(math.degrees(math.atan2(right_cheek.y - left_cheek.y, max(1e-4, right_cheek.x - left_cheek.x))), 1)

    if len(lms) >= 474:
        gx = (lms[468].x - 0.5 * (lms[33].x + lms[133].x)) / max(0.01, abs(lms[133].x - lms[33].x))
        gy = (lms[468].y - 0.5 * (lms[159].y + lms[145].y)) / max(0.008, abs(lms[145].y - lms[159].y))
        gaze = [round(float(np.clip(gx, -1.0, 1.0)), 3), round(float(np.clip(gy, -1.0, 1.0)), 3)]
    else:
        gaze = [round(yaw / 45.0, 3), round(pitch / 45.0, 3)]

    gaze_zone = 'direct_camera'
    if gaze[1] > 0.28 or pitch > 12.0:
        gaze_zone = 'look_down_object'
    elif abs(gaze[0]) > 0.28 or abs(yaw) > 14.0:
        gaze_zone = 'look_right' if (gaze[0] > 0 or yaw > 0) else 'look_left'

    # Exact feature boxes for dynamic occlusion review (eyes & mouth must NEVER be covered by creative text!)
    eyes_box = _landmark_box(lms, (33, 133, 159, 145, 362, 263, 386, 374, 70, 300), pad_x=0.018, pad_y=0.015)
    mouth_box = _landmark_box(lms, (61, 291, 0, 17, 13, 14), pad_x=0.016, pad_y=0.014)

    metrics = {
        'eye_wide': 0.0,
        'brow_up': 0.0,
        'brow_down': 0.0,
        'squint': 0.0,
        'smile': 0.0,
        'smirk_asym': 0.0,
        'pucker_frown': 0.0,
        'jaw_open': 0.0,
    }
    expr = 'neutral'
    arousal = 0.15
    if res.face_blendshapes and best_idx < len(res.face_blendshapes):
        bs = {b.category_name: float(b.score) for b in res.face_blendshapes[best_idx]}
        eye_wide = 0.5 * (bs.get('eyeWideLeft', 0.0) + bs.get('eyeWideRight', 0.0))
        brow_up = bs.get('browInnerUp', 0.0) + 0.5 * (bs.get('browOuterUpLeft', 0.0) + bs.get('browOuterUpRight', 0.0))
        brow_down = 0.5 * (bs.get('browDownLeft', 0.0) + bs.get('browDownRight', 0.0))
        squint = 0.5 * (bs.get('eyeSquintLeft', 0.0) + bs.get('eyeSquintRight', 0.0))
        smile_l, smile_r = bs.get('mouthSmileLeft', 0.0), bs.get('mouthSmileRight', 0.0)
        smile = 0.5 * (smile_l + smile_r)
        smirk_asym = abs(smile_l - smile_r)
        pucker = bs.get('mouthPucker', 0.0)
        frown = 0.5 * (bs.get('mouthFrownLeft', 0.0) + bs.get('mouthFrownRight', 0.0))
        pucker_frown = max(pucker, frown)
        jaw = bs.get('jawOpen', 0.0)

        metrics = {
            'eye_wide': round(eye_wide, 3),
            'brow_up': round(brow_up, 3),
            'brow_down': round(brow_down, 3),
            'squint': round(squint, 3),
            'smile': round(smile, 3),
            'smirk_asym': round(smirk_asym, 3),
            'pucker_frown': round(pucker_frown, 3),
            'jaw_open': round(jaw, 3),
        }
        arousal = round(min(1.0, 0.34 * jaw + 0.34 * smile + 0.44 * brow_up + 0.52 * eye_wide + 0.28 * max(squint, brow_down)), 3)

        if eye_wide > 0.20 or (brow_up > 0.38 and jaw > 0.20):
            expr = 'surprise_emphasis'
        elif (abs(roll) > 7.8 and (brow_down > 0.18 or squint > 0.26 or pucker_frown > 0.28)) or brow_down > 0.34 or squint > 0.38 or pucker_frown > 0.42:
            expr = 'squint_contrast'
        elif smile > 0.26 and smirk_asym > 0.12:
            expr = 'smirk_proud'
        elif smile > 0.35:
            expr = 'smile_amused'
        elif jaw > 0.23:
            expr = 'speaking_active'

    return {
        'face_count': len(res.face_landmarks),
        'all_boxes': [[round(v, 4) for v in b] for b in boxes],
        'box': [round(x0, 4), round(y0, 4), round(bw, 4), round(bh, 4)],
        'eyes_box': eyes_box,
        'mouth_box': mouth_box,
        'center': [round(cx, 4), round(cy, 4)],
        'pose': {'yaw': yaw, 'pitch': pitch, 'roll': roll},
        'gaze': {'vector': gaze, 'zone': gaze_zone},
        'expression': expr,
        'arousal': arousal,
        'metrics': metrics,
        'nose_z': round(float(nose.z), 4),
    }


def analyze_hands_rich(suite, rgb: np.ndarray, face_box: list[float] | None) -> list[dict]:
    """Extract 21-point hand kinematics, scale-invariant pinch/spread ratios, perch anchor & hull polygon."""
    hl = suite.get_hand()
    if hl is None:
        return []
    mp_im = suite.mp.Image(image_format=suite.mp.ImageFormat.SRGB, data=rgb)
    res = hl.detect(mp_im)
    hands_out = []
    face_cx = (face_box[0] + face_box[2] * 0.5) if face_box else 0.5

    for idx, lms in enumerate(res.hand_landmarks):
        mp_side = 'right'
        if res.handedness and idx < len(res.handedness) and res.handedness[idx]:
            mp_side = res.handedness[idx][0].category_name.lower()

        wrist = lms[0]
        thumb_tip = lms[4]
        index_mcp = lms[5]
        index_tip = lms[8]
        middle_mcp = lms[9]
        middle_tip = lms[12]
        ring_tip = lms[16]
        pinky_mcp = lms[17]
        pinky_tip = lms[20]

        xs = [float(p.x) for p in lms]
        ys = [float(p.y) for p in lms]
        hx0, hx1 = max(0.0, min(xs)), min(1.0, max(xs))
        hy0, hy1 = max(0.0, min(ys)), min(1.0, max(ys))

        palm_cx = float(wrist.x + index_mcp.x + pinky_mcp.x) / 3.0
        palm_cy = float(wrist.y + index_mcp.y + pinky_mcp.y) / 3.0
        palm_len = max(0.045, _dist_aspect((wrist.x, wrist.y), (middle_mcp.x, middle_mcp.y)))

        pinch_raw = math.hypot(thumb_tip.x - index_tip.x, thumb_tip.y - index_tip.y)
        pinch_aspect = _dist_aspect((thumb_tip.x, thumb_tip.y), (index_tip.x, index_tip.y))
        pinch_ratio = pinch_aspect / palm_len

        tip_dists = [_dist_aspect((t.x, t.y), (palm_cx, palm_cy)) for t in (index_tip, middle_tip, ring_tip, pinky_tip)]
        spread_ratio = float(np.mean(tip_dists)) / palm_len
        index_ext = _dist_aspect((index_tip.x, index_tip.y), (wrist.x, wrist.y))
        others_curl = float(np.mean([_dist_aspect((t.x, t.y), (wrist.x, wrist.y)) for t in (middle_tip, ring_tip, pinky_tip)]))
        point_ratio = index_ext / max(0.025, others_curl)
        fore_z = float(index_tip.z - wrist.z)

        # Viewer-space left/right is unambiguous on screen (0..0.5 is viewer_left, 0.5..1.0 is viewer_right)
        viewer_side = 'viewer_left' if palm_cx < face_cx else 'viewer_right'

        gesture = 'open_gesture'
        if face_box:
            fx, fy, fw, fh = face_box
            if (fx - 0.035 <= index_tip.x <= fx + fw + 0.035) and (fy - 0.035 <= index_tip.y <= fy + fh + 0.05):
                gesture = 'face_touch_apply'
        if gesture == 'open_gesture':
            if pinch_ratio < 0.44 or pinch_raw < 0.052:
                gesture = 'pinching_detail'
            elif point_ratio > 1.24 and fore_z < -0.022:
                gesture = 'pointing_camera'
            elif point_ratio > 1.23:
                gesture = 'pointing'
            elif (hx1 - hx0) * (hy1 - hy0) > 0.032:
                gesture = 'holding_or_presenting'

        pinch_anchor = [
            round(0.5 * (float(thumb_tip.x) + float(index_tip.x)), 4),
            round(min(float(thumb_tip.y), float(index_tip.y)), 4),
        ]
        point_vec = [round(float(index_tip.x - index_mcp.x), 4), round(float(index_tip.y - index_mcp.y), 4)]
        poly21 = [[round(float(p.x), 4), round(float(p.y), 4)] for p in lms]

        hands_out.append({
            'side': mp_side,
            'viewer_side': viewer_side,
            'box': [round(hx0, 4), round(hy0, 4), round(hx1 - hx0, 4), round(hy1 - hy0, 4)],
            'wrist': [round(float(wrist.x), 4), round(float(wrist.y), 4)],
            'palm': [round(palm_cx, 4), round(palm_cy, 4)],
            'thumb': [round(float(thumb_tip.x), 4), round(float(thumb_tip.y), 4)],
            'index': [round(float(index_tip.x), 4), round(float(index_tip.y), 4)],
            'middle': [round(float(middle_tip.x), 4), round(float(middle_tip.y), 4)],
            'pinch_anchor': pinch_anchor,
            'landmarks': poly21,
            'depth_z': round(float(np.mean([p.z for p in lms])), 4),
            'fore_z': round(fore_z, 4),
            'pinch_dist': round(float(pinch_raw), 4),
            'pinch_ratio': round(float(pinch_ratio), 4),
            'spread_ratio': round(float(spread_ratio), 4),
            'point_ratio': round(float(point_ratio), 4),
            'point_vector': point_vec,
            'gesture': gesture,
        })
    return hands_out


def _group_hand_tracks(rows: list[dict]) -> dict[str, list[dict]]:
    """Link per-frame hands into coherent viewer_left / viewer_right temporal tracks."""
    tracks: dict[str, list[dict]] = {'viewer_left': [], 'viewer_right': []}
    for r in rows:
        t = float(r['t'])
        hands = r.get('hands') or []
        if not hands:
            continue
        if len(hands) == 2:
            ordered = sorted(hands, key=lambda h: h.get('palm', h['wrist'])[0])
            tracks['viewer_left'].append({**ordered[0], 't': t})
            tracks['viewer_right'].append({**ordered[1], 't': t})
        else:
            h = hands[0]
            vside = h.get('viewer_side')
            if not vside:
                fcx = r['face']['center'][0] if r.get('face') else 0.5
                vside = 'viewer_left' if h['wrist'][0] < fcx else 'viewer_right'
            # Check continuity against most recent sample within 0.35s to avoid crossing flip
            opp = 'viewer_right' if vside == 'viewer_left' else 'viewer_left'
            if (tracks[opp] and (t - tracks[opp][-1]['t']) <= 0.28
                    and (not tracks[vside] or (t - tracks[vside][-1]['t']) > 0.35)
                    and _dist_aspect(h['wrist'], tracks[opp][-1]['wrist']) < 0.14):
                vside = opp
            tracks[vside].append({**h, 't': t})
    return tracks


def detect_performance_events(rows: list[dict]) -> list[dict]:
    """Extract 3-phase acting primitives (onset -> apex -> release) from continuous frame samples."""
    if len(rows) < 3:
        return []
    events: list[dict] = []
    hand_tracks = _group_hand_tracks(rows)

    # 1. Hand Gesture Primitives per track (pinch_emphasis, palm_sweep, circular_loop, point_to_camera, raise)
    for vside, seq in hand_tracks.items():
        if len(seq) < 3:
            continue

        # Compute instantaneous velocities
        vels = [0.0]
        vvecs = [[0.0, 0.0]]
        for a, b in zip(seq, seq[1:]):
            dt = max(0.03, b['t'] - a['t'])
            p0 = a.get('palm', a['wrist'])
            p1 = b.get('palm', b['wrist'])
            vx, vy = (p1[0] - p0[0]) / dt, (p1[1] - p0[1]) / dt
            vels.append(math.hypot(vx, vy * (16.0 / 9.0)))
            vvecs.append([round(vx, 3), round(vy, 3)])

        # A. Pinch Emphasis (3-phase: fingers closing/hand rising -> tight pinch apex -> fingers open/sweep)
        i = 0
        while i < len(seq):
            pr = seq[i].get('pinch_ratio', seq[i].get('pinch_dist', 0.1) * 8.0)
            if pr < 0.45 and seq[i]['gesture'] != 'face_touch_apply' and seq[i]['index'][1] < 0.80:
                j = i
                while j + 1 < len(seq) and (seq[j + 1]['t'] - seq[j]['t']) <= 0.36:
                    pr_next = seq[j + 1].get('pinch_ratio', seq[j + 1].get('pinch_dist', 0.1) * 8.0)
                    if pr_next < 0.49 and seq[j + 1]['gesture'] != 'face_touch_apply':
                        j += 1
                    else:
                        break
                if j - i >= 1:
                    sub = seq[i:j + 1]
                    apex_item = min(sub, key=lambda h: h.get('pinch_ratio', 0.5) + 0.15 * h['index'][1])
                    # Backtrack onset up to 0.45s while hand was rising into pinch
                    onset_idx = i
                    while onset_idx > 0 and (seq[i]['t'] - seq[onset_idx - 1]['t']) <= 0.48:
                        if seq[onset_idx - 1]['index'][1] >= seq[onset_idx]['index'][1] - 0.01:
                            onset_idx -= 1
                        else:
                            break
                    release_idx = min(len(seq) - 1, j + 1)
                    anchor_xy = apex_item.get('pinch_anchor', apex_item['index'])
                    events.append({
                        'kind': 'pinch_emphasis',
                        'side': vside,
                        'onset_t': round(seq[onset_idx]['t'], 3),
                        'formed_t': round(sub[0]['t'], 3),
                        'apex_t': round(apex_item['t'], 3),
                        'release_t': round(seq[release_idx]['t'], 3),
                        'anchor_xy': anchor_xy,
                        'confidence': round(min(0.97, 0.58 + 0.12 * len(sub) + max(0.0, 0.45 - apex_item.get('pinch_ratio', 0.4))), 3),
                        'semantics': ACTING_CATALOG['pinch_emphasis']['meanings'],
                        'styles': ACTING_CATALOG['pinch_emphasis']['candidate_styles'],
                    })
                i = j + 1
            else:
                i += 1

        # B. Palm Sweep (open/opening fingers sweeping laterally or outward with decisive velocity)
        k = 1
        while k < len(seq):
            sp_r = seq[k].get('spread_ratio', 0.8)
            pr_r = seq[k].get('pinch_ratio', 0.6)
            if vels[k] >= 0.44 and (sp_r >= 0.68 or pr_r >= 0.52):
                m = k
                while m + 1 < len(seq) and (seq[m + 1]['t'] - seq[m]['t']) <= 0.28 and vels[m + 1] >= 0.30:
                    m += 1
                p_start = seq[max(0, k - 1)].get('palm', seq[max(0, k - 1)]['wrist'])
                p_end = seq[m].get('palm', seq[m]['wrist'])
                dx = p_end[0] - p_start[0]
                dy = p_end[1] - p_start[1]
                disp = _dist_aspect(p_start, p_end)
                if disp >= 0.085:
                    peak_k = max(range(k, m + 1), key=lambda q: vels[q])
                    sweep_dir = 'left_to_right' if dx >= 0 else 'right_to_left'
                    events.append({
                        'kind': 'palm_sweep',
                        'side': vside,
                        'onset_t': round(seq[max(0, k - 1)]['t'], 3),
                        'apex_t': round(seq[peak_k]['t'], 3),
                        'release_t': round(seq[min(len(seq) - 1, m + 1)]['t'], 3),
                        'anchor_xy': [round(p_start[0], 4), round(p_start[1], 4)],
                        'end_xy': [round(p_end[0], 4), round(p_end[1], 4)],
                        'sweep_vec': [round(dx, 4), round(dy, 4)],
                        'direction': sweep_dir,
                        'peak_speed': round(vels[peak_k], 3),
                        'confidence': round(min(0.96, 0.52 + disp * 1.4 + min(0.22, vels[peak_k] * 0.12)), 3),
                        'semantics': ACTING_CATALOG['palm_sweep']['meanings'],
                        'styles': ACTING_CATALOG['palm_sweep']['candidate_styles'],
                    })
                k = m + 1
            else:
                k += 1

        # C. Circular Loop Gesture (cumulative angular rotation >= 195 deg over 0.45..2.0s)
        if len(seq) >= 6:
            win_len = min(len(seq), 16)
            for s0 in range(0, len(seq) - 5, 3):
                sub = seq[s0:min(len(seq), s0 + win_len)]
                if sub[-1]['t'] - sub[0]['t'] > 2.2 or sub[-1]['t'] - sub[0]['t'] < 0.38:
                    continue
                pts = np.array([h['index'] for h in sub], dtype=np.float64)
                ctr = pts.mean(axis=0)
                radii = np.hypot(pts[:, 0] - ctr[0], (pts[:, 1] - ctr[1]) * (16.0 / 9.0))
                if float(np.median(radii)) < 0.036:
                    continue
                angs = np.unwrap(np.arctan2(pts[:, 1] - ctr[1], pts[:, 0] - ctr[0]))
                total_deg = float(math.degrees(abs(angs[-1] - angs[0])))
                if total_deg >= 195.0:
                    sample_ids = np.linspace(0, len(sub) - 1, min(7, len(sub))).astype(int)
                    arc_pts = [[round(float(pts[idx, 0]), 4), round(float(pts[idx, 1]), 4)] for idx in sample_ids]
                    events.append({
                        'kind': 'circular_loop',
                        'side': vside,
                        'onset_t': round(sub[0]['t'], 3),
                        'apex_t': round(sub[len(sub) // 2]['t'], 3),
                        'release_t': round(sub[-1]['t'], 3),
                        'anchor_xy': [round(float(ctr[0]), 4), round(float(ctr[1]), 4)],
                        'arc_points': arc_pts,
                        'rotation_deg': round(total_deg, 1),
                        'confidence': round(min(0.95, 0.55 + (total_deg - 195.0) / 360.0), 3),
                        'semantics': ACTING_CATALOG['circular_loop']['meanings'],
                        'styles': ACTING_CATALOG['circular_loop']['candidate_styles'],
                    })
                    break

        # D. Point to Camera
        pt_frames = [h for h in seq if h.get('point_ratio', 1.0) > 1.23 and (h.get('fore_z', 0.0) < -0.018 or h['gesture'] in ('pointing_camera', 'pointing'))]
        if len(pt_frames) >= 2 and (pt_frames[-1]['t'] - pt_frames[0]['t']) <= 2.4:
            apex_p = max(pt_frames, key=lambda h: h.get('point_ratio', 1.0) - h.get('fore_z', 0.0) * 3.0)
            events.append({
                'kind': 'point_to_camera',
                'side': vside,
                'onset_t': round(pt_frames[0]['t'], 3),
                'apex_t': round(apex_p['t'], 3),
                'release_t': round(pt_frames[-1]['t'], 3),
                'anchor_xy': apex_p['index'],
                'confidence': round(min(0.94, 0.56 + 0.08 * len(pt_frames)), 3),
                'semantics': ACTING_CATALOG['point_to_camera']['meanings'],
                'styles': ACTING_CATALOG['point_to_camera']['candidate_styles'],
            })

        # E. Single-Hand Raise Presentation (lifting product/hand from lower half to showcase zone)
        ys = [h.get('palm', h['wrist'])[1] for h in seq]
        min_y_idx = int(np.argmin(ys))
        if min_y_idx > 0 and (ys[0] - ys[min_y_idx]) >= 0.085 and ys[min_y_idx] < 0.72:
            rel_idx = min_y_idx
            while rel_idx + 1 < len(seq) and ys[rel_idx + 1] <= ys[min_y_idx] + 0.075:
                rel_idx += 1
            events.append({
                'kind': 'hand_raise_present',
                'side': vside,
                'onset_t': round(seq[max(0, min_y_idx - 2)]['t'], 3),
                'apex_t': round(seq[min_y_idx]['t'], 3),
                'release_t': round(seq[min(len(seq) - 1, rel_idx + 1)]['t'], 3),
                'anchor_xy': seq[min_y_idx].get('palm', seq[min_y_idx]['wrist']),
                'lift_dy': round(float(ys[0] - ys[min_y_idx]), 4),
                'confidence': round(min(0.94, 0.56 + (ys[0] - ys[min_y_idx]) * 1.6), 3),
                'semantics': ACTING_CATALOG['hand_raise_present']['meanings'],
                'styles': ACTING_CATALOG['hand_raise_present']['candidate_styles'],
            })

    # 2. Dual-Hand Simultaneous Presentation (both hands active in showcase band)
    dual_rows = [r for r in rows if len(r.get('hands') or []) >= 2]
    if len(dual_rows) >= 2:
        apex_d = min(dual_rows, key=lambda r: np.mean([h.get('palm', h['wrist'])[1] for h in r['hands']]))
        mid_x = float(np.mean([h.get('palm', h['wrist'])[0] for h in apex_d['hands']]))
        mid_y = float(np.mean([h.get('palm', h['wrist'])[1] for h in apex_d['hands']]))
        events.append({
            'kind': 'dual_hand_present',
            'side': 'both',
            'onset_t': round(float(dual_rows[0]['t']), 3),
            'apex_t': round(float(apex_d['t']), 3),
            'release_t': round(float(dual_rows[-1]['t']), 3),
            'anchor_xy': [round(mid_x, 4), round(mid_y, 4)],
            'confidence': round(min(0.96, 0.60 + 0.06 * len(dual_rows)), 3),
            'semantics': ACTING_CATALOG['dual_hand_present']['meanings'],
            'styles': ACTING_CATALOG['dual_hand_present']['candidate_styles'],
        })

    # 3. Facial & Full-Body Acting Primitives (sudden_eye_widen, head_tilt_frown, reach_down_reveal)
    face_rows = [(float(r['t']), r['face']) for r in rows if r.get('face')]
    if len(face_rows) >= 3:
        widen_vals = [
            f.get('metrics', {}).get('eye_wide', 0.0) + 0.65 * f.get('metrics', {}).get('brow_up', 0.0)
            for _, f in face_rows
        ]
        base_widen = float(np.percentile(widen_vals, 30))
        peak_wi = int(np.argmax(widen_vals))
        if widen_vals[peak_wi] >= max(0.34, base_widen + 0.14):
            lo_w = max(0, peak_wi - 2)
            hi_w = min(len(face_rows) - 1, peak_wi + 3)
            events.append({
                'kind': 'sudden_eye_widen',
                'side': 'face',
                'onset_t': round(face_rows[lo_w][0], 3),
                'apex_t': round(face_rows[peak_wi][0], 3),
                'release_t': round(face_rows[hi_w][0], 3),
                'anchor_xy': face_rows[peak_wi][1]['center'],
                'confidence': round(min(0.96, 0.54 + (widen_vals[peak_wi] - base_widen) * 1.1), 3),
                'semantics': ACTING_CATALOG['sudden_eye_widen']['meanings'],
                'styles': ACTING_CATALOG['sudden_eye_widen']['candidate_styles'],
            })

        rolls = [f['pose']['roll'] for _, f in face_rows]
        med_roll = float(np.median(rolls))
        tilt_scores = [
            abs(f['pose']['roll'] - med_roll) / 14.0
            + f.get('metrics', {}).get('brow_down', 0.0) * 0.9
            + f.get('metrics', {}).get('squint', 0.0) * 0.8
            + f.get('metrics', {}).get('pucker_frown', 0.0) * 0.7
            for _, f in face_rows
        ]
        peak_ti = int(np.argmax(tilt_scores))
        if tilt_scores[peak_ti] >= 0.56:
            events.append({
                'kind': 'head_tilt_frown',
                'side': 'face',
                'onset_t': round(face_rows[max(0, peak_ti - 2)][0], 3),
                'apex_t': round(face_rows[peak_ti][0], 3),
                'release_t': round(face_rows[min(len(face_rows) - 1, peak_ti + 3)][0], 3),
                'anchor_xy': face_rows[peak_ti][1]['center'],
                'roll_deg': round(face_rows[peak_ti][1]['pose']['roll'], 1),
                'confidence': round(min(0.94, 0.50 + tilt_scores[peak_ti] * 0.42), 3),
                'semantics': ACTING_CATALOG['head_tilt_frown']['meanings'],
                'styles': ACTING_CATALOG['head_tilt_frown']['candidate_styles'],
            })

        pitches = [f['pose']['pitch'] for _, f in face_rows]
        peak_pi = int(np.argmax(pitches))
        if pitches[peak_pi] >= 11.5 or face_rows[peak_pi][1].get('gaze', {}).get('zone') == 'look_down_object':
            # Check if followed by returning gaze/pitch upward (reveal arc!)
            after_pitches = pitches[peak_pi + 1:]
            if not after_pitches or min(after_pitches) <= pitches[peak_pi] - 3.5:
                events.append({
                    'kind': 'reach_down_reveal',
                    'side': 'body',
                    'onset_t': round(face_rows[max(0, peak_pi - 1)][0], 3),
                    'apex_t': round(face_rows[peak_pi][0], 3),
                    'release_t': round(face_rows[min(len(face_rows) - 1, peak_pi + 3)][0], 3),
                    'anchor_xy': [round(face_rows[peak_pi][1]['center'][0], 4), 0.72],
                    'confidence': round(min(0.92, 0.55 + max(0.0, pitches[peak_pi] - 10.0) * 0.03), 3),
                    'semantics': ACTING_CATALOG['reach_down_reveal']['meanings'],
                    'styles': ACTING_CATALOG['reach_down_reveal']['candidate_styles'],
                })

    # Link causal pinch -> palm_sweep pairs (e.g. 18.03s pinch "小贵" -> 18.50s sweep out!)
    pinches = [e for e in events if e['kind'] == 'pinch_emphasis']
    sweeps = [e for e in events if e['kind'] == 'palm_sweep']
    for pe in pinches:
        follow_sw = [
            sw for sw in sweeps
            if sw['side'] == pe['side'] and -0.08 <= (sw['onset_t'] - pe['apex_t']) <= 1.25
        ]
        if follow_sw:
            best_sw = min(follow_sw, key=lambda sw: abs(sw['onset_t'] - pe['release_t']))
            pe['linked_sweep'] = {
                'onset_t': best_sw['onset_t'],
                'apex_t': best_sw['apex_t'],
                'release_t': best_sw['release_t'],
                'direction': best_sw['direction'],
                'sweep_vec': best_sw['sweep_vec'],
            }

    events.sort(key=lambda e: (e['onset_t'], -e['confidence']))
    return events
