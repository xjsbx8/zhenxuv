"""Optional supplied backing track with mood dynamics and M07 beat-breathing synchronization."""
from pathlib import Path
from array import array
import json, math, os, tempfile
import media_color

LEVELS = {'calm': -7, 'neutral': -5, 'tense': -9, 'lift': -2}
REV = 'music07-1'


def validate(pool, ref):
    m = pool.get(ref)
    if not m or m['w'] or not m['audio']:
        raise ValueError('配乐需要单独导入的音频素材编号')
    return m


def configure(seq, board, pool, ref, b, beat_sync=True):
    m = validate(pool, ref)
    if ref not in b['assets'] or any(c['source'] == ref for c in seq):
        raise ValueError('请选择独立于口播的配乐')
    for c, row in zip(seq, board['shots']):
        mood = row.get('direction', {}).get('mood', 'neutral')
        c['music'] = dict(source=ref, media_key=m['media_key'], mood=mood, beat_sync=bool(beat_sync))
    board['music'] = dict(source=ref, ducking=True, beat_sync=bool(beat_sync), moods=[c['music']['mood'] for c in seq])


def enabled(seq):
    return any(c.get('music') for c in seq)


def _speech_quiet_mask(stem_path, lm):
    """Return 50 Hz boolean mask (20 ms frames) indicating silent speech pauses (< -42 dBFS)."""
    raw = lm.ff('-i', Path(stem_path).resolve(), '-vn', '-ac', 1, '-ar', 4000, '-f', 'f32le', 'pipe:1')
    pcm = array('f', raw[: (len(raw) // 4) * 4])
    hop = 80  # 20 ms @ 4000 Hz
    quiet = []
    for idx in range(0, len(pcm) - hop + 1, hop):
        chunk = pcm[idx:idx + hop]
        rms = math.sqrt(sum(v * v for v in chunk) / hop)
        quiet.append(rms < 0.008)
    return quiet


def mix(pool, seq, folder, stem, speech, target):
    import live_media as lm, sound_design
    refs = {c['music']['source'] for c in seq if c.get('music')}
    if len(refs) != 1:
        raise ValueError('当前版本支持一条配乐')
    ref = next(iter(refs))
    m = validate(pool, ref)
    src = lm.verified(m)
    if (media_color.sha256(src) != m['sha256'] or any(
        c['source'] == ref or c.get('music', {}).get('media_key', m['media_key']) != m['media_key']
        for c in seq
    )):
        raise ValueError('配乐素材已变更或与主轨相同，请重新选择')

    want_beats = any(c.get('music', {}).get('beat_sync') for c in seq)
    rows = [(a, b, c.get('music', {}).get('mood')) for c, (a, b) in zip(seq, lm.frames_at(seq))]
    sig = lm.digest([REV, speech['sha256'], target, m['media_key'], rows, want_beats])
    root = folder / 'Voice'
    root.mkdir(exist_ok=True)
    bed = root / (sig + '-music.wav')
    out = root / (sig + '-mix.wav')
    report = root / (sig + '-mix.json')
    try:
        meta = json.loads(report.read_text('utf8'))
        if meta['mix_sha'] == media_color.sha256(out) and meta['bed_sha'] == media_color.sha256(bed):
            return out, dict(speech, sha256=meta['mix_sha'], music=meta, wav=str(out))
    except (KeyError, OSError, ValueError, TypeError):
        pass

    samples = speech['samples']
    dur = samples / 48000
    available = min(m['duration'], dur)
    beats_info = sound_design.detect_beats(pool, ref, folder, duration=max(2.0, available))

    with tempfile.TemporaryDirectory(dir=root) as td:
        td = Path(td)
        level, _ = lm.measure([*lm.RESTRICT, '-t', available, '-i', src], -16)
        if level['lufs'] is None:
            raise ValueError('配乐太短或静音，无法测量响度')
        base = min(12, -22 - level['lufs'], -2 - level['peak'])

        # Build 30 Hz timeline mood curve in dB, then overlay subtle beat-breathing pulses in speech pauses
        total_frames = max(1, rows[-1][1] if rows else int(round(dur * 30)))
        frame_db = [base + LEVELS.get(rows[0][2], -80)] * total_frames
        prior = None
        for a, b, mood in rows:
            db = base + LEVELS.get(mood, -80)
            prior = db if prior is None else prior
            count = min(10, max(1, b - a))
            for idx in range(a, min(total_frames, b)):
                step = idx - a
                if prior != db and step < count:
                    frame_db[idx] = prior + (db - prior) * (step + 1) / count
                else:
                    frame_db[idx] = db
            prior = db

        pulsed_beats = []
        if want_beats and beats_info.get('beats'):
            quiet_50 = _speech_quiet_mask(stem, lm)
            accent_set = set(beats_info.get('accents', []))
            for bt in beats_info['beats']:
                if bt >= available - 0.15:
                    continue
                q_idx = int(round(bt * 50))
                # Require >= 400ms quiet window around the beat (-6..+14 x 20ms) so speech is never crowded
                lo_q = max(0, q_idx - 6)
                hi_q = min(len(quiet_50), q_idx + 14)
                if hi_q - lo_q >= 16 and all(quiet_50[lo_q:hi_q]):
                    lift = 1.8 if bt in accent_set else 1.15
                    center_f = bt * 30.0
                    for f_idx in range(max(0, int(center_f - 4)), min(total_frames, int(center_f + 6))):
                        u = (f_idx - center_f) / 5.0
                        if abs(u) < 1.0:
                            frame_db[f_idx] += lift * 0.5 * (1.0 + math.cos(math.pi * u))
                    pulsed_beats.append(bt)

        commands = []
        first_db = frame_db[0]
        last_sent = first_db
        for f_idx in range(1, total_frames):
            if abs(frame_db[f_idx] - last_sent) >= 0.08:
                commands.append(f'{f_idx / 30:.6f} volume@bed volume {10 ** (frame_db[f_idx] / 20):.8f};')
                last_sent = frame_db[f_idx]

        (td / 'gain.txt').write_text('\n'.join(commands), 'ascii')
        first = 10 ** (first_db / 20)
        fade = min(.55, available / 3)
        gain = ('asendcmd=f=gain.txt,' if commands else '') + f'volume@bed={first}'
        filters = (
            f'[0:a:0]aresample=48000,aformat=channel_layouts=stereo,asetpts=N/SR/TB,apad,atrim=end_sample={samples},'
            f'asetnsamples=n=480:p=0,{gain},afade=t=in:d={min(.18, fade)},afade=t=out:st={max(0.0, available - fade)}:d={fade}[bed];'
            '[bed][1:a:0]sidechaincompress=threshold=0.028:ratio=5:attack=12:release=320:link=maximum,'
            f'apad,atrim=end_sample={samples}[music]'
        )
        lm.ff(*lm.RESTRICT, '-t', available, '-i', src, '-i', stem.resolve(), '-filter_complex', filters, '-map', '[music]',
              '-c:a', 'pcm_s24le', '-rf64', 'auto', 'bed.wav', cwd=td)
        lm.ff('-i', stem.resolve(), '-i', 'bed.wav', '-filter_complex', 'amix=inputs=2:duration=first:normalize=0',
              '-c:a', 'pcm_f32le', '-rf64', 'auto', 'sum.wav', cwd=td)
        met, _ = lm.measure(['-i', 'sum.wav'], -16, td)
        change = 0 if target is None or met['lufs'] is None else min(5, target - met['lufs'])
        if met['peak'] is not None:
            change = min(change, -1.8 - met['peak'])
        lm.ff('-i', 'sum.wav', '-af', f'volume={change}dB', '-c:a', 'pcm_s24le', '-rf64', 'auto', 'mix.wav', cwd=td)
        os.replace(td / 'mix.wav', out)
        os.replace(td / 'bed.wav', bed)
        meta = dict(
            source=ref,
            ducking=True,
            beat_sync=want_beats,
            bpm=beats_info.get('bpm', 0.0),
            beat_count=beats_info.get('beat_count', 0),
            pulsed_beats=pulsed_beats[:32],
            mix_sha=media_color.sha256(out),
            bed_sha=media_color.sha256(bed),
            gain=10 ** (change / 20),
            seconds=round(available, 3),
            moods=[v[2] for v in rows],
            bed=bed.name,
        )
        media_color.write(report, meta)
    return out, dict(speech, sha256=meta['mix_sha'], music=meta, wav=str(out))
