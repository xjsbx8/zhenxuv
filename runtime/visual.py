"""Visual composition, source-space annotations, brand visual specs and restrained kinetic typography for zhenxuv."""
import re, math, json, copy, ctypes as ct
from pathlib import Path
import motion as M
from motion import num, sat, params, spring
from transcript import flat, joined

ROOT = Path(__file__).resolve().parents[1]

# Calibrated editorial palettes: (bg0, bg1, bg2, primary_ink, primary_accent, surface_panel)
PALETTES = {
    'lagoon':   ('0b101c', '162638', '24344d', 'f6fbff', '5eead4', '112233'),
    'paper':    ('f3ede3', 'fefbf3', 'eadcc9', '231f1b', 'bd3d16', 'fff9f2'),
    'orchid':   ('15101c', '2d1b2e', '221e38', 'faf5f2', 'f2b872', '241526'),
    'linear':   ('090b10', '111520', '1b2234', 'f7f8fb', '7aa2f7', '121621'),
    'atelier':  ('f5f2eb', 'fcfaf5', 'e6dfd3', '18181b', 'c84b31', 'faf7f0'),
    'monolith': ('0d0e11', '17191e', '24272f', 'f4f4f6', 'e2b97f', '14161a'),
}
PRESETS = tuple(PALETTES)
CAPTION_MODES = ('karaoke', 'reveal', 'glide', 'still', 'off')
HIGHLIGHT_MODES = ('tint', 'underline', 'pill', 'off')
POP_MODES = ('auto', 'editorial', 'minimal', 'off')
ARROW_STYLES = ('editorial', 'minimal', 'classic')
FONT_ROLES = ('sans', 'serif')

# Canonical Brand Visual Specifications (Linear / Stripe / Apple editorial restraint)
BRAND_SPECS = {
    'lagoon':   dict(font_role='sans',  highlight='off', captions='still', pop='off', spotlight_dim=0.36, arrow_style='editorial', safe=0.066),
    'paper':    dict(font_role='sans',  highlight='off', captions='still', pop='off', spotlight_dim=0.34, arrow_style='editorial', safe=0.066),
    'orchid':   dict(font_role='sans',  highlight='off', captions='still', pop='off', spotlight_dim=0.38, arrow_style='editorial', safe=0.066),
    'linear':   dict(font_role='sans',  highlight='off', captions='still', pop='off', spotlight_dim=0.34, arrow_style='editorial', safe=0.066),
    'atelier':  dict(font_role='serif', highlight='off', captions='still',   pop='off', spotlight_dim=0.32, arrow_style='editorial', safe=0.068),
    'monolith': dict(font_role='sans',  highlight='off', captions='still', pop='off', spotlight_dim=0.38, arrow_style='minimal',   safe=0.066),
}

GUIDE = (
    "Restrained Editorial Typography & Visual Guidance (M07): Prioritize clarity, restraint and commercial-free fonts (Noto Sans SC / Noto Serif SC, SIL OFL 1.1). "
    "Use plain unboxed single-line spoken captions with subtle glyph contour. Avoid decorative badges, mascots and staged chrome unless authorized by a brand Skill or brand_file. "
    "Templates: linear (dark precision slate), atelier (warm Swiss editorial), monolith (minimalist champagne), lagoon, paper, orchid. "
    "Default to captions=still and highlight=off. Other modes require explicit request. captions: karaoke (zero-jitter progressive spoken illumination), glide (word-level soft editorial settle), reveal (per-character entrance), still, or off. "
    "highlight: tint (calibrated accent), underline (2px optical sweep under keywords), pill (minimalist micro-tag), or off. Copy 1-3 exact keywords from captions or rely on local extraction. "
    "pop: off by default; editorial/minimal/auto shows at most 1 restrained keyword callout per shot in open space and automatically yields when an operation spotlight/arrow is active. "
    "For recorded UIs use auto_marks=true (throttled to key settled clicks) or marks=[{start,end,x,y,w,h,kind,label,arrow,dim}] in shot seconds and normalized overlay coordinates (space=canvas for fixed framing). "
    "kind=spot (soft 36% optical dim + 1.6px hairline), outline, mask, arrow (collision-aware SDF vector pointer that never covers the target). Always inspect rendered frames."
)


def schema(e):
    S, B, N, E = e.S, e.B, e.N, e.enum
    mark = e.obj(
        dict(
            start=N, end=N, x=N, y=N, w=N, h=N,
            space=E('overlay', 'canvas'),
            kind=E('spot', 'outline', 'mask', 'arrow'),
            arrow=B, label=S, dim=N, round=N,
        ),
        ['start', 'end', 'x', 'y', 'w', 'h', 'kind'],
    )
    return e.obj(
        dict(
            template=E(*PRESETS),
            accent=S,
            brand=S,
            kicker=S,
            title=S,
            caption_y=N,
            scale=N,
            keywords=e.array_of(S),
            captions=E(*CAPTION_MODES),
            highlight=E(*HIGHLIGHT_MODES),
            pop=E(*POP_MODES),
            font_role=E(*FONT_ROLES),
            spotlight_dim=N,
            arrow_style=E(*ARROW_STYLES),
            mascot=E('wave', 'nod', 'float', 'off'),
            auto_marks=B,
            stage=B,
            marks=e.array_of(mark),
            align=E('left', 'center'),
            safe=N,
            badge=B,
            step=S,
        )
    )


def clean(f, c, d):
    for k, v in dict(brand=20, kicker=32, title=32, step=10, accent=7).items():
        if k in f and (len(f[k]) > v or any(ord(t) < 32 for t in f[k])):
            raise ValueError(f'{k} 限 {v} 字单行')
    if not re.fullmatch('#[0-9a-fA-F]{6}', f.get('accent', '#000000')):
        raise ValueError('强调色请使用 #RRGGBB')
    if f.get('stage') and (not c.get('overlay') or c.get('layout') not in ('cover', 'floating')):
        raise ValueError('讲解舞台需要 cover 或 floating 录屏')
    for k, a, b in [('safe', .035, .16), ('caption_y', .12, .91), ('scale', .7, 1.4), ('spotlight_dim', .12, .75)]:
        if k in f:
            num(f[k], a, b)
    if 'captions' in f and f['captions'] not in CAPTION_MODES:
        raise ValueError('无效字幕动画模式')
    if 'highlight' in f and f['highlight'] not in HIGHLIGHT_MODES:
        raise ValueError('无效关键词高亮模式')
    if 'pop' in f and f['pop'] not in POP_MODES:
        raise ValueError('无效高级花字模式')
    if 'font_role' in f and f['font_role'] not in FONT_ROLES:
        raise ValueError('无效字体角色')
    if 'arrow_style' in f and f['arrow_style'] not in ARROW_STYLES:
        raise ValueError('无效箭头标注样式')
    if len(f.get('keywords', [])) > 12 or any(not s.strip() or len(s) > 24 for s in f.get('keywords', [])):
        raise ValueError('关键词最多 12 个，每个 1–24 字')
    if len(f.get('marks', [])) > 30:
        raise ValueError('每镜最多 30 个标注')
    for x in f.get('marks', []):
        num(x['start'], 0, d)
        num(x['end'], x['start'] + .032, d + .0001)
        for k in ('x', 'y', 'dim', 'round'):
            if k in x:
                num(x[k], 0, 1)
        for k in ('w', 'h'):
            num(x[k], .005, 1)
        if len(x.get('label', '')) > 16 or any(ord(t) < 32 for t in x.get('label', '')):
            raise ValueError('标注限 16 字单行')
        if not c.get('overlay') and x.get('space', 'overlay') == 'overlay':
            raise ValueError('无录屏时请用 space=canvas')
    return f


def trim(track, left, right):
    if 'pack' not in track:
        return
    f = copy.deepcopy(track['pack'])
    track['pack'] = f
    if 'marks' in f:
        f['marks'] = [
            dict(x, start=round(max(0, x['start'] - left), 6), end=round(min(right, x['end']) - left, 6))
            for x in f['marks']
            if min(right, x['end']) - max(left, x['start']) > .032
        ]


def _rel_luma(rgb):
    def ch(v):
        u = v / 255.0
        return u / 12.92 if u <= 0.04045 else ((u + 0.055) / 1.055) ** 2.4
    r, g, b = rgb
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def contrast_ratio(rgb1, rgb2=(12, 15, 22)):
    l1, l2 = _rel_luma(rgb1), _rel_luma(rgb2)
    hi, lo = (l1, l2) if l1 >= l2 else (l2, l1)
    return round((hi + 0.05) / (lo + 0.05), 2)


def caption_accent(rgb):
    """Ensure keyword highlight accent maintains >= 4.8:1 contrast against dark glyph contour without turning neon."""
    if contrast_ratio(rgb, (12, 15, 22)) >= 4.8:
        return tuple(int(v) for v in rgb)
    # Smoothly lift toward warm editorial alabaster/gold while preserving brand hue angle
    target = (248, 222, 166) if rgb[0] >= rgb[2] else (178, 218, 255)
    for step in range(1, 21):
        u = step / 20.0
        cand = tuple(int(round(a + (b - a) * u)) for a, b in zip(rgb, target))
        if contrast_ratio(cand, (12, 15, 22)) >= 4.8:
            return cand
    return target


def brand(f):
    tpl = f.get('template', 'lagoon')
    pal = list(PALETTES[tpl if tpl in PALETTES else 'lagoon'])
    if 'accent' in f:
        pal[4] = f['accent'][1:]
    return tuple(tuple(bytes.fromhex(v)) for v in pal)


def brand_spec(f=None):
    """Compile normalized Brand Visual Specification tokens and commercial font audit."""
    import live_media as lm
    f = f or {}
    tpl = f.get('template', 'linear' if not f else 'lagoon')
    if tpl not in PALETTES:
        tpl = 'lagoon'
    base = dict(BRAND_SPECS[tpl])
    for k in ('font_role', 'highlight', 'captions', 'pop', 'spotlight_dim', 'arrow_style', 'safe'):
        if k in f:
            base[k] = f[k]
    pal = brand(dict(f, template=tpl))
    raw_acc = pal[4]
    cap_acc = caption_accent(raw_acc)
    ff_font = lm.font_info()
    import font_audit
    cpp_fonts, fallback = M.render_fonts()
    roles=font_audit.roles(cpp_fonts)
    cpp_ok=all(face['commercial_safe'] for faces in roles.values() for face in faces)
    return dict(
        template=tpl,
        accent='#%02X%02X%02X' % raw_acc,
        caption_accent='#%02X%02X%02X' % cap_acc,
        caption_contrast=contrast_ratio(cap_acc, (12, 15, 22)),
        typography=dict(
            font_role=base['font_role'],
            display_family=cpp_fonts.get(base['font_role'], ff_font['family']),
            caption_family=cpp_fonts.get('sans', ff_font['family']),
            mono_family=cpp_fonts.get('mono', 'Cascadia Mono'),
            ffmpeg_family=ff_font['family'],
            license=ff_font['license'],fallback_roles=fallback,checks=roles,
            commercial_safe=bool(ff_font['commercial_safe'] and cpp_ok),
        ),
        tokens=dict(
            captions=base['captions'],
            highlight=base['highlight'],
            pop=base['pop'],
            spotlight_dim=base['spotlight_dim'],
            arrow_style=base['arrow_style'],
            safe_margin=base['safe'],
            panel_radius_px=8,
            max_accents=1,
        ),
    )


def stage(f, W, H, aspect):
    k = min(W, H) / 1080
    if W > H * 1.24:
        rect = (.399, .135, .563, .615)
    elif H > W * 1.43:
        rect = (.052, .322, .896, .35)
    else:
        rect = (.068, .28, .864, .42)
    x, y, w, h = rect
    A = min(w * W, h * H * aspect)
    B = A / aspect
    return (x * W + (W * w - A) / 2, y * H + (H * h - B) / 2, A, B, 8 * k, 1)


def project(m, box, src, W, H):
    if m.get('space') == 'canvas':
        return (0, 0, W, H, 0, 1), (W * m['x'], H * m['y'], W * m['w'], H * m['h'])
    if not src or box[5] < .02:
        return None
    x, y, w, h, rad, op, z, fx, fy = box
    sw, sh = src[1:]
    scale = max(w / sw, h / sh) * z
    left = max(0, min(sw - w / scale, fx * sw - .5 * w / scale))
    top = max(0, min(sh - h / scale, fy * sh - .5 * h / scale))
    cx = x + (m['x'] * sw - left) * scale
    cy = y + (m['y'] * sh - top) * scale
    rw = m['w'] * sw * scale
    rh = m['h'] * sh * scale
    l = max(x, cx - rw * .5)
    r = min(x + w, cx + rw * .5)
    u = max(y, cy - rh * .5)
    b = min(y + h, cy + rh * .5)
    if r - l < 1 or b - u < 1:
        return None
    return box[:6], ((l + r) / 2, (u + b) / 2, r - l, b - u)


def resolved(c):
    """Resolve explicit marks plus throttled, non-cluttered auto spotlight/arrow callouts on key clicks."""
    s = c['motion']
    f = s['pack']
    marks = f.get('marks', [])[:]
    d = c['end'] - c['start']
    if f.get('auto_marks') and c.get('overlay'):
        auto_added = []
        for a in s.get('points', []):
            t = a['t']
            if not a.get('click') or any(v['start'] <= t <= v['end'] for v in marks):
                continue
            # Coalesce rapid nearby clicks (<0.85s and <0.18 normalized distance) and cap to 2 per shot for restraint
            if auto_added:
                prev = auto_added[-1]
                if (t - prev['_t']) < 0.85 and math.hypot(a['x'] - prev['x'], a['y'] - prev['y']) < 0.18:
                    prev['end'] = min(d, max(prev['end'], t + .72))
                    continue
                if len(auto_added) >= 2:
                    continue
            item = dict(
                kind='spot',
                start=max(0, round(t - .22, 4)),
                end=min(round(t + .86, 4), d),
                x=a['x'],
                y=a['y'],
                w=.15,
                h=.105,
                arrow=True,
                _t=t,
            )
            auto_added.append(item)
        for item in auto_added:
            item.pop('_t', None)
            marks.append(item)
        # Fallback: if attention metadata identified an active UI button on an action shot without cursor track
        if not auto_added and not marks:
            btns = [b for b in (c.get('attention') or {}).get('buttons', []) if b.get('active')]
            if btns and d >= 0.6:
                b0 = btns[0]
                marks.append(dict(
                    kind='spot',
                    start=round(min(0.18, d * 0.15), 4),
                    end=round(min(d, max(0.75, d * 0.78)), 4),
                    x=round(min(1.0, b0['x'] + b0['w'] * 0.5), 4),
                    y=round(min(1.0, b0['y'] + b0['h'] * 0.5), 4),
                    w=round(max(0.08, min(0.36, b0['w'] * 1.24)), 4),
                    h=round(max(0.07, min(0.24, b0['h'] * 1.32)), 4),
                    arrow=True,
                    **({'label': b0['label'][:16]} if b0.get('label') else {}),
                ))
    return marks


_KEYWORD_PATTERN = re.compile(
    r'\d+(?:[.]\d+)?(?:秒|分钟|小时|天|年|元|万|%|倍|折|款|个|步|帧|Hz|kHz|GB|MB|KB|TB|fps|FPS|K|px|ms|dB|LUFS)?'
    r'|(?<=[「“])[^」”\s，。！？、；：]{2,8}(?=[」”])'
    r'|字幕文件|历史记录|聊天记录|防甩锅|快捷键|时间轴|原视频'
    r'|字幕|导出|导入|保存|搜索|定位|勾选|点击|开启|关闭|高清|夹心|开心果|酥脆|对比|完成|成功|第一次|原图|重点|放大|免费|自动|复制|粘贴|设置|下载'
    r'|[A-Z][A-Z0-9.+_-]{1,9}'
)
_NEGATION_PREFIX = r'(?:没|未|非|不|不能|并非|不再|不可|没有|不含|不支持|不是).{0,3}'


def keywords(txt, f):
    explicit = [s for s in f.get('keywords', []) if s in txt]
    if explicit:
        return explicit
    found = list(dict.fromkeys(_KEYWORD_PATTERN.findall(txt)))
    return [k for k in found if not re.search(_NEGATION_PREFIX + re.escape(k), txt)][:3]


def _salience(word):
    if re.search(r'\d', word):
        return (3, len(word))
    if re.fullmatch(r'[A-Z0-9.+_-]+', word):
        return (2, len(word))
    return (1, len(word))


def letters(c):
    """Use exact word bounds when copy matches; subdivide only within that word."""
    txt = c['caption']
    words = c.get('lex', [])
    ok = bool(words and flat(txt) and flat(txt) == flat(joined(words)))
    a = c['start']
    d = c['end'] - a
    intervals = []
    word_ids = []
    if ok:
        for wid, w in enumerate(words):
            q = [t for t in w[2] if flat(t)]
            for j, _ in enumerate(q):
                step = (w[1] - w[0]) / len(q)
                intervals.append((max(0, w[0] - a + j * step), min(d, w[0] - a + (j + 1) * step)))
                word_ids.append((wid, max(0, w[0] - a), min(d, w[1] - a)))
    count = sum(bool(flat(t)) for t in txt)
    if not ok or count != len(intervals):
        ok = False
        intervals = [(j * d / max(1, count), (j + 1) * d / max(1, count)) for j in range(count)]
        word_ids = [(j // 2, (j // 2) * 2 * d / max(1, count), min(d, ((j // 2) * 2 + 2) * d / max(1, count))) for j in range(count)]
    out = []
    i = 0
    for j, t in enumerate(txt):
        if flat(t):
            start, end = intervals[i]
            i += 1
        else:
            start = end = intervals[i - 1][1] if i else 0
        out.append((t, start, end, j))
    return out, c.get('timing', 'word') if ok else 'estimate'


def _word_bounds(c, char_letters):
    """Group characters into lexical word spans for smooth editorial word-glide animation."""
    txt = c['caption']
    words = c.get('lex', [])
    ok = bool(words and flat(txt) and flat(txt) == flat(joined(words)))
    a = c['start']
    d = c['end'] - a
    spans = {}
    if ok:
        flat_idx = [it[3] for it in char_letters if flat(it[0])]
        pos = 0
        for w in words:
            q = [t for t in w[2] if flat(t)]
            ws, we = max(0.0, w[0] - a), min(d, w[1] - a)
            for _ in q:
                if pos < len(flat_idx):
                    spans[flat_idx[pos]] = (ws, we)
                    pos += 1
    if not spans:
        # Pairwise lexical rhythm fallback
        non_space = [it for it in char_letters if flat(it[0])]
        for k_i in range(0, len(non_space), 2):
            grp = non_space[k_i:k_i + 2]
            ws, we = grp[0][1], grp[-1][2]
            for it in grp:
                spans[it[3]] = (ws, we)
    prev = (0.0, 0.0)
    for _, st, en, idx in char_letters:
        if idx in spans:
            prev = spans[idx]
        else:
            spans[idx] = prev
    return spans


def weight(ch):
    if ch.isspace():
        return .32
    if ch in '，、。；：！？…':
        return .68
    if ch in '「」“”（）《》【】':
        return .64
    if ch.isascii():
        if ch in 'ijlI1.,:;!|\'':
            return .35
        if ch in 'WM@%':
            return .90
        if ch.isdigit():
            return .60
        return .64
    return 1.01


def paginate(items, capacity):
    lines = []
    line = []
    w = 0
    for it in items:
        ch = it[0]
        v = weight(ch)
        if line and w + v > capacity and ch not in '。？！，、；：,.?!…':
            split = len(line)
            if ch.isascii() and ch.isalnum():
                while split > 0 and line[split - 1][0].isascii() and line[split - 1][0].isalnum():
                    split -= 1
            if not split:
                split = len(line)
            lines.append(line[:split])
            line = line[split:]
            w = sum(weight(x[0]) for x in line)
        if ch.isspace() and not line:
            continue
        line.append(it)
        w += v
    if line:
        lines.append(line)
    return lines


def ease(x):
    x = sat(x)
    return x * x * (3 - 2 * x)


def ease_out(x):
    x = sat(x)
    return 1.0 - (1.0 - x) ** 3


def visible(t, a, b):
    return ease((t - a) / min(.16, (b - a) * .33)) * ease((b - t) / min(.14, (b - a) * .26))


def point(v, lo, hi):
    return max(lo, min(hi, v))


def _boxes_overlap(ax, ay, aw, ah, bx, by, bw, bh, pad=0.0):
    return abs(ax - bx) < (aw + bw) * 0.5 + pad and abs(ay - by) < (ah + bh) * 0.5 + pad


class Draw:
    def __init__(self, c, W, H, buf, engine, label, d):
        self.c = c
        self.W = W
        self.H = H
        self.k = min(W, H) / 1080
        self.buf = buf
        self.e = engine
        self.label = label
        self.d = d
        f = self.f = c['motion']['pack']
        tpl = f.get('template', 'lagoon')
        self.spec = BRAND_SPECS.get(tpl, BRAND_SPECS['lagoon'])
        self.display_role = 1 if f.get('font_role', self.spec['font_role']) == 'serif' else 0
        self.marks = resolved(c)
        self.stage = f.get('stage', False)
        self.wide = W > H * 1.24
        self.tall = H > W * 1.43
        self.ink, self.acc, self.panel = brand(f)[3:]
        self.cap_acc = caption_accent(self.acc)
        self.dark = (13, 16, 23)
        self.white = (250, 251, 255)
        self.muted_white = (228, 232, 240)
        self.margin = W * f.get('safe', self.spec['safe'])
        self.letters, self.clock = letters(c)
        self.word_spans = _word_bounds(c, self.letters)
        self.keys = keywords(c['caption'], f)
        self.hits = set()
        self.key_spans = []
        all_pops = []
        explicit_kw = bool(f.get('keywords'))
        for k_word in self.keys:
            for hit in re.finditer(re.escape(k_word), c['caption']):
                i, j = hit.span()
                self.key_spans.append((i, j, k_word, self.letters[i][1], self.letters[max(i, j - 1)][2]))
                all_pops.append((self.letters[i][1], k_word))
        self.key_spans.sort(key=lambda x: (x[0], -(x[1] - x[0])))

        # Restraint quota: select at most 1 highest-salience pop callout per shot
        if all_pops:
            best_pop = max(all_pops, key=lambda it: (_salience(it[1]), -it[0]))
            self.pops = [best_pop]
        else:
            self.pops = []

        self.px = ((56 if self.wide else 60) if self.stage else 54) * self.k * f.get('scale', 1)
        import spoken
        entries = spoken.spans(c, max(1, round(d * 30) + 1))
        self.lines = [self.letters[a:b] for _, _, a, b in entries]
        # Per-line restraint: max 2 non-overlapping keyword highlights per single-line cue (or up to 3 if explicitly listed)
        max_per_line = 3 if explicit_kw else 2
        self.line_key_spans = []
        for _, _, la, lb in entries:
            cands = [sp for sp in self.key_spans if sp[0] >= la and sp[1] <= lb]
            cands_ranked = sorted(cands, key=lambda sp: (_salience(sp[2]), -sp[0]), reverse=True)
            chosen = []
            for sp in cands_ranked:
                if len(chosen) >= max_per_line:
                    break
                if all(sp[1] <= o[0] or sp[0] >= o[1] for o in chosen):
                    chosen.append(sp)
                    self.hits.update(range(sp[0], sp[1]))
            chosen.sort(key=lambda sp: sp[0])
            self.line_key_spans.append(chosen)

        self.pages = [[line] for line in self.lines]
        self.starts = [first for first, _, _, _ in entries]
        self.caption_center = spoken.baseline(c, W, H, .827 if not self.wide else .855)

    def rect(self, x, y, w, h, r, color, a=1, stroke=0, angle=0):
        if a > .0001 and w > 0 and h > 0:
            self.e.shape(self.buf, self.W, self.H, params(x, y, w, h, r, a, stroke, *color, angle))

    def line(self, x1, y1, x2, y2, width, color, a=1):
        self.rect(
            (x1 + x2) / 2, (y1 + y2) / 2,
            math.hypot(x2 - x1, y2 - y1) + width, width, width / 2,
            color, a, 0, math.atan2(y2 - y1, x2 - x1),
        )

    def text(self, text, x, y, w, h, px, col, a=1, left=False, bold=700, role=0):
        self.label(text, x, y, w, h, px / self.k, col, a, left, bold, False, role)

    def _pip_obstacle(self):
        if self.c.get('layout') != 'pip' or self.c.get('motion', {}).get('hide_host'):
            return None
        W, H = self.W, self.H
        if self.c.get('motion', {}).get('speaker_top') and H / W > 1.55:
            return (W * 0.5, H * 0.196, W * 0.42, H * 0.26)
        corner = self.c.get('corner', 'bl')
        pw, ph = W * 0.25, H * 0.23
        px = W * 0.16 if corner[1] == 'l' else W * 0.84
        py = H * 0.17 if corner[0] == 't' else H * 0.68
        return (px, py, pw, ph)

    def _choose_arrow_route(self, x, y, w, h, L, b_glide):
        """Select clean 4-quadrant vector leader route with maximum open margin and zero collision with target/PiP/captions."""
        k, W, H = self.k, self.W, self.H
        gap = (13 + 7 * b_glide) * k
        stem = (68 + 10 * b_glide) * k
        tag_h = 44 * k if L > 0 else 16 * k
        tag_w = (L + 16 * k) if L > 0 else 20 * k
        cap_y = self.f.get('caption_y', self.caption_center) * H
        pip = self._pip_obstacle()

        candidates = []
        # 1 & 2: Horizontal-angled editorial leaders (Left / Right)
        for side in (1, -1):  # +1 = arrow sits to the right of target pointing left; -1 = sits left pointing right
            tip_x = x + side * (w * 0.5 + gap)
            for v_bias in (-0.32, 0.32, 0.0):
                tip_y = y + v_bias * min(h * 0.35, 18 * k)
                elbow_x = tip_x + side * stem
                elbow_y = tip_y + v_bias * 28 * k
                tail_x = elbow_x + side * (22 * k if L > 0 else 0)
                tail_y = elbow_y
                box_x = tail_x + side * (L * 0.5 + 6 * k) if L > 0 else elbow_x
                box_y = tail_y
                candidates.append((tip_x, tip_y, elbow_x, elbow_y, tail_x, tail_y, box_x, box_y, side))

        # 3 & 4: Vertical-angled editorial leaders (Above / Below)
        for vsign in (-1, 1):  # -1 = above target pointing down; +1 = below target pointing up
            tip_y = y + vsign * (h * 0.5 + gap)
            for h_bias in (1 if x < W * 0.5 else -1, -1 if x < W * 0.5 else 1):
                tip_x = x + h_bias * min(w * 0.16, 16 * k)
                elbow_x = tip_x + h_bias * 26 * k
                elbow_y = tip_y + vsign * (stem * 0.88)
                tail_x = elbow_x + (h_bias * 18 * k if L > 0 else 0)
                tail_y = elbow_y
                box_x = tail_x + (h_bias * (L * 0.5 + 6 * k) if L > 0 else 0)
                box_y = tail_y
                candidates.append((tip_x, tip_y, elbow_x, elbow_y, tail_x, tail_y, box_x, box_y, h_bias))

        best = None
        best_score = -1e9
        pad = max(14 * k, self.margin * 0.45)
        for cand in candidates:
            tx, ty, ex, ey, ox, oy, bx, by, side = cand
            # Margin clearance
            left_clear = min(tx, ex, bx - tag_w * 0.5) - pad
            right_clear = (W - pad) - max(tx, ex, bx + tag_w * 0.5)
            top_clear = min(ty, ey, by - tag_h * 0.5) - 38 * k
            bot_clear = (H - 38 * k) - max(ty, ey, by + tag_h * 0.5)
            min_edge = min(left_clear, right_clear, top_clear, bot_clear)
            score = min_edge * 1.4 + min(left_clear + right_clear, 260 * k) * 0.15
            # Never cover target box
            if _boxes_overlap(bx, by, tag_w, tag_h, x, y, w + 16 * k, h + 16 * k):
                score -= 5000 * k
            # Avoid subtitle band
            if self.pages and self.f.get('captions', 'still') != 'off':
                if _boxes_overlap(bx, by, tag_w, tag_h, W * 0.5, cap_y, W * 0.86, 78 * k):
                    score -= 1800 * k
            # Avoid PiP presenter window
            if pip and _boxes_overlap(bx, by, tag_w, tag_h, *pip, pad=10 * k):
                score -= 2200 * k
            if score > best_score:
                best_score = score
                best = cand

        tx, ty, ex, ey, ox, oy, bx, by, side = best
        bx = point(bx, tag_w * 0.5 + 12 * k, W - tag_w * 0.5 - 12 * k)
        by = point(by, tag_h * 0.5 + 36 * k, H - tag_h * 0.5 - 36 * k)
        if L > 0:
            ox = bx - side * (L * 0.5 + 6 * k)
            oy = by
        else:
            ox, oy = ex, ey
        return tx, ty, ex, ey, ox, oy, bx, by

    def spotlight(self, t, box, rec, space):
        k = self.k
        W = self.W
        H = self.H
        default_dim = self.f.get('spotlight_dim', self.spec['spotlight_dim'])
        arrow_style = self.f.get('arrow_style', self.spec['arrow_style'])
        active = [m for m in self.marks if m['start'] <= t < m['end'] and m.get('space', 'overlay') == space]
        spots = [m for m in active if m['kind'] == 'spot']
        for m in active:
            kind = m['kind']
            r = project(m, box, rec, W, H)
            if r is None:
                continue
            panel, (x, y, w, h) = r
            a = visible(t, m['start'], m['end']) * panel[5]
            b = 1.0 - ease_out((t - m['start']) / .22)
            if kind == 'spot' and m is not spots[-1]:
                continue
            # Subtle 5px optical settle on spotlight aperture arrival (never for pixel-exact mask redaction)
            settle = (5.0 * k * b) if kind in ('spot', 'outline') else 0.0
            sw, sh = w + settle * 2, h + settle * 1.5
            radius = min(10 * k if kind != 'mask' else min(sw, sh) * .5, min(sw, sh) * m.get('round', .14) * .5)
            if kind != 'arrow':
                dim_val = m.get('dim', default_dim) if kind == 'spot' else 0.0
                border_w = (1.65 * k if kind == 'spot' else 1.85 * k) if kind != 'mask' else 0.0
                feather = 24 * k if kind == 'spot' else 12 * k
                border_col = self.cap_acc if kind == 'outline' else tuple(int(v * .65 + 250 * .35) for v in self.cap_acc)
                self.e.focusMask(
                    self.buf, W, H,
                    params(*panel[:5], x, y, sw, sh, radius, a, dim_val, border_w, *border_col, feather, kind == 'mask'),
                )
            if not m.get('arrow', kind in ('arrow', 'spot')):
                continue

            label = m.get('label', '').strip()
            L = min(.28 * W, k * max(88, 25 * (sum(weight(ch) for ch in label) + 1.25))) if label else 0
            tx, ty, ex, ey, ox, oy, bx, by = self._choose_arrow_route(x, y, sw, sh, L, b)
            arrow_col = self.white if arrow_style == 'minimal' else self.cap_acc
            half_w = (1.25 if arrow_style == 'minimal' else 1.48) * k
            wing_l = (13.5 if arrow_style == 'minimal' else 16.0) * k
            self.e.arrow(
                self.buf, W, H,
                params(tx, ty, ex, ey, ox, oy, half_w, wing_l, 0.56, a, *arrow_col, 1.15 * k),
            )
            if label:
                # Minimalist editorial micro-pill callout (inspired by CleanShot X / Linear)
                ph = 42 * k
                self.rect(bx, by + 2 * k, L + 2 * k, ph, 7 * k, (4, 6, 11), a * .32)
                self.rect(bx, by, L, ph, 7 * k, (15, 18, 26), a * .91)
                self.rect(bx, by, L, ph, 7 * k, arrow_col, a * .58, max(1.0, 1.15 * k))
                self.text(label, bx, by, L - 18 * k, 34 * k, 23 * k, self.white, a, False, 600)

    def _active_spotlight_at(self, t):
        return any(m['start'] <= t < m['end'] and m['kind'] in ('spot', 'arrow', 'outline') for m in self.marks)

    def subtitles(self, t):
        f = self.f
        mode = f.get('captions', self.spec['captions'])
        if not self.pages or mode == 'off':
            return
        hi_mode = f.get('highlight', self.spec['highlight'])
        idx_page = 0
        frame_now = round(t * 30)
        window=self.c.get('caption_window')
        if window and not window[0]<=frame_now<window[1]:return
        for p_i, start in enumerate(self.starts):
            if start <= frame_now:
                idx_page = p_i
        page = self.pages[idx_page]
        line_spans = self.line_key_spans[idx_page] if idx_page < len(self.line_key_spans) else []

        W, H, k = self.W, self.H, self.k
        fg = self.white
        ac = self.cap_acc
        widths = [sum(weight(i[0]) for i in line) for line in page]
        px = min(self.px, (W - 2 * self.margin - 58 * k) / max(.1, max(widths)))
        # Lock px to a constant integer grid per cue to eliminate per-frame GDI font-size snapping jitter
        locked_px = max(12.0, round(px))
        h = locked_px * 1.37 * len(page) + 34 * k
        w = max(widths) * locked_px + 58 * k
        y = point(f.get('caption_y', self.caption_center) * H, self.margin * .48 + h / 2, H - h / 2 - 42 * k)
        align = f.get('align', 'center')
        x = W / 2 if align == 'center' else self.margin + w / 2

        for n, line in enumerate(page):
            line_left = x - (widths[n] * locked_px if align == 'center' else w - 58 * k) * .5
            yy = y + (n - (len(page) - 1) * .5) * locked_px * 1.37

            # Precompute exact horizontal x-intervals for keyword underline / micro-pill treatments
            char_x = {}
            cursor = line_left
            for ch, a, b, index in line:
                cw = locked_px * weight(ch)
                char_x[index] = (cursor, cursor + cw)
                cursor += cw

            if hi_mode in ('underline', 'pill') and line_spans:
                for si, sj, _, ka, kb in line_spans:
                    xs = [char_x[idx] for idx in range(si, sj) if idx in char_x]
                    if not xs:
                        continue
                    x0, x1 = xs[0][0], xs[-1][1]
                    span_w = max(4 * k, x1 - x0)
                    prog = 1.0 if mode == 'still' else ease((t - ka + .05) / max(.12, min(.34, kb - ka + .08)))
                    if mode in ('reveal', 'glide') and prog <= .01:
                        continue
                    if hi_mode == 'underline':
                        bar_w = span_w * (0.28 + 0.72 * prog if mode != 'still' else 1.0)
                        bar_y = yy + locked_px * 0.56
                        bar_op = (0.35 + 0.58 * prog) if mode != 'still' else 0.88
                        self.rect(x0 + bar_w * 0.5, bar_y + 1.2 * k, bar_w, 2.2 * k, 1.1 * k, (8, 10, 16), bar_op * 0.45)
                        self.rect(x0 + bar_w * 0.5, bar_y, bar_w, 2.2 * k, 1.1 * k, ac, bar_op)
                    elif hi_mode == 'pill':
                        pill_op = (0.42 + 0.50 * prog) if mode != 'still' else 0.88
                        pw_pad = span_w + 12 * k
                        ph_pad = locked_px * 1.16
                        cx_p = (x0 + x1) * 0.5
                        self.rect(cx_p, yy + 1 * k, pw_pad, ph_pad, 7 * k, (13, 16, 24), pill_op * 0.76)
                        self.rect(cx_p, yy + 1 * k, pw_pad, ph_pad, 7 * k, ac, pill_op * 0.52, max(1.0, 1.15 * k))

            # Render crisp constant-scale glyphs with smooth optical opacity & micro-glide
            for ch, a, b, index in line:
                size = locked_px * weight(ch)
                hot = (hi_mode != 'off') and (index in self.hits)
                if mode == 'still':
                    u = 1.0
                    active = 0.0
                    opacity = 1.0
                    dy = 0.0
                elif mode == 'glide':
                    ws, we = self.word_spans.get(index, (a, b))
                    u = ease_out((t - ws + .045) / .16)
                    active = ease((t - ws + .05) / .11) * ease((we - t + .12) / .14)
                    opacity = 0.16 + 0.84 * u
                    dy = (1.0 - u) * 3.2 * k - active * 1.1 * k
                elif mode == 'reveal':
                    u = ease_out((t - a + .04) / .14)
                    active = ease((t - a + .05) / .10) * ease((b - t + .12) / .12)
                    opacity = u
                    dy = (1.0 - u) * 3.6 * k
                else:  # 'karaoke'
                    u = ease((t - a + .04) / .13)
                    active = ease((t - a + .055) / .10) * ease((b - t + .13) / .13)
                    base_dim = .58 if self.stage else .96
                    opacity = base_dim + (1.0 - base_dim) * u
                    dy = -active * 1.5 * k

                if hot and hi_mode in ('tint', 'pill'):
                    if mode == 'karaoke':
                        col = tuple(int(round(v * (1.0 - 0.85 * u) + j * (0.85 * u))) for v, j in zip(self.muted_white, ac))
                        if u > 0.65:
                            col = ac
                    else:
                        col = ac
                elif hot and hi_mode == 'underline':
                    col = fg
                else:
                    base_fg = fg if u > 0.5 or (mode == 'karaoke' and not self.stage) else self.muted_white
                    if active > 0.02 and hi_mode != 'off':
                        col = tuple(int(round(v * (1.0 - active * .35) + j * (active * .35))) for v, j in zip(base_fg, ac))
                    else:
                        col = base_fg

                self.label(
                    ch,
                    line_left + size * .5,
                    yy + dy,
                    max(size * 1.22, locked_px * .58),
                    locked_px * 1.44,
                    locked_px / k,
                    col,
                    opacity,
                    subtitle=True,
                )
                line_left += size

    def sticker(self, t):
        pop_mode = self.f.get('pop', self.spec['pop'])
        if pop_mode == 'off' or not self.pops:
            return
        # Restraint rule: yield to active UI spotlight / arrow guidance so the frame never looks cluttered
        if self._active_spotlight_at(t):
            return
        hit = next(((a, s) for a, s in self.pops if a <= t < a + 1.12), None)
        if not hit:
            return
        a, word = hit
        k, W, H = self.k, self.W, self.H
        op = visible(t, a, a + 1.12)
        enter = ease_out((t - a) / .20)
        glide_y = (1.0 - enter) * 7.5 * k

        # Attention-aware placement in open negative space
        if self.stage:
            if not self.wide and not self.tall and len(self.lines) > 1:
                return
            x = W * (.19 if self.wide else .50)
            y = H * (.684 if self.wide else .642 if self.tall else .71)
        else:
            has_top_title = bool(ftitle(self.c))
            y = H * (.36 if has_top_title else .215)
            x = W * .50
            att = self.c.get('attention') or {}
            face = att.get('face')
            if face and self.c.get('layout') == 'solo':
                fx = face['x'] + face['w'] * 0.5
                fy = face['y']
                if fy < 0.34:
                    x = W * (0.74 if fx < 0.52 else 0.26)
                    y = H * 0.24
            pip = self._pip_obstacle()
            if pip and abs(y - pip[1]) < (pip[3] * 0.5 + 48 * k):
                x = W * (0.70 if pip[0] < W * 0.5 else 0.30)

        char_units = sum(weight(ch) for ch in word)
        if pop_mode == 'minimal':
            pw = min(.46 * W, (char_units + 2.1) * 30 * k)
            ph = 48 * k
            x = point(x, self.margin + pw * .5, W - self.margin - pw * .5)
            yy = y + glide_y
            self.rect(x, yy + 2 * k, pw, ph, 7 * k, (4, 6, 12), op * .28)
            self.rect(x, yy, pw, ph, 7 * k, (15, 18, 26), op * .86)
            self.rect(x, yy, pw, ph, 7 * k, self.white, op * .16, max(1.0, 1.1 * k))
            dot_x = x - pw * 0.5 + 17 * k
            self.rect(dot_x, yy, 6 * k, 6 * k, 3 * k, self.cap_acc, op * .95)
            self.label(word, x + 7 * k, yy, pw - 32 * k, 38 * k, 28, self.white, op, False, 600, False, self.display_role)
        else:
            # High-design editorial lockup: precision hairline accent rule + crisp display typography (no bouncy scale)
            px_disp = 48 if len(word) <= 5 else 42
            w = min(.52 * W, (char_units + 1.4) * px_disp * k)
            h = (76 if self.wide or self.tall else 62) * k
            x = point(x, self.margin + w * .5, W - self.margin - w * .5)
            yy = y + glide_y
            rule_w = min(28 * k, w * 0.38) * (0.4 + 0.6 * enter)
            self.rect(x, yy - h * 0.44, rule_w, 2.2 * k, 1.1 * k, self.cap_acc, op * .92)
            self.label(word, x, yy, w, h, px_disp, self.white, op, False, 700, True, self.display_role)

    def friend(self, t):
        f = self.f
        pose = f.get('mascot', 'off')
        if pose == 'off':
            return
        W, H, k = self.W, self.H, self.k
        size = min(W * .157, H * .104) if self.stage else min(W * .135, H * .113)
        x = W - self.margin - size * .82
        y = H * (.197 if self.tall else .153)
        if self.wide and self.stage:
            x = .293 * W
            y = .209 * H
            size = H * .114
        elif not self.stage:
            y = .20 * H
        elif not self.tall:
            y = .182 * H
            size = H * .088
        arrival = spring(t / .43, 'smooth')
        size *= .86 + .14 * arrival
        tick = math.sin(4 * t)
        y += size * (.044 * tick + .16 * (1 - arrival))
        yaw = -.29 + .21 * math.sin(3 * t)
        roll = -.09 + .11 * math.sin(4.3 * t)
        blink = 1 - math.exp(-((t % 2.84 - 1.01) / .053) ** 2)
        wave = 0.
        if pose == 'nod':
            y += size * .103 * math.sin(t * 10)
            roll += .064 * math.cos(t * 10)
        if pose == 'wave':
            wave = .82 + .18 * math.sin(10 * t)
        self.e.mascot(self.buf, W, H, params(x, y, size, 1, t, yaw, roll, blink, wave, *self.acc))

    def identity(self, t):
        W, H, k = self.W, self.H, self.k
        f = self.f
        left = self.margin
        acc = self.cap_acc
        ink = self.white
        if f.get('badge', bool(f.get('brand') or f.get('step'))):
            top = H * .069
            name = f.get('brand', 'zhenxuv')
            step = f.get('step', '')
            # Refined editorial brand mark: precision vertical accent bar + clean wordmark + tabular mono step
            self.rect(left + 2 * k, top, 3.2 * k, 22 * k, 1.6 * k, acc, .95)
            self.text(name, left + 16 * k, top, 220 * k, 46 * k, 28 * k, ink, .96, True, 700, 0)
            if step:
                w = 132 * k
                x = W - left - w * .5
                if self.stage and not self.tall and not self.wide:
                    x -= W * .15
                self.text(step, x, top, w * .92, 42 * k, 23 * k, self.muted_white, .88, False, 500, 2)
            if self.stage:
                w = W - left * 2
                y = H * .935
                self.rect(.5 * W, y, w, 2.5 * k, 1.25 * k, ink, .14)
                parts = re.fullmatch(r'\s*(\d{1,3})\s*/\s*(\d{1,3})\s*', step)
                frac = sat(t / max(.001, self.d))
                if parts and 1 <= int(parts[1]) <= int(parts[2]):
                    frac = (int(parts[1]) - 1 + frac) / int(parts[2])
                z = max(3 * k, frac * w)
                self.rect(left + z / 2, y, z, 3 * k, 1.5 * k, acc, .92)
        title = f.get('title', self.c.get('title', '') if self.c['layout'] not in ('cards', 'kinetic') else '')
        kicker = f.get('kicker', '')
        if title and f.get('captions') != 'off' and flat(title) == flat(self.c.get('caption', '')):
            title = ''
        if title or kicker:
            friend = f.get('mascot', 'off') != 'off'
            w = W * .307 if self.wide and self.stage else W - left * 2 - (W * .277 if friend else 0)
            center = f.get('align', 'left' if self.stage and self.wide or friend else 'center') == 'center'
            x = left + w * .5 if center else left
            y = H * (.41 if self.wide and self.stage else (.175 if self.tall else .204) if kicker else .14)
            px = min(w / max(1, sum(weight(v) for v in title)), H * .066, 62 * k)
            if kicker:
                ky = max(.104 * H, y - px * .80 - 14 * k) if title else y
                self.label(kicker, x, ky, w, 42 * k, 26, self.muted_white, .86, not center, 500, subtitle=True, role=2 if '/' in kicker else 0)
            if title:
                self.label(title, x, y, w, px * 1.42, px / k, ink, 1, not center, 700, subtitle=True, role=self.display_role)
        self.friend(t)

    def finish(self, t, box, rec, hide_spoken=False):
        self.spotlight(t, box, rec, 'canvas')
        self.identity(t)
        self.sticker(t)
        if not hide_spoken:self.subtitles(t)


def ftitle(c):
    return c['motion']['pack'].get('title', c.get('title', ''))


def contrast(rgb):
    return (12, 16, 28) if sum(x * y for x, y in zip(rgb, (.299, .587, .114))) > 144 else (252, 252, 255)


def demo(template='linear'):
    if template not in PALETTES:
        template = 'linear'
    data = json.loads((ROOT / 'sample/Narration.json').read_text('utf8'))
    shots = []
    clock = 0
    for i, (idx, start, title, sub, key) in enumerate([
        (2, 7.5035, '字幕怎么存？', 'QUICK GUIDE  /  速成课', '单独保存'),
        (4, 13.727, '打开导出面板', '01  /  EXPORT', '导出'),
        (6, 17.963, '勾选字幕', '02  /  CAPTIONS', '字幕'),
        (7, 23.58, '选对文件格式', '03  /  FORMAT', '字幕文件'),
        (8, 25.35, '保存到本地', '04  /  SAVE', '保存'),
        (9, 26.8654, '字幕已就位', 'DONE  /  .SRT', '字幕文件'),
    ]):
        v = data[idx]
        v['end'] = min(v['end'], 29.801)
        words = [w for w in v['lex'] if w[0] >= start - .001]
        d = v['end'] - start
        f = dict(
            template=template,
            brand='zhenxuv',
            title=title,
            kicker=sub,
            step=f'{i + 1:02} / 06',
            keywords=[key],
            stage=True,
            captions='glide' if i in (0, 5) else 'karaoke',
            highlight='underline' if template == 'linear' else 'tint',
            mascot='off',
            pop='editorial' if i in (0, 5) else 'off',
        )
        motion = dict(enabled=True, pack=f, transition=.33, push=.4, lead=.28, release=.42, hold=.77, scale=1.04, origin='events', ambient=0)
        if i in (1, 2, 3, 4):
            x, y, w, h, when, desc, kind, z = [
                (.879, .067, .19, .102, 4.24, '导出', 'spot', 1.35),
                (.802, .64, .317, .113, 6.25, '打开开关', 'spot', 1.69),
                (.765, .726, .233, .083, 8.25, '检查后缀', 'outline', 1.64),
                (.802, .853, .308, .132, 10.04, '保存', 'spot', 1.38),
            ][i - 1]
            motion['points'] = [dict(t=round(when - clock, 4), x=[1336, 1303, 1160, 1280][i - 1] / 1440, y=y, click=i != 3, zoom=z)]
            f['marks'] = [dict(start=.19, end=round(d - .04, 4), x=x, y=y, w=w, h=h, kind=kind, label=desc, arrow=True)]
        if i == 5:
            f['marks'] = [dict(start=.31, end=2.55, x=.5, y=.51, w=.306, h=.135, kind='outline')]
        shots.append(dict(source='A01', start=start, end=v['end'], overlay='A02', overlay_start=clock, caption=joined(words), lex=words, timing='events', layout='cover', motion=motion))
        clock = round(clock + d, 4)
    return shots


def install(env):
    S, B, N, I, E = env.S, env.B, env.N, env.I, env.enum
    env.tool(
        'style_demo',
        'Restrained editorial tutorial demo: commercial-free Noto Sans/Serif typography, animated spoken captions, keyword underline/tint and collision-aware vector callouts.',
        dict(show=B, quality=E('preview', 'final'), ratio=env.RATIO, template=E(*PRESETS)),
    )
    patch = env.obj(dict(id=S, pack=schema(env), clear=B), ['id'])
    env.tool(
        'style',
        'Read or batch apply kinetic typography, visual guidance and brand specifications on existing timeline. ' + GUIDE + ' Brand packaging (brand, badge, mascot) is enabled only via a specified brand Skill (skill/skill_path/skill_text) or explicit brand_file. Set pack for global defaults or tracks for shot overrides. Merge by default. Optional render=preview or final. Clear removes styling. Use revision for writes.',
        dict(skill=S, skill_path=S, skill_text=S, pack=schema(env), tracks=env.array_of(patch), brand_file=S, replace=B, clear=B, dry_run=B, revision=I, ratio=env.RATIO, render=E('preview', 'final')),
    )


def run(env, tool, a):
    if tool == 'frame_style_demo':
        env.execute('frame_open', dict(name='zhenxuv · 字幕速成课', files=[str(ROOT / 'sample' / v) for v in ('Narration.wav', 'Caption-studio.mp4')], show=a.get('show', False)))
        p = env.STORE
        p.commit(demo(a.get('template', 'linear')), '完成克制动态排版与视觉引导')
        result = env.execute('frame_render', dict(quality=a.get('quality', 'preview'), ratio=a.get('ratio', '9:16')))
        if a.get('show', False):
            env.execute('frame_playback', dict(action='play', time=0))
        return result
    p = env.STORE
    if not p or not p.seq:
        raise ValueError('请先创建时间轴')
    if a.get('revision', p.version) != p.version:
        raise ValueError('工程版本已更新')
    opts = {}
    import attention, editorial_profiles as profiles
    has_skill_arg = any(k in a for k in ('skill', 'skill_path', 'skill_text'))
    skill_obj = profiles.select(a) if has_skill_arg else None
    if not skill_obj:
        sk = ((env.director.current(p) or {}).get('skill') or {}).get('id')
        if sk and sk != 'native':
            try:
                skill_obj = profiles.select(dict(skill=sk), save=False)
            except ValueError:
                skill_obj = None
    brand_skill = (skill_obj or {}).get('profile', {})
    if brand_skill.get('brand_pack'):
        opts.update(copy.deepcopy(brand_skill['brand_pack']))
    if 'brand_file' in a:
        path = env.media(a['brand_file'], {'.json'})
        if path.stat().st_size > 32768:
            raise ValueError('模板上限 32KB')
        opts.update(json.loads(path.read_text('utf-8-sig')))
        env.validate(opts, schema(env))
    allow_brand = bool('brand_file' in a or brand_skill.get('brand_pack'))
    raw_packs = [a.get('pack', {}), *(v.get('pack', {}) for v in a.get('tracks', []))]
    if has_skill_arg and not allow_brand and any(pk.get('brand') or pk.get('badge') or pk.get('mascot', 'off') != 'off' for pk in raw_packs):
        raise ValueError('所选 Skill 未声明 brand_pack，默认审美禁止启用品牌角标与吉祥物包装')
    opts.update(a.get('pack', {}))
    tracks = a.get('tracks', [])
    seq = copy.deepcopy(p.seq)
    by = {c['id']: c for c in seq}
    if len({v['id'] for v in tracks}) != len(tracks) or any(v['id'] not in by for v in tracks):
        raise ValueError('镜头编号缺失或重复')

    def apply(c, patch, clear):
        if clear:
            c.get('motion', {}).pop('pack', None)
            return
        m = c.setdefault('motion', dict(enabled=True))
        f = m['pack'] = {**({} if a.get('replace') else m.get('pack', {})), **copy.deepcopy(patch)}
        if c['overlay'] and f.get('auto_marks') and not m.get('points'):
            m.pop('points', None)
            m.update(auto=True)

    for c in seq:
        item = next((v for v in tracks if v['id'] == c['id']), None)
        if item or opts or a.get('clear'):
            apply(c, {**opts, **(item or {}).get('pack', {})}, (item or {}).get('clear', a.get('clear', False)))
    if opts or tracks or a.get('clear'):
        seq, _ = attention.solve_timeline(seq, p.pool, a.get('ratio', p.ratio), brand_skill=brand_skill, allow_brand=allow_brand)
        seq = M.resolve(env.normalize(seq, p.pool), p.pool, p.folder / 'cache')
    active_pack = next((c['motion']['pack'] for c in seq if 'pack' in c.get('motion', {})), opts)
    result = dict(
        templates=PRESETS,
        brand_spec=brand_spec(active_pack),
        tracks=[
            dict(
                id=c['id'],
                pack=c['motion']['pack'],
                events=resolved(c),
                timing=letters(c)[1],
                keywords=keywords(c['caption'], c['motion']['pack']),
            )
            for c in seq
            if 'pack' in c.get('motion', {})
        ],
    )
    if not a.get('dry_run'):
        if seq != p.seq:
            board = copy.deepcopy(env.director.current(p))
            if board:
                if board.get('review', {}).get('state') == 'pending':
                    raise ValueError('待审工程请通过 frame_decide 提交 motion.pack 变更')
                board.pop('review', None)
                p.boards[env.digest(seq)] = board
            p.commit(seq, '更新字幕与视觉包装')
        if a.get('render'):
            result.update(env.execute('frame_render', dict(quality=a['render'], ratio=a.get('ratio', p.ratio))))
    result.update(p.get())
    return result
