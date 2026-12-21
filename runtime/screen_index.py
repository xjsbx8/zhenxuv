"""Offline, timestamped OCR and local visual changes with perceptual frame deduplication & cross-project caching."""
import json, math, os, re, shutil, tempfile, unicodedata, uuid
from pathlib import Path
import accelerate, media_color


def norm(s):
    return ''.join(c for c in unicodedata.normalize('NFKC', s).casefold() if c.isalnum())


def video(p, ref):
    m = p.pool.get(ref)
    if not m or not m['w']:
        raise ValueError('请指定视频素材 ID')
    return m


def _perceptual_same(buf_a, buf_b, w=160, h=90):
    """Return True only when every 8x6 cell across the 160x90 grayscale frame stays within H.264 noise floor."""
    total_diff = 0
    stride = w
    # 20 x 15 grid of 8x6 cells; any single digit/glyph/button change triggers >14 cell mean diff or >26 peak pixel diff
    for cy in range(0, h - 5, 6):
        for cx in range(0, w - 7, 8):
            # Ignore extreme bottom-right system clock cell (cx>=144, cy>=84)
            if cx >= 144 and cy >= 84:
                continue
            cell_sum = 0
            cell_peak = 0
            for dy in range(6):
                row_off = (cy + dy) * stride + cx
                for dx in range(8):
                    d = abs(buf_a[row_off + dx] - buf_b[row_off + dx])
                    cell_sum += d
                    if d > cell_peak:
                        cell_peak = d
            if cell_peak > 22 or cell_sum > 48 * 3.6:  # cell mean > 3.6 or sharp glyph edge > 22
                return False
            total_diff += cell_sum
    return (total_diff / max(1, w * h)) <= 1.15


def scan(p, ref, a):
    import live_media as lm
    m = video(p, ref)
    src = media_color.preview_file(m, p.folder)
    start = lm.number(a.get('start', 0), 0, m['duration'] - .04)
    end = lm.number(a.get('end', m['duration']), start + .04, m['duration'])
    step = round(lm.number(a.get('interval', .5), .1, 3) * 30)
    first = math.floor(start * 30)
    last = min(math.ceil(end * 30), m['proxy']['frames'])
    if last <= first:
        raise ValueError('选区没有画面')
    if (last - first) > step * 720:
        raise ValueError('单次最多取 720 帧，请分段指定 start 和 end 或增大 interval')
    cache = p.folder / 'Screen'
    cache.mkdir(exist_ok=True)
    cache_name = 'ocr-' + lm.digest(['index-2', m['media_key'], first, last, step]) + '.json'
    path = cache / cache_name
    if path.exists() and not a.get('refresh'):
        return json.loads(path.read_text('utf8'))
    if accelerate.enabled() and not a.get('refresh'):
        for shared_cand in media_color.sibling_caches(p.folder, cache_name):
            try:
                cached_data = json.loads(shared_cand.read_text('utf8'))
                if isinstance(cached_data.get('hits'), list) and cached_data.get('frames', 0) >= 1:
                    media_color.write(path, cached_data)
                    return cached_data
            except (OSError, ValueError, TypeError):
                continue

    import host
    helper = host.ocr_helper()
    args = [*lm.RESTRICT, '-threads', 2, '-ss', first / 30, '-i', src, '-an', '-t', (last - first) / 30]
    times = list(range(first, last, step))
    if times[-1] != last - 1:
        times.append(last - 1)
    sel_expr = f"not(mod(n,{step}))+eq(n,{last - first - 1})"

    with tempfile.TemporaryDirectory(dir=cache) as td:
        td_path = Path(td)
        use_fast_gate = accelerate.enabled() and len(times) >= 4
        if use_fast_gate:
            # Fast 160x90 grayscale pre-scan in memory avoids encoding & writing redundant static JPEGs to disk
            tw, th = 160, 90
            fbytes = tw * th
            raw_gray = lm.ff(
                *args, '-vf', f"select='{sel_expr}',scale={tw}:{th}:flags=area",
                '-fps_mode', 'vfr', '-pix_fmt', 'gray', '-f', 'rawvideo', 'pipe:1',
            )
            actual = len(raw_gray) // fbytes
            if actual < 1:
                raise ValueError('录屏选区取帧失败')
            thumbs = [raw_gray[k * fbytes:(k + 1) * fbytes] for k in range(actual)]
            aliases = {}
            keep_indices = []  # 0-based index into sampled times[]
            anchors = []       # [(sample_idx_1based, thumb_bytes)]
            for idx0, tb in enumerate(thumbs):
                idx1 = idx0 + 1
                matched_anchor = None
                # Compare against most recent anchor and up to 2 prior anchors (catches A->B->A tab toggles!)
                for anc_idx1, anc_tb in reversed(anchors[-3:]):
                    if _perceptual_same(tb, anc_tb, tw, th):
                        matched_anchor = anc_idx1
                        break
                if matched_anchor is not None:
                    aliases[matched_anchor].append(idx1)
                else:
                    aliases[idx1] = [idx1]
                    keep_indices.append(idx0)
                    anchors.append((idx1, tb))

            # Extract full-res JPEGs ONLY for unique perceptual states
            rel_frames = [times[k] - first for k in keep_indices if k < len(times)]
            uniq_expr = '+'.join(f'eq(n,{rf})' for rf in rel_frames)
            vf_jpg = f"select='{uniq_expr}',scale=1440:1080:force_original_aspect_ratio=decrease:flags=lanczos"
            lm.ff(*args, '-vf', vf_jpg, '-fps_mode', 'vfr', '-q:v', 2, td_path / 'u_%06d.jpg')
            extracted = sorted(td_path.glob('u_*.jpg'))
            if len(extracted) != len(keep_indices):
                # Fallback to full JPEG extraction if VFR rounding differed
                for f_old in extracted:
                    f_old.unlink(missing_ok=True)
                use_fast_gate = False
            else:
                for f_jpg, idx0 in zip(extracted, keep_indices):
                    f_jpg.rename(td_path / f'{idx0 + 1:06d}.jpg')

        if not use_fast_gate:
            vf = f"select='{sel_expr}',scale=1440:1080:force_original_aspect_ratio=decrease:flags=lanczos"
            lm.ff(*args, '-vf', vf, '-fps_mode', 'vfr', '-q:v', 2, td_path / '%06d.jpg')
            actual = len(list(td_path.glob('*.jpg')))
            if actual < 1:
                raise ValueError('录屏选区取帧失败')
            unique = {}
            aliases = {}
            for f in sorted(td_path.glob('*.jpg')):
                key = media_color.sha256(f)
                idx = int(f.stem)
                aliases.setdefault(unique.setdefault(key, idx), []).append(idx)
                if idx != unique[key]:
                    f.rename(f.with_suffix('.duplicate'))

        try:
            lines = lm.cmd([helper], cwd=td_path, timeout=1200).decode('utf-8-sig').splitlines()
        except (ValueError, OSError) as exc:
            raise ValueError('本机 Windows OCR 不可用，请检查语言包或直接指定打码区域。' + str(exc)[:180]) from exc
        hits = []
        for line in lines:
            r = json.loads(line)
            i = r['i'] - 1
            if not 0 <= i < len(times):
                continue
            box = {k: round(min(1., max(0., r[k])), 5) for k in 'xywh'}
            if box['w'] * box['h'] > 0:
                for j in aliases.get(i + 1, (i + 1,)):
                    if j <= len(times):
                        hits.append(dict(text=r['text'][:300], time=round(times[j - 1] / 30, 4), **box))
        hits.sort(key=lambda r: r['time'])

    data = dict(start=first / 30, end=last / 30, interval=step / 30, frames=actual, hits=hits)
    media_color.write(path, data)
    sc = media_color.shared_cache_dir()
    if sc is not None and accelerate.enabled():
        try:
            if not (sc / cache_name).exists():
                media_color.write(sc / cache_name, data)
        except OSError:
            pass
    return data


def fast_asset_ocr(p, ref, interval=1.5, refresh=False):
    """Unified multi-core Windows OCR path for frame_ocr, sharing SharedCache with screen_index."""
    import live_media as lm
    m = video(p, ref)
    dur = m['duration']
    step_sec = max(.4, min(3.0, float(interval)))
    fast_key = 'fast-ocr-' + lm.digest(['fast-ocr-1', m['media_key'], round(step_sec * 30)]) + '.json'
    if accelerate.enabled() and not refresh:
        for cand in media_color.sibling_caches(p.folder, fast_key):
            try:
                doc = json.loads(cand.read_text('utf8'))
                if doc.get('format') == 'frame.analysis/1' and isinstance(doc.get('screens'), list):
                    return doc
            except (OSError, ValueError, TypeError):
                continue
    chunk_span = max(30.0, min(360.0, step_sec * 600))
    seen = set()
    hits = []
    pos = 0.0
    while dur - pos >= 0.05:
        seg_end = min(dur, pos + chunk_span)
        res = scan(p, ref, dict(start=pos, end=seg_end, interval=step_sec, refresh=refresh))
        for h in res['hits']:
            cx = round(min(1.0, max(0.0, h['x'] + h['w'] * 0.5)), 4)
            cy = round(min(1.0, max(0.0, h['y'] + h['h'] * 0.5)), 4)
            dedup_key = (h['text'], round(cx, 1), round(cy, 1))
            if dedup_key not in seen:
                seen.add(dedup_key)
                hits.append(dict(text=h['text'][:90], time=round(h['time'], 3), x=cx, y=cy))
                if len(hits) >= 1500:
                    break
        if len(hits) >= 1500:
            break
        pos = seg_end
    doc = dict(
        format='frame.analysis/1',
        source=dict(name=m['name'], bytes=m['size']),
        segments=[],
        screens=[dict(name=m['name'], bytes=m['size'], hits=hits[:1500])],
    )
    if accelerate.enabled():
        try:
            media_color.write(p.folder / 'cache' / fast_key, doc)
            sc = media_color.shared_cache_dir()
            if sc is not None and not (sc / fast_key).exists():
                media_color.write(sc / fast_key, doc)
        except OSError:
            pass
    return doc


def proposal(p, kind, data):
    import live_media as lm
    folder = p.folder / 'Screen'
    folder.mkdir(exist_ok=True)
    item = dict(project=p.key, revision=p.version, timeline=lm.digest(p.seq), kind=kind, **data)
    token = lm.digest(item)
    media_color.write(folder / (token + '.json'), item)
    return dict(revision=p.version, committed=False, token=token, **data)


def load(p, a, kind):
    import live_media as lm
    token = a.get('token', '')
    if not re.fullmatch('[0-9a-f]{20}', token):
        raise ValueError('请先分析并传入 token')
    path = p.folder / 'Screen' / (token + '.json')
    if not path.is_file():
        raise ValueError('未找到当前工程方案')
    v = json.loads(path.read_text('utf8'))
    if (v['kind'] != kind or lm.digest(v) != token or v['project'] != p.key or v['revision'] != p.version
            or v['timeline'] != lm.digest(p.seq) or v['media_key'] != video(p, v['source'])['media_key']):
        raise ValueError('方案已过期，请重新分析')
    return v


def require_edit(env, p, a):
    if a.get('revision') != p.version:
        raise ValueError('请核对当前工程版本 revision')
    if ((env.director.current(p) or {}).get('review') or {}).get('state') == 'pending':
        raise ValueError('当前母版待审，请先以 preview 重提分镜再修改')


def images(p, ref, times):
    import director
    return [director.frame(p, (ref, t))[0] for t in times]
