"""M18 Design-System Tokens: Swiss 12x16 Modular Grid, Apple/Material Easing, ShotDeck & Eyecannndy Taxonomies."""
from __future__ import annotations
import math
import numpy as np

CANVAS_W = 1080
CANVAS_H = 1920
FPS = 30

# Swiss 12-column x 16-row Modular Grid (Readymag / International Typographic Style)
GRID_COLS = 12
GRID_ROWS = 16
MARGIN_X = 0.055   # 60px safe horizontal margin on 1080w
MARGIN_Y = 0.045   # 86px safe vertical margin on 1920h

# ShotDeck Cinematographic Framing Scale Taxonomy
SHOT_SCALES = {
    'ECU': {'label': '极特写 (Extreme Close-Up)', 'min_face_h': 0.42},
    'CU':  {'label': '特写 (Close-Up)',           'min_face_h': 0.27},
    'MCU': {'label': '近景 (Medium Close-Up)',    'min_face_h': 0.17},
    'MS':  {'label': '中景 (Medium Shot)',        'min_face_h': 0.09},
    'WS':  {'label': '全景/环境景 (Wide Shot)',   'min_face_h': 0.00},
}

# Eyecannndy + Studio Visual Technique Taxonomy
TECHNIQUE_TAXONOMY = {
    'spatial_parallax':   'Spatial Depth / Z-Parallax (主体稳定·空间拉扯)',
    'rhythmic_3beat':     'Rhythmic Punctuation / 3-Beat Arc (情绪三段式推拉)',
    'causal_object_relay':'Causal Object Relay (手势驱动·实物视觉接力)',
    'kinetic_swiss_type': 'Kinetic Swiss Typography (瑞士网格·遮挡穿插大字)',
    'acoustic_void':      'Acoustic Negative Space (听觉留白·阶梯进乐)',
    'contour_isolation':  'Contour & Rim Isolation (主体/实物轮廓发光分离)',
    'match_motion_bridge':'Match Motion / Gesture Bridge (动作匹配·手势转场)',
    'split_evidence':     'Comparative Split / Magnifier (前后对照·局部证据放大)',
}

# Editorial Color Palettes paired by ShotDeck Lighting & Color-Temperature analysis (WCAG AAA >= 7:1 on dark/plate)
EDITORIAL_PALETTES = {
    'warm_studio': {
        'primary': '#FFFDF7',
        'accent': '#FFE156',
        'secondary': '#FF7A45',
        'ink': '#16141A',
        'pill_bg': '#17151CEB',
        'rim': (128, 232, 255),      # BGR warm-ice rim contrast
        'ambient_tint': (26, 22, 28),
    },
    'low_key_cinema': {
        'primary': '#F8F9FA',
        'accent': '#FFD84D',
        'secondary': '#5CE1E6',
        'ink': '#101218',
        'pill_bg': '#12141CEB',
        'rim': (195, 244, 255),
        'ambient_tint': (20, 18, 24),
    },
    'high_key_editorial': {
        'primary': '#FFFFFF',
        'accent': '#FF5A36',
        'secondary': '#1E222B',
        'ink': '#14161D',
        'pill_bg': '#181A22F0',
        'rim': (88, 214, 255),
        'ambient_tint': (32, 30, 36),
    },
    'cool_tech': {
        'primary': '#F7FAFC',
        'accent': '#64F4AC',
        'secondary': '#FFE066',
        'ink': '#0F172A',
        'pill_bg': '#0F172AEB',
        'rim': (255, 235, 130),
        'ambient_tint': (28, 22, 18),
    },
}


def clamp01(t: float) -> float:
    return 0.0 if t <= 0.0 else (1.0 if t >= 1.0 else float(t))


def cubic_bezier_y(t: float, x1: float, y1: float, x2: float, y2: float) -> float:
    """Evaluate 1D CSS/Material cubic-bezier(x1, y1, x2, y2) at normalized time t in [0, 1]."""
    t = clamp01(t)
    if t in (0.0, 1.0):
        return t
    u = t
    for _ in range(6):
         omt = 1.0 - u
         bx = 3 * omt * omt * u * x1 + 3 * omt * u * u * x2 + u * u * u - t
         dbx = 3 * omt * omt * x1 + 6 * omt * u * (x2 - x1) + 3 * u * u * (1.0 - x2)
         if abs(dbx) < 1e-6:
             break
         u = clamp01(u - bx / dbx)
    omt = 1.0 - u
    return 3 * omt * omt * u * y1 + 3 * omt * u * u * y2 + u * u * u


def ease(token: str, t: float) -> float:
    """Apple HIG / Material 3 / Studio Motion Easing Tokens."""
    t = clamp01(t)
    if token == 'linear':
        return t
    if token == 'emphasized_decel':
        # Material 3 Emphasized Decelerate: snappy launch, long silky settle
        return cubic_bezier_y(t, 0.05, 0.70, 0.10, 1.00)
    if token == 'accelerated_exit':
        # Material 3 Emphasized Accelerate
        return cubic_bezier_y(t, 0.30, 0.00, 0.80, 0.15)
    if token == 'expo_punch':
        # High-impact spatial pullback / punch-in (03:12 style)
        return 1.0 - pow(2.0, -10.0 * t) if t < 0.999 else 1.0
    if token == 'spring_out':
        # Apple HIG damped spring (subtle 4% physical overshoot, quick settle)
        if t >= 1.0:
            return 1.0
        return 1.0 - math.exp(-7.2 * t) * math.cos(9.5 * t)
    if token == 'snap_hold':
        return 1.0 if t > 0.12 else t / 0.12
    # Default: smooth_in_out (standard studio ease)
    return cubic_bezier_y(t, 0.40, 0.00, 0.20, 1.00)


EASING_CANDIDATES = ('expo_punch', 'emphasized_decel', 'smooth_in_out', 'accelerated_exit', 'linear')


def fit_easing_curve(samples: list[float]) -> dict:
    """Fit observed motion progression to design-system easing tokens and report R^2 confidence."""
    arr = np.asarray([v for v in samples if v is not None and math.isfinite(v)], dtype=np.float64)
    if len(arr) < 3:
        return {'token': 'emphasized_decel', 'confidence': 0.35, 'status': 'estimated'}
    lo, hi = float(arr[0]), float(arr[-1])
    span = hi - lo
    if abs(span) < 1e-4:
        peak_idx = int(np.argmax(np.abs(arr - lo)))
        if abs(float(arr[peak_idx]) - lo) > 0.025:
            return {'token': 'spring_out', 'confidence': 0.74, 'status': 'measured_impulse'}
        return {'token': 'snap_hold', 'confidence': 0.55, 'status': 'static_or_hold'}
    norm = np.clip((arr - lo) / span, -0.25, 1.25)
    ts = np.linspace(0.0, 1.0, len(norm))
    best_tok = 'emphasized_decel'
    best_err = 999.0
    for tok in EASING_CANDIDATES:
        pred = np.array([ease(tok, float(x)) for x in ts])
        err = float(np.mean((norm - pred) ** 2))
        if err < best_err:
            best_err = err
            best_tok = tok
    var = max(1e-4, float(np.var(norm)))
    r2 = max(0.25, min(0.98, 1.0 - best_err / var))
    return {'token': best_tok, 'confidence': round(r2, 2), 'status': 'measured' if r2 >= 0.65 else 'estimated'}


def swiss_cell_to_norm(col: float, row: float, col_span: float = 1.0, row_span: float = 1.0) -> list[float]:
    """Convert 12x16 Swiss Grid coordinates into normalized [x, y, w, h]."""
    usable_w = 1.0 - 2 * MARGIN_X
    usable_h = 1.0 - 2 * MARGIN_Y
    cw = usable_w / GRID_COLS
    rh = usable_h / GRID_ROWS
    return [
        round(MARGIN_X + col * cw, 4),
        round(MARGIN_Y + row * rh, 4),
        round(col_span * cw, 4),
        round(row_span * rh, 4),
    ]


def select_editorial_palette(mean_luma: float, warm_bias: float) -> tuple[str, dict]:
    """Select ShotDeck-inspired editorial palette from measured frame luminance and b-channel warmth."""
    if mean_luma < 88:
        key = 'low_key_cinema'
    elif mean_luma > 168:
        key = 'high_key_editorial'
    elif warm_bias >= 5.0:
        key = 'warm_studio'
    else:
        key = 'cool_tech'
    return key, EDITORIAL_PALETTES[key]
