"""M18.2 Meta-Tutorial Video Reverse-Engineering Engine (Eyecannndy / ShotDeck 9-D Deconstruction).

Jointly learns from the 3-part tutorial structure:
1. What the teacher explains (讲解内容)
2. What the demo clip shows (示范画面)
3. Why the editor cut it that way (创作意图与前后镜头因果)

Automatically separates 5 meta-tutorial states so pedagogical overlays are NEVER confused with commercial style:
- teacher_fullscreen (教学者全屏出镜讲解)
- demo_clean (纯净被分析原成片)
- demo_with_teacher_pip (原成片 + 教学者抠像画中画叠层 -> 自动掩膜剥离讲师区后再测算原成片运动)
- teacher_annotation_overlay (教学者后期添加的箭头、软件轨道框、暂停黑板说明 -> 标记 pedagogical_only)
- replay_slowmo_pause (重播、慢放、暂停拆解片段 -> 交叉哈希去重与帧率节奏识别)

Outputs 9-dimension reverse parameters per demonstration with explicit estimates & confidence scores.
"""
from __future__ import annotations
from pathlib import Path
import hashlib
import json
import math
import re
import subprocess as sp
import cv2 as cv
import numpy as np
from tokens18 import fit_easing_curve

STUDY_REV = 'study209-fidelity1'
ROOT = Path(__file__).resolve().parents[1]
CACHE_DIR = ROOT / 'MediaIntelligence' / 'study18'


def _decode_window(video_path: str, start_s: float, dur_s: float, fps: float = 12.0, w: int = 216, h: int = 384) -> np.ndarray:
    cmd = [
        'ffmpeg', '-v', 'error', '-nostdin', '-threads', '2',
        '-ss', f'{max(0.0, start_s):.3f}', '-i', str(video_path), '-t', f'{max(0.25, dur_s):.3f}',
        '-an', '-vf', f'fps={fps},scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2',
        '-pix_fmt', 'bgr24', '-f', 'rawvideo', '-',
    ]
    raw = sp.check_output(cmd, creationflags=getattr(sp, 'CREATE_NO_WINDOW', 0))
    if not raw:
        return np.zeros((0, h, w, 3), dtype=np.uint8)
    return np.frombuffer(raw, dtype=np.uint8).reshape(-1, h, w, 3).copy()


def _hsv_hist(bgr: np.ndarray, mask: np.ndarray | None = None) -> np.ndarray:
    hsv = cv.cvtColor(bgr, cv.COLOR_BGR2HSV)
    hist = cv.calcHist([hsv], [0, 1], mask, [18, 12], [0, 180, 0, 256])
    cv.normalize(hist, hist)
    return hist.ravel().astype(np.float32)


def _dhash(gray: np.ndarray) -> np.ndarray:
    small = cv.resize(gray, (17, 16), interpolation=cv.INTER_AREA)
    return (small[:, 1:] > small[:, :-1]).ravel()


def _affine_scale_and_shift(a_gray: np.ndarray, b_gray: np.ndarray, valid_mask: np.ndarray | None = None) -> dict | None:
    pts = cv.goodFeaturesToTrack(a_gray, 120, 0.015, 6, mask=valid_mask)
    if pts is None or len(pts) < 7:
        return None
    nxt, ok, err = cv.calcOpticalFlowPyrLK(a_gray, b_gray, pts, None, winSize=(15, 15), maxLevel=2)
    keep = (ok.ravel() > 0) & (err.ravel() < 18.0)
    if int(keep.sum()) < 6:
        return None
    p0 = pts[keep]
    p1 = nxt[keep]
    mat, inliers = cv.estimateAffinePartial2D(p0, p1, ransacReprojThreshold=2.2)
    if mat is None or inliers is None or int(inliers.sum()) < 5:
        return None
    scale = float(math.hypot(mat[0, 0], mat[0, 1]))
    if not (0.55 <= scale <= 1.85):
        return None
    inlier_ratio = float(inliers.sum()) / max(1, len(pts))
    return {
        'scale': round(scale, 4),
        'dx': round(float(mat[0, 2]) / a_gray.shape[1], 4),
        'dy': round(float(mat[1, 2]) / a_gray.shape[0], 4),
        'inliers': int(inliers.sum()),
        'confidence': round(min(0.96, 0.35 + inlier_ratio * 0.75), 2),
    }


def _detect_pedagogical_annotations(bgr: np.ndarray) -> dict:
    """Detect synthetic teacher overlays: yellow/cyan arrows, UI waveform boxes, dimmed chalkboard pauses."""
    H, W = bgr.shape[:2]
    hsv = cv.cvtColor(bgr, cv.COLOR_BGR2HSV)
    # High-saturation pure yellow/cyan annotation graphics in upper/mid regions
    yellow_arrow = (hsv[:, :, 0] >= 18) & (hsv[:, :, 0] <= 36) & (hsv[:, :, 1] >= 175) & (hsv[:, :, 2] >= 185)
    cyan_box = (hsv[:, :, 0] >= 84) & (hsv[:, :, 0] <= 108) & (hsv[:, :, 1] >= 165) & (hsv[:, :, 2] >= 170)

    # Sharp axis-aligned UI screenshot / waveform boxes (nested straight horizontal+vertical lines)
    edges = cv.Canny(cv.cvtColor(bgr, cv.COLOR_BGR2GRAY), 80, 180)
    horiz = cv.morphologyEx(edges, cv.MORPH_OPEN, np.ones((1, max(18, W // 7)), np.uint8))
    vert = cv.morphologyEx(edges, cv.MORPH_OPEN, np.ones((max(18, H // 14), 1), np.uint8))
    ui_rect_score = float((horiz > 0).mean() + (vert > 0).mean())

    # Dimmed pedagogical chalkboard (e.g. "内心独白/吐槽", "BGM的本质"): background severely darkened (< 42 luma)
    upper_luma = float(bgr[:round(H * 0.55), :, :].mean())
    chalkboard = upper_luma < 36.0 and float((bgr[:round(H * 0.55)] > 175).mean()) > 0.008

    arrow_ratio = float(yellow_arrow[:round(H * 0.65)].mean() + cyan_box[:round(H * 0.65)].mean())
    has_annot = bool(arrow_ratio > 0.0035 or ui_rect_score > 0.012 or chalkboard)
    return {
        'has_teacher_annotation': has_annot,
        'chalkboard_explain_board': chalkboard,
        'vector_arrow_or_highlight': bool(arrow_ratio > 0.0035),
        'software_ui_or_waveform_box': bool(ui_rect_score > 0.012),
        'upper_luma': round(upper_luma, 1),
    }


def _detect_teacher_pip(bgr: np.ndarray, teacher_room_hist: np.ndarray | None, teacher_torso_hist: np.ndarray | None) -> dict:
    """Distinguish teacher_fullscreen vs demo_with_teacher_pip vs demo_clean."""
    H, W = bgr.shape[:2]
    upper_hist = _hsv_hist(bgr[:round(H * 0.45), :])
    mid_torso_hist = _hsv_hist(bgr[round(H * 0.48):round(H * 0.88), round(W * 0.18):round(W * 0.82)])

    full_teacher_sim = 0.0
    if teacher_room_hist is not None and teacher_torso_hist is not None:
        r_sim = float(cv.compareHist(upper_hist, teacher_room_hist, cv.HISTCMP_CORREL))
        t_sim = float(cv.compareHist(mid_torso_hist, teacher_torso_hist, cv.HISTCMP_CORREL))
        full_teacher_sim = 0.55 * max(0.0, r_sim) + 0.45 * max(0.0, t_sim)

    if full_teacher_sim > 0.72:
        return {'mode': 'teacher_fullscreen', 'pip_box': None, 'confidence': round(min(0.96, full_teacher_sim), 2)}

    # Check bottom-left PiP region (x in [0, 0.54], y in [0.50, 1.0]) for white cutout outline + teacher torso match
    pip_roi = bgr[round(H * 0.52):, :round(W * 0.54)]
    hsv_pip = cv.cvtColor(pip_roi, cv.COLOR_BGR2HSV)
    # White PiP cutout stroke around teacher silhouette in bottom-left
    white_rim = (hsv_pip[:, :, 1] < 38) & (hsv_pip[:, :, 2] > 218)
    rim_edges = cv.Canny((white_rim.astype(np.uint8) * 255), 50, 150)
    rim_density = float((rim_edges > 0).mean())

    pip_sim = 0.0
    if teacher_torso_hist is not None:
        pip_hist = _hsv_hist(bgr[round(H * 0.66):round(H * 0.96), :round(W * 0.48)])
        pip_sim = max(0.0, float(cv.compareHist(pip_hist, teacher_torso_hist, cv.HISTCMP_CORREL)))

    if (pip_sim > 0.44 and rim_density > 0.008) or rim_density > 0.019:
        return {
            'mode': 'demo_with_teacher_pip',
            'pip_box': [0.0, 0.49, 0.55, 0.51],
            'confidence': round(min(0.95, 0.48 + pip_sim * 0.35 + rim_density * 8.0), 2),
        }
    return {'mode': 'demo_clean', 'pip_box': None, 'confidence': 0.86}


def _infer_purpose_and_technique(spoken: str, fg_stable: bool, bg_pullback: bool, zoom_3beat: bool, has_rim: bool, has_behind_type: bool) -> tuple[str, dict | None]:
    """Synthesize joint triad (what explained + what shown + why) into structured technique metadata."""
    s = spoken
    if bg_pullback or re.search(r'抠[像向]|保持不动|往后一[串蹿]|拉扯|冲击', s):
        return (
            '保持人物主体视觉锚点稳定，通过环境背景快速独立后撤制造空间视差冲击并让出数字/关键词排版区',
            {
                'slug': 'spatial_pullback_reveal',
                'name': '逆向习得 · 主体稳定空间后撤',
                'taxonomy': 'spatial_parallax',
                'intent': '强调核心数字/清单钩子，制造视觉拉扯与心理冲击',
                'when_applicable': '数量揭示、价格反差、关键结论出场',
                'triggers': ['这7个', '七个', '三种', '价格', '回购', '居然'],
                'required_evidence': {'person_matte_min': 0.14, 'person_matte_max': 0.88, 'min_duration_s': 1.0},
                'choreography': {'actions': ['person_isolate', 'bg_pullback', 'behind_giant_type'], 'easing_token': 'expo_punch'},
            },
        )
    if zoom_3beat or re.search(r'突然放大|缩回去|三段论|响指|拉回来|真心话', s):
        return (
            '用突然推进打断平淡节奏拉回游离注意力，化解敏感/痛点话题严肃感后再收回正常景别真诚表达',
            {
                'slug': 'emotional_three_beat',
                'name': '逆向习得 · 情绪三段式推拉',
                'taxonomy': 'rhythmic_3beat',
                'intent': '强行召回注意力并制造情绪反差与幽默感，随后回归真诚沟通',
                'when_applicable': '转折吐槽、价格/痛点反转、自嘲包袱句',
                'triggers': ['但是', '这个钱', '心甘情愿', '进货', '没招', '本来', '居然'],
                'required_evidence': {'person_matte_min': 0.10, 'min_duration_s': 1.3},
                'choreography': {'actions': ['emotion_push_pull', 'token_emphasis', 'contrast_drop'], 'easing_token': 'emphasized_decel'},
            },
        )
    if re.search(r'关键[帧针].*跟|手部动作|视觉聚焦|念到.*名字|右边.*左边|指引感', s):
        return (
            '点名实物瞬间推进聚焦，并让镜头焦点与说明标签紧跟真实手部动作与左右实物交接',
            {
                'slug': 'causal_object_relay',
                'name': '逆向习得 · 手势驱动实物视觉接力',
                'taxonomy': 'causal_object_relay',
                'intent': '强化口播词与真实实物的因果对应及交互指引感',
                'when_applicable': '多商品/多步骤依次出镜、手势指向或拿取实物讲解',
                'triggers': ['你看', '比如', '这个', '第一', '第二', '找到', '这一套'],
                'required_evidence': {'requires_object': True, 'requires_hand_motion': True, 'min_duration_s': 0.9},
                'choreography': {'actions': ['action_follow', 'along_object_type', 'object_relay'], 'easing_token': 'spring_out'},
            },
        )
    if has_rim or re.search(r'轮廓|描[边面]|发光|虚线|强调主体|搞笑反[差插]', s):
        return (
            '在商品或主体出场时勾勒单层/发光/虚线轮廓，从复杂背景中分离主体并配合反差感收尾',
            {
                'slug': 'contour_rim_isolation',
                'name': '逆向习得 · 轮廓描边主体分离',
                'taxonomy': 'contour_isolation',
                'intent': '降低复杂背景下的视觉搜索成本，强化产品主体辨识度与结尾反差幽默',
                'when_applicable': '核心商品定格展示、多物件同框点名、结尾态度收束',
                'triggers': ['真爱', '变成', '价格', '最后', '总结', '推荐'],
                'required_evidence': {'requires_object_or_matte': True, 'min_duration_s': 0.8},
                'choreography': {'actions': ['object_extract', 'person_outline', 'object_showcase'], 'easing_token': 'emphasized_decel'},
            },
        )
    if re.search(r'听觉留白|干扰信号|钩子结束.*音乐|阶梯式上升', s):
        return (
            '开场钩子保留纯干声听觉留白去除BGM干扰，进正文后阶梯拉起音乐推动情绪递进',
            {
                'slug': 'acoustic_hook_void',
                'name': '逆向习得 · 开场听觉留白与阶梯进乐',
                'taxonomy': 'acoustic_void',
                'intent': '聚焦前3秒核心钩子文案与语调，制造面对面唠嗑真实感',
                'when_applicable': '痛点提问开场、悬念数字钩子起手句',
                'triggers': ['朋友', '想问', '有些', '大家', '你知道'],
                'required_evidence': {'opening_only': True, 'min_duration_s': 1.4},
                'choreography': {'actions': ['rhythm_break'], 'easing_token': 'smooth_in_out'},
            },
        )
    if has_behind_type:
        return (
            '在人物双肩与头顶负空间置入大号动态标题，利用前景人物遮挡形成空间纵深层次',
            {
                'slug': 'swiss_split_behind_type',
                'name': '逆向习得 · 人物遮挡纵深大字',
                'taxonomy': 'kinetic_swiss_type',
                'intent': '不遮挡五官的前提下强化态度词与视觉记忆点',
                'when_applicable': '核心态度词、四字短语、悬念数字',
                'triggers': ['心甘情愿', '进货', '回购', '没招'],
                'required_evidence': {'person_matte_min': 0.15, 'min_duration_s': 1.0},
                'choreography': {'actions': ['person_isolate', 'behind_giant_type'], 'easing_token': 'emphasized_decel'},
            },
        )
    return ('通过局部景别或节奏变化维持画面信息密度与观看注意力', None)


def learn(folder: Path, lines: list[list], examples: list[dict], reference_path: str | None = None) -> list[dict]:
    """Reverse-engineer tutorial demonstrations with 5-way layer separation & 9-D confidence metrics."""
    folder = Path(folder)
    if reference_path is None:
        job_file = folder.parent / 'job.json'
        if job_file.is_file():
            try:
                reference_path = json.loads(job_file.read_text('utf8')).get('reference')
            except Exception:
                reference_path = None

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    ref_tag = 'ref_unknown'
    cache_file = None
    if reference_path and Path(reference_path).is_file():
        rp = Path(reference_path)
        with rp.open('rb') as src: digest=hashlib.file_digest(src,'sha256').hexdigest()
        ref_sig=hashlib.sha256(json.dumps([STUDY_REV,digest,lines,examples],sort_keys=True).encode()).hexdigest()[:24]
        ref_tag = rp.stem[:16] + '-' + ref_sig[:8]
        cache_file = CACHE_DIR / f'{ref_sig}.json'
        if cache_file.is_file():
            try:
                cached_payload = json.loads(cache_file.read_text('utf8'))
                (folder / 'evidence.json').write_text(json.dumps(cached_payload['cards'], ensure_ascii=False, indent=2), 'utf8')
                import library18
                library18.ingest_reverse_study(ROOT / 'Projects', ref_tag, cached_payload['cards'])
                return cached_payload['summary']
            except Exception:
                pass

    # Fallback tile reader from ref contact sheets if video path unavailable
    sheet_cache = {}

    def read_tile(i: int) -> np.ndarray:
        j = i // 100
        if j not in sheet_cache:
            sheet_cache[j] = cv.imdecode(np.frombuffer((folder / f'ref{j}.jpg').read_bytes(), np.uint8), 1)
        y = (i % 100) // 10 * 176
        x = (i % 10) * 108
        return sheet_cache[j][y + 16:y + 172, x + 5:x + 103].copy()

    # Step 1: Build Teacher Visual Signature from meta-commentary sentences
    teacher_room_hist = None
    teacher_torso_hist = None
    if reference_path and Path(reference_path).is_file():
        teacher_times = [
            0.5 * (float(a) + float(b))
            for a, b, txt in lines[:90]
            if re.search(r'欢迎来到|老规矩|答案就是|记住|我现在开始讲|为什么|我是', str(txt))
        ][:5]
        room_hists, torso_hists = [], []
        for tt in teacher_times:
             clip = _decode_window(reference_path, tt, 0.25, fps=4.0, w=216, h=384)
             if len(clip):
                 f0 = clip[0]
                 H0, W0 = f0.shape[:2]
                 room_hists.append(_hsv_hist(f0[:round(H0 * 0.45), :]))
                 torso_hists.append(_hsv_hist(f0[round(H0 * 0.48):round(H0 * 0.88), round(W0 * 0.18):round(W0 * 0.82)]))
        if room_hists:
            teacher_room_hist = np.mean(room_hists, axis=0).astype(np.float32)
            teacher_torso_hist = np.mean(torso_hists, axis=0).astype(np.float32)

    from studio import Matte
    rvm = Matte()

    seen_hashes: list[tuple[int, np.ndarray]] = []
    cards = []

    # Decode one window ahead. Keep replay detection, mattes and insertion in source order.
    def windows():
        import concurrent.futures as futures
        if not reference_path or not Path(reference_path).is_file():
            for e in examples:yield e,None
            return
        def read_one(e):
            end=float(e['end'])
            start=max(0.,round(end-3.6,2))
            return _decode_window(reference_path,start,max(.8,round(end-start+.2,2)),fps=10.,w=216,h=384)
        with futures.ThreadPoolExecutor(max_workers=1) as pool:
            pending=pool.submit(read_one,examples[0]) if examples else None
            for j,item in enumerate(examples):
                ready=pending.result()
                if j+1<len(examples):pending=pool.submit(read_one,examples[j+1])
                yield item,ready
    for idx_e, (e,decoded) in enumerate(windows()):
        end_t = float(e['end'])
        start_t = max(0.0, round(end_t - 3.6, 2))
        dur_t = max(0.8, round(end_t - start_t + 0.2, 2))
        if reference_path and Path(reference_path).is_file():
            fps_w = 10.0
            seq = decoded
        else:
            fps_w = 1.0 / 0.6
            seq = np.stack([cv.resize(read_tile(i), (216, 384)) for i in e['frames']]) if e.get('frames') else np.zeros((0, 384, 216, 3), np.uint8)

        if len(seq) < 3:
            continue

        H, W = seq[0].shape[:2]
        # Classify each frame's meta-tutorial layer state
        frame_modes = []
        annots = []
        pip_boxes = []
        for f in seq:
            p_info = _detect_teacher_pip(f, teacher_room_hist, teacher_torso_hist)
            a_info = _detect_pedagogical_annotations(f)
            frame_modes.append(p_info['mode'])
            if p_info['pip_box']:
                pip_boxes.append(p_info['pip_box'])
            annots.append(a_info)

        # Keep non-teacher-fullscreen frames for demo measurement
        demo_indices = [k for k, m in enumerate(frame_modes) if m != 'teacher_fullscreen']
        if len(demo_indices) < 3:
            demo_indices = list(range(len(seq)))

        demo_seq = seq[demo_indices]
        dominant_mode = max(set(frame_modes), key=frame_modes.count)
        pip_box = pip_boxes[0] if pip_boxes else None

        # Replay / Slow-mo / Pause detection
        mid_gray = cv.cvtColor(demo_seq[len(demo_seq) // 2], cv.COLOR_BGR2GRAY)
        # Mask out PiP zone for perceptual hash so same demo clip with/without teacher PiP matches as replay!
        hash_crop = mid_gray[:round(H * 0.52), :]
        dh = _dhash(hash_crop)
        replay_of = None
        for prev_id, prev_dh in seen_hashes:
            hamming = float(np.mean(dh != prev_dh))
            if hamming < 0.14:
                replay_of = prev_id
                break
        seen_hashes.append((e['id'], dh))

        # Build valid commercial-area mask (excluding teacher PiP & bottom caption strip)
        valid_demo_mask = np.full((H, W), 255, dtype=np.uint8)
        valid_demo_mask[round(H * 0.78):, :] = 0
        if pip_box:
            px, py, pw, ph = [round(v * s) for v, s in zip(pip_box, (W, H, W, H))]
            valid_demo_mask[max(0, py - 6):min(H, py + ph), max(0, px):min(W, px + pw + 6)] = 0

        # RVM foreground/background separation on demo frames (sampled up to 12 frames around peak motion)
        grays = [cv.cvtColor(f, cv.COLOR_BGR2GRAY) for f in demo_seq]
        raw_diffs = [
            float(cv.absdiff(a, b)[valid_demo_mask > 0].mean()) if (valid_demo_mask > 0).any() else float(cv.absdiff(a, b).mean())
            for a, b in zip(grays, grays[1:])
        ]
        dup_ratio = float(sum(1 for d in raw_diffs if d < 1.15)) / max(1, len(raw_diffs))
        playback_state = 'paused_freeze' if dup_ratio > 0.62 else ('slow_motion' if dup_ratio > 0.30 else 'normal_1x')

        peak_local_i = int(np.argmax(raw_diffs)) if raw_diffs else 0
        peak_t = round(start_t + (demo_indices[min(len(demo_indices) - 1, peak_local_i + 1)]) / fps_w, 2)

        # Decode focused 8-12 frame burst around peak_local_i for RVM foreground vs background motion decoupling
        b0 = max(0, peak_local_i - 4)
        b1 = min(len(demo_seq), peak_local_i + 7)
        burst = demo_seq[b0:b1]
        burst_grays = grays[b0:b1]
        burst_mattes = []
        # Reference fidelity path. Match baseline resolution and sequential state within this reference.
        for bf in burst:
            m_full=rvm(cv.resize(bf,(1080,1920),interpolation=cv.INTER_LINEAR))
            burst_mattes.append(cv.resize(m_full,(W,H),interpolation=cv.INTER_AREA))

        fg_scales, bg_scales, lower_scales, stages = [], [], [], []
        rim_scores = []
        upper_type_behind_votes = 0

        for k in range(len(burst) - 1):
            m_a = burst_mattes[k]
            fg_mask = ((m_a > 0.55) & (valid_demo_mask > 0)).astype(np.uint8) * 255
            bg_mask = ((m_a < 0.22) & (valid_demo_mask > 0)).astype(np.uint8) * 255
            pip_mask = np.zeros((H, W), dtype=np.uint8)
            pip_mask[round(H * 0.52):, :round(W * 0.55)] = 255

            fg_m = _affine_scale_and_shift(burst_grays[k], burst_grays[k + 1], fg_mask)
            bg_m = _affine_scale_and_shift(burst_grays[k], burst_grays[k + 1], bg_mask)
            lo_m = _affine_scale_and_shift(burst_grays[k], burst_grays[k + 1], pip_mask)

            fg_s = fg_m['scale'] if fg_m else None
            bg_s = bg_m['scale'] if bg_m else None
            lo_s = lo_m['scale'] if lo_m else None
            if fg_s is not None:
                fg_scales.append(fg_s)
            if bg_s is not None:
                bg_scales.append(bg_s)
            if lo_s is not None:
                lower_scales.append(lo_s)

            # Rim / contour stroke test along RVM boundary (outside PiP!)
            m_u8 = (m_a * 255).astype(np.uint8)
            band = cv.dilate(m_u8, np.ones((5, 5), np.uint8)) - cv.erode(m_u8, np.ones((5, 5), np.uint8))
            band_valid = (band > 45) & (valid_demo_mask > 0)
            if band_valid.sum() > 40:
                rim_luma = float(burst_grays[k][band_valid].mean())
                bg_luma = float(burst_grays[k][bg_mask > 0].mean()) if (bg_mask > 0).sum() > 40 else rim_luma
                rim_scores.append(max(0.0, rim_luma - bg_luma))

            # Behind-subject / upper display typography test: high-contrast bright glyphs touching RVM upper contour
            upper_zone = (np.arange(H)[:, None] < H * 0.34) & (valid_demo_mask > 0)
            high_ink = (burst_grays[k] > 205) & upper_zone & (m_a < 0.35)
            touch_matte = (cv.dilate((m_a > 0.5).astype(np.uint8), np.ones((7, 7), np.uint8)) > 0) & high_ink
            if float(high_ink.mean()) > 0.006 and touch_matte.sum() >= 6:
                upper_type_behind_votes += 1

            t_stage = round(start_t + demo_indices[b0 + k + 1] / fps_w, 2)
            stages.append({
                't': t_stage,
                'delta': round(raw_diffs[b0 + k], 2),
                'subject_scale': fg_s,
                'bg_scale': bg_s,
                'lower_pip_scale': lo_s,
            })

        # Accumulate trajectory curves for easing fit & parallax divergence
        cum_fg = list(np.cumprod(fg_scales)) if fg_scales else [1.0]
        cum_bg = list(np.cumprod(bg_scales)) if bg_scales else [1.0]
        fg_net = float(cum_fg[-1]) if cum_fg else 1.0
        bg_net = float(cum_bg[-1]) if cum_bg else 1.0
        fg_stable = abs(fg_net - 1.0) < 0.055
        parallax_div = abs(bg_net - fg_net)
        bg_indep_pullback = (parallax_div > 0.065) or (fg_stable and abs(bg_net - 1.0) > 0.05)
        zoom_3beat = (max(cum_fg, default=1.0) - min(cum_fg, default=1.0) > 0.085) or (max(cum_bg, default=1.0) > 1.08 and bg_net < max(cum_bg) - 0.05)

        active_motion_steps = [d for d in raw_diffs if d > max(3.2, float(np.median(raw_diffs)) * 1.25)]
        est_duration_frames = max(6, min(48, round((len(active_motion_steps) / fps_w) * 30)))
        easing_fit = fit_easing_curve(cum_bg if abs(bg_net - 1.0) >= abs(fg_net - 1.0) else cum_fg)

        explain_i = int(e['explain'])
        explain_lines = lines[explain_i:min(len(lines), explain_i + 7)]
        spoken_explain = ' '.join(r[2] for r in explain_lines)
        explain_span = [explain_lines[0][0], explain_lines[-1][1]] if explain_lines else [end_t, end_t + 4.0]

        # Demo's own spoken line right at peak_t
        demo_words = [r[2] for r in lines if float(r[0]) <= peak_t + 0.6 and float(r[1]) >= start_t]
        trigger_phrase = demo_words[-1] if demo_words else (lines[max(0, explain_i - 1)][2] if lines else '')

        annot_rate = sum(1 for a in annots if a['has_teacher_annotation']) / max(1, len(annots))
        chalkboard_rate = sum(1 for a in annots if a['chalkboard_explain_board']) / max(1, len(annots))
        pedagogical_only = bool(dominant_mode == 'teacher_fullscreen' or chalkboard_rate > 0.45 or (playback_state == 'paused_freeze' and annot_rate > 0.5))

        has_rim = float(np.mean(rim_scores)) > 22.0 if rim_scores else False
        has_behind_type = upper_type_behind_votes >= 1

        purpose_text, inferred_tech = _infer_purpose_and_technique(
            spoken_explain, fg_stable, bg_indep_pullback, zoom_3beat, has_rim, has_behind_type
        )

        # Neighbor shot rhythm context
        prev_delta = round(float(np.mean(raw_diffs[:max(1, peak_local_i)])), 2)
        post_delta = round(float(np.mean(raw_diffs[peak_local_i + 1:])), 2) if peak_local_i + 1 < len(raw_diffs) else prev_delta
        context_why = (
            '前段画面静态平缓，此处通过突发视觉位移打破死板平面、重新抓回注意力'
            if prev_delta < 4.5 and max(raw_diffs, default=0) > 6.5
            else '承接连续口播信息流，在关键词落点建立视觉层次与指引锚点'
        )

        overall_conf = round(
            float(np.clip(
                0.52
                + (0.18 if len(bg_scales) >= 2 else 0.0)
                + (0.14 if not pedagogical_only else -0.22)
                + (0.10 if inferred_tech is not None else 0.0),
                0.25,
                0.95,
            )),
            2,
        )

        card = {
            'id': e['id'],
            'demo_span': [start_t, round(end_t, 2)],
            'explain': explain_i,
            'explain_span': explain_span,
            'spoken': spoken_explain,
            'peak': peak_t,
            'meta_separation': {
                'layer_state': dominant_mode,
                'teacher_pip_masked': pip_box is not None,
                'teacher_pip_box': pip_box,
                'has_teacher_annotations': annot_rate > 0.25,
                'pedagogical_chalkboard': chalkboard_rate > 0.45,
                'playback_state': playback_state,
                'replay_of_demo_id': replay_of,
            },
            'pedagogical_only': pedagogical_only,
            'is_replay_only': replay_of is not None and playback_state != 'normal_1x',
            'reverse_deconstruction': {
                'person': {
                    'relatively_stable': fg_stable,
                    'net_scale': round(fg_net, 3),
                    'confidence': round(0.84 if len(fg_scales) >= 2 else 0.48, 2),
                    'status': 'measured' if len(fg_scales) >= 2 else 'estimated',
                },
                'background': {
                    'independent_scaling': bg_indep_pullback,
                    'net_scale': round(bg_net, 3),
                    'parallax_divergence': round(parallax_div, 3),
                    'confidence': round(0.86 if len(bg_scales) >= 2 else 0.44, 2),
                    'status': 'measured' if len(bg_scales) >= 2 else 'estimated',
                },
                'edge': {
                    'has_cutout_or_stroke': bool(bg_indep_pullback or has_rim),
                    'rim_contrast_delta': round(float(np.mean(rim_scores)), 1) if rim_scores else 0.0,
                    'style': 'rim_stroke' if has_rim else ('clean_matte' if bg_indep_pullback else 'natural_frame'),
                    'confidence': 0.79 if rim_scores else 0.50,
                },
                'timing': {
                    'duration_frames_30fps': est_duration_frames,
                    'peak_t': peak_t,
                    'confidence': 0.78 if active_motion_steps else 0.45,
                },
                'speed_and_easing': {
                    'launch_profile': '快速启动 (Fast Impulse)' if easing_fit['token'] in ('expo_punch', 'emphasized_decel', 'spring_out') else '平稳过渡 (Smooth)',
                    'easing_token': easing_fit['token'],
                    'confidence': easing_fit['confidence'],
                    'status': easing_fit['status'],
                },
                'typography_relation': {
                    'relation': 'behind_subject_occluded' if has_behind_type else ('pedagogical_caption_ignored' if pedagogical_only else 'clean_or_foreground_accent'),
                    'confidence': 0.80 if has_behind_type else 0.62,
                },
                'speech_trigger': {
                    'matched_phrase': trigger_phrase,
                    'peak_t': peak_t,
                },
                'shot_context': {
                    'pre_motion': prev_delta,
                    'post_motion': post_delta,
                    'why_change_needed': context_why,
                },
                'creative_purpose': purpose_text,
            },
            'creative_purpose': purpose_text,
            'inferred_technique': inferred_tech,
            'confidence': overall_conf,
            'motion': stages,
        }
        cards.append(card)

    (folder / 'evidence.json').write_text(json.dumps(cards, ensure_ascii=False, indent=2), 'utf8')
    import library18
    library18.ingest_reverse_study(ROOT / 'Projects', ref_tag, cards)

    # Compact host-friendly summary preserving backward-compatible fields + rich M18.2 intelligence
    summary = [
        {
            'id': c['id'],
            'peak': c['peak'],
            'layer_state': c['meta_separation']['layer_state'],
            'pedagogical_only': c['pedagogical_only'],
            'playback_state': c['meta_separation']['playback_state'],
            'replay_of': c['meta_separation']['replay_of_demo_id'],
            'person_stable': c['reverse_deconstruction']['person']['relatively_stable'],
            'bg_independent_scale': c['reverse_deconstruction']['background']['independent_scaling'],
            'bg_net_scale': c['reverse_deconstruction']['background']['net_scale'],
            'duration_frames': c['reverse_deconstruction']['timing']['duration_frames_30fps'],
            'easing': c['reverse_deconstruction']['speed_and_easing']['easing_token'],
            'typography_relation': c['reverse_deconstruction']['typography_relation']['relation'],
            'trigger_phrase': c['reverse_deconstruction']['speech_trigger']['matched_phrase'],
            'purpose': c['creative_purpose'],
            'technique_slug': c['inferred_technique']['slug'] if c['inferred_technique'] else None,
            'confidence': c['confidence'],
            'scale': [s['bg_scale'] if s['bg_scale'] is not None else s['subject_scale'] for s in c['motion']],
            'lower': [s['lower_pip_scale'] for s in c['motion']],
        }
        for c in cards
    ]
    if cache_file is not None:
        try:
            cache_file.write_text(json.dumps({'cards': cards, 'summary': summary}, ensure_ascii=False), 'utf8')
        except Exception:
            pass
    return summary
