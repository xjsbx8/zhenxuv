"""M18.1 10-Layer Z-Space Compositor with True RVM Occlusion, Easing Tokens & Causal Object Cutouts."""
from __future__ import annotations
import json
import math
import re
import subprocess as sp
import cv2 as cv
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from studio import Matte, smooth
from tokens18 import CANVAS_W as W, CANVAS_H as H, ease

VALID_OPS = ('depth', 'type', 'crop', 'focus', 'ring', 'privacy', 'freeze', 'grade_pulse', 'transition')


def parse(e: dict) -> list[dict]:
    raw = e.get('layers_json')
    if raw is not None:
        layers = json.loads(raw) if isinstance(raw, str) else list(raw)
    else:
        layers = list(e.get('layers', []))
    if not isinstance(layers, list) or len(layers) > 28:
        raise ValueError('图层数量超出上限 (28)')
    for l in layers:
        if l.get('op') not in VALID_OPS:
            raise ValueError('未知图层类型: ' + str(l.get('op')))
        if not (0 <= float(l['a']) < float(l['b']) <= 190):
            raise ValueError('图层起止时间无效')
        if not re.fullmatch(r'#[a-fA-F0-9]{6}', l.get('color', '#FFFFFF')):
            raise ValueError('颜色格式需为 #RRGGBB')
        if len(l.get('text', '')) > 22 or not (22 <= int(l.get('size', 60)) <= 360):
            raise ValueError('文字长度或字号越界')
        if l['op'] in ('crop', 'privacy', 'ring'):
            x, y, w, h = l['rect']
            if min(x, y) < -0.01 or min(w, h) < 0.01 or max(x + w, y + h) > 1.01:
                raise ValueError('取景区域越界')
        for row in l.get('keys', []):
            t, x, y, z, r, o = row
            if not (0 <= t <= 190 and -1.2 < x < 2.2 and -1.2 < y < 2.2 and 0.1 <= z <= 2.4 and abs(r) <= 180 and 0 <= o <= 1.05):
                raise ValueError('关键帧参数越界')
    return layers


def key(l: dict, t: float) -> list[float]:
    ks = l.get('keys') or [[0.0, l.get('x', 0.5), l.get('y', 0.5), 1.0, 0.0, 1.0]]
    tok = l.get('easing', 'emphasized_decel')
    for a, b in zip(ks, ks[1:]):
        if t <= b[0]:
            prog = (t - a[0]) / max(0.001, b[0] - a[0])
            k = ease(tok, prog)
            return [x + (y - x) * k for x, y in zip(a[1:], b[1:])]
    return list(ks[-1][1:])


def tile(txt: str, font: str, size: int, color: str, pill: bool = False, behind: bool = False) -> np.ndarray:
    f = ImageFont.truetype(font, size)
    stroke = max(2, size // (24 if behind else 30))
    pad_x = round(size * (0.88 if pill else 0.56))
    w = max(32, round(f.getlength(txt)) + pad_x * 2)
    h = max(32, round(size * (1.46 if pill else 1.56)))
    im = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if pill:
        d.rounded_rectangle((4, 6, w - 5, h - 7), radius=(h - 12) // 2, fill='#16151EE8', outline='#FFFFFF38', width=2)
        d.text((w // 2, h // 2), txt, font=f, anchor='mm', fill=color, stroke_width=max(1, stroke // 2), stroke_fill=color)
    else:
        # Clean editorial depth shadow (avoids muddy default drop shadow)
        shadow = Image.new('RGBA', (w, h), (0, 0, 0, 0))
        sd = ImageDraw.Draw(shadow)
        sd.text((w // 2, h // 2 + max(4, size // 26)), txt, font=f, anchor='mm', fill='#0D0C12B8', stroke_width=stroke + 4, stroke_fill='#0D0C12B8')
        shadow = shadow.filter(ImageFilter.GaussianBlur(radius=max(3, size // 26)))
        im = Image.alpha_composite(im, shadow)
        d = ImageDraw.Draw(im)
        if behind:
            d.text((w // 2, h // 2), txt, font=f, anchor='mm', fill=color, stroke_width=stroke, stroke_fill=color)
        else:
            # Crisp dark editorial ink contour (matches reference "小贵" / "身体乳" legibility on bright packaging & skin)
            ink_w = max(3, size // 17)
            d.text((w // 2, h // 2), txt, font=f, anchor='mm', fill=color, stroke_width=ink_w, stroke_fill='#18141AE6')
    return np.asarray(im)[:, :, [2, 1, 0, 3]].copy()


def editorial_tile(l, font):
    """Compact ink underline or numbered editorial label, no whole-screen filter."""
    size=int(l['size'])
    txt=l['text']
    f=ImageFont.truetype(font,size)
    w=round(f.getlength(txt))+80
    h=round(size*1.75)
    im=Image.new('RGBA',(w,h))
    d=ImageDraw.Draw(im)
    if l['style'] in ('figure','inkline'):
        number=l['style']=='figure'
        ink=l['color']
        d.text((w//2+2,h//2+1),txt,font=f,anchor='mm',fill='#241F22B0',stroke_width=6,stroke_fill='#241F22B0')
        d.text((w//2,h//2-5),txt,font=f,anchor='mm',fill=ink if number else '#FFFFF9',stroke_width=2,stroke_fill=ink if number else '#FFFFF9')
        if not number:
            d.polygon([(w*.29,h*.84),(w*.63,h*.77),(w-22,h*.78),(w*.62,h*.82)],fill=ink)
    elif l['style']=='tag':
        d.rounded_rectangle((8,6,w-8,h-6),radius=19,fill='#F9F1DF',outline='#332522',width=3)
        d.text((w//2,h//2-3),txt,font=f,anchor='mm',fill='#32201D',stroke_width=1)
    else:
        d.text((w//2,h//2-6),txt,font=f,anchor='mm',fill='#FFF9EA',stroke_width=5,stroke_fill='#241F22')
        d.line([(int(w*.42),h-19),(int(w*.7),h-24),(w-24,h-23)],fill='#FFAB95',width=8)
    return np.asarray(im)[:,:,[2,1,0,3]].copy()


def place(
    im: np.ndarray,
    patch: np.ndarray,
    x: float,
    y: float,
    z: float,
    angle: float,
    k: float,
    wipe_in: dict | None = None,
    wipe_out: dict | None = None,
    rel_t: float = 0.0,
    span: float = 1.0,
) -> None:
    if k <= 0.001:
        return
    h, w = patch.shape[:2]
    z = max(0.05, min(z, W * 0.975 / max(1, w)))
    m = cv.getRotationMatrix2D((w / 2, h / 2), angle, z)
    wh = np.ceil(np.abs(m[:, :2]) @ [w, h]).astype(int)
    m[:, 2] += (wh - [w, h]) / 2
    a, b = round(x * W - wh[0] / 2), round(y * H - wh[1] / 2)
    left, top = max(0, a), max(0, b)
    right, bot = min(W, a + wh[0]), min(H, b + wh[1])
    if left >= right or top >= bot:
        return
    m[:, 2] -= [left - a, top - b]
    v = cv.warpAffine(patch, m, (int(right - left), int(bot - top)), flags=cv.INTER_LINEAR, borderMode=cv.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))
    alpha = np.clip(v[:, :, 3].astype(np.float32) * (float(k) / 255.0), 0.0, 1.0)

    # Directional gesture wipe-in (brand ribbon sweep) & palm-sweep wipe-out ("手掌扫过文字消失")
    vw = alpha.shape[1]
    if vw >= 4 and (wipe_in or wipe_out):
        u = np.linspace(0.0, 1.0, vw, dtype=np.float32)
        if wipe_in:
            dur_in = max(0.06, float(wipe_in.get('duration', 0.20)))
            if rel_t < dur_in:
                prog = max(0.0, min(1.0, rel_t / dur_in))
                fth = max(0.05, float(wipe_in.get('feather', 0.12)))
                coord = u if wipe_in.get('direction', 'left_to_right') == 'left_to_right' else (1.0 - u)
                mask_x = np.clip((prog * (1.0 + fth) - coord) / fth, 0.0, 1.0)
                alpha *= mask_x[None, :]
        if wipe_out:
            st_rel = float(wipe_out.get('start_rel', max(0.0, span - 0.24)))
            if rel_t >= st_rel:
                prog = max(0.0, min(1.0, (rel_t - st_rel) / max(0.06, span - st_rel)))
                fth = max(0.05, float(wipe_out.get('feather', 0.10)))
                # Palm sweeping left_to_right erases left side (u=0) first and sweeps toward right (u=1)
                coord = u if wipe_out.get('direction', 'left_to_right') == 'left_to_right' else (1.0 - u)
                mask_x = np.clip((coord - prog * (1.0 + fth) + fth) / fth, 0.0, 1.0)
                alpha *= mask_x[None, :]

    dst = im[top:bot, left:right]
    cv.blendLinear(dst, np.ascontiguousarray(v[:, :, :3]), 1.0 - alpha, alpha, dst)


def box(l: dict) -> tuple[int, int, int, int]:
    x = max(0, min(W - 4, round(l['rect'][0] * W)))
    y = max(0, min(H - 4, round(l['rect'][1] * H)))
    w = max(4, min(W - x, round(l['rect'][2] * W)))
    h = max(4, min(H - y, round(l['rect'][3] * H)))
    return x, y, w, h


def _add_card_shadow(bgra: np.ndarray) -> np.ndarray:
    h, w = bgra.shape[:2]
    pad = 22
    canvas = Image.new('RGBA', (w + pad * 2, h + pad * 2), (0, 0, 0, 0))
    alpha = Image.fromarray(bgra[:, :, 3])
    sh = Image.new('RGBA', (w, h), (10, 10, 16, 155))
    sh.putalpha(alpha.point(lambda p: int(p * 0.58)))
    canvas.paste(sh, (pad, pad + 8))
    canvas = canvas.filter(ImageFilter.GaussianBlur(radius=9))
    fg_rgba = Image.fromarray(bgra[:, :, [2, 1, 0, 3]])
    canvas.alpha_composite(fg_rgba, (pad, pad))
    return np.asarray(canvas)[:, :, [2, 1, 0, 3]].copy()


def getcrop(l: dict, cfg: dict) -> np.ndarray:
    src_id = l['source']
    src_path = cfg['files'][src_id]
    chain = cfg.get('chains', {}).get(src_id, '')
    target_w = int(W * min(0.94, max(0.14, float(l.get('width', 0.50)))))

    if l.get('cutout') or l.get('smart_segment'):
        try:
            import scene18
            face_box = cfg.get('scenes', {}).get(src_id, {}).get('person', {}).get('primary_face_box')
            bgra = scene18.extract_object_rgba(src_path, float(l['sourceTime']), l['rect'], face_box=face_box, chain=chain)
            th = max(24, min(1400, round(target_w * bgra.shape[0] / max(1, bgra.shape[1]))))
            scaled = cv.resize(bgra, (target_w, th), interpolation=cv.INTER_CUBIC)
            return _add_card_shadow(scaled)
        except Exception:
            pass

    vf = 'scale=1080:1920' + (',' + chain if chain else '')
    cmd = ['ffmpeg', '-v', 'error', '-ss', str(l['sourceTime']), '-i', src_path, '-frames:v', '1', '-vf', vf, '-pix_fmt', 'bgr24', '-f', 'rawvideo', '-']
    im = np.frombuffer(sp.check_output(cmd), np.uint8).reshape(H, W, 3)
    x, y, w, h = box(l)
    crop = im[y:y + h, x:x + w]
    th = max(24, min(1400, round(target_w * crop.shape[0] / max(1, crop.shape[1]))))
    pic = cv.resize(crop, (target_w, th), interpolation=cv.INTER_CUBIC)
    radius = min(34, th // 5)
    a = Image.new('L', (target_w, th), 0)
    ImageDraw.Draw(a).rounded_rectangle((1, 1, target_w - 2, th - 2), radius, fill=255)
    stroke = Image.fromarray(cv.cvtColor(pic, cv.COLOR_BGR2RGB))
    ImageDraw.Draw(stroke).rounded_rectangle((2, 2, target_w - 3, th - 3), radius, outline='#FFFDF8', width=5)
    bgra = np.dstack([np.asarray(stroke)[:, :, ::-1], np.asarray(a)])
    return _add_card_shadow(bgra)


class Anchor:
    def __init__(self):
        self.last = None
        self.dx = 0.0
        self.dy = 0.0

    def update(self, gray: np.ndarray, x: float, y: float) -> tuple[float, float]:
        if self.last is not None:
            area = np.zeros_like(gray)
            cx = int(np.clip(round(x * 270 + self.dx), 12, 258))
            cy = int(np.clip(round(y * 480 + self.dy), 12, 468))
            cv.circle(area, (cx, cy), 46, 255, -1)
            p = cv.goodFeaturesToTrack(self.last, 36, 0.018, 4, mask=area)
            if p is not None and len(p) >= 5:
                q, s, err = cv.calcOpticalFlowPyrLK(self.last, gray, p, None)
                v = (q - p).reshape(-1, 2)[(s.ravel() > 0) & (err.ravel() < 14)]
                if len(v) >= 4:
                    d = np.median(v, axis=0)
                    if np.linalg.norm(d) < 19 and np.median(np.linalg.norm(v - d, axis=1)) < 3.4:
                        self.dx += float(d[0])
                        self.dy += float(d[1])
        self.last = gray
        return self.dx / 270.0, self.dy / 480.0


def _build_vignette_plate() -> np.ndarray:
    yy, xx = np.ogrid[:H, :W]
    nx = (xx - W * 0.5) / (W * 0.58)
    ny = (yy - H * 0.42) / (H * 0.56)
    r2 = np.clip(nx * nx + ny * ny, 0.0, 1.45)
    # Subtle studio ambient radial falloff + upper typography contrast veil
    top_veil = np.clip((0.40 - yy / H) * 1.15, 0.0, 0.42)
    vig = np.clip(r2 * 0.34 + top_veil, 0.0, 0.68).astype(np.float32)
    return vig


_VIGNETTE = _build_vignette_plate()


def _render_contour(im: np.ndarray, mask: np.ndarray, amt: float, style: str = 'glow', color_bgr: tuple[int, int, int] = (205, 245, 255)) -> np.ndarray:
    """Render L06 person contour highlight: solid, glow, or dashed (M18.2 teacher styles)."""
    if amt <= 0.02:
        return np.zeros((H, W), dtype=np.float32)
    m_u8 = np.clip(mask * 255.0, 0, 255).astype(np.uint8)
    if style == 'dashed':
        contours, _ = cv.findContours((m_u8 > 128).astype(np.uint8), cv.RETR_EXTERNAL, cv.CHAIN_APPROX_NONE)
        dash_mask = np.zeros((H, W), dtype=np.uint8)
        for cnt in contours:
            if len(cnt) < 40:
                continue
            pts = cnt.reshape(-1, 2)
            step = 26
            for k in range(0, len(pts) - 14, step):
                cv.polylines(dash_mask, [pts[k:k + 14]], False, 255, 6, cv.LINE_AA)
        border = (cv.GaussianBlur(dash_mask, (5, 5), 1.0).astype(np.float32) / 255.0) * amt
    elif style == 'glow':
        outer = cv.dilate(mask, cv.getStructuringElement(cv.MORPH_ELLIPSE, (19, 19)))
        rim = np.clip(outer - mask, 0.0, 1.0)
        border = cv.GaussianBlur(rim, (17, 17), 4.2) * min(1.0, amt * 1.25)
    else:
        outer = cv.dilate(mask, cv.getStructuringElement(cv.MORPH_ELLIPSE, (13, 13)))
        border = np.clip((outer - mask) * amt, 0.0, 1.0)

    col = np.full_like(im, color_bgr)
    cv.blendLinear(im, col, 1.0 - border, border, im)
    return border


def _detect_hand_foreground_mask(
    bgr: np.ndarray,
    person_mask: np.ndarray,
    t_rel: float = 0.0,
    tracking_rows: list[dict] | None = None,
) -> np.ndarray:
    """Build L07 foreground hand mask from 21-point MediaPipe hand hull + RVM silhouette (with skin fallback)."""
    if tracking_rows:
        near = min(tracking_rows, key=lambda r: abs(float(r['t']) - t_rel))
        if abs(float(near['t']) - t_rel) <= 0.16 and near.get('hands'):
            poly_mask = np.zeros((H, W), dtype=np.uint8)
            for hd in near['hands']:
                lms = hd.get('landmarks')
                if lms and len(lms) >= 21:
                    pts = np.array([[round(p[0] * W), round(p[1] * H)] for p in lms], dtype=np.int32)
                    hull = cv.convexHull(pts)
                    cv.fillConvexPoly(poly_mask, hull, 255)
                    # Thicken finger capsules so fingertips cleanly occlude interleaved typography
                    for a_i, b_i in ((0, 5), (5, 8), (0, 9), (9, 12), (0, 13), (13, 16), (0, 17), (17, 20), (1, 4)):
                        cv.line(poly_mask, tuple(pts[a_i]), tuple(pts[b_i]), 255, 28, cv.LINE_AA)
                else:
                    bx, by, bw, bh = hd['box']
                    cv.rectangle(poly_mask, (round(bx * W), round(by * H)), (round((bx + bw) * W), round((by + bh) * H)), 255, -1)
            fg_hand = (poly_mask.astype(np.float32) / 255.0) * np.clip((person_mask - 0.25) / 0.55, 0.0, 1.0)
            if fg_hand.mean() >= 0.0015:
                return cv.GaussianBlur(fg_hand, (11, 11), 2.4)

    ycrcb = cv.cvtColor(bgr, cv.COLOR_BGR2YCrCb)
    skin = ((ycrcb[:, :, 1] >= 135) & (ycrcb[:, :, 1] <= 177) & (ycrcb[:, :, 2] >= 84) & (ycrcb[:, :, 2] <= 135)).astype(np.float32)
    hand_zone = np.zeros_like(skin)
    hand_zone[round(H * 0.44):, :] = 1.0
    hand_zone[:, :round(W * 0.24)] = 1.0
    hand_zone[:, round(W * 0.76):] = 1.0
    fg_hand = skin * hand_zone * (person_mask > 0.45).astype(np.float32)
    if fg_hand.mean() < 0.004:
        return np.zeros_like(person_mask)
    return cv.GaussianBlur(fg_hand, (9, 9), 2.0)


def scene(e: dict, font: str, cfg: dict, plane_sink=None):
    layers = parse(e)
    tiles = {}
    anchors = {}
    n = e['end'] - e['start']
    e['layers'] = layers
    e['tracked'] = 0
    e['matte_frames'] = 0
    e['outline_frames'] = 0
    e['framed'] = False
    has_depth = any(l['op'] == 'depth' for l in layers)
    net = Matte() if has_depth else None

    exported_crops = {}
    for j, l in enumerate(layers):
        if l['op'] == 'type':
            if l.get('style')=='editorial19':
                from layout19 import tile as text19
                tiles[j]=text19(l)
                continue
            tiles[j] = editorial_tile(l,font) if l.get('style') in ('note','tag','figure','inkline') else tile(l['text'], font, int(l.get('size', 90)), l.get('color', '#FFFFFF'), bool(l.get('pill')), bool(l.get('behind')))
        elif l['op'] == 'crop':
            tiles[j] = getcrop(l, cfg)
            exported_crops[j] = tiles[j]
        if l.get('follow'):
            anchors[j] = Anchor()
    e['_crop_tiles'] = exported_crops

    import presenter11
    paint11=presenter11.painter(e)
    pane212=None
    if e.get('stack212',{}).get('mode')=='document':
        from page213 import Document
        pane212=Document(e,cfg)
    elif e.get('stack212',{}).get('mode')=='mixed':
        import panel212
        pane212=panel212.Pane(e,cfg)
    elif e.get('stack212',{}).get('mode') in ('contact','object','extracted','performance'):
        import panel212
        pane212=panel212.Accent(e)
    frozen_frame = [None]
    import ensemble212
    used=e['_used21']={}
    ops=set()
    if e.get('stack212'):e['_draw212']={}
    def mark(op):
        ops.add(op)
        used[op]=used.get(op,0)+1

    def draw(im: np.ndarray, i: int) -> np.ndarray:
        mark('frames')
        if pane212 is not None:return pane212.draw(im,i,mark,plane_sink)
        fx207=e.get('layout19',{}).get('direction207',{})
        if fx207.get('camera'):
            import director207
            mark('camera207')
            im=director207.camera(im,fx207,i)
        if e.get('layout19',{}).get('interaction208'):
            import director208
            mark('interaction208')
            im=director208.paint(im,e['layout19']['interaction208'],i)
        shift=e.get('layout19',{}).get('rise208',0)
        if shift:
            mark('rise208')
            im=rise_frame(im,shift)
        g209=e.get('layout19',{}).get('acting209')
        if g209:
            import acting209
            mark('acting209')
            im=acting209.draw(im,e,g209,i)
        raw=im
        if '_gallery20' in e:
            import space20
            plan=e['space20']
            mark('space20' if i and plan['method']=='space' and i>plan['shift'] else 'proof19')
            if i==0 or plan['method']!='space' or i<=plan['shift']:im=e['_proof19'].copy()
            elif plan.get('tail20') and i>=plan['tail20']['start']:
                im=space20.render(plan,e['_gallery20'],i)
            elif i>=plan['read'][0]:
                if '_settled20' not in e:e['_settled20']=space20.render(plan,e['_gallery20'],i)
                im=e['_settled20'].copy()
            else:im=space20.render(plan,e['_gallery20'],i)
        elif '_proof19' in e:
            mark('proof19')
            im=e['_proof19'].copy()
        if paint11:
            mark('presenter11')
            im=paint11(im,raw,i)
        if '_compare19' in e:
            mark('compare19')
            a,b=e['_compare19']
            u=i/max(n-1,1)
            # Labels stay over their respective images until the final reveal.
            edge=round(1080*(.58-.16*smooth(u/.55)-.42*smooth((u-.62)/.28)))
            im[:,:edge]=a[:,:edge]
            im[:,edge:]=b[:,edge:]
            if edge>1:im[:,edge-1:edge+1]=235
        t = i / 30.0
        active = []
        mask = None
        fg = None
        hand_fg = None
        amt = 0.0

        if e.get('document_context'):
            from interaction19 import protect_paper
            im=im.copy()
            mark('protect_paper')
            protect_paper(im)
        # Check sudden_freeze / person_freeze
        freeze_layer = next((l for l in layers if l['op'] == 'freeze' and l['a'] <= t < l['b']), None)
        if freeze_layer is not None:
            mark('freeze')
            if frozen_frame[0] is None:
                frozen_frame[0] = im.copy()
            im = frozen_frame[0].copy()
            if freeze_layer.get('contrast_boost'):
                gray3 = cv.cvtColor(cv.cvtColor(im, cv.COLOR_BGR2GRAY), cv.COLOR_GRAY2BGR)
                im = cv.addWeighted(im, 0.45, cv.convertScaleAbs(gray3, alpha=1.12, beta=6), 0.55, 0)
        else:
            frozen_frame[0] = None

        if not layers:
            if plane_sink is not None:plane_sink(im,None)
            return im
        gray = cv.cvtColor(cv.resize(im, (270, 480)), cv.COLOR_BGR2GRAY)
        for j, l in enumerate(layers):
            if not (l['a'] <= t < l['b']):
                continue
            x, y, z, r, o = key(l, t - l['a'])
            tail_fade = 0.05 if l.get('wipe_out') else 0.15
            in_fade = 0.05 if l.get('wipe_in') else 0.11
            k = o * smooth((t - l['a']) / in_fade) * smooth((min(n / 30.0, l['b']) - t) / tail_fade)
            if j in anchors:
                mark('tracking')
                dx, dy = anchors[j].update(gray, *l['follow'])
                x += dx
                y += dy
                e['tracked'] += 1
            op = l['op']
            if op=='privacy' or (op in ('focus','grade_pulse') and k>0):mark(op)
            if op == 'privacy':
                u, v, w, h = box(l)
                part = im[v:v + h, u:u + w]
                part[:] = cv.resize(cv.resize(part, (6, 5)), (w, h), interpolation=cv.INTER_NEAREST)
            elif op == 'focus':
                zoom = max(1.0, min(1.68, 1.0 + (z - 1.0) * k))
                im = cv.warpAffine(im, cv.getRotationMatrix2D((x * W, y * H), 0, zoom), (W, H), borderMode=cv.BORDER_REFLECT_101)
            elif op == 'grade_pulse':
                desat = float(l.get('desaturate', 0.5)) * k
                g3 = cv.cvtColor(cv.cvtColor(im, cv.COLOR_BGR2GRAY), cv.COLOR_GRAY2BGR)
                im = cv.addWeighted(im, 1.0 - desat, g3, desat, 0)
            active.append((j, l, x, y, z, r, k))

        bg_export = im.copy()
        person_alpha_export = None

        for j, l, x, y, z, r, k in active:
            if l['op'] == 'depth':
                raw_mask = net(im)
                # Smooth anti-halo alpha edge without losing curly hair / shoulder silhouette
                mask = cv.GaussianBlur(raw_mask, (5, 5), 1.05)
                cov = float(mask.mean())
                amt = k * smooth((0.985 - cov) * 18.0) * smooth((cov - 0.08) * 7.0)
                if amt < 0.01:
                    mask = None
                    continue
                fg = im.copy()
                mark('depth')
                e['matte_frames'] += 1
                top_touch = bool(mask[:18, :].mean() > 0.10)
                e['tight'] = top_touch

                # L01 Independent Environment Background + L02 Studio Vignette Depth Fill
                blur_k = int(l.get('bg_blur', 21)) | 1
                small = cv.resize(im, (180, 320), interpolation=cv.INTER_AREA)
                small = cv.GaussianBlur(small, (blur_k, blur_k), max(4.0, blur_k / 3.2))
                pan_m = cv.getRotationMatrix2D((90, 160), 0, max(0.82, float(z)))
                pan_m[0, 2] += (x - 0.5) * 36.0
                pan_m[1, 2] += (y - 0.5) * 48.0
                bg = cv.warpAffine(small, pan_m, (180, 320), borderMode=cv.BORDER_REFLECT_101)
                dim = float(l.get('dim', 0.54))
                bg_full = cv.resize(cv.convertScaleAbs(bg, alpha=dim), (W, H), interpolation=cv.INTER_LINEAR)
                # Apply L02 radial studio vignette
                vig_keep = (1.0 - _VIGNETTE * (0.65 * amt))[:, :, None]
                bg_full = np.clip(bg_full.astype(np.float32) * vig_keep, 0, 255).astype(np.uint8)
                if l.get('room_retreat'):
                    # Preserve the original figure scale and motion. Recede the room
                    # independently onto a soft extension of this same source.
                    r = min(.18,max(0.,float(l['room_retreat']))) * amt
                    inset = cv.getRotationMatrix2D((W*.5,H*.48),0,1-r)
                    outside = cv.convertScaleAbs(bg_full,alpha=.42)
                    room = cv.warpAffine(im,inset,(W,H),dst=outside,borderMode=cv.BORDER_TRANSPARENT)
                    bg_full = cv.convertScaleAbs(room,alpha=float(l.get('dim',.85)))
                im = cv.addWeighted(im, 1.0 - amt, bg_full, amt, 0)
                bg_export = im.copy()

                # L05 True RVM Person Subject (never collapsed into a rounded rectangle box!)
                if 'subject' in l:
                    target_s = float(l['subject'])
                    # Prevent flat cut-line at top of head when hair touches top frame edge
                    if top_touch and target_s < 1.0:
                        target_s = 1.0
                    s_from = float(l.get('subject_from', 1.0))
                    if top_touch and s_from < 1.0:
                        s_from = 1.0
                    scale = s_from + (max(0.72, min(1.16, target_s)) - s_from) * amt
                    if abs(scale - 1.0) > 0.002:
                        mat = cv.getRotationMatrix2D((W * 0.5, float(H)), 0, scale)
                        if scale < 1 and max(mask[:, :5].mean(),mask[:, -5:].mean()) > 0.025:
                            # Ease to the original edge when a shoulder extends outside the source.
                            # Preserve the projected scale in the centre without inventing pixels.
                            x = np.linspace(-1,1,W,dtype=np.float32)
                            x = (x*(1-(1-scale)*x**4)/scale+1)*((W-1)/2)
                            y = H+(np.arange(H,dtype=np.float32)-H)/scale
                            mx,my = np.meshgrid(x,y)
                            fg = cv.remap(fg,mx,my,cv.INTER_LINEAR,borderMode=cv.BORDER_REPLICATE)
                            mask = cv.remap(mask,mx,my,cv.INTER_LINEAR,borderMode=cv.BORDER_CONSTANT)
                        else:
                            fg = cv.warpAffine(fg, mat, (W, H), flags=cv.INTER_LINEAR, borderMode=cv.BORDER_REPLICATE)
                            mask = cv.warpAffine(mask, mat, (W, H), flags=cv.INTER_LINEAR, borderMode=cv.BORDER_CONSTANT, borderValue=0)

                if l.get('hand_foreground'):
                    hand_fg = _detect_hand_foreground_mask(fg, mask, t, e.get('_tracking_rows'))

                # L06 Contour / Rim Highlight
                rim_border = None
                if l.get('edge'):
                    rim_border = _render_contour(im, mask, amt, style=l.get('outline_style', 'glow'))
                    mark('outline')
                    e['outline_frames'] += 1

                if plane_sink is not None:
                    alpha_u8 = np.clip(np.maximum(mask, rim_border if rim_border is not None else 0.0) * 255.0, 0, 255).astype(np.uint8)
                    person_alpha_export = np.dstack([fg, alpha_u8])

        # Z-Depth Multi-Plane Ordering:
        # 1. Behind-person layers (L03 behind_giant_type / environment graphics)
        # 2. Person foreground silhouette (L05)
        # 3. Foreground layers (L04 product cutouts, L08 emphasis pills, ring)
        # 4. Optional L07 foreground hand interleave over interleaved typography
        interleaved_hand_needed = False
        for behind in (True, False):
            for j, l, x, y, z, r, k in active:
                if bool(l.get('behind')) != behind:
                    continue
                if j in tiles:
                    gain = k * (amt if (behind and fg is not None) else 1.0)
                    if gain>0:mark(l['op'])
                    place(
                        im,
                        tiles[j],
                        x,
                        y,
                        z,
                        r,
                        gain,
                        wipe_in=l.get('wipe_in'),
                        wipe_out=l.get('wipe_out'),
                        rel_t=t - float(l['a']),
                        span=max(0.08, float(l['b']) - float(l['a'])),
                    )
                    if l.get('hand_occlude'):
                        interleaved_hand_needed = True
                if l['op'] == 'ring':
                    if k>0:mark('ring')
                    u, v, w, h = box(l)
                    layer = im.copy()
                    ang_end = 185 + round(353 * ease('emphasized_decel', (t - l['a']) / 0.30))
                    cv.ellipse(layer, (int(u + w / 2 + (x - 0.5) * W), int(v + h / 2 + (y - 0.5) * H)), (w // 2, h // 2), -6, 185, ang_end, (86, 229, 255), 7, cv.LINE_AA)
                    im = cv.addWeighted(im, 1.0 - k, layer, k, 0)
            if behind and fg is not None and mask is not None:
                im = cv.blendLinear(im, fg, 1.0 - mask, mask)

        if interleaved_hand_needed and hand_fg is not None and fg is not None:
            im = cv.blendLinear(im, fg, 1.0 - hand_fg, hand_fg)

        # Transition entry overlay (gesture_wipe / occlusion_wipe)
        for j, l, x, y, z, r, k in active:
            if l['op'] == 'transition':
                prog = ease('emphasized_decel', (t - l['a']) / max(0.05, l['b'] - l['a']))
                if prog < 0.99:
                    mark('transition')
                    band_w = max(8, round(W * (1.0 - prog) * 0.28))
                    shade = im.copy()
                    if l.get('direction') == 'left':
                        cv.rectangle(shade, (0, 0), (band_w, H), (18, 17, 22), -1)
                    else:
                        cv.rectangle(shade, (W - band_w, 0), (W, H), (18, 17, 22), -1)
                    im = cv.addWeighted(im, 0.35 + 0.65 * prog, shade, 0.65 * (1.0 - prog), 0)

        if plane_sink is not None:
            editable = e.get('layout19') and any(l.get('op') in ('crop','type') for l in layers)
            separate = editable or person_alpha_export is not None or e.get('pulse',{}).get('design') not in (None,'explicit')
            plane_sink(bg_export if separate else im,person_alpha_export)

        return im

    # Compare native pixels before subtitles. Preview checks all samples. Final
    # checks first, last and 2 fps to limit memory traffic on long renders.
    pixels=e['_pixels21']=dict(checked=0,changed=0)
    def observed(im,i):
        compare=cfg.get('op')!='perform' or i%15==0 or i==n-1
        if compare:before=im.copy()
        ops.clear()
        rendered=draw(im,i)
        if e.get('stack212'):ensemble212.note(e,i,ops)
        if compare:
            pixels['checked']+=1
            pixels['changed']+=int(cv.norm(before,rendered,cv.NORM_INF)>0)
        return rendered
    observed.close=pane212.close if pane212 else lambda:None
    return observed


def rise_frame(im,shift):
    import cv2 as cv208
    # Keep native aspect and motion. Fade only the soft bottom extension.
    moved=np.empty_like(im)
    moved[:-shift]=im[shift:]
    edge=cv208.resize(cv208.resize(im[-96:],(45,4),interpolation=cv208.INTER_AREA),(1080,shift+64))
    mix=np.linspace(0,1,shift+64,dtype='float32')[:,None,None]
    moved[-shift:]=im[-1:]
    moved[-shift-64:]=(moved[-shift-64:]*(1-mix)+edge*mix*(1-.9*mix)).astype('uint8')
    return moved
