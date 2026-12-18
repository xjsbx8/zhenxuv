"""M11.2 真人口播精剪与人物抠像（RVM）。

能力：
1. 精剪（polish_plan）：基于词级时间戳，去除语气词/口误标记/相邻重复，压缩长停顿，
   保留自然呼吸；每个删除项带原因与原片时间。
2. 人物抠像（matte_main，子进程）：RVM (RobustVideoMatting) 逐帧生成 alpha，输出 RGBA
   ProRes 4444 透明视频层（alpha.mov）+ matte.json；按 (源,范围,模型,分辨率,ratio) 缓存。
3. 合成（compose）：人物透明层 + 设计背景 + 单行口播字幕 + 原声，输出成片。

授权提示：RVM 代码/权重为 GPL-3.0（训练数据含非商用集），抠像为可选动作，
包中已含模型，显式 action=setup 时校验或补下载；数据不出本机。
"""
from __future__ import annotations

import json, math, os, re, subprocess, sys, time
import backtype
from pathlib import Path

REV = 'm10.1-portrait-3'
RVM_MODEL = 'rvm_mobilenetv3_fp32.onnx'
MODEL_SHA = '88d4531297118f595bf2fd60f6f566aec2e559393802d1f436c380f0cbbd2828'
MODEL_URL = 'https://github.com/PeterL1n/RobustVideoMatting/releases/download/v1.0.0/rvm_mobilenetv3_fp32.onnx'
FPS = 30
BG_THEMES = {
    'blur': ('0x222222','0x222222'),
    'light': ('0xEEF2F7', '0xD6E2F2'),
    'warm': ('0xFBF4E9', '0xEEDDC6'),
    'mint': ('0xEAF6EF', '0xCDE9DC'),
    'night': ('0x10151E', '0x1E2A3D'),
}


# ---------------- 模型 ----------------

def model_dir():
    env = os.getenv('FRAME_MODEL_DIR')
    if env:
        return Path(env)
    try:
        import live_media as lm
        root = Path(lm.ROOT)
    except Exception:  # noqa: BLE001
        root = Path(__file__).resolve().parents[1]
    return root / 'models'


def model_path():
    p = model_dir() / RVM_MODEL
    if p.is_file():
        return p
    old = Path(__file__).resolve().parents[1] / 'models' / RVM_MODEL
    if old.is_file():
        return old
    return None


def setup_model():
    import hashlib, urllib.request
    dest = model_dir() / RVM_MODEL
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.is_file() and hashlib.sha256(dest.read_bytes()).hexdigest()==MODEL_SHA:
        return dict(ok=True, path=str(dest), bytes=dest.stat().st_size, reused=True)
    tmp = dest.with_suffix('.part')
    urllib.request.urlretrieve(MODEL_URL, tmp)
    sha = hashlib.sha256(tmp.read_bytes()).hexdigest()
    if sha != MODEL_SHA:
        raise ValueError('抠像模型校验失败')
    tmp.replace(dest)
    return dict(ok=True, path=str(dest), bytes=dest.stat().st_size, reused=False, sha256=sha)


# ---------------- 精剪 ----------------

FILLERS = {'嗯', '呃', '额', '唔', '啊', '哦', '诶', '哎', 'emm', 'em', 'um', 'uh', 'er'}
SELF_FIX = re.compile(r'说错了|重来|重新说|更正一下|sorry|i mean|let me rephrase|再来一遍|重录')
PUNCT = re.compile(r'[，。！？,.!?；;…]$')


def _flat(s):
    return ''.join(c for c in s.casefold() if c.isalnum())


def polish_plan(words, duration, *, gap=0.42, lead=0.10, trail=0.20,
                fillers=True, repeats=True, slips=True):
    """词级精剪。返回 keep=[(a,b)]（原片绝对时间）、dropped、stats。"""
    if not words:
        raise ValueError('缺少词级时间戳，请先转写')
    if not .12<=gap<=3 or not 0<=lead<=1 or not 0<=trail<=1:
        raise ValueError('停顿阈值应为 0.12–3 秒，首尾余量 0–1 秒')
    ws = sorted(words, key=lambda w: w['start'])
    dropped = []
    drop_idx = [False] * len(ws)

    if fillers:
        for k, w in enumerate(ws):
            core = _flat(w['word'])
            # Only isolated fillers; don't clip words attached to a short particle.
            if (core in FILLERS and w['end']-w['start'] < .6 and
                (not k or w['start']-ws[k-1]['end']>=.08) and
                (k+1==len(ws) or ws[k+1]['start']-w['end']>=.08)):
                drop_idx[k] = True
                dropped.append(dict(start=round(w['start'], 3), end=round(w['end'], 3), reason='语气词', text=w['word']))

    if slips:
        text_all = ''.join(w['word'] for w in ws)
        for m in SELF_FIX.finditer(text_all):
            pos = 0
            for k, w in enumerate(ws):
                a, b = pos, pos + len(w['word'])
                pos = b
                if a < m.end() and b > m.start() and not drop_idx[k]:
                    drop_idx[k] = True
                    dropped.append(dict(start=round(w['start'], 3), end=round(w['end'], 3), reason='口误标记', text=w['word']))

    if repeats:
        sent, buf = [], []
        for k, w in enumerate(ws):
            if drop_idx[k]:
                continue
            buf.append(k)
            if PUNCT.search(w['word']) or (k+1<len(ws) and ws[k+1]['start']-w['end']>.42):
                sent.append(buf)
                buf = []
        if buf:
            sent.append(buf)

        def key(ids):
            return _flat(''.join(ws[j]['word'] for j in ids))

        def score(ids):
            pr = [ws[j].get('probability', 0.8) for j in ids if ws[j].get('probability') is not None]
            dur = ws[ids[-1]]['end'] - ws[ids[0]]['start']
            return (sum(pr) / len(pr) if pr else 0.8) * 0.7 + min(1.0, dur / 2.5) * 0.3

        out = []
        for ids in sent:
            k = key(ids)
            if out and len(k) >= 3 and k == out[-1][1]:
                prev_ids, _ = out[-1]
                if score(ids) > score(prev_ids):
                    for j in prev_ids:
                        if not drop_idx[j]:
                            drop_idx[j] = True
                            dropped.append(dict(start=round(ws[j]['start'], 3), end=round(ws[j]['end'], 3), reason='相邻重复', text=ws[j]['word']))
                    out[-1] = (ids, k)
                else:
                    for j in ids:
                        if not drop_idx[j]:
                            drop_idx[j] = True
                            dropped.append(dict(start=round(ws[j]['start'], 3), end=round(ws[j]['end'], 3), reason='相邻重复', text=ws[j]['word']))
                continue
            out.append((ids, k))

    kept = [k for k, d in enumerate(drop_idx) if not d]
    if not kept:
        raise ValueError('精剪后没有可保留的内容')
    runs, run_start, prev = [], kept[0], kept[0]
    for k in kept[1:]:
        between_dropped = any(drop_idx[j] for j in range(prev + 1, k))
        pause = ws[k]['start'] - ws[prev]['end']
        if between_dropped or pause > gap:
            runs.append((run_start, prev))
            run_start = k
        prev = k
    runs.append((run_start, prev))

    ranges = []
    for i0, i1 in runs:
        a = max(0.0, ws[i0]['start'] - lead)
        b = min(duration, ws[i1]['end'] + trail)
        if i0 and drop_idx[i0-1]:a=max(a,min(ws[i0]['start'],ws[i0-1]['end']))
        if i1+1<len(ws) and drop_idx[i1+1]:b=min(b,max(ws[i1]['end'],ws[i1+1]['start']))
        ranges.append((a, b))
    ranges.sort()
    merged = []
    for a, b in ranges:
        if merged and a <= merged[-1][1] + 0.02:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    keep_s = round(sum(b - a for a, b in merged), 3)
    stats = dict(original=round(duration, 3), retained=keep_s,
                 removed=round(max(0.0, duration - keep_s), 3), cuts=len(merged),
                 dropped=len(dropped),
                 filler=sum(1 for d in dropped if d['reason'] == '语气词'),
                 repeat=sum(1 for d in dropped if d['reason'] == '相邻重复'),
                 slip=sum(1 for d in dropped if d['reason'] == '口误标记'),
                 max_pause=round(gap, 2), lead=lead, trail=trail)
    return dict(keep=[(round(a, 3), round(b, 3)) for a, b in merged], dropped=dropped, stats=stats)


# ---------------- 抠像（子进程入口） ----------------

def _load_rvm():
    import numpy as np
    import onnxruntime as ort
    p = model_path()
    if not p:
        raise ValueError('未找到抠像模型，请先运行 frame_portrait action=setup')
    import hashlib
    if hashlib.sha256(p.read_bytes()).hexdigest()!=MODEL_SHA:raise ValueError('抠像模型校验失败')
    so = ort.SessionOptions()
    so.intra_op_num_threads = max(2, min(8, (os.cpu_count() or 4) - 2))
    so.add_session_config_entry('session.intra_op.allow_spinning','0')
    so.inter_op_num_threads = 1
    so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    so.log_severity_level = 3
    sess = ort.InferenceSession(str(p), so, providers=['CPUExecutionProvider'])
    return np, sess


def matte_main(job_path):
    """job.json -> alpha.mov + matte.json。"""
    job = json.loads(Path(job_path).read_text(encoding='utf8'))
    np, sess = _load_rvm()
    src = str(job['source'])
    out_dir = Path(job['out']); out_dir.mkdir(parents=True, exist_ok=True)
    W = int(job.get('width', 540)); ratio = float(job.get('ratio', 0.5))
    start = float(job.get('start', 0.0)); end = job.get('end')
    fps = int(job.get('fps', FPS))
    sw, sh = job['display']
    W = min(W, round(1920*sw/sh/2)*2)
    chain = job['color_chain']
    H = int(round(sh * W / sw / 2) * 2)
    t0 = time.time()
    dec_args = ['ffmpeg', '-nostdin', '-v', 'error', '-ss', f'{start:.4f}', '-i', src]
    if end is not None:
        dec_args += ['-t', f'{max(0.05, end - start):.4f}']
    dec_args += ['-vf', f'fps={fps},scale={W}:{H}:flags=bicubic,setsar=1,{chain}', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-']
    cf = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    dec = subprocess.Popen(dec_args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=cf)
    mov = out_dir / 'alpha-pending.mov'
    enc = subprocess.Popen(['ffmpeg', '-y', '-v', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgba',
                            '-s', f'{W}x{H}', '-r', str(fps), '-i', '-',
                            '-threads','3','-c:v', 'prores_ks', '-profile:v', '4444', '-pix_fmt', 'yuva444p10le',
                            '-qscale:v', '4', '-an', str(mov)],
                           stdin=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=cf)
    z = lambda c: np.zeros((1, c, 1, 1), dtype=np.float32)
    st = [z(16), z(20), z(40), z(64)]
    n = 0; fb = W * H * 3; cov_sum = 0.0
    try:
        while True:
            buf = dec.stdout.read(fb)
            if len(buf) < fb:
                break
            fr = np.frombuffer(buf, dtype=np.uint8).reshape(H, W, 3)
            x = np.ascontiguousarray(fr.transpose(2,0,1)[None],dtype=np.float32)
            x *= (1.0/255.0)
            out = sess.run(None, {'src': x, 'r1i': st[0], 'r2i': st[1], 'r3i': st[2], 'r4i': st[3],
                                  'downsample_ratio': np.array([ratio], dtype=np.float32)})
            st = [out[2], out[3], out[4], out[5]]
            pha = (out[1][0, 0] * 255).clip(0, 255).astype(np.uint8)
            cov_sum += float(out[1].mean())
            enc.stdin.write(np.dstack([fr, pha]).tobytes())
            n += 1
            if n % 30 == 0:
                print(f'PROGRESS {n}', flush=True)
    finally:
        try:
            enc.stdin.close()
        except Exception:  # noqa: BLE001
            pass
        enc.wait()
        dec.wait()
    wall = time.time() - t0
    if enc.returncode or dec.returncode or abs(n-fps*job['duration'])>max(3,.25*fps):
        raise ValueError(f'抠像解码或编码不完整，已写入 {n} 帧')
    if n == 0:
        raise ValueError('抠像失败，没有可解码帧')
    mov=mov.replace(out_dir/'alpha.mov')
    stats = dict(model=RVM_MODEL, width=W, height=H, ratio=ratio, fps=fps, frames=n,
                 seconds=round(n / fps, 3), wall_seconds=round(wall, 2),
                 sec_per_frame=round(wall / n, 4), mean_coverage=round(cov_sum / n, 4),
                 path=str(mov), bytes=mov.stat().st_size)
    (out_dir / 'matte.json').write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding='utf8')
    print('MATTE_DONE ' + json.dumps(stats, ensure_ascii=False), flush=True)
    return stats


# ---------------- 合成（透明人物层 + 设计背景 + 单行字幕 + 原声） ----------------

def word_pages(shot,frames,words,creative_mode=False):
    if creative_mode:
        from creative import cues
        return cues(shot,frames,words)
    """Use actual ASR word boundaries, retaining timing through text corrections."""
    from difflib import SequenceMatcher
    import spoken
    text=shot['caption'].strip()
    if not text:return []
    base=round(shot['src_start']*FPS)
    raw=''; at=[]
    for w in words:
        if shot['src_start']-.02<=w['start']<shot['src_end']-.02:
            token=w.get('word',w.get('text',''))
            raw+=token
            at.extend([max(0,round(w['start']*FPS)-base)]*len(token))
    align={a+k:at[b+k] for a,b,n in SequenceMatcher(None,text,raw,autojunk=False).get_matching_blocks() for k in range(n)}
    if len(align)<len(text)*.55:
        return list(spoken.cues(dict(caption=text),frames))
    boundaries=[0]
    for m in re.finditer(r'[，,。！？!?；;]+',text):
        j=m.end()
        if len(_flat(text[boundaries[-1]:j]))>=4 and len(_flat(text[j:]))>=4:
            boundaries.append(j)
    # Keep a pronoun with its following clause across a line break.
    for m in re.finditer(r'(?<=[到说问看])(?=[他她你我它](?:在|是|有|会|能|要))',text):
        j=m.start()
        if len(text)>15 and min(abs(j-k) for k in boundaries+[len(text)])>=5:
            boundaries.append(j)
    boundaries.sort()
    boundaries.append(len(text))
    groups=[]
    for a,b in zip(boundaries,boundaries[1:]):
        for lo,hi in spoken.breaks(text[a:b]):
            offset=lo+a
            part=text[offset:a+hi].strip(' ，,。；;')
            if not part:continue
            mark=next((align[i] for i in range(offset,a+hi) if i in align),round(frames*offset/len(text)))
            groups.append((mark,part))
    if not groups or len(groups)>frames:return list(spoken.cues(dict(caption=text),frames))
    starts=[0]
    minimum=min(8,frames//len(groups))
    for i,(mark,_) in enumerate(groups[1:],1):
        starts.append(max(starts[-1]+minimum,min(mark,frames-minimum*(len(groups)-i))))
    return [(a,b,t[1])for a,b,t in zip(starts,starts[1:]+[frames],groups)]


def compose(shots, alpha_mov, out_mp4, td, *, src_path, theme='light', ratio='9:16', width=1080,
            caption_y=0.74, alt_crop=0.0, font=None, bottom_fade=0.0, color_chain='format=yuv420p', words=(), headlines=(), captions=True, layers_dir=None, performance=None):
    """shots: [{src_start, src_end, timeline_start, duration, caption}]（时间轴顺序）。
    alpha_mov: 整条源片的 RGBA 层（源时间轴，30fps，从 0 开始）。
    画面 = 渐变设计背景 + 人物透明层（逐镜裁切）+ 单行字幕；音频 = 逐镜原声拼接。
    """
    from composition import size
    import spoken
    td = Path(td)
    W, H = size(ratio, width)
    c0, c1 = BG_THEMES.get(theme, BG_THEMES['light'])
    total = sum(s['duration'] for s in shots)
    import media_color
    parts = []
    # A single source decode. Preserve the detail of the original foreground.
    # Alpha is inferred at analysis resolution and scaled separately.
    intervals=[]
    nf=0
    for shot in shots:
        start=round(shot['src_start']*FPS)
        end=round(shot['src_end']*FPS)
        if end<=start or (intervals and intervals[-1][1]>start):
            raise ValueError('精剪需要正序且不重叠的口播片段')
        intervals.append((start,end))
        shot.update(timeline_start=nf/FPS,duration=(end-start)/FPS)
        nf+=end-start
    total=nf/FPS
    select="select='"+'+'.join(f'between(n,{i},{j-1})' for i,j in intervals)+"',setpts=N/(30*TB)"
    scale=f"scale={W}:{H}:force_original_aspect_ratio=increase:force_divisible_by=2:flags=lanczos,crop={W}:{H},setsar=1"
    parts.append(f"[0:v]fps=30,{select},{scale},{color_chain}[raw]")
    story=bool(performance and performance.get('performance')=='creative')
    if story:
        parts=['[1:v]scale=out_color_matrix=bt709,format=yuv420p,setsar=1[vg]']
        inputs=['-f','rawvideo','-pix_fmt','bgr24','-video_size',f'{W}x{H}','-framerate','30','-i','pipe:0']
    elif performance:
        import performance_edit
        inputs=performance_edit.composite(parts,td,performance,W,H,font)
    else:
        parts.append(f"[1:v]{select},alphaextract,{scale},format=gray[mat]")
        if theme=='blur':
            parts.append('[raw]split[base][small]')
            if headlines:
                # Keep the original room colours but exclude the central subject from the
                # defocused backing. Otherwise head motion reveals a second head.
                parts.append('[small]scale=64:112:flags=area,format=yuv444p,gblur=sigma=2.1,split[left][right]')
                parts.append('[left]crop=6:112:0:0,scale=1:56:flags=area[wallL]')
                parts.append('[right]crop=6:112:58:0,scale=1:56:flags=area[wallR]')
                parts.append(f'[wallL][wallR]hstack,scale=64:112:flags=bilinear,gblur=sigma=11,eq=brightness=-0.075:saturation=0.84,scale={W}:{H}:flags=bilinear,format=yuv420p,setsar=1[bg]')
            else:
                parts.append(f'[small]scale={W//4*2}:{H//4*2},gblur=sigma=18,eq=brightness=-0.075:saturation=0.84,scale={W}:{H}[bg]')
        else:
            parts.append('[raw]null[base]')
            parts.append(f'gradients=s={W}x{H}:c0={c0}:c1={c1}:duration={total+1:.4f}:rate=30:speed=0.00001:seed=1,format=yuv420p[bg]')
        if bottom_fade:
            parts.append(f"[mat]geq=lum='lum(X,Y)*min(1,(H-Y)/{max(1,int(H*bottom_fade))})'[soft]")
        else:parts.append('[mat]null[soft]')
        if not headlines:parts.append('[base][soft]alphamerge[fg]')
    pages = []
    for s in shots:
        frames = max(1, round(s['duration'] * FPS))
        cap = s.get('caption', '').strip()
        if not cap:
            continue
        for lo, hi, txt in word_pages(s, frames, words,story):
            pages.append((s['timeline_start'] + lo / FPS, s['timeline_start'] + hi / FPS, ' '.join(txt.split())))
    layers=[]
    if not performance:
        layers=backtype.resolve(headlines,pages)
        inputs=[]
        if layers:
            if alt_crop:raise ValueError('背后标题自动安排构图，请勿同时设置 alt_crop')
            inputs=backtype.composite(parts,td,layers,W,H,alpha_mov,intervals,caption_y)
        else:
            parts.append('[bg][fg]overlay=shortest=1:format=yuv420[vg]')
    if not captions:pages=[]

    prev='vg'
    if alt_crop and len(shots)>1:
        # Apply to the composed picture before drawing text, never to one layer.
        parts.append('[vg]split='+str(len(shots))+''.join('[split%d]'%i for i in range(len(shots))))
        for i,s in enumerate(shots):
            pre=round(s['timeline_start']*FPS)
            post=pre+round(s['duration']*FPS)
            seg=f'[split{i}]trim=start_frame={pre}:end_frame={post},setpts=PTS-STARTPTS'
            if i%2 and s['duration']>2.2:
                cw=int(W/(1+alt_crop))//2*2
                ch=int(H/(1+alt_crop))//2*2
                seg+=f',crop={cw}:{ch},scale={W}:{H}'
            parts.append(seg+f',setsar=1[p{i}]')
        parts.append(''.join('[p%d]'%i for i in range(len(shots)))+f'concat=n={len(shots)}:v=1:a=0[zoomed]')
        prev='zoomed'
    unit = min(W, H) / 1080
    texts = []
    for j, (t0, t1, txt) in enumerate([] if story else pages):
        name = f'c{j}.txt'
        texts.append((name, txt, t0, t1))
        px = max(7, int(round((dict(natural=55,lively=62,restrained=52)[performance['performance']] if performance else 58) * unit)))
        parts.append(
            f"[{prev}]drawtext=fontfile='{font}':textfile={name}:expansion=none:fontcolor=white:fontsize={px}:"
            f"borderw={max(1, round(2 * unit))}:bordercolor=black@0.60:shadowcolor=black@0.55:shadowx=1:shadowy=2:"
            f"x=(w-tw)/2:y={caption_y:.3f}*h-th/2:enable='between(n,{round(t0*FPS)},{round(t1*FPS)-1})'[d{j}]")
        prev = f'd{j}'
    parts.append(f'[{prev}]format=yuv420p,setsar=1[vout]')
    for i, s in enumerate(shots):
        d = s['duration']
        parts.append(f"[0:a]atrim=start={round(s['src_start']*FPS)/FPS:.6f}:duration={d:.4f},asetpts=PTS-STARTPTS,"
                     f"afade=t=in:d=0.006,afade=t=out:st={max(0.0, d - 0.010):.4f}:d=0.007[a{i}]")
    parts.append('[a0]anull[aout]' if len(shots) == 1 else f"[a0][a1]concat=n={len(shots)}:v=0:a=1[aout]" if len(shots)==2 else "[a0][a1]" + "".join(f"[a{i}]" for i in range(2, len(shots))) + f"concat=n={len(shots)}:v=0:a=1[aout]")
    graph = ';'.join(parts)
    if len(graph)>24000:(td/'filters.txt').write_text(graph,'utf8')
    cmd = ['ffmpeg', '-y', '-v', 'error',
           '-filter_complex_threads','4','-i',str(src_path),*([] if performance else ['-i',str(alpha_mov)]),
           *inputs, *(['-/filter_complex','filters.txt'] if len(graph)>24000 else ['-filter_complex',graph]), '-map', '[vout]', '-map', '[aout]',
           '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '18','-color_primaries','bt709','-color_trc','bt709','-colorspace','bt709','-color_range','tv', '-pix_fmt', 'yuv420p', '-r', '30',
           '-c:a', 'aac', '-b:a', '192k', '-ar', '48000', '-movflags', '+faststart',
           '-t', f'{total:.4f}', str(out_mp4)]
    for name, txt, t0, t1 in texts:
        (td / name).write_text(txt, encoding='utf8')
    t0 = time.time()
    if story:
        import live_media as lm
        payload=dict(plan=performance,cmd=cmd,path=str(src_path),intervals=intervals,width=W,chain=color_chain,mask=alpha_mov,
                     font=lm.fontpath().replace(chr(92)+':',':'))
        (td/'compose.json').write_text(json.dumps(payload,ensure_ascii=False),'utf8')
        cmd=[str(lm.ai_python()),'-B',str(Path(__file__).with_name('creative_layers.py')),str(td/'compose.json')]
        layers=performance['layers']
    cp = subprocess.run(cmd, cwd=str(td), stdin=subprocess.DEVNULL,capture_output=True,
                        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if cp.returncode:
        raise ValueError('合成失败: ' + cp.stderr.decode('utf-8', 'replace')[-400:])
    streams=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(out_mp4)]))['streams']
    v=next(x for x in streams if x['codec_type']=='video')
    a=next(x for x in streams if x['codec_type']=='audio')
    from math import gcd
    div=gcd(W,H)
    if (v['width'],v['height'])!=(W,H) or v.get('sample_aspect_ratio')!='1:1' or v.get('display_aspect_ratio')!=f'{W//div}:{H//div}':
        raise ValueError('成片显示比例或像素比例异常，已拦截')
    if int(v.get('nb_frames',0))!=nf or abs(float(a['duration'])-total)>.05:
        raise ValueError('成片帧数或音轨时长异常')
    if story:texts=[(None,re.sub('微信|wechat|weixin','＊＊',t,flags=re.I),a,b) for a,b,t in pages]
    if story and layers_dir:
        layers_dir.mkdir(exist_ok=True)
        track=td/'mouth.json'
        phonemes=td/'phones.json'
        if (td/'beats.json').exists():
            beats=json.loads((td/'beats.json').read_text('utf8'))
            layers=[dict(l,beat=beats.pop(0)) if l['kind']=='actor' else l for l in layers]
        media_color.write(layers_dir/'layers.json',dict(width=W,height=H,fps=FPS,events=layers,frames=nf,source_intervals=intervals,
                          alignment='mandarin-dp-10ms' if phonemes.exists() else None,
                          phonemes=json.loads(phonemes.read_text('utf8')) if phonemes.exists() else [],
                          mouth=json.loads(track.read_text('utf8')) if track.exists() else []))
    elif layers and layers_dir:
        import shutil
        layers_dir.mkdir(exist_ok=True)
        for i,l in enumerate(layers):
            for role in ('back','graphic','type'):
                path=layers_dir/f'{role}{i}.png'
                shutil.copyfile(td/path.name,path)
                l[role]=path.name
        media_color.write(layers_dir/'layers.json',dict(order=['background','back','graphic','type','shadow','person','subtitles'],transition=dict(curve='cosine',half_frames=7),light_wrap=True,
            width=W,height=H,fps=FPS,events=layers,frames=nf,source_intervals=intervals))
    return dict(sar=v['sample_aspect_ratio'],dar=v['display_aspect_ratio'],layers=layers,out=str(out_mp4), seconds=round(total, 3), wall_seconds=round(time.time() - t0, 2),frames=nf,
                captions=len(texts), shots=len(shots), pages=[dict(start=round(a,4),end=round(b,4),text=t) for _,t,a,b in texts])


if __name__ == '__main__':
    if len(sys.argv) >= 3 and sys.argv[1] == '--job':
        matte_main(sys.argv[2])


# ---------------- MCP 工具与工程集成 ----------------

GUIDE = ("M11.2 真人口播精剪与人物抠像。先用 frame_open 打开口播素材（A01）。"
         "action=polish 生成精剪计划（语气词/口误/相邻重复/长停顿，逐项给原因），apply=true 才提交时间轴；"
         "action=matte 用 RVM 生成人物透明层（alpha），按源文件哈希缓存，后续复用；"
         "action=render 把人物层叠在原片模糊背景上，corrections 可按 original、replacement 仅校对成片字幕，输出成片（默认 540 预览，quality=final 出 1080 母版）。"
         "模型已随包提供，action=setup 校验或补下载模型（RVM GPL-3.0，本机推理，不上传）。无音效、单行静态字幕、保留原声。竖屏 render 可传 headlines 数组，把标题放在真人背后。每项 anchor 是一页字幕内的原话，text 为 1–8 字大标题，accent 为需强调的标题子串，style 可用 ink/blue/amber/paper。occurrence 从 1 起，span 覆盖 1–3 页。选少数重点句，其余留给原景。graphic 默认 auto 按文案选择图形，支持 shield、clock、chat、search、none。自动平滑人物位置并融合背景光。")


def ensure_matte(env, p, source='A01', *, width=540, ratio=0.5, refresh=False):
    """返回 (stats, cached) —— 缓存键 = (源sha, 模型, 宽度, ratio, 区间)。"""
    import live_media as lm
    import media_color
    m = p.pool[source]
    if not m.get('w') or m.get('color',{}).get('state') not in ('ready','confirmed','sample'):
        raise ValueError('请先核对源视频色彩标记')
    if not 0.4 <= m['w']/m['h'] <= 2.5: raise ValueError('请使用常规横屏或竖屏口播')
    key = lm.digest([REV,MODEL_SHA, m['sha256'], m.get('media_key'), RVM_MODEL, int(width), float(ratio), 0, None])
    folder = p.folder / 'portrait' / key
    meta = folder / 'matte.json'
    if meta.is_file() and (folder / 'alpha.mov').is_file() and not refresh:
        try:
            stats = json.loads(meta.read_text('utf8'))
            if abs(stats.get('seconds', 0) - m['duration']) < 0.5 and stats.get('frames', 0) > 0 and stats.get('bytes')==(folder/'alpha.mov').stat().st_size and stats.get('path')==str(folder/'alpha.mov'):
                return dict(stats, cached=True), key
        except (ValueError, OSError):
            pass
    if model_path() is None:
        raise ValueError('未找到抠像模型，请先调用 frame_portrait(action="setup")')
    ai = lm.ai_python()
    py = str(ai) if ai.is_file() else sys.executable
    folder.mkdir(parents=True, exist_ok=True)
    job = folder / 'job.json'
    media_color.write(job, dict(source=str(lm.verified(m)), out=str(folder), width=int(width),
                                ratio=float(ratio), display=[m['w'],m['h']], color_chain=media_color.video_chain(m),duration=m['duration'],start=0.0, end=None, fps=30))
    t0 = time.time()
    cp = subprocess.run([py, '-B', str(Path(__file__).resolve()), '--job', str(job)],
                        stdin=subprocess.DEVNULL,stdout=subprocess.PIPE, stderr=subprocess.PIPE,timeout=3600,
                        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if cp.returncode:
        raise ValueError('抠像未完成: ' + cp.stderr.decode('utf-8', 'replace')[-400:])
    stats = json.loads(meta.read_text('utf8'))
    stats.update(cached=False, elapsed=round(time.time() - t0, 2), key=key)
    return stats, key


def shots_from_keep(keep, words, duration):
    """把 keep 区间转成带字幕的时间轴镜头（原片绝对时间 + 字幕文本）。"""
    out = []
    for a, b in keep:
        txt = ''.join(w['word'] for w in words if a - 0.02 <= w['start'] < b - 0.02)
        txt = re.sub(r'^[，。,.、；;：:\s]+|[，。,.、；;：:\s]+$', '', txt)
        out.append(dict(src_start=round(a, 3), src_end=round(b, 3), caption=txt.strip()))
    return out


def install(env):
    S, E, N, B, I = env.S, env.enum, env.N, env.B, env.I
    headline=env.obj(dict(anchor=S,text=S,accent=S,style=E(*backtype.PALETTES),graphic=E(*backtype.motifs.MOTIFS),
                          occurrence=I,span=I),['anchor','text'])
    candidate=env.obj(dict(kind=E('screen','photo'),file=S,tags=env.array_of(S)),['kind','file'])
    env.tool('portrait', GUIDE+ ' 有参考片时先激活用户上传的编导 Skill。track 用 source、start 和 duration 秒（最长30秒）单独诊断手势及浅色手持包装，不入正片。M11.4.1 真人优先，原创小熊仅在有动机的语气转折短暂点缀，actor_mode=off 禁用。仅用户明确要角色表演时使用 story 恢复音素口型和完整动作。 performance=creative 要先启用用户 Skill，polish apply、direct、render 均传 performance=creative，后两步传 reference 与可选录屏候选。可用 semantics 补充原话 quote、intent 和原文角色 speaker，不接收标题、切点或颜色。旧模式 performance=natural/lively/restrained 时，polish apply 之后直接 direct 和 render，不用 matte，需传 reference。保留真实背景且不收标题、时间和配色，只支持录屏候选。旧模式 matte 后 direct。若证据与口播不符，移除不可靠候选或以 omit_pages 指定回到人物的页码。render 传 reference=样片本机绝对路径，可选 candidates=[{kind:screen 或 photo,file:绝对路径,tags:实物名数组}]。只传授权的成片候选，图片标签由宿主看图提取，不指定标题配色。返回 direction 含逐页选择。',
             dict(action=E('setup','track', 'polish', 'matte', 'direct', 'render'), source=S,
                  start=N, duration=N,semantics=env.array_of(env.obj(dict(quote=S,intent=E('hook','speech','question','setup','bridge','reply','conflict','benefit','result'),speaker=S),['quote','intent'])),
                  gap=N, lead=N, trail=N, theme=E(*BG_THEMES), width=I,
                  downsample=E('0.25', '0.5', '1.0', 'auto'), quality=E('preview', 'final'),
                  captions=B,actor_mode=E('auto','off','story'),performance=E('natural','lively','restrained','creative'),omit_pages=env.array_of(I),reference=S,candidates=env.array_of(candidate), headlines=env.array_of(headline), alt_crop=N, refresh=B, apply=B, bottom_fade=N,caption_y=N,
                  corrections=env.array_of(env.obj(dict(original=S,replacement=S),['original','replacement']))), ['action'])


def enum_ratio():
    return {'type': 'string', 'enum': ['9:16', '16:9', '1:1', '3:4']}


def command(env, p, a):
    import live_media as lm
    action = a['action']
    creative = a.get('performance')=='creative'
    asr_rev='story-words-1' if creative else 'words-v1'
    if action == 'setup':
        return setup_model()
    if p is None:
        raise ValueError('请先 frame_open 打开素材')
    if action=='track':
        import tempfile,media_color
        m=p.pool[a.get('source','A01')]
        start=float(a.get('start',0));duration=min(float(m['duration'])-start,float(a.get('duration',10)))
        if not (0<=start<m['duration'] and .1<=duration<=30):raise ValueError('跟踪时段须位于素材内，长度 0.1 到 30 秒')
        job=dict(path=str(lm.verified(m)),start=start,duration=duration,chain=media_color.video_chain(m))
        tag='track-'+lm.digest([m['sha256'],job,'interaction-1'])
        video=p.folder/(tag+'.mp4');report=p.folder/(tag+'.json')
        cached=report.exists() and video.exists() and not a.get('refresh')
        if not cached:
            with tempfile.TemporaryDirectory(dir=p.folder) as td:
                tmp=Path(td);f=tmp/'job.json';f.write_text(json.dumps(job),'utf8')
                res=subprocess.run([str(lm.ai_python()),'-B',str(Path(__file__).with_name('interaction.py')),str(f)],stdin=subprocess.DEVNULL,capture_output=True,timeout=300)
                if res.returncode:raise ValueError('跟踪失败，请检查 Install-AI 依赖和视频。'+res.stderr.decode('utf8','replace')[-320:])
                (tmp/'track.mp4').replace(video);(tmp/'track.json').replace(report)
        brief=json.loads(report.read_text('utf8'))
        return dict(file=str(video),trace=str(report),cached=cached,**{k:v for k,v in brief.items()if k not in ('hands','objects')})
    if creative:
        import director_access
        director_access.require(p)
    if action == 'polish':
        source = a.get('source', 'A01')
        m = p.pool[source]
        if not m.get('audio'):
            raise ValueError('口播素材需要音轨')
        import auto_asr, media_color
        cache=p.folder/('portrait-asr-'+lm.digest([m['sha256'],'small',asr_rev])+'.json')
        if cache.exists():
            data=json.loads(cache.read_text('utf8'))
        else:
            cfg=dict(path=str(lm.verified(m)),spans=[],model='small',language='zh',full_segments=True,story=creative)
            ai=lm.ai_python()
            data=auto_asr.request_decode(ai,cfg) if ai.is_file() else None
            if not data and ai.is_file():
                import tempfile
                with tempfile.TemporaryDirectory(dir=p.folder) as td:
                    req=Path(td)/'in.json';result=Path(td)/'out.json'
                    media_color.write(req,cfg)
                    subprocess.run([str(ai),'-B',lm.ROOT/'runtime/auto_asr.py',req,result],stdin=subprocess.DEVNULL,capture_output=True,check=True,timeout=600)
                    data=json.loads(result.read_text('utf8'))
            if not data:data=auto_asr.decode(**cfg)
            if data.get('words'):media_color.write(cache,data)
        words = [dict(start=w['start'], end=w['end'], word=w.get('word', w.get('text', '')),
                      probability=w.get('probability')) for w in data.get('words', [])]
        plan = polish_plan(words, m['duration'], gap=a.get('gap', 0.42),
                           lead=a.get('lead', 0.10), trail=a.get('trail', 0.20))
        if creative:
            from creative import protect
            protect(plan,words,m['duration'],data.get('recheck'))
        plan['words'] = len(words)
        plan['text'] = ''.join(w['word'] for w in words)
        if not a.get('apply'):
            return dict(plan=plan['stats'], transcript=plan['text'], proposed=shots_from_keep(plan['keep'],words,m['duration']),removed=plan['dropped'][:80], keep=plan['keep'],
                        next='apply=true 提交精剪时间轴；随后 action=matte 抠像，action=render 合成')
        shots = shots_from_keep(plan['keep'], words, m['duration'])
        seq = []
        for s in shots:
            seq.append(dict(source=source, start=s['src_start'], end=s['src_end'],
                            caption=s['caption'], layout='solo', fit='auto', style='clean'))
        p.portrait = dict(p.portrait or {}, active=False,story_audio=creative, polish=plan['stats'])
        p.commit(seq, '口播精剪 · 去语气词/重复/长停顿')
        return dict(plan=plan['stats'], removed=plan['dropped'][:80], clips=len(seq),
                    duration=round(sum(c['end'] - c['start'] for c in seq), 3),
                    project=p.key, revision=p.version)
    if action == 'matte':
        source = a.get('source', 'A01')
        width = int(a.get('width', 540)); ratio = a.get('downsample', 0.5)
        ratio = 0.5 if ratio == 'auto' else float(ratio)
        if width not in (540, 720, 1080):
            raise ValueError('width 仅支持 540/720/1080')
        if ratio not in (0.25, 0.5, 1.0):
            raise ValueError('ratio 仅支持 0.25/0.5/1.0')
        stats, key = ensure_matte(env, p, source, width=width, ratio=ratio, refresh=bool(a.get('refresh')))
        p.portrait = dict(p.portrait or {}, matte=dict(stats, key=key, source=source))
        p.save()
        return dict(matte=dict(stats, key=key), source=source, width=width, ratio=ratio,
                    cached=bool(stats.get('cached')))
    if action in ('direct','render'):
        if action=='direct' and not a.get('reference'):raise ValueError('direct 需要本机参考片')
        if a.get('reference'):
            import director_access
            director_access.require(p)
        if not p.seq:
            raise ValueError('请先 action=polish apply=true 生成精剪时间轴')
        acting=a.get('performance')
        if creative and not (p.portrait or {}).get('story_audio'):raise ValueError('请用 performance=creative 重新 polish apply，保护原声及停顿')
        if acting and not a.get('reference'):raise ValueError('表演编导需要参考片')
        matte = (p.portrait or {}).get('matte')
        if acting:
            matte=dict(source=p.seq[0]['source'],key='original-105',path=None)
        if not matte:
            raise ValueError('请先 action=matte 生成人物透明层')
        src = matte.get('source', 'A01')
        if any(c['source'] != src for c in p.seq):
            raise ValueError('M11.2 抠像合成仅支持单一主素材')
        if matte.get('width', 540) not in (540, 720, 1080):
            raise ValueError('抠像层宽度无效')
        quality = a.get('quality', 'preview')
        width = 1080 if quality == 'final' else 540
        import media_color
        theme = a.get('theme', 'blur')
        m=p.pool[src]
        if not 0<=a.get('alt_crop',0)<=.25 or not .15<=a.get('caption_y',.74)<=.85 or not 0<=a.get('bottom_fade',0)<=.35:
            raise ValueError('检查裁剪、字幕高度和底部淡出范围')
        if not acting and matte.get('key')!=lm.digest([REV,MODEL_SHA,m['sha256'],m.get('media_key'),RVM_MODEL,int(matte['width']),float(matte['ratio']),0,None]):
            raise ValueError('素材或色彩信息已变，请重新抠像')
        speech=p.folder/('portrait-asr-'+lm.digest([m['sha256'],'small',asr_rev])+'.json')
        words=json.loads(speech.read_text('utf8'))['words'] if speech.exists() else []
        correction=a.get('corrections',[])
        for pair in correction:
            if not pair['original'].strip() or not pair['replacement'].strip() or len(pair['replacement'])>100:
                raise ValueError('字幕校对需提供原文及替换文本')
        shots = []
        t = 0.0
        for c in p.seq:
            d = c['end'] - c['start']
            shots.append(dict(src_start=c['start'], src_end=c['end'], timeline_start=round(t, 4),
                              duration=round(d, 4), caption=c.get('caption', '')))
            t += d
        for pair in correction:
            if not any(pair['original'] in shot['caption'] for shot in shots):raise ValueError('未找到需校对的字幕原文')
            for shot in shots:shot['caption']=shot['caption'].replace(pair['original'],pair['replacement'])
        out_dir = p.folder
        headlines=a.get('headlines',[])
        direction=None
        if a.get('candidates') and not a.get('reference'):raise ValueError('候选插图和录屏需搭配参考片')
        if a.get('reference'):
            if p.ratio!='9:16':raise ValueError('参考片编导当前支持 9:16')
            import portrait_direct
            pos=0;pages=[]
            for shot in shots:
                frames=round(shot['src_end']*FPS)-round(shot['src_start']*FPS)
                for lo,hi,text in word_pages(shot,frames,words,creative):
                    pages.append(((pos+lo)/FPS,(pos+hi)/FPS,' '.join(text.split())))
                pos+=frames
            if not pages:raise ValueError('口播未识别到字幕')
            if acting:
                import performance_edit
                direction=performance_edit.prep(p,a,m,shots,words,pages)
            else:
                direction=portrait_direct.prepare(p,a,pages)
                headlines=direction.pop('headlines')
            if creative:
                if m['color']['state']=='blocked' or quality=='final' and m['color']['state']=='pending':
                    if action=='render':raise ValueError('正式输出需用户确认色彩信息，请先用 frame_color 核对')
                direction['captions']=a.get('captions',True)
                if not direction['captions']:direction['layers']=[x for x in direction['layers'] if x['kind']!='caption']
                direction['audio_guard']=(p.portrait or {}).get('polish',{})
                if any(l['kind']=='presenter' for l in direction['layers']):
                    if m['color']['state']=='pending':
                        for l in direction['layers']:
                            if l['kind']=='presenter':l['cutout']=False
                    elif action=='render':
                        stats,key=ensure_matte(env,p,src)
                        matte=dict(stats,key=key)
            if action=='direct':return direction
        elif any(set(h)-{'anchor','text','accent','style','graphic','occurrence','span'} for h in headlines):
            raise ValueError('手工标题不能附带外部资产')
        render_key = lm.digest([backtype.REV,direction,headlines,a.get("captions",True),lm.font_info().get("sha256"),words,p.key, p.version, matte["key"], theme, int(width),p.ratio,a.get('caption_y',.74),a.get('alt_crop',0),a.get('bottom_fade',0),shots])[:10]
        out = out_dir / f'portrait-{quality}-{render_key}.mp4'
        layers_dir=out.with_suffix('.layers')
        missing_art=creative and not (layers_dir/'layers.json').is_file() or any(not (layers_dir/f'{role}{i}.png').is_file() for i in range(len(headlines)) for role in ('back','graphic','type'))
        if missing_art or (headlines and not (layers_dir/'layers.json').is_file()) or not out.is_file() or not out.with_suffix('.json').is_file() or a.get('refresh'):
            import tempfile
            with tempfile.TemporaryDirectory(dir=p.folder) as td:
                pending=Path(td)/'render.mp4'
                res = compose(shots, matte['path'], pending, td, src_path=lm.verified(m),color_chain=media_color.video_chain(m),words=words,
                              theme=theme, ratio=p.ratio,performance=direction if acting else None,headlines=headlines,captions=a.get("captions",True),layers_dir=layers_dir,
                              width=width, caption_y=a.get('caption_y', 0.74),
                              alt_crop=a.get('alt_crop', 0.0), font=lm.fontpath(),
                              bottom_fade=a.get('bottom_fade', 0))
                pending.replace(out)
                res.update(out=str(out),cached=False,direction=direction)
                media_color.write(out.with_suffix('.json'),res)
        else:
            res = dict(json.loads(out.with_suffix('.json').read_text('utf8')),cached=True,wall_seconds=0.0)
        p.video = out.name; p.output = out.name if quality == 'final' else p.output
        p.portrait = dict(p.portrait or {}, active=True, theme=theme, quality=quality, last=dict(res))
        p.update(); p.save()
        return dict(**res, project=p.key, revision=p.version, quality=quality, theme=theme,
                    matte=None if acting else dict(width=matte.get('width'), ratio=matte.get('ratio'), frames=matte.get('frames')),
                    file=str(out),manifest=str(layers_dir/'layers.json') if headlines or creative else None)
    raise ValueError('未知操作')
