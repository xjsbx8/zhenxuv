"""Local word timing & warm on-demand Faster-Whisper sidecar. No implicit downloads."""
from pathlib import Path
import atexit, bisect, json, os, re, subprocess, sys, threading, time

_MODELS = {}
_WORKER_LOCK = threading.Lock()
_WORKER_PROC = None


def _get_model(model):
    os.environ['HF_HUB_OFFLINE'] = '1'
    if not re.fullmatch(r'[a-zA-Z0-9._-]+', model):
        raise ValueError('请使用本机已缓存的模型名称')
    if model in _MODELS:
        return _MODELS[model]
    from faster_whisper import WhisperModel
    cached = Path.home() / '.cache/huggingface/hub' / ('models--Systran--faster-whisper-' + model) / 'snapshots'
    options = sorted((f for f in cached.glob('*') if (f / 'model.bin').exists()), key=lambda x: x.stat().st_mtime) if cached.exists() else []
    threads = min(8, max(2, (os.cpu_count() or 4) // 2))
    w = WhisperModel(
        str(options[-1]) if options else model,
        device='cpu',
        compute_type='int8',
        cpu_threads=threads,
        local_files_only=True,
    )
    _MODELS[model] = w
    return w


def _coalesce_spans(spans, duration, pad=0.32, min_gap=1.6):
    if not spans or duration < 10.0:
        return None
    merged = []
    for a, b in spans:
        sa = max(0.0, float(a) - pad)
        sb = min(duration, float(b) + pad)
        if sb <= sa:
            continue
        if merged and sa - merged[-1][1] < min_gap:
            merged[-1][1] = max(merged[-1][1], sb)
        else:
            merged.append([sa, sb])
    kept_dur = sum(b - a for a, b in merged)
    if not merged or (duration - kept_dur) < 3.5:
        return None
    return merged


def decode(path, spans, model, language='zh', full_segments=False, story=False):
    import numpy as np
    w = _get_model(model)
    raw = subprocess.check_output(
        ['ffmpeg', '-v', 'error', '-nostdin', '-threads', '2', '-i', path, '-map', '0:a:0', '-ar', '16000', '-ac', '1', '-f', 's16le', '-'],
        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
    )
    pcm = np.frombuffer(raw, dtype='<i2').astype('float32') / 32768.0
    duration = len(pcm) / 16000.0
    lang_arg = None if language == 'auto' else language
    prompt = '以下是简体中文口播视频的逐字稿。' if lang_arg == 'zh' else None

    def recognize_raw(a, b, retry=False):
        seg, _ = w.transcribe(
            pcm[round(a * 16000):round(b * 16000)],
            language=lang_arg,
            beam_size=4 if retry else 5,
            word_timestamps=True,
            condition_on_previous_text=False,
            vad_filter=bool(full_segments and not spans and not retry),
            initial_prompt='以下是普通话对白，使用简体中文。' if retry and lang_arg=='zh' else prompt,
        )
        words_out = []
        for s in seg:
            if s.words:
                for v in s.words:
                    if v.word.strip() or full_segments:
                        words_out.append(dict(
                            text=v.word.strip(),
                            word=v.word,
                            start=round(float(v.start) + a, 3),
                            end=round(float(v.end) + a, 3),
                            probability=round(float(getattr(v, 'probability', 1.0)), 4),
                        ))
            elif full_segments and s.text.strip():
                words_out.append(dict(
                    text=s.text.strip(),
                    word=s.text,
                    start=round(float(s.start) + a, 3),
                    end=round(float(s.end) + a, 3),
                    estimated=True,
                ))
        return words_out

    def recognize_packed(a, b):
        sub_spans = [[max(a, x), min(b, y)] for x, y in (spans or []) if min(b, y) > max(a, x) + 0.04]
        packed = _coalesce_spans(sub_spans, b, pad=0.32, min_gap=1.6) if a == 0 and b == duration else None
        if not packed:
            return recognize_raw(a, b)
        # Pack active speech chunks separated by 0.24s zero-delimiters and project timestamps back to source clock
        delim = np.zeros(int(0.24 * 16000), dtype='float32')
        pieces = []
        mapping = []  # [(packed_start, packed_end, orig_start)]
        cursor = 0.0
        for sa, sb in packed:
            chunk = pcm[round(sa * 16000):round(sb * 16000)]
            clen = len(chunk) / 16000.0
            if clen <= 0.02:
                continue
            pieces.append(chunk)
            pieces.append(delim)
            mapping.append((cursor, cursor + clen, sa, sb))
            cursor += clen + 0.24
        if not pieces:
            return []
        buf = np.concatenate(pieces)
        seg, _ = w.transcribe(
            buf,
            language=lang_arg,
            beam_size=5,
            word_timestamps=True,
            condition_on_previous_text=False,
            vad_filter=False,
            initial_prompt=prompt,
        )
        p_ends = [m[1] + 0.12 for m in mapping]
        words_out = []
        for s in seg:
            for v in (s.words or []):
                if not (v.word.strip() or full_segments):
                    continue
                mid = 0.5 * (float(v.start) + float(v.end))
                idx = min(len(mapping) - 1, bisect.bisect_left(p_ends, mid))
                ps, pe, oa, ob = mapping[idx]
                ws = min(ob, max(oa, oa + (float(v.start) - ps)))
                we = min(ob, max(ws + 0.01, oa + (float(v.end) - ps)))
                words_out.append(dict(
                    text=v.word.strip(),
                    word=v.word,
                    start=round(ws, 3),
                    end=round(we, 3),
                    probability=round(float(getattr(v, 'probability', 1.0)), 4),
                ))
        return words_out

    if full_segments:
        raw_words = recognize_packed(0, duration)
        retry_info=None
        if story:
            # Short-form skits often contain long visual gags and shouting skipped by VAD.
            gap=max([b-a for a,b in zip([0]+[w['end'] for w in raw_words],[w['start'] for w in raw_words]+[duration])])
            if gap>3 or len(raw_words)<duration*.9:
                alt=recognize_raw(0,duration,True)
                def coverage(ws):
                    return len({int(w['start']*2) for w in ws if w.get('probability',1)>.25})
                if coverage(alt)>coverage(raw_words):
                    raw_words=alt
                    retry_info='full-audio'
                else:retry_info='vad'
        clean_words = [
            ({k: w[k] for k in ('start', 'end', 'word', 'probability') if k in w}
             | ({'estimated': True} if w.get('estimated') else {}))
            for w in raw_words
        ]
        return dict(words=clean_words,**({'recheck':retry_info} if story else {}))

    def slim(seq):
        return [dict(text=w['text'], start=w['start'], end=w['end']) for w in seq if w['text']]

    report = {}
    if len(spans) >= 2 and spans[0][1] - spans[0][0] < 1.8 and spans[1][0] - spans[0][1] > .55:
        pause = sum([spans[0][1], spans[1][0]]) / 2
        first, rest = slim(recognize_raw(0, pause)), slim(recognize_raw(pause, duration))
        norm = lambda seq: ''.join(c for r in seq for c in r['text'] if c.isalnum())
        a_s, b_s = norm(first), norm(rest)
        report = dict(first=a_s, next=b_s[:10], resume=round(max(0, spans[1][0] - .14), 3))
        if len(a_s) >= 2 and b_s.startswith(a_s[:min(3, len(a_s))]) and len(b_s) > len(a_s):
            return dict(words=rest, retake=report, trim=report['resume'])
    words = slim(recognize_packed(0, duration))
    if report:
        prefix = norm([r for r in words if r['start'] < spans[0][1]])
        crosses = any(r['start'] <= spans[0][1] and r['end'] >= spans[1][0] for r in words)
        from difflib import SequenceMatcher
        full = norm(words)
        agreement = SequenceMatcher(None, full[:14], b_s[:14]).ratio()
        if crosses and len(prefix) >= 2 and b_s.startswith(prefix[:2]) and agreement >= .64 and len(b_s) > len(prefix):
            report.update(first=prefix, method='context_prefix_and_pause')
            return dict(words=rest, retake=report, trim=report['resume'])
    return dict(words=words, retake_candidate=report, trim=0)


def _worker_loop():
    sys.stdin.reconfigure(encoding='utf8')
    sys.stdout.reconfigure(encoding='utf8')
    last_active = [time.monotonic()]

    def watchdog():
        while True:
            time.sleep(15)
            if time.monotonic() - last_active[0] > 180.0:
                os._exit(0)

    threading.Thread(target=watchdog, daemon=True).start()
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        last_active[0] = time.monotonic()
        try:
            req = json.loads(line)
            if req.get('cmd') == 'ping':
                resp = dict(ok=True)
            else:
                resp = dict(ok=True, data=decode(
                    req['path'], req.get('spans', []), req.get('model', 'small'),
                    req.get('language', 'zh'), bool(req.get('full_segments', False)), bool(req.get('story',False)),
                ))
        except Exception as exc:
            resp = dict(ok=False, error=str(exc)[:600])
        last_active[0] = time.monotonic()
        sys.stdout.write(json.dumps(resp, ensure_ascii=False) + '\n')
        sys.stdout.flush()


def shutdown_worker():
    global _WORKER_PROC
    with _WORKER_LOCK:
        proc = _WORKER_PROC
        _WORKER_PROC = None
        if proc is not None:
            try:
                if proc.stdin:
                    proc.stdin.close()
                proc.terminate()
                proc.wait(timeout=3)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass


atexit.register(shutdown_worker)


def request_decode(ai_python, cfg):
    """Execute ASR via warm persistent sidecar worker when FRAME_ACCEL=1, with cold-process fallback."""
    global _WORKER_PROC
    if os.getenv('FRAME_ACCEL', '1') == '0':
        return None
    script = Path(__file__).resolve()
    with _WORKER_LOCK:
        if _WORKER_PROC is None or _WORKER_PROC.poll() is not None:
            _WORKER_PROC = subprocess.Popen(
                [str(ai_python), '-B', '-u', str(script), '--worker'],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding='utf8',
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
            )
        proc = _WORKER_PROC
        try:
            proc.stdin.write(json.dumps(cfg, ensure_ascii=False) + '\n')
            proc.stdin.flush()
            raw_line = proc.stdout.readline()
            if not raw_line:
                raise RuntimeError('ASR worker closed')
            reply = json.loads(raw_line)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
            _WORKER_PROC = None
            return None
    if not reply.get('ok'):
        raise ValueError(reply.get('error') or '本机语音识别失败')
    return reply['data']


if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == '--worker':
        _worker_loop()
    else:
        payload = json.loads(Path(sys.argv[1]).read_text('utf8'))
        result = decode(**payload)
        Path(sys.argv[2]).write_text(json.dumps(result, ensure_ascii=False), 'utf8')
