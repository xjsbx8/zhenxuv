"""M18.1 Multi-Object Continuous Scene Understanding Engine.

Two-tier architecture (CPU-friendly, content-addressed cache):
- Tier 1 (Low-cost 3fps scan): ShotDeck lighting/color-temp profile, frame-delta curve, audio energy,
  and ASR semantic triggers -> identifies candidate Creative Windows (值得创作的瞬间).
- Tier 2 (Fine-grained 10fps analysis on Creative Windows):
  * Person A: FaceLandmarker (face box, yaw/pitch/roll, iris gaze vector, 52 blendshape expressions),
    HandLandmarker (left/right wrist + thumb/index/middle trajectories, pinch/point/hold/apply/swipe),
    and RVM silhouette (headroom, shoulder span, edge-touch flags, foreground-hand occlusion hints).
  * Object B: EfficientDet-Lite0 + hand-proximal non-skin packaging/screen proposals + causal lifecycle
    (first_seen -> hand_reach -> contact_pickup -> front_showcase -> handoff_exit) + InteractiveSegmenter
    positive/negative stroke RGBA cutout + RapidOCR packaging/screen text verification.
  * Environment C: 12x16 Swiss Modular Grid negative-space solver, Z-depth plane separability,
    and WCAG-checked ShotDeck editorial color palette.
"""
from __future__ import annotations
from pathlib import Path
import hashlib
import json
import math
import re
import subprocess as sp
import time
import cv2 as cv
import numpy as np
from tokens18 import (
    CANVAS_W,
    CANVAS_H,
    SHOT_SCALES,
    select_editorial_palette,
    swiss_cell_to_norm,
)

ROOT = Path(__file__).resolve().parents[1]
MODELS_DIR = ROOT / 'models'
CACHE_DIR = ROOT / 'MediaIntelligence' / 'scene18'
SCENE_REV = 'scene22-3-anchor-v1'

MODEL_AUDIT = {
    'rvm_mobilenetv3': {
        'file': 'rvm_mobilenetv3_fp32.onnx',
        'role': '人物连续抠像与发丝边缘分层',
        'license': 'GPL-3.0 / Existing Bundled Runtime Asset',
        'cross_platform': 'ONNXRuntime CPU/CoreML/DirectML',
    },
    'mediapipe_hand_landmarker': {
        'file': 'hand_landmarker.task',
        'role': '双手21关键点、手指轨迹与拿取/指向手势识别',
        'license': 'Apache-2.0',
        'cross_platform': 'MediaPipe Tasks LiteRT XNNPACK (Windows/macOS/Linux)',
    },
    'mediapipe_face_landmarker': {
        'file': 'face_landmarker.task',
        'role': '面部478点、头部朝向、虹膜视线方向与52维微表情分析',
        'license': 'Apache-2.0',
        'cross_platform': 'MediaPipe Tasks LiteRT XNNPACK (~6ms/frame CPU)',
    },
    'mediapipe_interactive_segmenter_v2': {
        'file': 'interactive_segmentation.task',
        'role': '正负提示点驱动的商品/局部实物高精度分割抠像 (SAM-style INT8)',
        'license': 'Apache-2.0',
        'cross_platform': 'MediaPipe Tasks LiteRT XNNPACK',
    },
    'mediapipe_efficientdet_lite0': {
        'file': 'efficientdet_lite0.tflite',
        'role': '低成本通用实物候选框检测（配合UForm开放词汇语义与手势关联）',
        'license': 'Apache-2.0',
        'cross_platform': 'MediaPipe Tasks LiteRT XNNPACK',
    },
    'uform3_multilingual_and_rapidocr': {
        'file': 'HF-cache uform3-image-text-multilingual-base + RapidOCR ONNX',
        'role': '开放词汇商品/场景语义匹配与包装/屏幕真实文字核验',
        'license': 'Apache-2.0',
        'cross_platform': 'ONNXRuntime CPU',
    },
    'z_depth_multiplane_audit': {
        'file': 'RVM + 3D Landmarks + Defocus/Gradient Z-Planes (Depth-Anything-V2-Small Apache-2.0 compatible; Base/Large CC-BY-NC-4.0 excluded)',
        'role': '前后景空间层次、桌面/背景墙分离与视差运动参数估算',
        'license': 'Apache-2.0 / Built-in',
        'cross_platform': 'NumPy / OpenCV Cross-Platform',
    },
}

CREATIVE_TRIGGER_RE = re.compile(
    r'(\d+|一|二|三|四|五|六|七|八|九|十|百|千|万|折|块|元|毛|半小时|'
    r'但是|居然|其实|本来|结果|依然|没招|奇怪|离谱|真香|进货|心甘情愿|回购|真爱|'
    r'比如|你看|看到|这个|这款|第一|第二|第三|方法|修容|眼影|遮瑕|面霜|喷雾|优惠券|截图)'
)


def _decode_frames(path: str, fps: float, w: int, h: int, start: float = 0.0, duration: float | None = None, chain: str = '', shared=None) -> np.ndarray:
    cmd = ['ffmpeg', '-v', 'error', '-nostdin', '-threads', '2']
    if start > 0.01:
        cmd += ['-ss', f'{start:.3f}']
    cmd += ['-i', str(path)]
    if duration is not None and duration > 0.05:
        cmd += ['-t', f'{duration:.3f}']
    vf = f'fps={fps},scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2'
    if chain:
        if w <= 360 and h <= 640 and duration is None:
            # Analysis proxy only. Preserve source bit depth before tone mapping.
            vf = vf.replace('force_original_aspect_ratio=decrease','force_original_aspect_ratio=decrease:force_divisible_by=2') + ',format=yuv420p10le,' + chain
        else:
            vf = chain + ',' + vf
    if shared is not None:
        import proxy206
        return proxy206.decode(path,vf,w,h,*shared)
    cmd += ['-an', '-vf', vf, '-pix_fmt', 'bgr24', '-f', 'rawvideo', '-']
    raw = sp.check_output(cmd, creationflags=getattr(sp, 'CREATE_NO_WINDOW', 0))
    if not raw:
        return np.zeros((0, h, w, 3), dtype=np.uint8)
    return np.frombuffer(raw, dtype=np.uint8).reshape(-1, h, w, 3).copy()


def _audio_arousal_curve(path: str, step_s: float = 0.25) -> list[float]:
    try:
        raw = sp.check_output(
            ['ffmpeg', '-v', 'error', '-nostdin', '-i', str(path), '-vn', '-ac', '1', '-ar', '16000', '-f', 'f32le', '-'],
            creationflags=getattr(sp, 'CREATE_NO_WINDOW', 0),
        )
    except Exception:
        return []
    pcm = np.frombuffer(raw, dtype=np.float32)
    win = max(160, round(16000 * step_s))
    n = len(pcm) // win
    if n <= 0:
        return []
    rms = np.sqrt(np.mean(pcm[:n * win].reshape(n, win) ** 2, axis=1))
    p90 = max(1e-4, float(np.percentile(rms, 90)))
    return [round(float(min(1.5, v / p90)), 3) for v in rms]


def _classify_shot_scale(face_h: float, matte_cov: float) -> str:
    for code, spec in SHOT_SCALES.items():
        if face_h >= spec['min_face_h']:
            if code == 'WS' and matte_cov > 0.32:
                return 'MS'
            return code
    return 'MCU'


class _VisionSuite:
    """Lazy per-process holder for MediaPipe Tasks + RVM + RapidOCR."""

    def __init__(self):
        self.mp = None
        self.vis = None
        self.face = None
        self.hand = None
        self.det = None
        self.iseg = None
        self.ocr = None

    def ensure_mp(self):
        if self.mp is None:
            import mediapipe as mp
            self.mp = mp
            self.vis = mp.tasks.vision

    def get_face(self):
        self.ensure_mp()
        if self.face is None and (MODELS_DIR / 'face_landmarker.task').is_file():
            opts = self.vis.FaceLandmarkerOptions(
                base_options=self.mp.tasks.BaseOptions(
                    model_asset_buffer=(MODELS_DIR / 'face_landmarker.task').read_bytes()
                ),
                output_face_blendshapes=True,
                output_facial_transformation_matrixes=True,
                num_faces=2,
                min_face_detection_confidence=0.35,
            )
            self.face = self.vis.FaceLandmarker.create_from_options(opts)
        return self.face

    def get_hand(self):
        self.ensure_mp()
        if self.hand is None and (MODELS_DIR / 'hand_landmarker.task').is_file():
            opts = self.vis.HandLandmarkerOptions(
                base_options=self.mp.tasks.BaseOptions(
                    model_asset_buffer=(MODELS_DIR / 'hand_landmarker.task').read_bytes()
                ),
                running_mode=self.vis.RunningMode.IMAGE,
                num_hands=2,
                min_hand_detection_confidence=0.25,
                min_hand_presence_confidence=0.28,
            )
            self.hand = self.vis.HandLandmarker.create_from_options(opts)
        return self.hand

    def get_detector(self):
        self.ensure_mp()
        if self.det is None and (MODELS_DIR / 'efficientdet_lite0.tflite').is_file():
            opts = self.vis.ObjectDetectorOptions(
                base_options=self.mp.tasks.BaseOptions(
                    model_asset_buffer=(MODELS_DIR / 'efficientdet_lite0.tflite').read_bytes()
                ),
                score_threshold=0.22,
                max_results=6,
            )
            self.det = self.vis.ObjectDetector.create_from_options(opts)
        return self.det

    def get_iseg(self):
        self.ensure_mp()
        if self.iseg is None and (MODELS_DIR / 'interactive_segmentation.task').is_file():
            from mediapipe.tasks.python.vision import interactive_segmenter as iseg_mod
            self._iseg_mod = iseg_mod
            opts = iseg_mod.InteractiveSegmenterOptions(
                base_options=self.mp.tasks.BaseOptions(
                    model_asset_buffer=(MODELS_DIR / 'interactive_segmentation.task').read_bytes()
                )
            )
            self.iseg = iseg_mod.InteractiveSegmenter.create_from_options(opts)
        return self.iseg

    def get_ocr(self):
        if self.ocr is None:
            try:
                from rapidocr_onnxruntime import RapidOCR
                self.ocr = RapidOCR(intra_op_num_threads=2,inter_op_num_threads=1)
            except Exception:
                self.ocr = False
        return self.ocr or None

    def close(self):
        for attr in ('face', 'hand', 'det', 'iseg'):
            obj = getattr(self, attr, None)
            if obj is not None:
                try:
                    obj.close()
                except Exception:
                    pass
                setattr(self, attr, None)


def _analyze_face_frame(suite: _VisionSuite, rgb: np.ndarray) -> dict | None:
    import performance18
    return performance18.analyze_face_rich(suite, rgb)


def _analyze_hands_frame(suite: _VisionSuite, rgb: np.ndarray, face_box: list[float] | None) -> list[dict]:
    import performance18
    return performance18.analyze_hands_rich(suite, rgb, face_box)


def _candidate_objects_frame(suite: _VisionSuite, bgr: np.ndarray, rgb: np.ndarray, face_box: list[float] | None, hands: list[dict]) -> list[dict]:
    import relations18
    return relations18.detect_held_objects(suite, bgr, rgb, face_box, hands)


def _iou(a: list[float], b: list[float]) -> float:
    ax0, ay0, aw, ah = a
    bx0, by0, bw, bh = b
    ix0, iy0 = max(ax0, bx0), max(ay0, by0)
    ix1, iy1 = min(ax0 + aw, bx0 + bw), min(ay0 + ah, by0 + bh)
    if ix1 <= ix0 or iy1 <= iy0:
        return 0.0
    inter = (ix1 - ix0) * (iy1 - iy0)
    return inter / max(1e-6, aw * ah + bw * bh - inter)


def _solve_swiss_safe_zones(matte: np.ndarray, face_box: list[float] | None, obj_boxes: list[list[float]], hand_boxes: list[list[float]]) -> dict:
    """Compute 12x16 Swiss Grid negative-space slots and Z-depth occlusion opportunities."""
    H, W = matte.shape[:2]
    ys_fg = np.where(matte.mean(axis=1) > 0.16)[0]
    head_top_y = float(ys_fg[0] / H) if len(ys_fg) else (face_box[1] if face_box else 0.18)
    top_touch = bool(matte[:max(4, H // 40), :].mean() > 0.10)
    left_touch = bool(matte[:, :max(4, W // 36)].mean() > 0.18)
    right_touch = bool(matte[:, -max(4, W // 36):].mean() > 0.18)

    # Upper left & upper right background void area (rows 0..5, cols 0..4 and cols 7..11)
    upper_h = max(10, round(H * 0.36))
    left_void = float(1.0 - matte[:upper_h, :round(W * 0.40)].mean())
    right_void = float(1.0 - matte[:upper_h, round(W * 0.60):].mean())

    if head_top_y >= 0.18 and not top_touch:
        behind_mode = 'natural_headroom'
        rec_settle = 1.0
    elif max(left_void, right_void) >= 0.34:
        behind_mode = 'split_shoulder_grid'
        rec_settle = 0.92 if top_touch else 0.96
    else:
        behind_mode = 'settled_backdrop'
        rec_settle = 0.86

    # Build occupancy mask for foreground callout placement (avoiding face, hands, and active product)
    occ = np.zeros((H, W), dtype=np.float32)
    for box, weight in (
        ([(face_box, 1.0)] if face_box else [])
        + [(b, 0.85) for b in obj_boxes]
        + [(b, 0.65) for b in hand_boxes]
    ):
        x, y, w, h = [round(v * s) for v, s in zip(box, (W, H, W, H))]
        occ[max(0, y):min(H, y + h), max(0, x):min(W, x + w)] = np.maximum(
            occ[max(0, y):min(H, y + h), max(0, x):min(W, x + w)], weight
        )

    # Candidate Swiss Grid callout slots (side badges / emphasis pills)
    candidate_slots = [
        ('upper_right', swiss_cell_to_norm(7, 2, 4.5, 2.2)),
        ('upper_left', swiss_cell_to_norm(0.5, 2, 4.5, 2.2)),
        ('mid_right', swiss_cell_to_norm(7.2, 6.5, 4.3, 2.2)),
        ('mid_left', swiss_cell_to_norm(0.5, 6.5, 4.3, 2.2)),
        ('above_caption', swiss_cell_to_norm(2.0, 9.6, 8.0, 2.0)),
    ]
    scored_slots = []
    for name, rect in candidate_slots:
        rx, ry, rw, rh = [round(v * s) for v, s in zip(rect, (W, H, W, H))]
        patch = occ[max(0, ry):min(H, ry + rh), max(0, rx):min(W, rx + rw)]
        free = 1.0 - float(patch.mean()) if patch.size else 0.0
        scored_slots.append((free, name, rect))
    scored_slots.sort(key=lambda z: -z[0])
    best_free, best_slot_name, best_slot_rect = scored_slots[0]

    # Check caption band (y in [0.71, 0.80]) for hand/product overlap
    cap_occ = float(occ[round(H * 0.70):round(H * 0.81), round(W * 0.08):round(W * 0.92)].mean())
    caption_y = 0.745 if cap_occ < 0.35 else (0.835 if float(occ[round(H * 0.80):round(H * 0.90), :].mean()) < 0.35 else 0.14)

    return {
        'head_top_y': round(head_top_y, 4),
        'edge_flags': {
            'top_touch': top_touch,
            'left_touch': left_touch,
            'right_touch': right_touch,
        },
        'behind_head_band': {
            'mode': behind_mode,
            'recommended_subject_scale': rec_settle,
            'left_shoulder_void': round(left_void, 3),
            'right_shoulder_void': round(right_void, 3),
            'center_y': 0.165 if behind_mode != 'split_shoulder_grid' else 0.195,
            'left_anchor': [0.24, 0.19],
            'right_anchor': [0.76, 0.19],
        },
        'best_callout_slot': {
            'name': best_slot_name,
            'rect': best_slot_rect,
            'clear_ratio': round(best_free, 3),
        },
        'caption_band': {
            'y_center': caption_y,
            'clear_ratio': round(1.0 - cap_occ, 3),
        },
    }


def extract_object_rgba(
    video_path: str,
    timestamp_s: float,
    box: list[float],
    face_box: list[float] | None = None,
    chain: str = '',
    rim_color: tuple[int, int, int] | None = (128, 232, 255),
    strict: bool = False,
) -> np.ndarray:
    """Extract a pixel-accurate RGBA cutout of a verified object at timestamp_s using InteractiveSegmenter v2."""
    frames = _decode_frames(video_path, fps=30 if strict else 1, w=CANVAS_W, h=CANVAS_H, start=max(0.0, timestamp_s), duration=0.12, chain=chain)
    if not len(frames):
        raise ValueError('无法读取实物提取帧')
    bgr = frames[0]
    H, W = bgr.shape[:2]
    bx, by, bw, bh = box
    x0 = max(0, round((bx - bw * 0.14) * W))
    y0 = max(0, round((by - bh * 0.14) * H))
    x1 = min(W, round((bx + bw * 1.14) * W))
    y1 = min(H, round((by + bh * 1.14) * H))
    if x1 - x0 < 32 or y1 - y0 < 32:
        raise ValueError('实物区域过小')

    alpha_full = None
    suite = _VisionSuite()
    try:
        iseg = suite.get_iseg()
        if iseg is not None:
            small_w, small_h = 360, 640
            rgb_small = cv.cvtColor(cv.resize(bgr, (small_w, small_h), interpolation=cv.INTER_AREA), cv.COLOR_BGR2RGB)
            mp_im = suite.mp.Image(image_format=suite.mp.ImageFormat.SRGB, data=rgb_small)
            iseg.set_image(mp_im)
            mod = suite._iseg_mod
            cx, cy = bx + bw * 0.5, by + bh * 0.5
            pos_pts = [
                mod.StrokePoint(float(np.clip(cx, 0.02, 0.98)), float(np.clip(cy, 0.02, 0.98))),
                mod.StrokePoint(float(np.clip(cx - bw * 0.18, 0.02, 0.98)), float(np.clip(cy, 0.02, 0.98))),
                mod.StrokePoint(float(np.clip(cx + bw * 0.18, 0.02, 0.98)), float(np.clip(cy, 0.02, 0.98))),
            ]
            neg_pts = [
                mod.StrokePoint(0.03, 0.03),
                mod.StrokePoint(0.97, 0.03),
            ]
            if face_box:
                neg_pts.append(mod.StrokePoint(
                    float(np.clip(face_box[0] + face_box[2] * 0.5, 0.02, 0.98)),
                    float(np.clip(face_box[1] + face_box[3] * 0.5, 0.02, 0.98)),
                ))
            strokes = [
                mod.Stroke(mod.BrushMode.POSITIVE, pos_pts, True),
                mod.Stroke(mod.BrushMode.NEGATIVE, neg_pts, True),
            ]
            mask_im = iseg.segment(strokes)
            raw_m = np.squeeze(mask_im.numpy_view()).astype(np.float32)
            if raw_m.max() > 1.05:
                raw_m /= 255.0
            roi_check = raw_m[round(by * small_h):round((by + bh) * small_h), round(bx * small_w):round((bx + bw) * small_w)]
            if roi_check.size and 0.12 < float((roi_check > 0.45).mean()) < 0.92:
                cand_alpha = cv.resize(raw_m, (W, H), interpolation=cv.INTER_LINEAR)
                fg_pixels = bgr[y0:y1, x0:x1][cand_alpha[y0:y1, x0:x1] > 0.5]
                # Veto dark featureless shirt cloth cutouts
                if len(fg_pixels) > 100 and (float(fg_pixels.mean()) > 52.0 or float(fg_pixels.std()) > 32.0):
                    alpha_full = cand_alpha
    except Exception:
        alpha_full = None
    finally:
        suite.close()

    crop_bgr = bgr[y0:y1, x0:x1].copy()
    ch, cw = crop_bgr.shape[:2]
    if alpha_full is not None:
        alpha = np.clip(alpha_full[y0:y1, x0:x1] * 255.0, 0, 255).astype(np.uint8)
        # Suppress stray islands outside main object contour
        num_lbl, lbl, stats, _ = cv.connectedComponentsWithStats((alpha > 110).astype(np.uint8))
        if num_lbl > 1:
            best_c = 1 + int(np.argmax(stats[1:, cv.CC_STAT_AREA]))
            keep = (lbl == best_c).astype(np.uint8) * 255
            keep = cv.GaussianBlur(keep, (7, 7), 1.6)
            alpha = np.minimum(alpha, keep)
    else:
        if strict:raise ValueError("实物分离缺乏可靠轮廓")
        mask = np.zeros((ch, cw), np.uint8)
        pad_x, pad_y = max(4, cw // 14), max(4, ch // 14)
        cv.grabCut(crop_bgr, mask, (pad_x, pad_y, max(10, cw - 2 * pad_x), max(10, ch - 2 * pad_y)), None, None, 3, cv.GC_INIT_WITH_RECT)
        fg = np.where((mask == cv.GC_FGD) | (mask == cv.GC_PR_FGD), 255, 0).astype(np.uint8)
        if 0.14 < float((fg > 0).mean()) < 0.90:
            alpha = cv.GaussianBlur(fg, (7, 7), 1.5)
        else:
            alpha = np.zeros((ch, cw), np.uint8)
            cv.roundedRectangle = None
            from PIL import Image, ImageDraw
            pil_a = Image.new('L', (cw, ch), 0)
            ImageDraw.Draw(pil_a).rounded_rectangle((2, 2, cw - 3, ch - 3), radius=min(36, min(cw, ch) // 6), fill=255)
            alpha = np.asarray(pil_a)

    if rim_color is not None:
        dil = cv.dilate(alpha, cv.getStructuringElement(cv.MORPH_ELLIPSE, (9, 9)))
        rim = np.clip(dil.astype(np.int16) - alpha.astype(np.int16), 0, 255).astype(np.uint8)
        rim_f = (rim.astype(np.float32) / 255.0)[:, :, None]
        rim_bgr = np.full_like(crop_bgr, rim_color, dtype=np.uint8)
        crop_bgr = np.clip(crop_bgr.astype(np.float32) * (1.0 - rim_f) + rim_bgr.astype(np.float32) * rim_f, 0, 255).astype(np.uint8)
        alpha = np.maximum(alpha, rim)

    return np.dstack([crop_bgr, alpha])


def analyze_take(
    take_id: str,
    video_path: str,
    lines: list[list],
    duration: float,
    file_sha256: str | None = None,
    chain: str = '',
    motion_sheet: Path | None = None,
    board_dest=None, board_step=1.,
) -> dict:
    """Run two-tier continuous scene understanding on a raw take (cached by SHA256 + SCENE_REV)."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    p = Path(video_path)
    import media_color
    digest = file_sha256 or media_color.sha256(p)
    line_sig = hashlib.sha256(json.dumps(lines, ensure_ascii=False).encode()).hexdigest()[:12]
    cache_key = hashlib.sha256(f'{SCENE_REV}:{digest}:{line_sig}:{chain}'.encode()).hexdigest()[:24]
    cache_file = CACHE_DIR / f'{cache_key}.json'
    cache_views=[(board_dest,cache_file.with_suffix('.board.jpg')),(motion_sheet,cache_file.with_suffix('.motion.jpg'))]
    if cache_file.is_file() and (not board_dest or cache_views[0][1].is_file()):
        try:
            cached = json.loads(cache_file.read_text('utf8'))
            cached['cache_hit'] = True
            cached['take']=take_id
            for dest,src in cache_views:
                if dest and (dest==board_dest or cached.get('silent20')):
                    if dest==motion_sheet and cached.get('sheet_key')!=take_id:raise ValueError('refresh labels')
                    dest.write_bytes(src.read_bytes())
            return cached
        except Exception:
            pass

    t0 = time.perf_counter()
    # ---------------- SINGLE-PASS 6fps 360x640 DECODE (continuous acting + product Re-ID) ----------------
    scan_fps = 6.0
    import proxy206
    decode_meta={}
    all_frames = _decode_frames(video_path, fps=scan_fps, w=360, h=640, chain=chain,shared=(duration,scan_fps,decode_meta))
    if board_dest:proxy206.board(all_frames, board_step,scan_fps,board_dest)
    arousal_audio = _audio_arousal_curve(video_path, step_s=1.0 / scan_fps) if lines else []

    if not len(all_frames):
        raise ValueError(f'素材无法解码画面: {take_id}')

    # ---------------- TIER 1: Low-cost full-clip scan (<15ms in-memory) ----------------
    sample_idx = np.linspace(0, len(all_frames) - 1, min(7, len(all_frames))).astype(int)
    labs = [cv.cvtColor(all_frames[i][::2, ::2], cv.COLOR_BGR2LAB) for i in sample_idx]
    mean_luma = float(np.mean([im[:, :, 0].mean() for im in labs]))
    warm_bias = float(np.mean([im[:, :, 2].mean() - 128.0 for im in labs]))
    contrast_std = float(np.mean([im[:, :, 0].std() for im in labs]))
    palette_key, palette = select_editorial_palette(mean_luma, warm_bias)

    small_grays = [cv.cvtColor(f[::2, ::2], cv.COLOR_BGR2GRAY) for f in all_frames]
    frame_deltas = [0.0] + [round(float(cv.absdiff(a, b).mean()), 2) for a, b in zip(small_grays, small_grays[1:])]

    # Candidate Creative Windows: align speech lines + audio arousal + visual motion peaks
    candidate_windows = []
    for idx, (la, lb, text) in enumerate(lines):
        la, lb = float(la), float(lb)
        mid = 0.5 * (la + lb)
        i0 = max(0, int(la * scan_fps))
        i1 = min(len(frame_deltas), max(i0 + 1, int(math.ceil(lb * scan_fps))))
        local_motion = float(np.max(frame_deltas[i0:i1])) if i1 > i0 else 0.0
        local_audio = float(np.max(arousal_audio[i0:min(len(arousal_audio), i1)])) if arousal_audio and i1 > i0 else 0.5
        kw_hits = CREATIVE_TRIGGER_RE.findall(str(text))
        is_edge_sentence = (idx == 0) or (idx == len(lines) - 1)
        score = len(kw_hits) * 1.4 + (0.9 if local_motion > 7.5 else 0.0) + (0.8 if local_audio > 0.95 else 0.0) + (1.0 if is_edge_sentence else 0.0)
        candidate_windows.append({
            'sentence_index': idx,
            'span': [round(la, 3), round(lb, 3)],
            'mid_t': round(mid, 3),
            'text': text,
            'triggers': list(dict.fromkeys(kw_hits)),
            'scan_motion': round(local_motion, 2),
            'audio_arousal': round(local_audio, 3),
            'priority_score': round(score, 2),
        })

    # Select top creative windows for Tier-2 fine analysis (up to 6 expressive windows + start/end)
    ranked_win = sorted(candidate_windows, key=lambda w: -w['priority_score'])
    selected_indices = sorted({w['sentence_index'] for w in ranked_win[:6]} | ({0, len(lines) - 1} if lines else set()))
    import discovery22,interaction22
    selected_indices=sorted(set(selected_indices)|discovery22.windows(candidate_windows))
    if not selected_indices:
        selected_indices = [-1]

    # ---------------- TIER 2: Continuous multi-object & acting analysis in-memory ----------------
    import performance18
    import relations18
    from studio import Matte
    suite = _VisionSuite()
    rvm = Matte()

    face_samples = []
    hand_samples = []
    timeline_rows = []
    object_detections = []
    matte_coverages = []
    safe_zone_by_sentence = {}

    try:
        import motion20
        silent=[] if lines else motion20.scan(all_frames,scan_fps)
        for cue in silent:
            cue['id']=hashlib.sha256(f"{digest}:{cue['frame']}:{SCENE_REV}".encode()).hexdigest()[:16]
        if silent and motion_sheet:motion20.sheet(all_frames,silent,motion_sheet,take_id)
        windows_to_probe = (
            [(idx, max(0.0, float(lines[idx][0])), min(duration, float(lines[idx][1]))) for idx in selected_indices if idx >= 0]
            if lines else motion20.windows(silent,duration)
        )
        for s_idx, w_start, w_end in windows_to_probe:
            f0 = max(0, min(len(all_frames) - 1, int(w_start * scan_fps)))
            f1 = max(f0 + 1, min(len(all_frames), int(math.ceil(w_end * scan_fps))))
            # Sample up to 10 continuous frames per window so 3-phase pinch->sweep & dual-product handoffs are captured intact!
            if f1 - f0 <= 10:
                probe_fids = list(range(f0, f1))
            else:
                peak_f = f0 + int(np.argmax(frame_deltas[f0:f1]))
                even = np.linspace(f0, f1 - 1, 9).round().astype(int).tolist()
                probe_fids = sorted(set(even + [peak_f]))

            local_mattes = []
            local_face = None
            local_objs = []
            local_hands = []
            for r_i, fi in enumerate(probe_fids):
                bgr = all_frames[fi]
                t_now = round(fi / scan_fps, 3)
                rgb = cv.cvtColor(bgr, cv.COLOR_BGR2RGB)

                if r_i in (0, len(probe_fids) - 1):
                    m_full = rvm(cv.resize(bgr, (CANVAS_W, CANVAS_H), interpolation=cv.INTER_LINEAR))
                    m_small = cv.resize(m_full, (180, 320), interpolation=cv.INTER_AREA)
                    local_mattes.append(m_small)
                    matte_coverages.append(float(m_small.mean()))

                f_info = _analyze_face_frame(suite, rgb)
                if f_info:
                    f_info['t'] = t_now
                    f_info['sentence_index'] = s_idx
                    face_samples.append(f_info)
                    local_face = f_info['box']

                h_info = _analyze_hands_frame(suite, rgb, local_face)
                if h_info:
                    for hd in h_info:
                        hd['t'] = t_now
                        hd['sentence_index'] = s_idx
                        hand_samples.append(hd)
                        local_hands.append(hd['box'])

                timeline_rows.append({'t': t_now, 'sentence_index': s_idx, 'face': f_info, 'hands': h_info or []})

                if h_info or r_i in (0, len(probe_fids) // 2, len(probe_fids) - 1):
                    objs = _candidate_objects_frame(suite, bgr, rgb, local_face, h_info)
                    for ob in objs:
                        ob['t'] = t_now
                        ob['sentence_index'] = s_idx
                        object_detections.append(ob)
                        local_objs.append(ob['box'])

            avg_matte = np.mean(local_mattes, axis=0) if local_mattes else np.zeros((320, 180), dtype=np.float32)
            safe_zone_by_sentence[str(s_idx)] = _solve_swiss_safe_zones(
                avg_matte,
                local_face,
                local_objs[:4],
                local_hands[:4],
            )
        # Cheap coverage for speech between the expensive matte/recognition windows.
        # Keep these sparse samples out of dense action estimates.
        sparse22={}
        for idx,(a,b,txt) in enumerate(lines):
            if idx in selected_indices or not (discovery22.PRODUCT.search(txt) or discovery22.ACT.search(txt)):continue
            for fi in sorted({round((a+(b-a)*r)*scan_fps) for r in (.23,.54,.82)}):
                if not 0<=fi<len(all_frames):continue
                rgb=cv.cvtColor(all_frames[fi],cv.COLOR_BGR2RGB)
                face=_analyze_face_frame(suite,rgb)
                hands=_analyze_hands_frame(suite,rgb,face['box'] if face else None)
                sparse22.setdefault(idx,[]).append(dict(t=fi/scan_fps,face=face,hands=hands or [],sentence_index=idx))
    finally:
        perf_events = performance18.detect_performance_events(timeline_rows)
        object_tracks, obj_relations = relations18.link_and_track_relations(object_detections, hand_samples, face_samples)
        if lines and object_tracks:
            ocr_engine = suite.get_ocr()
            if ocr_engine is not None:
                for tr in object_tracks[:3]:
                    try:
                        fi_peak = max(0, min(len(all_frames) - 1, round(tr['lifecycle']['showcase_peak_t'] * scan_fps)))
                        bx, by, bw, bh = tr['best_box']
                        H0, W0 = all_frames[fi_peak].shape[:2]
                        crop = all_frames[fi_peak][max(0, round(by * H0)):min(H0, round((by + bh) * H0)), max(0, round(bx * W0)):min(W0, round((bx + bw) * W0))]
                        if crop.size > 900:
                            ocr_res, _ = ocr_engine(crop)
                            if ocr_res:
                                texts = [str(r[1]).strip() for r in ocr_res if float(r[2]) >= 0.62 and len(str(r[1]).strip()) >= 2]
                                tr['ocr_labels'] = texts[:5]
                    except Exception:
                        tr['ocr_labels'] = []
        suite.close()

    # Aggregate Person A profile
    mean_matte = round(float(np.mean(matte_coverages)), 3) if matte_coverages else 0.0
    mean_face_h = round(float(np.mean([f['box'][3] for f in face_samples])), 3) if face_samples else 0.0
    shot_scale = _classify_shot_scale(mean_face_h, mean_matte)
    dominant_expr = 'neutral'
    if face_samples:
        non_neutral = [f['expression'] for f in face_samples if f['expression'] != 'neutral']
        if non_neutral:
            dominant_expr = max(set(non_neutral), key=non_neutral.count)

    hand_velocities = []
    by_side = {'left': [], 'right': []}
    for hd in hand_samples:
        by_side.setdefault(hd['side'], []).append(hd)
    for side, pts in by_side.items():
        for a, b in zip(pts, pts[1:]):
            dt = max(0.04, b['t'] - a['t'])
            vel = math.hypot(b['index'][0] - a['index'][0], b['index'][1] - a['index'][1]) / dt
            b['speed'] = round(vel, 3)
            hand_velocities.append(vel)

    gestures_seen = sorted({h['gesture'] for h in hand_samples})
    has_hand_motion = bool(len(hand_samples) >= 2 and (max(hand_velocities, default=0.0) > 0.22 or len(gestures_seen) >= 1))

    # Enrich Creative Moments with causal evidence & safe zones
    default_safe = next(iter(safe_zone_by_sentence.values()), {
        'head_top_y': 0.16,
        'edge_flags': {'top_touch': False, 'left_touch': False, 'right_touch': False},
        'behind_head_band': {'mode': 'split_shoulder_grid', 'recommended_subject_scale': 0.92, 'center_y': 0.18, 'left_anchor': [0.24, 0.19], 'right_anchor': [0.76, 0.19]},
        'best_callout_slot': {'name': 'upper_right', 'rect': [0.58, 0.16, 0.34, 0.12], 'clear_ratio': 0.9},
        'caption_band': {'y_center': 0.745, 'clear_ratio': 0.95},
    })

    creative_moments = []
    for cw in candidate_windows:
        s_idx = cw['sentence_index']
        la, lb = cw['span']
        win_faces = [f for f in face_samples if f['sentence_index'] == s_idx]
        win_hands = [h for h in hand_samples if h['sentence_index'] == s_idx]
        win_objs = [
            tr for tr in object_tracks
            if tr['lifecycle']['first_seen_t'] <= lb + 0.25 and tr['lifecycle']['handoff_or_exit_t'] >= la - 0.25
        ]
        win_acts = [
            ev for ev in perf_events
            if min(lb + 0.25, float(ev['release_t'])) - max(la - 0.20, float(ev['onset_t'])) > 0.02
        ]
        win_handoffs = [
            ho for ho in (obj_relations.get('handoff_events') or [])
            if la - 0.25 <= float(ho['crossover_t']) <= lb + 0.25
        ]
        safe = safe_zone_by_sentence.get(str(s_idx), default_safe)
        expr_peak = max((f['arousal'] for f in win_faces), default=0.2)
        import performance214
        sight=[]
        for row in sparse22.get(s_idx,timeline_rows):
            if row['sentence_index']!=s_idx:continue
            loc=min(len(all_frames)-1,round(row['t']*scan_fps))
            sm=cv.resize(all_frames[loc],(270,480),interpolation=cv.INTER_AREA)
            items=performance214.outlines(sm,row)
            sight.append([bool(items),any(d['grip'] for d in items),bool(performance214.implement(sm,row)),bool(row.get('face')),bool(row.get('hands')),frame_deltas[loc]>44])
        creative_moments.append({
            'contact214':dict(zip(('outline','grip','tool','face','hands','cuts'),map(sum,zip(*sight)))),
            **cw,
            'duration': round(lb - la, 3),
            'is_opening': s_idx == 0,
            'is_closing': s_idx == len(lines) - 1,
            'matte_coverage': mean_matte,
            'expression': win_faces[0]['expression'] if win_faces else dominant_expr,
            'expression_arousal': round(expr_peak, 3),
            'has_hand_motion': bool(win_hands),
            'active_gestures': sorted({h['gesture'] for h in win_hands}),
            'acting_events': win_acts,
            'hand_anchor': win_hands[len(win_hands) // 2]['index'] if win_hands else None,
            'has_verified_object': any(o['category']!='handheld_product' and o['samples']>=3 and o['confidence']>=.50 for o in win_objs),
            'active_objects': [
                {
                    'track_id': o['track_id'], 'verified206':o['category']!='handheld_product' and o['samples']>=3 and o['confidence']>=.50,
                    'category': o['category'],
                    'hand_owner': o.get('hand_owner'),
                    'box': o['best_box'],
                    'showcase_t': o['lifecycle']['showcase_peak_t'],
                    'raised_peak_t': o['lifecycle'].get('raised_peak_t', o['lifecycle']['showcase_peak_t']),
                    'ocr_labels': o.get('ocr_labels', []),
                }
                for o in win_objs[:3]
            ],
            'handoffs': win_handoffs,
            'safe_zones': safe,
        })

    result = {
        'schema': SCENE_REV,'sheet_key':take_id,
        'source_text22':interaction22.source_text(all_frames) if lines else None,
        'proxy206':decode_meta,
        'visual206':proxy206.features(all_frames,timeline_rows,lines,silent,scan_fps,duration,digest),
        'silent20':silent,
        'take': take_id,
        'duration': round(duration, 3),
        'cache_hit': False,
        'analysis_ms': round((time.perf_counter() - t0) * 1000, 1),
        'person': {
            'present': bool(face_samples or mean_matte > 0.12),
            'shot_scale': shot_scale,
            'shot_scale_label': SHOT_SCALES[shot_scale]['label'],
            'matte_coverage': mean_matte,
            'primary_face_box': face_samples[len(face_samples) // 2]['box'] if face_samples else None,
            'head_pose': face_samples[len(face_samples) // 2]['pose'] if face_samples else {'yaw': 0, 'pitch': 0, 'roll': 0},
            'gaze': face_samples[len(face_samples) // 2]['gaze'] if face_samples else {'vector': [0, 0], 'zone': 'direct_camera'},
            'dominant_expression': dominant_expr,
            'hands_summary': {
                'detected_samples': len(hand_samples),
                'has_motion': has_hand_motion,
                'gestures': gestures_seen,
                'peak_speed': round(max(hand_velocities, default=0.0), 3),
            },
        },
        'objects': object_tracks,
        'object_relations': obj_relations,
        'performance_events': perf_events,
        'has_verified_object': any(o['samples']>=3 and o['category']!='handheld_product' and o['confidence']>=.50 for o in object_tracks),
        'has_hand_motion': has_hand_motion,
        'environment': {
            'lighting': {
                'mean_luma': round(mean_luma, 1),
                'contrast_std': round(contrast_std, 1),
                'warm_bias': round(warm_bias, 1),
                'key_tone': 'low_key' if mean_luma < 88 else ('high_key' if mean_luma > 168 else 'balanced_studio'),
                'color_temp': 'warm' if warm_bias > 5 else ('cool' if warm_bias < -4 else 'neutral'),
            },
            'editorial_palette_name': palette_key,
            'editorial_palette': palette,
            'depth_planes': {
                'foreground_hand_plane': any(h.get('depth_z', 0.0) < -0.04 for h in hand_samples),
                'person_bg_separable': round(min(0.96, 0.45 + mean_matte * 0.85) if 0.10 < mean_matte < 0.90 else 0.35, 2),
                'default_safe_zones': default_safe,
            },
        },
        'beat_features': {'fps': scan_fps, 'motion': frame_deltas, 'voice': [round(float(v),3) for v in arousal_audio]},
        'creative_moments': creative_moments,
    }
    try:
        for dest,src in cache_views:
            if dest and dest.exists():src.write_bytes(dest.read_bytes())
        cache_file.write_text(json.dumps(result, ensure_ascii=False), 'utf8')
    except Exception:
        pass
    return result


def _link_object_lifecycles(detections: list[dict], hand_samples: list[dict]) -> list[dict]:
    """Associate per-frame object detections into causal object lifecycle tracks."""
    if not detections:
        return []
    ordered = sorted(detections, key=lambda d: d['t'])
    tracks: list[list[dict]] = []
    for det in ordered:
        best_tr = None
        best_iou = 0.22
        for tr in tracks:
            if det['t'] - tr[-1]['t'] > 1.35:
                continue
            ov = _iou(det['box'], tr[-1]['box'])
            if ov > best_iou:
                best_iou = ov
                best_tr = tr
        if best_tr is not None:
            best_tr.append(det)
        else:
            tracks.append([det])

    valid_tracks = []
    for tid, tr in enumerate(tracks, 1):
        if len(tr) < 2 and tr[0].get('score', 0) < 0.48:
            continue
        first_t = tr[0]['t']
        last_t = tr[-1]['t']
        best_det = max(
            tr,
            key=lambda d: d.get('score', 0.3)
            * ((d['box'][2] * d['box'][3]) ** 0.30)
            * min(1.75, max(0.45, (float(d.get('sharpness', 80.0)) / 110.0) ** 0.5)),
        )
        bx, by, bw, bh = best_det['box']
        cx, cy = bx + bw * 0.5, by + bh * 0.5

        # Find earliest hand reach toward this object before or at contact
        reach_candidates = [
            h['t'] for h in hand_samples
            if first_t - 0.8 <= h['t'] <= best_det['t'] + 0.2
            and math.hypot(h['index'][0] - cx, h['index'][1] - cy) < max(0.26, max(bw, bh))
        ]
        reach_t = min(reach_candidates) if reach_candidates else first_t
        contact_candidates = [
            h['t'] for h in hand_samples
            if first_t - 0.2 <= h['t'] <= last_t + 0.2
            and math.hypot(h['index'][0] - cx, h['index'][1] - cy) < max(0.16, 0.65 * max(bw, bh))
        ]
        contact_t = min(contact_candidates) if contact_candidates else first_t

        valid_tracks.append({
            'track_id': f'obj-{tid:02d}',
            'category': best_det['category'],
            'confidence': round(float(np.mean([d.get('score', 0.5) for d in tr])), 3),
            'samples': len(tr),
            'best_box': best_det['box'],
            'ocr_labels': [],
            'lifecycle': {
                'first_seen_t': round(first_t, 3),
                'hand_reach_t': round(reach_t, 3),
                'pickup_or_contact_t': round(contact_t, 3),
                'showcase_peak_t': round(best_det['t'], 3),
                'handoff_or_exit_t': round(last_t, 3),
            },
            'trajectory': [
                [
                    d['t'],
                    round(d['box'][0] + d['box'][2] * 0.5, 4),
                    round(d['box'][1] + d['box'][3] * 0.5, 4),
                    round(d['box'][2], 4),
                    round(d['box'][3], 4),
                ]
                for d in tr[:16]
            ],
        })
    def _track_rank(tr_item: dict) -> float:
        area = max(0.01, tr_item['best_box'][2] * tr_item['best_box'][3])
        cat_w = 1.35 if tr_item['category'] in ('handheld_product', 'cell phone', 'bottle', 'cup', 'book', 'remote') else 0.72
        return tr_item['samples'] * tr_item['confidence'] * (area ** 0.35) * cat_w

    valid_tracks.sort(key=lambda x: -_track_rank(x))
    return valid_tracks[:5]
