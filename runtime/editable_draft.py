"""M10. Export an existing, checked timeline into a new, self-contained draft.

Only selected media reaches the draft. Screen sound and out-of-cut source
handles are excluded physically. Frame boundaries have one clock throughout.
"""
from __future__ import annotations

import ctypes as ct
import importlib.util
import json
import math
import os
from pathlib import Path
import shutil
import tempfile

import build_draft as jy
import live_media as lm
import media_color as color
import motion
import jy_native
import accelerate
from concurrent.futures import ThreadPoolExecutor
import copy
import spoken


FPS = 30
TRACKS = ['录屏', '人物', '合成画面', '人声', '配乐', '音效', '标题', '字幕']
DIRECT = {'solo', 'clean', 'split', 'pip', 'cover', 'focus', 'product'}


def us(frame):
    """Round absolute edges. Never accumulate per-shot rounding error."""
    return round(frame * 1_000_000 / FPS)


def video_args(path, alpha=False):
    codec = (['-c:v', 'prores_ks', '-profile:v', '4', '-pix_fmt', 'yuva444p10le',
              '-alpha_bits', '16', '-slices', '8', '-vendor', 'apl0'] if alpha else
             ['-c:v', 'libx264', '-preset', 'veryfast', '-crf', '16', '-pix_fmt', 'yuv420p'])
    return ['-an', '-sn', '-dn', '-map_metadata', '-1', '-map_chapters', '-1',
            '-threads', 6 if alpha and accelerate.enabled() else 4, *codec, *color.OUTPUT, path]


def panel(pool, shot, idx, count, W, H, folder, scratch, path, alpha):
    """Reuse the master renderer's crop, padding, grade, zoom and rounded mask."""
    with tempfile.TemporaryDirectory(dir=scratch) as tmp:
        td = Path(tmp)
        main = lm.grading.view(pool[shot['source']], shot, 'main', td, folder)
        screen = lm.grading.view(pool.get(shot['overlay']), shot, 'overlay', td, folder)
        args = [*lm.RESTRICT, '-threads', 2, '-ss', shot['start'], '-t',
                round(shot['end']-shot['start'], 4), '-i', lm.verified(main)]
        if screen:
            loop = ['-stream_loop', '-1'] if shot.get('loop') else []
            args += [*lm.RESTRICT, '-threads', 2, *loop, '-ss', shot['overlay_start'],
                     '-t', count / FPS + .2, '-i', lm.verified(screen)]
        graph, last = lm.compose(shot, main, screen, W, H, count, args, td, '',
                                 lm.wrap, lm.cues, isolated=idx)
        graph.append(f'[{last}]trim=end_frame={count},setpts=PTS-STARTPTS,setsar=1[v]')
        lm.ff(*args, '-filter_complex_threads', 2, '-filter_complex', ';'.join(graph),
              '-map', '[v]', '-frames:v', count, *video_args(path, alpha), cwd=td)


class MotionLayers:
    """Tap the native compositor at the screen/presenter boundary, before text."""
    def __init__(self, W, H, path):
        self.W, self.H, self.path = W, H, path
        self.engine = motion.native()
        self.visible = {'人物': [], '录屏': []}
        self.pixels = ct.create_string_buffer(W*H*3)
        self.matte = ct.create_string_buffer(W*H*3)
        self.fast = accelerate.enabled()
        self.rgba = ct.create_string_buffer(W*H*4) if self.fast else None
        ct.memset(self.matte, 255, W*H*3)
        self.dirty_y0, self.dirty_y1 = 0, H

    def open(self, stack, td):
        w, h = self.W, self.H
        if self.fast:
            # Single-plane straight RGBA -> YUVA444P10LE cuts pipe bandwidth by 33% and skips 6 filter passes.
            graph = 'scale=in_range=full:out_range=limited:out_color_matrix=bt709,format=yuva444p10le'
            args = ['-f', 'rawvideo', '-pix_fmt', 'rgba', '-video_size', f'{w}x{h}',
                    '-framerate', FPS, '-i', 'pipe:0', '-vf', graph, *video_args(self.path, True)]
        else:
            graph = (f'[0:v]format=gbrp,split=2[r][m];[r]crop={w}:{h}:0:0[rgb];'
                     f'[m]crop={w}:{h}:0:{h},extractplanes=g,negate[opacity];'
                     '[rgb][opacity]alphamerge,scale=in_range=full:out_range=limited:'
                     'out_color_matrix=bt709,format=yuva444p10le[v]')
            args = ['-f', 'rawvideo', '-pix_fmt', 'rgb24', '-video_size', f'{w}x{2*h}',
                    '-framerate', FPS, '-i', 'pipe:0', '-filter_complex_threads', 2,
                    '-filter_complex', graph, '-map', '[v]', *video_args(self.path, True)]
        self.writer = stack.enter_context(motion.pipe(args, True, td))

    def presenter(self, i, host, raw, a, b, shadow, light):
        for key, active in (('人物', raw is not None and a[5] > .001), ('录屏', b[5] > .001)):
            if active:
                ranges = self.visible[key]
                if not ranges or ranges[-1][1] != i:ranges.append([i, i+1])
                else:ranges[-1][1] = i+1
        w, h = self.W, self.H
        if self.fast:
            if self.dirty_y1 > self.dirty_y0:
                off = self.dirty_y0 * w * 3
                span = (self.dirty_y1 - self.dirty_y0) * w * 3
                ct.memset(ct.addressof(self.pixels) + off, 0, span)
                ct.memset(ct.addressof(self.matte) + off, 255, span)
                self.dirty_y0, self.dirty_y1 = h, 0
        else:
            ct.memset(self.pixels, 0, w*h*3)
            ct.memset(self.matte, 255, w*h*3)
        if raw is not None and a[5] > .001:
            x, y, pw, ph, radius, op = a[:6]
            pad = int(math.ceil(min(w, h) / 1080.0 * 136)) + 4
            self.dirty_y0 = max(0, int(math.floor(y - pad)))
            self.dirty_y1 = min(h, int(math.ceil(y + ph + pad)))
            target = .42 + (a[8]-.42)*motion.sat((ph/h-.76)/.24)
            params = motion.params(*a[:5], 1, *a[6:], .5, target, 0)
            self.engine.panel(self.pixels, w, h, raw, *host[1:], params)
            self.engine.depth(self.matte, w, h, motion.params(*a[:6], shadow, light))
            mask = motion.params(x+pw/2, y+ph/2, pw, ph, radius, op, 0, 0, 0, 0, 0)
            self.engine.shape(self.matte, w, h, mask)
        if self.fast:
            self.engine.packRgba(self.rgba, self.pixels, self.matte, w, h)
            self.writer.write(self.rgba)
        else:
            self.writer.write(self.pixels)
            self.writer.write(self.matte)


def animated(pool, c, previous, count, W, H, scratch, base, front):
    layers = MotionLayers(W, H, front)
    with tempfile.TemporaryDirectory(dir=scratch) as tmp:
        args = ['-f', 'rawvideo', '-pix_fmt', 'rgb24', '-video_size', f'{W}x{H}',
                '-framerate', FPS, '-i', 'pipe:0', '-vf',
                'scale=in_range=full:out_range=limited:out_color_matrix=bt709,format=yuv420p',
                *video_args(base)]
        motion.stream(pool, c, previous, count, W, H, args, Path(tmp), layers=layers)
    return layers.visible


def caption_mode(c):
    s = c.get('motion', {})
    pack = s.get('pack', {})
    if not c.get('caption') or pack.get('captions') == 'off':return 'off'
    if 'pack' not in s and (c['layout']=='clean' or s.get('strip') is False):return 'off'
    if (s.get('columns') or pack.get('captions','still') != 'still' or
        pack.get('highlight','off') != 'off' or pack.get('pop','off') != 'off' or
        (not s and c.get('style') == 'accent')):return 'baked'
    return 'editable'


def fallback(c, previous, pool):
    s = c.get('motion', {})
    pack = s.get('pack', {})
    if c['layout'] not in DIRECT:return '信息卡、对比或复合布局保留原画面'
    if not pool[c['source']]['w'] and not c['overlay']:return '纯音频口播保留原画布'
    if caption_mode(c) == 'baked':return '原字幕含特殊样式或动画，保留合成字幕'
    if any(c.get(k) for k in ('_early','_return','_enter')):return '跨镜人物与录屏衔接'
    if previous and (previous.get('overlay') != c['overlay'] or previous['motion'].get('columns')):
        return '上一镜有不同的录屏或分栏，保留跨镜过渡'
    if (s.get('columns') or s.get('headline') or s.get('kicker') or
        pack.get('mascot','off') != 'off' or
        any(pack.get(key) for key in ('stage','marks','auto_marks','kicker','title','brand','badge','step'))):
        return '包装、标注或画布遮罩保留在画面内'
    if s and c.get('title') and c['title'] != c['caption']:return '保留动态标题位置'
    if s and c['overlay'] and c['layout'] not in ('pip','split','focus') and previous:
        return '保留跨布局运镜'
    return ''


class Builder:
    def __init__(self, pool, seq, folder, scratch, ratio, revision):
        self.pool, self.seq = pool, seq
        self.folder, self.scratch = folder, scratch
        self.media = scratch / 'media'
        self.media.mkdir()
        self.ratio = ratio
        self.W, self.H = lm.RATIOS[ratio]
        self.bounds = list(lm.frames_at(seq))
        self.frames = self.bounds[-1][1]
        self.job = dict(format='frame.jy/1', name='Live-M10', mode='editable',
                        canvas=[self.W,self.H], duration=us(self.frames),
                        tracks=TRACKS, clips=[], assets={}, warnings=[])
        self.timeline = dict(format='frame.timeline/1', revision=revision, fps=FPS,
                             canvas=self.job['canvas'], ratio=ratio, frames=self.frames,
                             duration_us=us(self.frames), sample_rate=48000, shots=[],
                             clock='[start, end)', client_verified=False)

    def add(self, track, kind, start, end, path=None, rect=None, offset=0, volume=0,
            text='', y=None, alpha=False, shot=None, size=7.):
        x, top, w, h = rect or (0, 0, self.W, self.H)
        scale = max(w/self.W, h/self.H)
        d = us(end) - us(start)
        name = path.name if path else None
        if path and name not in self.job['assets']:
            video = kind == 'video'
            self.job['assets'][name] = dict(w=w if video else 0, h=h if video else 0,
                duration=d if video else us(self.frames), bytes=path.stat().st_size,
                has_audio=not video, alpha=alpha, sha256=color.sha256(path),
                frames=end-start if video else self.frames)
        clip = dict(track=track, kind=kind, file=name, rect=[x,top,w,h], start=us(start),
                    duration=d, length=d, volume=volume, x=(2*x+w)/self.W-1,
                    y=1-(2*top+h)/self.H if y is None else 1-2*y,
                    sx=scale, sy=scale, zoom=1, dx=0, dy=0, hidden=False, text=text,
                    size=size, shot=shot, **{'in':us(offset)})
        self.job['clips'].append(clip)

    def render(self, i):
        c, (a,b) = self.seq[i], self.bounds[i]
        n, ident = b-a, c['id']
        prev = motion.adjacent(self.seq, i)
        s, ref = c.get('motion',{}), c['overlay']
        mode, reason = caption_mode(c), fallback(c, prev, self.pool)
        row = dict(id=ident, frames=[a,b], target_us=[us(a),us(b)], audio_samples=[a*1600,b*1600],layout=c['layout'],
                   source=c['source'], source_us=[round(c['start']*1e6), round(c['end']*1e6)],
                   masked=bool(self.pool[c['source']].get('masked')), caption_mode=mode,
                   mode='baked' if reason else 'editable', reason=reason, layers=[], cues=[])
        self.timeline['shots'].append(row)
        if ref:
            row['overlay'] = dict(source=ref, source_in_us=round(c['overlay_start']*1e6),
                                  masked=bool(self.pool[ref].get('masked')),
                                  runs=s.get('_screen_runs',[]), intro_frames=s.get('_screen_intro',0),
                                  stage_delay=s.get('stage_delay',0), loop=bool(c.get('loop')))
            if not s.get('_screen_runs') and not c.get('loop'):
                row['overlay']['source_out_us']=min(round(self.pool[ref]['duration']*1e6),
                    row['overlay']['source_in_us']+us(b)-us(a))
        def video(track,path,rect=None,alpha=False):
            self.add(track,'video',a,b,path,rect,alpha=alpha,shot=ident)
            row['layers'].append(dict(track=track, file=path.name, alpha=alpha,
                                      rect=list(rect or (0,0,self.W,self.H))))
        if reason or (s and (not ref or c['layout'] in ('cover','product') or not self.pool[c['source']]['w'])):
            # Render from verified, current media in a fresh cache. Do not reuse
            # a stale pre-redaction video or recreate titles when hiding speech.
            plate = dict(c, _draft_clean=True) if mode=='editable' else c
            original,_ = lm.shot(self.pool, plate, self.scratch, 1080, n, self.ratio, prev)
            path = self.media / (ident + '-plate.mov')
            lm.ff('-i', original, '-map','0:v:0','-an','-sn','-dn','-map_metadata','-1',
                  '-map_chapters','-1','-c:v','copy',path)
            video('合成画面' if reason else ('录屏' if ref else '人物'),path)
        elif s:
            base, front = [self.media / (ident+'-'+k+'.mov') for k in ('screen','host')]
            visible = animated(self.pool,c,prev,n,self.W,self.H,self.scratch,base,front)
            row['visible_frames'] = {k:[[a+x,a+y] for x,y in v] for k,v in visible.items()}
            video('录屏',base)
            if visible['人物']:video('人物',front,alpha=True)
        else:
            boxes = lm.boxes(c,self.ratio)
            for idx in (1,0):
                if not boxes[idx]:continue
                path = self.media / (ident + ('-screen.mov' if idx else '-host.mov'))
                alpha = c['layout']=='pip' and idx==0
                panel(self.pool,c,idx,n,self.W,self.H,self.folder,self.scratch,path,alpha)
                video('录屏' if idx else '人物',path,boxes[idx],alpha)
            if c['title'] and c['title']!=c['caption'] and c['layout']!='clean':
                self.add('标题','text',a,b,text=c['title'],y=.068 if c['layout']=='pip' else .15,
                         size=8.,shot=ident)
        if mode=='editable':
            pack=s.get('pack',{})
            center=pack.get('caption_y',spoken.baseline(c,self.W,self.H))
            row['caption_y']=center
            for left,right,text in lm.cues(c,n):
                row['cues'].append(dict(frames=[a+left,a+right],text=text))
                self.add('字幕','text',a+left,a+right,text=text,y=center,
                         size=spoken.jianying_size(text,self.W,self.H,pack.get('scale',1.)),shot=ident)

    def audio(self, target):
        """One 48 kHz speech file referenced by independently trimmable cuts."""
        seq,pool,folder = self.seq,self.pool,self.folder
        stem, speech = lm.voice.bundle(pool,seq,folder,target)
        gain, beats = 1, None
        if lm.soundtrack.enabled(seq):
            _, mix = lm.soundtrack.mix(pool,seq,folder,stem,speech,target)
            music = mix['music']
            gain = music['gain']
            path = self.media/'music.wav'
            shutil.copyfile(folder/'Voice'/music['bed'],path)
            self.add('配乐','audio',0,self.frames,path,volume=gain)
            if music.get('source') and music.get('beat_sync'):
                beats = lm.sound_design.detect_beats(pool,music['source'],folder,
                    duration=max(2.,self.frames/FPS)).get('beats')
        if lm.sound_design.enabled(seq):
            fx,meta=lm.sound_design.build_sfx_stem(pool,seq,folder,speech['samples'],self.ratio,
                                                  speech_wav=stem,beats=beats)
            if fx and meta.get('count'):
                path = self.media/'sfx.wav'
                shutil.copyfile(fx,path)
                self.add('音效','audio',0,self.frames,path,volume=gain)
        path = self.media/'dialogue.wav'
        shutil.copyfile(stem,path)
        for c,(a,b) in zip(seq,self.bounds):
            self.add('人声','audio',a,b,path,offset=a,volume=gain,shot=c['id'])
        self.timeline['audio'] = dict(samples=speech['samples'], profiles=speech['profile'],
                                     target_lufs=target, source='timeline')
        self.job['warnings'] += speech.get('warnings',[])


def verify_files(job, root):
    """Validate every exported stream, including silence and frame counts."""
    media = root/'media'
    if set(p.name for p in media.iterdir()) != set(job['assets']):
        raise ValueError('草稿目录有非计划素材或素材缺失')
    def check_file(item):
        name,m=item
        videos = audio = alpha = 0
        path = jy.resolve_media(media, name)
        if path.stat().st_size!=m['bytes'] or color.sha256(path)!=m['sha256']:
            raise ValueError('分轨素材校验失败 '+name)
        streams = json.loads(color.run('ffprobe','-v','error',*lm.RESTRICT,
            '-show_streams','-of','json',path))['streams']
        if len(streams)!=1:raise ValueError('每个草稿素材必须只含一条流 '+name)
        stream = streams[0]
        if m['w']:
            videos += 1
            if (stream['codec_type']!='video' or int(stream.get('nb_frames',0))!=m['frames']
                or stream.get('avg_frame_rate')!='30/1' or (stream.get('width'),stream.get('height'))!=(m['w'],m['h'])):
                raise ValueError('视频流、帧数或分辨率不匹配 '+name)
            if m['alpha']:
                if not stream.get('pix_fmt','').startswith(('yuva','rgba','argb','gbrap')):
                    raise ValueError('人物透明通道缺失 '+name)
                alpha += 1
        else:
            audio += 1
            if (stream['codec_type']!='audio' or stream.get('sample_rate')!='48000'
                or int(stream.get('duration_ts',0))!=m['frames']*1600):
                raise ValueError('音频时钟或采样点数不一致 '+name)
        return videos,audio,alpha
    count=lm.workers(len(job['assets']),'light') if accelerate.enabled() else 1
    with ThreadPoolExecutor(max_workers=count) as ex:
        results=list(ex.map(check_file,job['assets'].items()))
    videos,audio,alpha=map(sum,zip(*results))
    return dict(video_only_files=videos, audio_only_files=audio, alpha_files=alpha,
                media_sha256=True, sample_rate=48000, fps=FPS, client_verified=False)


def verify_tracks(job, content, dest):
    """Match each segment by lane, order, actual file, timing and text."""
    lanes = {k:[c for c in job['clips'] if c['track']==k] for k in job['tracks']}
    names = [k for k,v in lanes.items() if v]
    if [t['name'] for t in content['tracks']]!=names:
        raise ValueError('草稿分轨名称或顺序与计划不符')
    materials = {m['id']:m for k in ('videos','audios','texts') for m in content['materials'].get(k,[])}
    if content.get('duration')!=job['duration']:raise ValueError('草稿总时长与时间轴不符')
    config=content['canvas_config']
    if content['fps']!=FPS or [config['width'],config['height']]!=job['canvas']:
        raise ValueError('草稿帧率或画幅错误')
    for t in content['tracks']:
        expected = lanes[t['name']]
        if len(expected)!=len(t['segments']):raise ValueError('草稿分轨片段数不一致')
        for c,seg in zip(expected,t['segments']):
            if t['type']!=c['kind'] or seg['target_timerange']!=jy.tr(c['start'],c['duration']):
                raise ValueError('草稿剪点不符 '+t['name'])
            m=materials[seg['material_id']]
            if c['kind']=='text':
                if json.loads(m['content'])['text']!=c['text'] or seg.get('common_keyframes'):
                    raise ValueError('静态文字不符')
            else:
                if Path(m['path']).resolve()!=(dest/'media'/c['file']).resolve():
                    raise ValueError('草稿引用了工程外素材或错误素材')
                if c['kind']=='video' and seg.get('volume')!=0:
                    raise ValueError('视频原声未静音')
                source=seg['source_timerange']
                if source['start']!=c['in'] or abs(source['duration']-c['length'])>1000:
                    raise ValueError('草稿素材入出点错误')
            if c['kind']!='audio':
                geo=seg['clip']
                for axis in ('x','y'):
                    if (abs(geo['transform'][axis]-c[axis])>.00001 or
                        abs(geo['scale'][axis]-c['s'+axis])>.00001):
                        raise ValueError('草稿分层位置或缩放错误')
    return names


def publish(builder, engine):
    job, timeline, scratch = builder.job, builder.timeline, builder.scratch
    types = jy.check(job, builder.media)
    job['tracks'] = [track for track in TRACKS if track in types]
    root = builder.folder/'Drafts'
    root.mkdir(exist_ok=True)
    name = 'zhenxuv-'+jy.uid()[:12]
    final = root/name
    if final.exists():raise FileExistsError(name)
    staged = scratch/name
    warnings = job['warnings']
    create = jy.build_sdk if engine=='sdk' else jy.compatibility
    create(job,scratch,name,types,builder.media,warnings)
    report = jy.verify(job,staged)
    check = verify_files(job,staged)
    content = jy.read(staged/'draft_content.json')
    metadata = jy.read(staged/'draft_meta_info.json')
    # Jianying closes gaps on import when the screen is the main track.
    content.setdefault('config',{})['maintrack_adsorb']=False
    tracks = verify_tracks(job,content,staged)
    # SDK metadata templates and local material paths refer to the temporary
    # assembly area. Publish only after checking, by a same-volume rename.
    for group in ('videos','audios'):
        for material in content['materials'].get(group,[]):
            material['path'] = (final/'media'/Path(material['path']).name).as_posix()
            if group=='videos':material['has_audio']=False
    metadata.update(draft_id=content['id'],draft_name=name,draft_fold_path=final.as_posix(),
                    draft_root_path=root.as_posix(),tm_duration=job['duration'])
    jy.write(staged/'draft_content.json',content)
    jy.write(staged/'draft_meta_info.json',metadata)
    verify_tracks(job,jy.read(staged/'draft_content.json'),final)
    check.update(exact_cut_times=True,track_order=tracks,native_points=jy_native.verify(job,content))
    baked = [s['id'] for s in timeline['shots'] if s['mode']=='baked']
    if baked:warnings.append('已逐镜预合成 '+str(len(baked))+' 镜，原因见 zhenxuv-timeline.json。')
    if check['alpha_files']:warnings.append('透明人物采用 ProRes 4444，请在目标客户端检查透明度、位置和缩放。')
    warnings.append('只包含剪辑使用的画面与独立音轨。请复核遮挡、文字、原声和客户端排版。')
    report.update(mode='editable', path=str(final), engine=engine, revision=timeline['revision'],
                  timeline=str(final/'zhenxuv-timeline.json'), editable_shots=len(timeline['shots'])-len(baked),
                  baked_shots=len(baked), baked_ids=baked, verification=check,
                  warnings=list(dict.fromkeys(warnings)))
    timeline.update(tracks=tracks,verification=check)
    jy.write(staged/'zhenxuv-timeline.json',timeline)
    jy.write(staged/'zhenxuv-plan.json',job)
    jy.write(staged/'zhenxuv-report.json',report)
    os.rename(staged, final)
    return report


def export(pool, seq, folder, engine='auto', ratio='9:16', target=-16, revision=None, progress=None, keyframes=None):
    if engine not in ('auto','compat','sdk'):raise ValueError('无效草稿引擎')
    if engine=='auto':engine='sdk' if importlib.util.find_spec('pyJianYingDraft') else 'compat'
    if engine=='sdk' and not importlib.util.find_spec('pyJianYingDraft'):
        raise ValueError('未安装剪映 SDK，请安装后重试或明确使用 compat')
    if not seq:raise ValueError('需要已有时间轴')
    if any(c.get('id')!=f'S{i:03d}' for i,c in enumerate(seq,1)):
        raise ValueError('时间轴镜头编号错误，请重新打开并检查工程')
    folder=Path(folder).resolve()
    refs=sorted({key for c in seq for key in (c['source'],c['overlay']) if key})
    lm.grading.verify(seq,pool,folder)
    pool=color.working_pool(pool,refs,folder,False)
    for key in refs:
        m=pool[key]
        if m.get('masked'):
            # Refuse a dangling/incorrect mask binding. Never dereference the
            # historical original or silently rebuild it during draft export.
            path=Path(m['path']).resolve()
            if (path.parent!=(folder/'Screen').resolve() or not path.stem.startswith('masked-')
                or not path.with_suffix('.json').is_file() or
                jy.read(path.with_suffix('.json')).get('sha256')!=m['sha256']):
                raise ValueError('遮挡素材或校验记录已失效，请重新检查 '+key)
    seq=lm.handoff.prepare(seq,pool,ratio)
    with tempfile.TemporaryDirectory(dir=folder,prefix='layers-') as tmp:
        build=Builder(pool,seq,folder,Path(tmp),ratio,revision)
        limit=lm.workers(len(seq)+1,'heavy' if any(c.get('motion') for c in seq) else 'medium') if accelerate.enabled() else 1
        if limit==1:
            for i,c in enumerate(seq):
                if progress:progress(i,len(seq)+2,'拆分画面 · '+c['id'])
                build.render(i)
            build.audio(target)
        else:
            # IDs make filenames disjoint. Isolate mutable job, timeline and scratch.
            def produce(i):
                part=copy.copy(build)
                part.scratch=build.scratch/('task-'+str(i))
                part.scratch.mkdir()
                part.job=dict(build.job,clips=[],assets={},warnings=[])
                part.timeline=dict(build.timeline,shots=[])
                if i==len(seq):part.audio(target)
                else:part.render(i)
                return part
            with ThreadPoolExecutor(max_workers=limit) as ex:
                tasks=[ex.submit(produce,i) for i in [len(seq),*range(len(seq))]]
                for i,t in enumerate(tasks[1:]+tasks[:1]):
                    part=t.result()
                    if progress:progress(i,len(seq)+2,'合并分轨 · '+str(i+1))
                    build.job['clips'].extend(part.job['clips'])
                    build.job['warnings'].extend(part.job['warnings'])
                    build.job['assets'].update(part.job['assets'])
                    build.timeline['shots'].extend(part.timeline['shots'])
                    if 'audio' in part.timeline:build.timeline['audio']=part.timeline['audio']
        build.timeline['workers']=limit
        jy_native.apply(build,keyframes)
        if progress:progress(len(seq)+1,len(seq)+2,'复核草稿素材与剪点')
        return publish(build,engine)
