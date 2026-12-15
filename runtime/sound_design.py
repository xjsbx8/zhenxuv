"""zhenxuv M07 • Restrained Studio Sound Design (Click & Transition Micro-SFX) and Music Beat Synchronization.

All sound cues are synthesized deterministically at 48 kHz stereo with zero external audio dependencies,
strictly throttled for editorial restraint, and dynamically ducked under active speech.
"""
from __future__ import annotations
import copy, json, math, os, random, tempfile
from array import array
from pathlib import Path
import media_color

REV = 'sound-m07.0'
RATE = 48000
CLICK_MODES = ('tactile', 'soft', 'off')
TRANSITION_MODES = ('subtle', 'air', 'off')
BEAT_MODES = ('auto', 'visual', 'cuts', 'off')

GUIDE = (
    "Restrained Studio Sound Design & Beat Sync (M07): Use frame_sound to analyze backing music beats, preview/apply "
    "tactile UI click feedback (click_sfx='tactile'|'soft'|'off'), airy transition accents (transition_sfx='subtle'|'air'|'off'), "
    "and music rhythm synchronization (beat_sync='auto'|'visual'|'cuts'|'off' with music asset ID). "
    "Restraint principles: clicks trigger only on confirmed cursor/UI actions (>=0.28s cooldown, max 3/shot, ~-23 dBFS); "
    "transitions trigger only on spatial handoffs or structural layout shifts, never on talking-head jump cuts (>=2.2s cooldown, ~-27 dBFS, ducked under voice); "
    "beat sync snaps non-speech/pause-safe cut boundaries and visual entrances to detected beats without ever clipping spoken words."
)


def schema(env):
    E, N, B = env.enum, env.N, env.B
    return env.obj(dict(
        click_sfx=E(*CLICK_MODES),
        transition_sfx=E(*TRANSITION_MODES),
        gain_db=N,
        mark_clicks=B,
    ))


def clean_sfx(cfg):
    import live_media as lm
    if not isinstance(cfg, dict):
        raise ValueError('音效配置须为对象')
    allowed = {'click_sfx', 'transition_sfx', 'gain_db', 'mark_clicks'}
    if set(cfg) - allowed:
        raise ValueError('不支持的音效字段')
    out = {}
    if 'click_sfx' in cfg:
        if cfg['click_sfx'] not in CLICK_MODES:
            raise ValueError('无效点击音效预设')
        out['click_sfx'] = cfg['click_sfx']
    if 'transition_sfx' in cfg:
        if cfg['transition_sfx'] not in TRANSITION_MODES:
            raise ValueError('无效转场音效预设')
        out['transition_sfx'] = cfg['transition_sfx']
    if 'gain_db' in cfg:
        out['gain_db'] = round(lm.number(cfg['gain_db'], -18.0, 6.0), 3)
    if 'mark_clicks' in cfg:
        if not isinstance(cfg['mark_clicks'], bool):
            raise ValueError('mark_clicks 须为布尔值')
        out['mark_clicks'] = cfg['mark_clicks']
    return out


def enabled(seq):
    for c in seq:
        sfx = c.get('sfx') or {}
        if sfx.get('click_sfx', 'off') != 'off' or sfx.get('transition_sfx', 'off') != 'off':
            return True
    return False


# ---------------------------------------------------------------------------
# 1. Deterministic 48 kHz Studio Micro-SFX Synthesis (Click & Transition)
# ---------------------------------------------------------------------------

def _pan_gains(pan):
    """Constant-power micro-panning in [-1, 1]; callers clamp to [-0.15, 0.15] for headphone comfort."""
    angle = (max(-1.0, min(1.0, pan)) + 1.0) * (math.pi * 0.25)
    return math.cos(angle) * 1.41421356 * 0.70710678, math.sin(angle) * 1.41421356 * 0.70710678


def synth_click(preset='tactile', gain_db=0.0, pan=0.0):
    """Synthesize a clean, damped studio UI micro-click in 48 kHz interleaved stereo float32."""
    if preset == 'off':
        return array('f')
    soft = (preset == 'soft')
    dur = 0.016 if soft else 0.024
    n = int(round(dur * RATE))
    peak = (0.048 if soft else 0.068) * (10.0 ** (gain_db / 20.0))
    gl, gr = _pan_gains(max(-0.14, min(0.14, pan)))

    mono = [0.0] * n
    phase1 = 0.0
    phase2 = 0.0
    for i in range(n):
        t = i / RATE
        # Smooth 0.35ms micro-attack eliminates digital Nyquist step aliasing
        att = 0.5 - 0.5 * math.cos(math.pi * min(1.0, t / 0.00035))
        if soft:
            freq = 740.0 + 580.0 * math.exp(-t / 0.0018)
            phase1 += 2.0 * math.pi * freq / RATE
            val = att * math.exp(-t / 0.0021) * math.sin(phase1)
        else:
            # Primary tactile contact chirp + subtle crisp upper harmonic
            freq1 = 940.0 + 980.0 * math.exp(-t / 0.0014)
            phase1 += 2.0 * math.pi * freq1 / RATE
            contact = att * math.exp(-t / 0.00185) * (
                math.sin(phase1) + 0.26 * math.exp(-t / 0.0009) * math.sin(phase1 * 2.15)
            )
            # Micro-release haptic body at 10.5ms (-11.5 dB relative)
            rel = 0.0
            if t >= 0.0105:
                tr = t - 0.0105
                ratt = 0.5 - 0.5 * math.cos(math.pi * min(1.0, tr / 0.0004))
                phase2 += 2.0 * math.pi * (680.0 + 180.0 * math.exp(-tr / 0.0015)) / RATE
                rel = 0.26 * ratt * math.exp(-tr / 0.0023) * math.sin(phase2)
            val = contact + rel
        mono[i] = val

    # 1-pole high-pass at 140 Hz + exact tail fade-out for zero DC offset
    hp_a = math.exp(-2.0 * math.pi * 140.0 / RATE)
    prev_x = 0.0
    prev_y = 0.0
    for i in range(n):
        y = hp_a * (prev_y + mono[i] - prev_x)
        prev_x = mono[i]
        prev_y = y
        tail = min(1.0, (n - 1 - i) / max(1.0, 0.002 * RATE))
        mono[i] = y * tail

    max_abs = max((abs(v) for v in mono), default=1.0) or 1.0
    scale = peak / max_abs
    out = array('f', [0.0] * (n * 2))
    for i, v in enumerate(mono):
        s = v * scale
        out[2 * i] = s * gl
        out[2 * i + 1] = s * gr
    return out


def synth_transition(preset='subtle', direction='enter', gain_db=0.0, seed=707):
    """Synthesize a whisper-quiet, silky studio air transition via stereo Chamberlin SVF bandpass."""
    if preset == 'off':
        return array('f')
    air = (preset == 'air')
    dur = 0.215 if air else 0.175
    n = int(round(dur * RATE))
    peak = (0.048 if air else 0.042) * (10.0 ** (gain_db / 20.0))
    rng = random.Random(seed)

    # State-variable filter states for Left and Right channels (subtle ±3.5% cutoff decorrelation)
    lp_l = bp_l = lp_r = bp_r = 0.0
    q_damp = 1.0 / (1.35 if air else 1.55)
    tone_phase = 0.0
    out_l = [0.0] * n
    out_r = [0.0] * n

    for i in range(n):
        u = i / max(1, n - 1)
        # Asymmetric raised-cosine envelope peaking at u = 0.38
        if u < 0.38:
            env = 0.5 - 0.5 * math.cos(math.pi * (u / 0.38))
        else:
            env = 0.5 + 0.5 * math.cos(math.pi * ((u - 0.38) / 0.62))
        env = env ** 1.15

        if direction == 'return':
            fc = 780.0 - 410.0 * (u ** 0.85)
            ft = 185.0 - 38.0 * u
        else:
            arch = math.sin(math.pi * (u ** 0.82))
            fc = 340.0 + (620.0 if air else 520.0) * arch
            ft = 148.0 + 44.0 * arch

        # Deterministic decorrelated Gaussian-like noise (Irwin-Hall 3-uniform sum)
        w_l = (rng.random() + rng.random() + rng.random() - 1.5)
        w_r = (rng.random() + rng.random() + rng.random() - 1.5)
        f_l = min(0.45, 2.0 * math.sin(math.pi * (fc * 0.968) / RATE))
        f_r = min(0.45, 2.0 * math.sin(math.pi * (fc * 1.032) / RATE))

        lp_l += f_l * bp_l
        hp_l = w_l - lp_l - q_damp * bp_l
        bp_l += f_l * hp_l

        lp_r += f_r * bp_r
        hp_r = w_r - lp_r - q_damp * bp_r
        bp_r += f_r * hp_r

        tone_phase += 2.0 * math.pi * ft / RATE
        warm = 0.14 * math.sin(tone_phase)
        out_l[i] = env * (bp_l + warm)
        out_r[i] = env * (bp_r + warm)

    max_abs = max(max(abs(v) for v in out_l), max(abs(v) for v in out_r), 1e-6)
    scale = peak / max_abs
    out = array('f', [0.0] * (n * 2))
    for i in range(n):
        out[2 * i] = out_l[i] * scale
        out[2 * i + 1] = out_r[i] * scale
    return out


# ---------------------------------------------------------------------------
# 2. Music Beat & Onset Detection + Speech-Safe Rhythm Linkage
# ---------------------------------------------------------------------------

def detect_beats(pool, ref, folder, duration=None):
    """Deterministic multi-band onset flux & dynamic-programming beat grid analyzer."""
    import live_media as lm, soundtrack
    m = soundtrack.validate(pool, ref)
    src = lm.verified(m)
    limit = round(min(m['duration'], duration if duration else m['duration'], 600.0), 3)
    if limit < 0.8:
        return dict(source=ref, bpm=0.0, confidence=0.0, beats=[], accents=[], duration=limit)

    root = folder / 'Voice'
    root.mkdir(exist_ok=True)
    sig = lm.digest([REV, 'beats', m['media_key'], limit])
    cache_file = root / f'beats-{sig}.json'
    if cache_file.is_file():
        try:
            return json.loads(cache_file.read_text('utf8'))
        except (OSError, ValueError):
            pass

    sr = 24000
    hop = 240  # 10.0 ms hop (100 Hz novelty rate)
    raw = lm.ff(*lm.RESTRICT, '-t', limit, '-i', src, '-vn', '-ac', 1, '-ar', sr, '-f', 'f32le', 'pipe:1')
    pcm = array('f', raw[: (len(raw) // 4) * 4])
    n_frames = len(pcm) // hop
    if n_frames < 40:
        return dict(source=ref, bpm=0.0, confidence=0.0, beats=[], accents=[], duration=limit)

    # Multi-band split: 1-pole low-pass at ~175 Hz separates kick/bass pulse from mid/high transients
    alpha_lp = 1.0 - math.exp(-2.0 * math.pi * 175.0 / sr)
    lp_state = 0.0
    e_low = [0.0] * n_frames
    e_hi = [0.0] * n_frames
    for f_i in range(n_frames):
        base = f_i * hop
        sl = 0.0
        sh = 0.0
        for j in range(hop):
            x = pcm[base + j]
            lp_state += alpha_lp * (x - lp_state)
            hi = x - lp_state
            sl += lp_state * lp_state
            sh += hi * hi
        e_low[f_i] = math.log1p(1200.0 * sl / hop)
        e_hi[f_i] = math.log1p(1200.0 * sh / hop)

    # Half-wave rectified spectral-band onset flux
    novelty = [0.0] * n_frames
    for i in range(1, n_frames):
        dl = max(0.0, e_low[i] - e_low[i - 1])
        dh = max(0.0, e_hi[i] - e_hi[i - 1])
        novelty[i] = 1.35 * dl + 1.0 * dh

    # 3-tap Gaussian smoothing + local 0.8s adaptive mean subtraction
    sm = [0.0] * n_frames
    for i in range(n_frames):
        a = novelty[max(0, i - 1)]
        b = novelty[i]
        c_v = novelty[min(n_frames - 1, i + 1)]
        sm[i] = 0.25 * a + 0.50 * b + 0.25 * c_v
    win = 40
    onset = [0.0] * n_frames
    running = sum(sm[:min(n_frames, win)])
    for i in range(n_frames):
        lo = max(0, i - win)
        hi = min(n_frames, i + win + 1)
        local_mean = sum(sm[lo:hi]) / max(1, hi - lo)
        onset[i] = max(0.0, sm[i] - local_mean * 0.85)

    max_on = max(onset) or 1.0
    onset = [v / max_on for v in onset]

    # Tempo estimation via perceptual-prior weighted autocorrelation over 68..168 BPM (lags 36..88 frames)
    best_lag = 50  # 120 BPM fallback
    best_ac = -1.0
    ac_scores = {}
    for lag in range(36, min(89, n_frames // 2)):
        s = 0.0
        cnt = n_frames - lag
        for i in range(cnt):
            s += onset[i] * onset[i + lag]
        raw_ac = s / max(1, cnt)
        bpm_cand = 6000.0 / lag
        # Gentle log-Gaussian prior favoring natural 90..135 BPM editorial pulse
        prior = math.exp(-0.5 * ((math.log2(bpm_cand / 116.0)) / 0.48) ** 2)
        ac_scores[lag] = raw_ac * (0.72 + 0.28 * prior)
        if ac_scores[lag] > best_ac:
            best_ac = ac_scores[lag]
            best_lag = lag

    mean_ac = sum(ac_scores.values()) / max(1, len(ac_scores))
    confidence = round(min(1.0, max(0.0, (best_ac - mean_ac * 0.65) / max(1e-5, best_ac + 1e-4))), 3)
    period = best_lag
    bpm = round(6000.0 / period, 1)

    # Ellis Dynamic Programming Beat Tracker
    min_step = max(22, int(round(period * 0.65)))
    max_step = max(min_step + 4, int(round(period * 1.45)))
    penalty = 1.65
    dp = [0.0] * n_frames
    back = [-1] * n_frames
    for i in range(n_frames):
        val = onset[i]
        best_prev = 0.0
        best_idx = -1
        if i >= min_step:
            j_lo = max(0, i - max_step)
            j_hi = i - min_step
            for j in range(j_lo, j_hi + 1):
                dt = i - j
                cost = penalty * (math.log(dt / period) ** 2)
                cand = dp[j] - cost
                if cand > best_prev or best_idx == -1:
                    best_prev = cand
                    best_idx = j
        dp[i] = val + max(0.0, best_prev)
        back[i] = best_idx

    # Backtrack from strongest terminal window
    tail_lo = max(0, n_frames - max_step)
    curr = max(range(tail_lo, n_frames), key=lambda idx: dp[idx])
    beat_frames = []
    while curr >= 0:
        beat_frames.append(curr)
        curr = back[curr]
    beat_frames.reverse()

    # Refine each beat within ±2 frames (20ms) to exact local onset peak
    refined = []
    for bf in beat_frames:
        lo = max(0, bf - 2)
        hi = min(n_frames - 1, bf + 2)
        pk = max(range(lo, hi + 1), key=lambda idx: onset[idx])
        t_sec = round(pk * 0.01, 3)
        if not refined or t_sec - refined[-1][0] >= 0.24:
            refined.append((t_sec, round(onset[pk], 3), round(e_low[pk], 3)))

    beats = [b[0] for b in refined]
    # Identify 4-beat bar accents (downbeats) by phase maximizing low-band + onset energy
    accents = []
    if len(refined) >= 4:
        phase_energy = [0.0, 0.0, 0.0, 0.0]
        for idx, (_, on_v, lo_v) in enumerate(refined):
            phase_energy[idx % 4] += on_v + 0.5 * lo_v
        best_phase = max(range(4), key=lambda ph: phase_energy[ph])
        accents = [refined[idx][0] for idx in range(best_phase, len(refined), 4)]
    elif beats:
        accents = [beats[0]]

    info = dict(
        source=ref,
        bpm=bpm,
        confidence=confidence,
        beat_count=len(beats),
        beats=beats,
        accents=accents,
        duration=limit,
    )
    media_color.write(cache_file, info)
    return info


def nearest_beat(t, beats, max_delta=0.14):
    if not beats:
        return None
    b = min(beats, key=lambda x: abs(x - t))
    return b if abs(b - t) <= max_delta else None


def _shot_has_protected_speech(c, m):
    if not m.get('audio') or c.get('volume', 1) == 0:
        return False
    if c.get('lex'):
        return True
    for sa, sb in m.get('speech', []):
        if sb > c['start'] + 0.02 and sa < c['end'] - 0.02:
            return True
    return bool(c.get('caption', '').strip())


def sync_timeline_to_beats(seq, pool, beats_info, mode='auto'):
    """Align non-speech cut boundaries and visual entrances to musical beats while strictly protecting spoken words."""
    import live_media as lm
    beats = beats_info.get('beats', [])
    if mode == 'off' or not beats or not seq:
        return copy.deepcopy(seq), dict(snapped_cuts=[], snapped_visuals=[])

    out = copy.deepcopy(seq)
    snapped_cuts = []
    snapped_visuals = []

    # Pass 1: Snap non-speech / B-roll / pause-safe cut durations (mode in 'auto', 'cuts')
    if mode in ('auto', 'cuts'):
        elapsed = 0.0
        for i, c in enumerate(out[:-1]):
            m = pool[c['source']]
            dur = c['end'] - c['start']
            boundary = elapsed + dur
            target_b = nearest_beat(boundary, beats, max_delta=0.15)
            if target_b is not None:
                delta = round((target_b - boundary) * 30) / 30.0
                new_end = round(c['end'] + delta, 4)
                new_dur = new_end - c['start']
                if abs(delta) >= 0.03 and new_dur >= 0.42 and new_end <= m['duration'] - 0.001:
                    safe = False
                    if not _shot_has_protected_speech(c, m):
                        safe = True
                    else:
                        # Check if new_end stays strictly outside all spoken word/speech spans
                        words = c.get('lex', [])
                        speeches = words if words else m.get('speech', [])
                        lo_e, hi_e = min(c['end'], new_end), max(c['end'], new_end)
                        if speeches and all(w[1] <= lo_e + 0.005 or w[0] >= hi_e - 0.005 for w in speeches):
                            # Never shift contiguous single-source dialogue splice unless next shot is independent
                            nxt = out[i + 1]
                            if nxt['source'] != c['source'] or abs(nxt['start'] - c['end']) > 0.05:
                                safe = True
                    if safe:
                        c['end'] = new_end
                        snapped_cuts.append(dict(
                            shot=c.get('id', f'S{i + 1:03}'),
                            before=round(boundary, 3),
                            after=round(elapsed + (c['end'] - c['start']), 3),
                            beat=target_b,
                            delta_ms=round(delta * 1000, 1),
                        ))
            elapsed += (c['end'] - c['start'])

    # Pass 2: Snap shot-interior visual entrances (stage_delay & spotlight/arrow marks) within ±100ms
    if mode in ('auto', 'visual'):
        bounds = list(lm.frames_at(out))
        for c, (fa, fb) in zip(out, bounds):
            shot_t0 = fa / 30.0
            shot_dur = (fb - fa) / 30.0
            mot = c.get('motion') or {}
            if mot.get('stage_delay') and mot['stage_delay'] > 0.08:
                abs_t = shot_t0 + mot['stage_delay']
                tb = nearest_beat(abs_t, beats, max_delta=0.10)
                if tb is not None and abs(tb - abs_t) >= 0.02:
                    new_sd = round(max(0.05, min(shot_dur - 0.25, tb - shot_t0)), 4)
                    snapped_visuals.append(dict(shot=c.get('id', ''), kind='stage_delay', beat=tb, before=mot['stage_delay'], after=new_sd))
                    mot['stage_delay'] = new_sd
            pack = mot.get('pack') or {}
            for mk in pack.get('marks', []):
                if mk['start'] > 0.06:
                    abs_m = shot_t0 + mk['start']
                    tb = nearest_beat(abs_m, beats, max_delta=0.10)
                    if tb is not None and abs(tb - abs_m) >= 0.02:
                        new_ms = round(max(0.0, min(mk['end'] - 0.15, tb - shot_t0)), 4)
                        snapped_visuals.append(dict(shot=c.get('id', ''), kind='mark_start', beat=tb, before=mk['start'], after=new_ms))
                        mk['start'] = new_ms

    return out, dict(snapped_cuts=snapped_cuts, snapped_visuals=snapped_visuals)


# ---------------------------------------------------------------------------
# 3. Timeline SFX Event Extraction & Sample-Accurate Stem Mixing
# ---------------------------------------------------------------------------

def collect_events(seq, pool, ratio='9:16', beats=None):
    """Extract throttled, frame-accurate click and transition SFX cues across the prepared timeline."""
    import live_media as lm, handoff
    prepared = handoff.prepare(seq, pool, ratio)
    bounds = list(lm.frames_at(prepared))
    handoff_map = {h['shot']: h for h in handoff.describe(prepared)}
    events = []
    last_trans_t = -99.0

    for i, (c, (fa, fb)) in enumerate(zip(prepared, bounds)):
        sfx = c.get('sfx') or {}
        click_mode = sfx.get('click_sfx', 'off')
        trans_mode = sfx.get('transition_sfx', 'off')
        gain_db = float(sfx.get('gain_db', 0.0))
        t0 = fa / 30.0
        t1 = fb / 30.0

        # A. Transition SFX: ONLY on spatial handoffs or major structural layout shifts (never solo->solo)
        if trans_mode != 'off':
            h = handoff_map.get(c.get('id'))
            trig_t = None
            direction = 'enter'
            reason = ''
            if h:
                trig_t = ((h['start'] + h['end']) * 0.5) / 30.0
                direction = 'return' if h['kind'] == 'return' else 'enter'
                reason = f"handoff_{h['kind']}"
            elif i == 0 and c.get('overlay') and (c.get('motion') or {}).get('stage_delay',0) > .05:
                trig_t = min(t1 - .08, t0 + min(c['motion']['stage_delay'], (t1-t0)*.72))
                reason = 'stage_delay'
            elif i > 0:
                prev = prepared[i - 1]
                mot = c.get('motion') or {}
                if mot.get('stage_delay', 0) > 0.05 and c.get('overlay'):
                    trig_t = min(t1 - 0.08, t0 + mot['stage_delay'])
                    direction = 'enter'
                    reason = 'stage_delay'
                elif prev['layout'] != c['layout'] and not ({prev['layout'], c['layout']} <= {'solo', 'clean'}):
                    trig_t = t0 + 0.02
                    direction = 'return' if c['layout'] == 'solo' else 'enter'
                    reason = f"{prev['layout']}_to_{c['layout']}"

            if trig_t is not None and (trig_t - last_trans_t) >= 2.2:
                unsnapped = trig_t
                if beats:
                    nb = nearest_beat(trig_t, beats, max_delta=0.055)
                    if nb is not None:
                        trig_t = max(0.05, min(bounds[-1][1] / 30.0 - 0.08, nb))
                if trig_t - last_trans_t < 2.2:
                    trig_t = unsnapped
                events.append(dict(
                    kind='transition',
                    preset=trans_mode,
                    direction=direction,
                    shot=c.get('id', f'S{i + 1:03}'),
                    time=round(trig_t, 4),
                    gain_db=gain_db,
                    reason=reason,
                ))
                last_trans_t = trig_t

        # B. Click Feedback SFX: synced to confirmed cursor clicks (or mark spotlights when mark_clicks=True)
        if click_mode != 'off' and (c.get('overlay') or sfx.get('mark_clicks')):
            mot = c.get('motion') or {}
            raw_clicks = []
            for pt in mot.get('points', []):
                if pt.get('click'):
                    raw_clicks.append((t0 + pt['t'], pt.get('x', 0.5), 'cursor_click'))
            if not raw_clicks and sfx.get('mark_clicks'):
                for mk in (mot.get('pack') or {}).get('marks', []):
                    if mk.get('kind') in ('spot', 'arrow'):
                        raw_clicks.append((t0 + mk['start'] + 0.04, mk.get('x', 0.5), 'mark_focus'))
            raw_clicks.sort(key=lambda x: x[0])
            shot_clicks = 0
            last_click_t = -99.0
            for ct_abs, cx, creason in raw_clicks:
                if shot_clicks >= 3 or (ct_abs - last_click_t) < 0.28:
                    continue
                if t0 <= ct_abs <= t1 - 0.015:
                    events.append(dict(
                        kind='click',
                        preset=click_mode,
                        shot=c.get('id', f'S{i + 1:03}'),
                        time=round(ct_abs, 4),
                        x=round(float(cx), 3),
                        gain_db=gain_db,
                        reason=creason,
                    ))
                    shot_clicks += 1
                    last_click_t = ct_abs

    events.sort(key=lambda e: (e['time'], 0 if e['kind'] == 'transition' else 1))
    return events


def build_sfx_stem(pool, seq, folder, total_samples, ratio='9:16', speech_wav=None, beats=None):
    """Synthesize a sample-accurate 48 kHz stereo SFX WAV stem and return (sfx_wav_path, sfx_meta)."""
    import live_media as lm
    events = collect_events(seq, pool, ratio, beats=beats)
    if not events:
        return None, dict(engine=REV, enabled=enabled(seq), events=[], count=0)

    root = folder / 'Voice'
    root.mkdir(exist_ok=True)
    speech_sha = media_color.sha256(speech_wav) if speech_wav and Path(speech_wav).is_file() else 'no-speech'
    sig = lm.digest([REV, total_samples, ratio, events, speech_sha])
    sfx_wav = root / f'sfx-{sig}.wav'
    sfx_json = root / f'sfx-{sig}.json'
    if sfx_wav.is_file() and sfx_json.is_file():
        try:
            meta = json.loads(sfx_json.read_text('utf8'))
            if meta.get('sha256') == media_color.sha256(sfx_wav) and meta.get('samples') == total_samples:
                return sfx_wav, dict(meta, wav=str(sfx_wav), reused=True)
        except (OSError, ValueError):
            pass

    # Optional 100 Hz speech envelope for speech-aware transition ducking
    speech_env = []
    if speech_wav and Path(speech_wav).is_file():
        raw_sp = lm.ff('-i', speech_wav, '-vn', '-ac', 1, '-ar', 4000, '-f', 'f32le', 'pipe:1')
        sp_pcm = array('f', raw_sp[: (len(raw_sp) // 4) * 4])
        hop_s = 40  # 10ms @ 4000 Hz
        for idx in range(0, len(sp_pcm) - hop_s + 1, hop_s):
            chunk = sp_pcm[idx:idx + hop_s]
            speech_env.append(math.sqrt(sum(v * v for v in chunk) / hop_s))

    buf = array('f', [0.0] * (total_samples * 2))
    placed = []
    for idx, ev in enumerate(events):
        if ev['kind'] == 'click':
            clip = synth_click(ev['preset'], ev['gain_db'], pan=(ev.get('x', 0.5) - 0.5) * 0.24)
            start_sample = int(round(ev['time'] * RATE))
            duck_db = 0.0
        else:
            # Center transition peak at ev['time'] (peak is at 38% of clip length)
            duck_db = 0.0
            if speech_env:
                c_idx = int(round(ev['time'] * 100))
                win = speech_env[max(0, c_idx - 9): min(len(speech_env), c_idx + 10)]
                if win and max(win) > 0.045:  # Active voice > ~-27 dBFS -> duck transition by -3.5 dB
                    duck_db = -3.5
            clip = synth_transition(ev['preset'], ev.get('direction', 'enter'), ev['gain_db'] + duck_db, seed=707 + idx * 31)
            n_frames_clip = len(clip) // 2
            start_sample = int(round(ev['time'] * RATE)) - int(round(n_frames_clip * 0.38))

        n_clip = len(clip) // 2
        s0 = max(0, start_sample)
        s1 = min(total_samples, start_sample + n_clip)
        if s1 > s0:
            c_off = (s0 - start_sample) * 2
            b_off = s0 * 2
            span2 = (s1 - s0) * 2
            for j in range(span2):
                buf[b_off + j] += clip[c_off + j]
            placed.append(dict(ev, duck_db=duck_db, sample=s0, duration_ms=round((s1 - s0) * 1000.0 / RATE, 1)))

    # Soft safety ceiling at -9 dBFS (0.355) so overlapping micro-cues never spike true peak
    for j in range(len(buf)):
        v = buf[j]
        if abs(v) > 0.355:
            buf[j] = math.copysign(0.355 + 0.08 * math.tanh((abs(v) - 0.355) / 0.08), v)

    with tempfile.TemporaryDirectory(dir=root) as td:
        td_p = Path(td)
        raw_f = td_p / 'sfx.f32'
        out_f = td_p / 'sfx.wav'
        raw_f.write_bytes(buf.tobytes())
        lm.ff('-f', 'f32le', '-ar', RATE, '-ac', 2, '-i', raw_f, '-c:a', 'pcm_s24le', '-rf64', 'auto', out_f)
        os.replace(out_f, sfx_wav)

    sha = media_color.sha256(sfx_wav)
    meta = dict(
        engine=REV,
        enabled=True,
        samples=total_samples,
        count=len(placed),
        clicks=sum(1 for e in placed if e['kind'] == 'click'),
        transitions=sum(1 for e in placed if e['kind'] == 'transition'),
        events=placed,
        sha256=sha,
        wav=str(sfx_wav),
    )
    media_color.write(sfx_json, meta)
    return sfx_wav, dict(meta, reused=False)


def mix_with_stem(folder, base_stem, speech_meta, sfx_wav, sfx_meta, target):
    """Mix 48 kHz master dialogue/music stem with the studio micro-SFX stem while preserving sample length & headroom."""
    import live_media as lm
    if not sfx_wav or not sfx_meta.get('count'):
        return base_stem, dict(speech_meta, sfx=sfx_meta)
    root = folder / 'Voice'
    sig = lm.digest([REV, 'mix', speech_meta['sha256'], sfx_meta['sha256'], target])
    out = root / f'master-sfx-{sig}.wav'
    rep = root / f'master-sfx-{sig}.json'
    if out.is_file() and rep.is_file():
        try:
            saved = json.loads(rep.read_text('utf8'))
            if saved.get('sha256') == media_color.sha256(out):
                return out, dict(speech_meta, sha256=saved['sha256'], wav=str(out), sfx=dict(sfx_meta, reused=True))
        except (OSError, ValueError):
            pass

    samples = speech_meta['samples']
    with tempfile.TemporaryDirectory(dir=root) as td:
        td_p = Path(td)
        sum_f = td_p / 'sum.wav'
        fin_f = td_p / 'out.wav'
        filt = (
            f'[0:a:0][1:a:0]amix=inputs=2:duration=first:normalize=0,'
            f'aresample=192000,alimiter=limit=0.79:level=0:attack=4:release=60:latency=1,'
            f'aresample=48000,apad,atrim=end_sample={samples},asetpts=N/SR/TB[out]'
        )
        lm.ff('-i', Path(base_stem).resolve(), '-i', Path(sfx_wav).resolve(), '-filter_complex', filt, '-map', '[out]', '-c:a', 'pcm_s24le', '-rf64', 'auto', fin_f)
        met, _ = lm.measure(['-i', fin_f], target if target is not None else -16)
        os.replace(fin_f, out)

    out_sha = media_color.sha256(out)
    saved = dict(sha256=out_sha, lufs=met['lufs'], peak=met['peak'])
    media_color.write(rep, saved)
    updated = dict(speech_meta, sha256=out_sha, wav=str(out), lufs=met['lufs'], peak=met['peak'], sfx=sfx_meta)
    return out, updated


# ---------------------------------------------------------------------------
# 4. MCP Tool: frame_sound
# ---------------------------------------------------------------------------

def command(env, p, a):
    import live_media as lm, soundtrack
    op = a.get('action', 'status')
    music_ref = a.get('music')
    beats_info = None
    if music_ref:
        dur_hint = lm.total(p.seq) if p.seq else None
        beats_info = detect_beats(p.pool, music_ref, p.folder, duration=max(8.0, (dur_hint or 0) + 4.0) if dur_hint else None)
    elif p.seq and soundtrack.enabled(p.seq):
        m_ref = next((c['music']['source'] for c in p.seq if c.get('music')), None)
        if m_ref and m_ref in p.pool:
            beats_info = detect_beats(p.pool, m_ref, p.folder, duration=max(8.0, lm.total(p.seq) + 4.0))

    if op == 'beats':
        if not beats_info:
            raise ValueError('请通过 music 参数指定已导入的独立音频素材编号（如 A03）')
        return beats_info

    if not p.seq:
        raise ValueError('请先创建时间轴')

    if op == 'status':
        beats_list = beats_info['beats'] if beats_info else None
        ev = collect_events(p.seq, p.pool, p.ratio, beats=beats_list)
        return dict(
            **p.get(),
            sfx_enabled=enabled(p.seq),
            music_enabled=soundtrack.enabled(p.seq),
            beats=beats_info,
            events=ev,
            shots=[dict(id=c['id'], sfx=c.get('sfx'), music=c.get('music')) for c in p.seq if c.get('sfx') or c.get('music')],
        )

    if not a.get('dry_run') and a.get('revision') != p.version:
        raise ValueError('请核对工程 revision')

    seq = copy.deepcopy(p.seq)
    target_ids = set(a['shots']) if a.get('shots') else {c['id'] for c in seq}
    if a.get('shots') and (len(a['shots']) != len(target_ids) or target_ids - {c['id'] for c in seq}):
        raise ValueError('镜头编号错误或重复')

    if op == 'reset':
        for c in seq:
            if c['id'] in target_ids:
                c.pop('sfx', None)
                if a.get('clear_music'):
                    c.pop('music', None)
        sync_report = dict(snapped_cuts=[], snapped_visuals=[])
    else:  # 'apply' or 'analyze'
        patch = clean_sfx({k: a[k] for k in ('click_sfx', 'transition_sfx', 'gain_db', 'mark_clicks') if k in a})
        for c in seq:
            if c['id'] in target_ids and patch:
                merged = {**(c.get('sfx') or {}), **patch}
                if merged.get('click_sfx', 'off') == 'off' and merged.get('transition_sfx', 'off') == 'off':
                    c.pop('sfx', None)
                else:
                    c['sfx'] = merged

        beat_mode = a.get('beat_sync', 'auto' if music_ref else 'off')
        if music_ref:
            m = soundtrack.validate(p.pool, music_ref)
            if any(c['source'] == music_ref for c in seq):
                raise ValueError('请选择独立于口播主轨的配乐素材')
            mood = a.get('mood', 'neutral')
            for c in seq:
                c['music'] = dict(
                    source=music_ref,
                    media_key=m['media_key'],
                    mood=c.get('music', {}).get('mood', mood) if 'mood' not in a else mood,
                    beat_sync=(beat_mode != 'off'),
                )
        elif beat_mode != 'off' and beats_info:
            for c in seq:
                if c.get('music'):
                    c['music'] = dict(c['music'], beat_sync=True)

        if beat_mode != 'off' and beats_info:
            seq, sync_report = sync_timeline_to_beats(seq, p.pool, beats_info, mode=beat_mode)
            seq = lm.normalize(seq, p.pool, p.ratio)
        else:
            sync_report = dict(snapped_cuts=[], snapped_visuals=[])

    events = collect_events(seq, p.pool, p.ratio, beats=beats_info['beats'] if beats_info else None)
    if op == 'analyze' or a.get('dry_run'):
        return dict(
            revision=p.version,
            committed=False,
            sfx_enabled=enabled(seq),
            music_enabled=soundtrack.enabled(seq),
            beats=beats_info,
            beat_alignment=sync_report,
            events=events,
        )

    changed = (seq != p.seq)
    if changed:
        board = env.director.current(p)
        if board:
            if (board.get('review') or {}).get('state') == 'pending':
                raise ValueError('当前为待审母版，请先完成审片决策')
            board = copy.deepcopy(board)
            board.pop('review', None)
            p.boards[env.digest(seq)] = board
        p.commit(seq, '更新声音设计与节奏联动' if op == 'apply' else '重置音效配置')
    res = p.preview() if a.get('preview') else p.get()
    return dict(
        res,
        committed=changed,
        sfx_enabled=enabled(p.seq),
        events=events,
        beats=beats_info,
        beat_alignment=sync_report,
    )


def install(env):
    S, B, N, I, E = env.S, env.B, env.N, env.I, env.enum
    env.tool(
        'sound',
        GUIDE,
        dict(
            action=E('status', 'beats', 'analyze', 'apply', 'reset'),
            shots=env.array_of(S),
            click_sfx=E(*CLICK_MODES),
            transition_sfx=E(*TRANSITION_MODES),
            gain_db=N,
            mark_clicks=B,
            music=S,
            mood=E('calm', 'neutral', 'tense', 'lift'),
            beat_sync=E(*BEAT_MODES),
            clear_music=B,
            dry_run=B,
            revision=I,
            preview=B,
        ),
    )
