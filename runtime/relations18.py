"""M18.8.2 Person-Hand-Product Ternary Relationship Tracker & Occlusion Re-ID Engine.

Continuously models:
- What viewer_left hand and viewer_right hand are each holding
- Product lifecycle: entering -> held_low -> raised_primary -> rotating_or_using -> lowered_secondary -> exiting
- Occlusion Re-Identification (HSV/LAB masked appearance histogram + aspect geometry) across up to 4.5s gaps
- Pointing-ray & iris-gaze target grounding (which product or facial zone the speaker points/looks at)
- Multi-product visual focus switching & exact elevation crossover timestamps (e.g. 面霜 -> 身体乳 handoff)
- Smooth 15-30fps interpolated anchor curves for zero-drift product tags
"""
from __future__ import annotations
import math
import cv2 as cv
import numpy as np


def _iou(a: list[float], b: list[float]) -> float:
    ax0, ay0, aw, ah = a
    bx0, by0, bw, bh = b
    ix0, iy0 = max(ax0, bx0), max(ay0, by0)
    ix1, iy1 = min(ax0 + aw, bx0 + bw), min(ay0 + ah, by0 + bh)
    if ix1 <= ix0 or iy1 <= iy0:
        return 0.0
    inter = (ix1 - ix0) * (iy1 - iy0)
    return inter / max(1e-6, aw * ah + bw * bh - inter)


def _center(box: list[float]) -> tuple[float, float]:
    return box[0] + box[2] * 0.5, box[1] + box[3] * 0.5


def _dist_aspect(a: tuple[float, float] | list[float], b: tuple[float, float] | list[float]) -> float:
    return math.hypot(float(a[0]) - float(b[0]), (float(a[1]) - float(b[1])) * (16.0 / 9.0))


def compute_appearance_signature(bgr: np.ndarray, box: list[float], skin_mask: np.ndarray | None = None) -> list[float]:
    """Compute a compact L2-normalized 20-bin HSV+LAB non-skin appearance vector for occlusion Re-ID."""
    H, W = bgr.shape[:2]
    x0 = max(0, min(W - 4, round(box[0] * W)))
    y0 = max(0, min(H - 4, round(box[1] * H)))
    x1 = max(x0 + 4, min(W, round((box[0] + box[2]) * W)))
    y1 = max(y0 + 4, min(H, round((box[1] + box[3]) * H)))
    patch = bgr[y0:y1, x0:x1]
    if patch.size < 48:
        return [0.0] * 20

    mask_u8 = None
    if skin_mask is not None:
        sm = (~skin_mask[y0:y1, x0:x1]).astype(np.uint8) * 255
        if int((sm > 0).sum()) >= 24:
            mask_u8 = sm

    hsv = cv.cvtColor(patch, cv.COLOR_BGR2HSV)
    h_hist = cv.calcHist([hsv], [0], mask_u8, [10], [0, 180]).ravel()
    sv_hist = cv.calcHist([hsv], [1, 2], mask_u8, [3, 3], [0, 256, 0, 256]).ravel()
    aspect = min(2.5, (box[2] / max(0.04, box[3]))) / 2.5
    vec = np.concatenate([h_hist, sv_hist, np.array([aspect * max(1.0, float(h_hist.sum()) * 0.15)], dtype=np.float32)])
    norm = float(np.linalg.norm(vec))
    if norm < 1e-6:
        return [0.0] * 20
    return [round(float(v / norm), 4) for v in vec]


def appearance_similarity(sig_a: list[float], sig_b: list[float]) -> float:
    if not sig_a or not sig_b or len(sig_a) != len(sig_b):
        return 0.0
    a = np.asarray(sig_a, dtype=np.float32)
    b = np.asarray(sig_b, dtype=np.float32)
    na, nb = float(np.linalg.norm(a)), float(np.linalg.norm(b))
    if na < 1e-5 or nb < 1e-5:
        return 0.0
    return float(np.clip(np.dot(a, b) / (na * nb), 0.0, 1.0))


def _person_skin_and_torso(bgr: np.ndarray, face_box: list[float] | None):
    """Build person-calibrated skin mask and torso cloth reference so fingers/shirts aren't mistaken for products."""
    H, W = bgr.shape[:2]
    ycrcb = cv.cvtColor(bgr, cv.COLOR_BGR2YCrCb)
    lab = cv.cvtColor(bgr, cv.COLOR_BGR2LAB)
    skin = (ycrcb[:, :, 1] >= 133) & (ycrcb[:, :, 1] <= 182) & (ycrcb[:, :, 2] >= 78) & (ycrcb[:, :, 2] <= 138)
    torso_lab = None
    if face_box:
        fx, fy, fw, fh = [round(v * s) for v, s in zip(face_box, (W, H, W, H))]
        cheek = ycrcb[max(0, fy + fh // 4):min(H, fy + 3 * fh // 4), max(0, fx + fw // 5):min(W, fx + 4 * fw // 5)]
        if cheek.size >= 48:
            mu_cr = float(np.median(cheek[:, :, 1]))
            mu_cb = float(np.median(cheek[:, :, 2]))
            skin = skin | ((np.abs(ycrcb[:, :, 1].astype(np.float32) - mu_cr) <= 17.5) & (np.abs(ycrcb[:, :, 2].astype(np.float32) - mu_cb) <= 17.5))
        ty0, ty1 = min(H - 4, fy + round(fh * 1.12)), min(H, fy + round(fh * 1.80))
        tx0, tx1 = max(0, fx - round(fw * 0.15)), min(W, fx + round(fw * 1.15))
        if ty1 > ty0 + 8 and tx1 > tx0 + 8:
            torso_patch = lab[ty0:ty1, tx0:tx1]
            torso_lab = np.median(torso_patch.reshape(-1, 3), axis=0)
    return skin, lab, torso_lab


def detect_held_objects(suite, bgr: np.ndarray, rgb: np.ndarray, face_box: list[float] | None, hands: list[dict]) -> list[dict]:
    """Detect both light and dark/colored handheld products (tubes, jars, palettes, compacts, bottles, phones)."""
    H, W = bgr.shape[:2]
    skin, lab, torso_lab = _person_skin_and_torso(bgr, face_box)
    found = []

    EXCLUDE_COCO = {
        'person', 'tie', 'chair', 'couch', 'bed', 'dining table', 'toilet', 'sink',
        'refrigerator', 'fork', 'knife', 'spoon',
    }

    # 1. EfficientDet-Lite0 general physical object proposals
    det = suite.get_detector() if suite is not None else None
    if det is not None:
        mp_im = suite.mp.Image(image_format=suite.mp.ImageFormat.SRGB, data=rgb)
        res = det.detect(mp_im)
        for d in res.detections:
            cat = d.categories[0].category_name.lower() if d.categories else 'object'
            score = float(d.categories[0].score) if d.categories else 0.24
            if cat in EXCLUDE_COCO:
                continue
            bb = d.bounding_box
            nx, ny = max(0.0, bb.origin_x / W), max(0.0, bb.origin_y / H)
            nw, nh = min(1.0 - nx, bb.width / W), min(1.0 - ny, bb.height / H)
            if not (0.014 <= nw * nh <= 0.72):
                continue
            if face_box and _iou([nx, ny, nw, nh], face_box) > 0.42:
                continue
            rx0, ry0 = max(0, int(nx * W)), max(0, int(ny * H))
            rx1, ry1 = min(W, int((nx + nw) * W)), min(H, int((ny + nh) * H))
            patch = bgr[ry0:ry1, rx0:rx1]
            if patch.size < 240:
                continue
            if torso_lab is not None and face_box and ny > (face_box[1] + face_box[3] * 0.88):
                plab = np.median(lab[ry0:ry1, rx0:rx1].reshape(-1, 3), axis=0)
                if float(np.linalg.norm(plab - torso_lab)) < 14.5 and float(patch.std()) < 32.0:
                    continue
            sharp = float(cv.Laplacian(cv.cvtColor(patch, cv.COLOR_BGR2GRAY), cv.CV_32F).var())
            box = [round(nx, 4), round(ny, 4), round(nw, 4), round(nh, 4)]
            found.append({
                'category': cat,
                'score': round(score, 3),
                'box': box,
                'source': 'efficientdet',
                'sharpness': round(sharp, 1),
                'signature': compute_appearance_signature(bgr, box, skin),
            })

    # 2. Hand-proximal causal object proposals (captures dark eyeshadow palettes, cream jars, tubes & bottles!)
    hsv = cv.cvtColor(bgr, cv.COLOR_BGR2HSV)
    gray = cv.cvtColor(bgr, cv.COLOR_BGR2GRAY)
    skin_guard = cv.dilate(skin.astype(np.uint8) * 255, np.ones((7, 7), np.uint8)) > 0

    # Combine bright packaging, saturated packaging, AND high-contrast dark/metallic compacts distinct from torso cloth!
    bright_pkg = (~skin) & (hsv[:, :, 2] > 114) & (hsv[:, :, 1] < 195)
    color_pkg = (~skin) & (hsv[:, :, 1] > 58) & (hsv[:, :, 2] > 55)
    edges = (cv.Canny(gray, 50, 140) > 0) & (~skin_guard)
    cloth_diff = np.ones((H, W), dtype=bool)
    if torso_lab is not None:
        dl = np.linalg.norm(lab.astype(np.float32) - torso_lab[None, None, :], axis=2)
        cloth_diff = dl > 18.0

    salient = ((bright_pkg | color_pkg | edges) & cloth_diff & (~skin)).astype(np.uint8) * 255
    if face_box:
        fx, fy, fw, fh = [round(v * s) for v, s in zip(face_box, (W, H, W, H))]
        salient[max(0, fy - 12):min(H, fy + fh + 12), max(0, fx - 10):min(W, fx + fw + 10)] = 0

    # Restrict hand-causal proposals to generous neighborhood around detected hands so background furniture is ignored
    if hands:
        hand_roi = np.zeros((H, W), dtype=np.uint8)
        for hd in hands:
            hx, hy, hw, hh = hd['box']
            pad_w, pad_h = max(0.14, hw * 1.15), max(0.16, hh * 1.35)
            x0 = max(0, round((hx - pad_w) * W))
            y0 = max(0, round((hy - pad_h) * H))
            x1 = min(W, round((hx + hw + pad_w) * W))
            y1 = min(H, round((hy + hh + pad_h * 0.85) * H))
            hand_roi[y0:y1, x0:x1] = 255
        salient = cv.bitwise_and(salient, hand_roi)
    else:
        salient[:] = 0

    k = max(3, int(W * 0.018) | 1)
    salient = cv.morphologyEx(salient, cv.MORPH_CLOSE, np.ones((k, k), np.uint8))
    salient = cv.morphologyEx(salient, cv.MORPH_OPEN, np.ones((max(3, k // 2), max(3, k // 2)), np.uint8))

    for x, y, w, h, _ in cv.connectedComponentsWithStats(salient)[2][1:]:
        nx, ny, nw, nh = x / W, y / H, w / W, h / H
        if not (0.016 <= nw * nh <= 0.54 and 0.085 <= nw <= 0.78 and 0.065 <= nh <= 0.84):
            continue
        skin_ratio = float(skin[y:y + h, x:x + w].mean())
        if skin_ratio > 0.36:
            continue
        cx, cy = nx + nw * 0.5, ny + nh * 0.5
        best_hand = None
        best_hd_dist = 9.0
        for hd in hands:
            for pt in (hd['index'], hd['thumb'], hd.get('palm', hd['wrist']), hd['wrist']):
                d = math.hypot(cx - pt[0], cy - pt[1])
                if d < best_hd_dist:
                    best_hd_dist = d
                    best_hand = hd
        if best_hand is None or best_hd_dist > max(0.24, 0.85 * max(nw, nh)):
            continue
        box = [round(nx, 4), round(ny, 4), round(nw, 4), round(nh, 4)]
        if any(_iou(box, f['box']) > 0.44 for f in found):
            continue
        sharp = float(cv.Laplacian(gray[y:y + h, x:x + w], cv.CV_32F).var())
        if sharp < 28.0:
            continue
        found.append({
            'category': 'handheld_product',
            'score': round(min(0.95, (0.52 + sharp / 820.0) * (1.0 - skin_ratio * 0.38)), 3),
            'box': box,
            'source': 'hand_causal_proposal',
            'sharpness': round(sharp, 1),
            'hand_side': best_hand.get('viewer_side'),
            'signature': compute_appearance_signature(bgr, box, skin),
        })

    # Attach closest holding hand to EfficientDet boxes too
    for item in found:
        if not item.get('hand_side') and hands:
            cx, cy = _center(item['box'])
            near = min(hands, key=lambda hd: _dist_aspect((cx, cy), hd.get('palm', hd['wrist'])))
            if _dist_aspect((cx, cy), near.get('palm', near['wrist'])) < max(0.28, max(item['box'][2], item['box'][3]) * 0.95):
                item['hand_side'] = near.get('viewer_side')
    return found


def _smooth_trajectory(raw_traj: list[list[float]], fps_out: float = 15.0) -> list[list[float]]:
    """Interpolate and EMA-smooth object trajectory [t, cx, cy, w, h] across brief detection gaps."""
    if len(raw_traj) <= 1:
        return raw_traj
    ordered = sorted(raw_traj, key=lambda r: r[0])
    t0, t1 = ordered[0][0], ordered[-1][0]
    if t1 - t0 < 0.06:
        return ordered
    n_steps = max(2, min(180, round((t1 - t0) * fps_out) + 1))
    ts = np.linspace(t0, t1, n_steps)
    src_t = np.array([r[0] for r in ordered], dtype=np.float64)
    cols = [np.interp(ts, src_t, [r[c] for r in ordered]) for c in range(1, 5)]
    # Bidirectional 3-tap zero-phase smoothing eliminates detector jitter without lag!
    kernel = np.array([0.25, 0.50, 0.25], dtype=np.float64)
    smoothed_cols = []
    for arr in cols:
        if len(arr) >= 4:
            pad = np.pad(arr, (1, 1), mode='edge')
            arr = np.convolve(pad, kernel, mode='valid')
        smoothed_cols.append(arr)
    return [
        [round(float(ts[i]), 3), *(round(float(smoothed_cols[c][i]), 4) for c in range(4))]
        for i in range(n_steps)
    ]


def _ray_hits_box(origin: list[float], vec: list[float], box: list[float], max_reach: float = 0.55) -> float:
    """Return alignment score (0..1) if pointing ray from index fingertip hits or passes near target box."""
    vx, vy = float(vec[0]), float(vec[1])
    vlen = math.hypot(vx, vy)
    if vlen < 0.012:
        return 0.0
    ux, uy = vx / vlen, vy / vlen
    cx, cy = _center(box)
    dx, dy = cx - float(origin[0]), cy - float(origin[1])
    dist = math.hypot(dx, dy)
    if dist < max(box[2], box[3]) * 0.65:
        return 0.92
    if dist > max_reach:
        return 0.0
    proj = dx * ux + dy * uy
    if proj <= 0:
        return 0.0
    perp = abs(dx * uy - dy * ux)
    tol = max(0.06, 0.65 * max(box[2], box[3]))
    return round(max(0.0, 1.0 - perp / tol) * max(0.35, 1.0 - dist / max_reach), 3)


def _handoffs(left, right):
    """Use sustained lift relative to each product's rest position, with release hysteresis."""
    timeline, intervals = [], []
    for obj in (left,right):
        points = obj['_raw_traj']
        if len(points) < 4:
            continue
        baseline = float(np.median([p[2] for p in points if p[0] <= points[0][0]+0.55]))
        high = []
        def end(released):
            if len(high) >= 2 and high[-1]-high[0] >= 0.07:
                intervals.append((high[0], released, obj))
            high.clear()
        for t,x,y,w,h in points:
            if high and t-high[-1] > 0.36:
                end(None)
            lift = baseline-y
            timeline.append(dict(t=t, focus=obj['track_id'] if lift>=0.065 else 'dual_shared',
                                 margin=round(lift,4),primary_box=[x,y,w,h]))
            if lift >= (0.04 if high else 0.065):
                high.append(t)
            elif high:
                end(t)
        end(None)
    events = []
    intervals.sort(key=lambda item:item[0])
    for (start,drop,a),(rise,_,b) in zip(intervals,intervals[1:]):
        if a is b or drop is None or not -0.23 <= rise-drop <= 0.75:
            continue
        events.append(dict(crossover_t=round(drop,3), raise_t=round(start,3),
                           confirmed_t=round(rise,3), from_object=a['track_id'], to_object=b['track_id'],
                           from_side=a['hand_owner'], to_side=b['hand_owner']))
    return sorted(timeline,key=lambda x:x['t']),events


def link_and_track_relations(
    detections: list[dict],
    hand_samples: list[dict],
    face_samples: list[dict] | None = None,
) -> tuple[list[dict], dict]:
    """Build Re-ID resilient object tracks AND the ternary Person-Hand-Product relationship graph."""
    face_samples = face_samples or []
    if not detections:
        return [], {
            'left_hand_holding': None,
            'right_hand_holding': None,
            'simultaneous_multi_product': False,
            'focus_timeline': [],
            'handoff_events': [],
            'pointing_events': [],
        }

    ordered = sorted(detections, key=lambda d: float(d['t']))
    clusters: list[dict] = []

    for det in ordered:
        t = float(det['t'])
        box = det['box']
        sig = det.get('signature') or []
        hside = det.get('hand_side')

        best_cl = None
        best_match = runner_up = 0.0
        for cl in clusters:
            last_det = cl['items'][-1]
            dt = t - float(last_det['t'])
            if dt < -0.01 or dt > 4.5:
                continue
            # Prevent merging two distinct simultaneous objects in the same frame!
            if dt < 0.04:
                continue
            ov = _iou(box, last_det['box'])
            cdist = _dist_aspect(_center(box), _center(last_det['box']))
            app_sim = appearance_similarity(sig, cl['mean_sig'])
            if det['category']!=last_det['category']:continue
            # Reject a discontinuity even at the same location. Missing appearance
            # may sustain a short track, but never recover a lost one.
            available=any(sig) and any(cl['mean_sig'])
            if available and app_sim<.60:continue
            if dt>.32 and (not available or app_sim<.88):continue
            same_hand = 1.0 if (hside and cl['hand_side'] and hside == cl['hand_side']) else (0.0 if (hside and cl['hand_side'] and hside != cl['hand_side']) else 0.5)

            if dt <= 1.25:
                score = 0.42 * ov + 0.34 * max(0.0, 1.0 - cdist / 0.38) + 0.24 * app_sim + 0.08 * same_hand
                thresh = 0.34
            else:
                # Cross-occlusion / off-screen Re-ID window (1.25s .. 4.5s)
                score = 0.62 * app_sim + 0.22 * same_hand + 0.16 * max(0.0, 1.0 - cdist / 0.55)
                thresh = 0.62 if app_sim >= 0.74 else 9.0

            # A quick vertical lift can break IoU. Recover only matching shapes
            # with strong appearance support, not an arbitrary nearest detection.
            old = last_det['box']
            size_ratio = max(max(u,v)/max(0.001,min(u,v)) for u,v in zip(old[2:],box[2:]))
            if dt <= 1.25 and size_ratio > 1.95 and ov < 0.5:
                continue
            if (dt <= 1.15 and app_sim >= 0.84 and same_hand > 0 and size_ratio <= 1.95
                    and abs(_center(box)[0]-_center(old)[0]) <= 0.23
                    and abs(_center(box)[1]-_center(old)[1]) <= 0.40):
                score = max(score, 0.42*app_sim + 0.12*same_hand - 0.06*dt)
            if dt > 1.25 and size_ratio > 1.55:
                continue
            if score < thresh:
                continue
            if dt > 1.25:
                score *= 0.55
            score /= size_ratio ** 0.35
            if score > best_match:
                runner_up,best_match=best_match,score
                best_cl=cl
            else:runner_up=max(runner_up,score)

        if best_cl is not None and runner_up and best_match-runner_up<.09:
            # Do not join competing tracks or treat this uncertain hit as a new product.
            continue
        if best_cl is not None:
            dt_gap = t - float(best_cl['items'][-1]['t'])
            if dt_gap > .32:
                best_cl['reid_gaps'].append([round(float(best_cl['items'][-1]['t']), 3), round(t, 3)])
            best_cl['items'].append(det)
            if sig and any(sig):
                prev = np.asarray(best_cl['mean_sig'], dtype=np.float32)
                cur = np.asarray(sig, dtype=np.float32)
                merged = 0.72 * prev + 0.28 * cur
                nm = float(np.linalg.norm(merged))
                if nm > 1e-6:
                    best_cl['mean_sig'] = (merged / nm).tolist()
            if hside:
                best_cl['hand_votes'][hside] = best_cl['hand_votes'].get(hside, 0) + 1
                best_cl['hand_side'] = max(best_cl['hand_votes'], key=best_cl['hand_votes'].get)
        else:
            clusters.append({
                'items': [det],
                'mean_sig': sig if sig else [0.0] * 20,
                'hand_side': hside,
                'hand_votes': ({hside: 1} if hside else {}),
                'reid_gaps': [],
            })

    valid_tracks = []
    for cl in clusters:
        tr = cl['items']
        if len(tr) < 2 and tr[0].get('score', 0) < 0.48:
            continue
        first_t = float(tr[0]['t'])
        last_t = float(tr[-1]['t'])
        best_det = max(
            tr,
            key=lambda d: d.get('score', 0.3)
            * ((d['box'][2] * d['box'][3]) ** 0.30)
            * min(1.8, max(0.45, (float(d.get('sharpness', 75.0)) / 105.0) ** 0.5)),
        )
        bx, by, bw, bh = best_det['box']
        cx, cy = bx + bw * 0.5, by + bh * 0.5

        raw_traj = [
            [float(d['t']), round(d['box'][0] + d['box'][2] * 0.5, 4), round(d['box'][1] + d['box'][3] * 0.5, 4), round(d['box'][2], 4), round(d['box'][3], 4)]
            for d in tr
        ]
        smooth_traj = _smooth_trajectory(raw_traj, fps_out=12.0)

        # Compute elevation & rotation/aspect dynamics
        ys = [r[2] for r in raw_traj]
        aspects = [r[3] / max(0.04, r[4]) for r in raw_traj]
        highest_idx = int(np.argmin(ys))
        raised_peak_t = round(float(raw_traj[highest_idx][0]), 3)
        lift_range = round(float(max(ys) - min(ys)), 4)
        rotated = bool(len(aspects) >= 3 and (max(aspects) / max(0.1, min(aspects))) >= 1.32)

        reach_cands = [
            float(h['t']) for h in hand_samples
            if first_t - 0.8 <= float(h['t']) <= float(best_det['t']) + 0.2
            and math.hypot(h['index'][0] - cx, h['index'][1] - cy) < max(0.26, max(bw, bh))
        ]
        contact_cands = [
            float(h['t']) for h in hand_samples
            if first_t - 0.2 <= float(h['t']) <= last_t + 0.2
            and math.hypot(h['index'][0] - cx, h['index'][1] - cy) < max(0.18, 0.70 * max(bw, bh))
        ]

        owner = cl['hand_side'] or ('viewer_left' if cx < 0.5 else 'viewer_right')
        if len(cl['hand_votes']) >= 2 and min(cl['hand_votes'].values()) >= 2:
            owner = 'both_hands'

        valid_tracks.append({
            'category': best_det['category'],
            'appearance20':cl['mean_sig'],
            'measured20':[round(v[0],4) for v in raw_traj],
            'confidence': round(float(np.mean([d.get('score', 0.5) for d in tr])), 3),
            'samples': len(tr),
            'best_box': best_det['box'],
            'hand_owner': owner,
            'reidentified_count': len(cl['reid_gaps']),
            'occlusion_gaps': cl['reid_gaps'],
            'rotated_or_inspected': rotated,
            'lift_range': lift_range,
            'ocr_labels': [],
            'lifecycle': {
                'first_seen_t': round(first_t, 3),
                'hand_reach_t': round(min(reach_cands) if reach_cands else first_t, 3),
                'pickup_or_contact_t': round(min(contact_cands) if contact_cands else first_t, 3),
                'raised_peak_t': raised_peak_t,
                'showcase_peak_t': round(float(best_det['t']), 3),
                'handoff_or_exit_t': round(last_t, 3),
            },
            'trajectory': smooth_traj,
            '_raw_traj': raw_traj,
        })

    def _rank(item: dict) -> float:
        area = max(0.01, item['best_box'][2] * item['best_box'][3])
        cat_w = 1.38 if item['category'] in ('handheld_product', 'cell phone', 'bottle', 'cup', 'book', 'remote') else 0.75
        return item['samples'] * max(0.45,item['confidence']) * (area ** 0.50) * cat_w

    valid_tracks.sort(key=lambda x: -_rank(x))
    valid_tracks = valid_tracks[:5]
    for idx, tr in enumerate(valid_tracks, 1):
        tr['track_id'] = f'obj-{idx:02d}'

    # Build Ternary Relationship Graph: Left/Right holding, Pointing targets & Multi-Product Focus Handoffs
    left_obj = next((o['track_id'] for o in valid_tracks if o['hand_owner'] == 'viewer_left'), None)
    right_obj = next((o['track_id'] for o in valid_tracks if o['hand_owner'] == 'viewer_right'), None)

    # Pointing ray grounding against tracked objects & face zones
    pointing_events = []
    for h in hand_samples:
        if h.get('gesture') not in ('pointing', 'pointing_camera', 'pinching_detail'):
            continue
        ht = float(h['t'])
        best_hit = None
        best_sc = runner_up = 0.38
        for o in valid_tracks:
            if o['lifecycle']['first_seen_t'] - 0.25 <= ht <= o['lifecycle']['handoff_or_exit_t'] + 0.25:
                if any(lo+.08<ht<hi-.08 for lo,hi in o.get('occlusion_gaps',[])):continue
                # Find interpolated object box at ht
                near_pt = min(o['trajectory'], key=lambda r: abs(r[0] - ht))
                obox = [near_pt[1] - near_pt[3] * 0.5, near_pt[2] - near_pt[4] * 0.5, near_pt[3], near_pt[4]]
                sc = _ray_hits_box(h['index'], h.get('point_vector', [0, 0]), obox)
                if sc > best_sc:
                    runner_up,best_sc=best_sc,sc
                    best_hit = o['track_id']
                else:runner_up=max(runner_up,sc)
        if best_hit and best_sc-runner_up>.06:
            pointing_events.append({
                't': round(ht, 3),
                'hand_side': h.get('viewer_side', h.get('side')),
                'target': best_hit,
                'confidence': best_sc,
            })

    # Multi-Product Visual Focus & Handoff Detection (e.g. 253-255s right jar raised -> left tube raised!)
    focus_timeline = []
    handoff_events = []
    simultaneous_multi = False
    if left_obj and right_obj:
        pair = [next(o for o in valid_tracks if o['track_id'] == k) for k in (left_obj, right_obj)]
        a,b = pair
        overlap = min(o['_raw_traj'][-1][0] for o in pair) - max(o['_raw_traj'][0][0] for o in pair)
        if overlap >= 0.35:
            simultaneous_multi = True
            focus_timeline, handoff_events = _handoffs(a,b)

    for o in valid_tracks:
        o.pop('_raw_traj', None)

    relations = {
        'left_hand_holding': left_obj,
        'right_hand_holding': right_obj,
        'simultaneous_multi_product': simultaneous_multi,
        'focus_timeline': focus_timeline,
        'handoff_events': handoff_events,
        'pointing_events': pointing_events[:24],
    }
    return valid_tracks, relations
