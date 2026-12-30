"""M18.1 True Multi-Layer Editable 1.9.10 Visual Project Exporter (Hyperframes / Kanvis Schema v1).

Generates genuine Z-ordered editable layers per shot instead of flattening everything into actor-N.mp4:
- L01: Environment Background video track (`sXX-bg.mp4`, with editable blur/brightness effects)
- L02: Studio Ambient Depth Fill plate (`ambient-fill.png`, RGBA image layer)
- L03: Behind-Person Environment Typography (`sXX-envtext-K`, native text layers BEFORE L05!)
- L04: Extracted Product Cutouts & Evidence Cards (`sXX-obj-K.png`, RGBA PNG image layers!)
- L05: Person Foreground Silhouette (`sXX-person.webm`, VP9 yuva420p transparent video layer!)
- L08: Foreground Emphasis Typography / Callout Pills (`sXX-accent-K`, native text layers!)
- L09: Paginated Spoken Subtitles (`line-K`, native text layers!)
- A01..A03: Independent Voice (`voice.wav`), SFX (`sfx.wav`), and Stepped BGM (`bgm.wav`) audio tracks!
"""
from __future__ import annotations
from pathlib import Path
import json
import subprocess as sp
import cv2 as cv
import numpy as np
from PIL import Image
from editor177 import seed
from studio import label, paste
from tokens18 import CANVAS_W as W, CANVAS_H as H


def _write_ambient_png(dest: Path) -> None:
    yy, xx = np.ogrid[:H, :W]
    nx = (xx - W * 0.5) / (W * 0.58)
    ny = (yy - H * 0.42) / (H * 0.56)
    r2 = np.clip(nx * nx + ny * ny, 0.0, 1.45)
    top_veil = np.clip((0.38 - yy / H) * 1.1, 0.0, 0.40)
    alpha = np.clip((r2 * 0.32 + top_veil) * 235.0, 0, 210).astype(np.uint8)
    rgba = np.zeros((H, W, 4), dtype=np.uint8)
    rgba[:, :, 0] = 18
    rgba[:, :, 1] = 16
    rgba[:, :, 2] = 24
    rgba[:, :, 3] = alpha
    Image.fromarray(rgba).save(dest, format='PNG', compress_level=3)


class Project:
    def __init__(self, out: Path, font: str):
        self.d = Path(out) / 'visual'
        self.media = self.d / 'media'
        self.media.mkdir(parents=True, exist_ok=True)
        self.assets = []
        self.z_layers = []   # Ordered bottom -> top for Hyperframes DOM Z-stack
        self.caps = []
        self.audio_layers = []
        self.font = font
        self.shot_idx = 0
        self._ambient_ready = False
        self._bg_proc = None
        self._fg_proc = None
        self._layered_mode = False
        self._panes212 = None
        self.current = []

    def _register_asset(self, asset_id: str, name: str, kind: str, rel_path: str, mime: str, duration_frames: int | None = None) -> None:
        if any(a['id'] == asset_id for a in self.assets):
            return
        entry = {
            'id': asset_id,
            'kind': kind,
            'name': name[:140],
            'relativePath': rel_path,
            'mimeType': mime,
        }
        if duration_frames is not None and kind in ('video', 'audio'):
            entry['durationMs'] = max(33, round(duration_frames * 1000 / 30))
        self.assets.append(entry)

    def _make_layer(
        self,
        layer_id: str,
        name: str,
        kind: str,
        start_f: int,
        dur_f: int,
        x: int = 0,
        y: int = 0,
        w: int = W,
        h: int = H,
        rotation: float = 0.0,
        opacity: float = 1.0,
        **extra,
    ) -> dict:
        allowed = ['startFrame', 'durationFrames', 'visible', 'locked']
        if kind != 'audio':
            allowed += ['x', 'y', 'width', 'height', 'rotation', 'opacity', 'transitionIn', 'transitionOut', 'effects']
        if kind in ('video', 'audio'):
            allowed += ['mediaStartFrame']
        if kind in ('video', 'image'):
            allowed += ['borderRadius', 'objectFit']
        if kind == 'text':
            allowed += ['text', 'textStyle', 'backgroundOpacity']
        return {
            'id': layer_id,
            'name': name[:150],
            'kind': kind,
            'startFrame': int(start_f),
            'durationFrames': max(1, int(dur_f)),
            'x': int(round(x)),
            'y': int(round(y)),
            'width': int(round(w)),
            'height': int(round(h)),
            'rotation': round(float(rotation), 2),
            'opacity': round(float(np.clip(opacity, 0.0, 1.0)), 3),
            'visible': True,
            'deleted': False,
            'locked': False,
            'allowedEdits': list(dict.fromkeys(allowed)),
            **extra,
        }

    def start(self, e: dict):
        self.shot_idx += 1
        sid = f's{self.shot_idx:02d}'
        self._event212=e
        self.current = []
        n = e['end'] - e['start']
        at = e['at']
        layers = e.get('layers', [])
        has_depth = any(l.get('op') == 'depth' for l in layers)
        self._layered_mode = has_depth

        # L09: Spoken Subtitles (independent editable text layers)
        if e.get('layout19'):
            from layout19 import captions,FAMILY
            for i,j,bitmap,s in captions(e):
                if j<=i:continue
                self.current.append((i,j,bitmap,s['cy'],s['cx'],s))
                cid=f'line-{len(self.caps)+1:02d}'
                if s.get('runs207'):
                    from layout19 import face
                    xpos=s['cx']-s['box'][2]/2
                    for part,sz,wt in s['runs207']:
                        width=round(face(sz,wt).getlength(part))
                        color=s['accent207'] if part==s['emphasis207'] else s['color']
                        self.caps.append(self._make_layer(f'line-{len(self.caps)+1:02d}','L09 口播字幕 · '+part,'text',at+i,j-i,
                            x=xpos-6,y=s['cy']+.37*(s['size']-sz)-.71*sz,w=width+12,h=1.42*sz,text=part,
                            textStyle=dict(fontFamily=FAMILY,fontSize=sz,fontWeight=wt,color=color,textAlign='center')))
                        xpos+=width+10
                    continue
                self.caps.append(self._make_layer(cid,'L09 口播字幕 · '+s['text'],'text',at+i,j-i,
                    x=s['cx']-min(468,s['cx']-32,1048-s['cx']),y=s['cy']-48,w=2*min(468,s['cx']-32,1048-s['cx']),h=96,text=s['text'],
                    **(dict(backgroundOpacity=.45) if s.get('smoke11') else {}),
                    textStyle=dict(**(dict(backgroundColor='#15191E') if s.get('smoke11') else {}),fontFamily=FAMILY,fontSize=s['size'],fontWeight=s['weight'],color=s['color'],textAlign='center')))
        for a, b, text in ([] if e.get('layout19') else e['lines']):
            i = max(0, round(a * 30) - e['start'])
            j = min(n, round(b * 30) - e['start'])
            if j <= i:
                continue
            size = min(60, 920 // max(1, len(text)))
            self.current.append((i, j, label(text, self.font, size, '#fffdf9', 3),1420,540,{}))
            cid = f'line-{len(self.caps) + 1:02d}'
            self.caps.append(self._make_layer(
                cid,
                f'L09 口播字幕 · {text}',
                'text',
                at + i,
                j - i,
                x=38,
                y=1358,
                w=1004,
                h=124,
                text=text,
                textStyle={'fontSize': size, 'color': '#fffdf9', 'textAlign': 'center', 'fontWeight': 600},
            ))

        if has_depth:
            # L01: Environment Background MP4
            bg_id = f'{sid}-L01-bg'
            bg_file = self.media / f'{bg_id}.mp4'
            self._register_asset(bg_id, f'{sid} · L01 原始环境背景 ({e["take"]})', 'video', f'media/{bg_id}.mp4', 'video/mp4', n)
            self.z_layers.append(self._make_layer(
                bg_id,
                f'{sid} · L01 环境背景 ({e["take"]})',
                'video',
                at,
                n,
                assetId=bg_id,
                mediaStartFrame=0,
                effects={'blur': 0, 'brightness': 1.0},
            ))
            self._bg_proc = sp.Popen(
                ['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-s', f'{W}x{H}', '-r', '30', '-i', '-',
                 '-vf', 'scale=out_color_matrix=bt709:out_range=tv,format=yuv420p', '-colorspace', 'bt709',
                 '-c:v', 'libx264', '-preset', 'veryfast', '-threads', '2', '-crf', '16', str(bg_file)],
                stdin=sp.PIPE,
            )

            # L02: Ambient Studio Fill Plate (shared RGBA PNG)
            if not self._ambient_ready:
                _write_ambient_png(self.media / 'ambient-fill.png')
                self._register_asset('ambient-fill', 'L02 环境光影补全层', 'image', 'media/ambient-fill.png', 'image/png')
                self._ambient_ready = True
            self.z_layers.append(self._make_layer(
                f'{sid}-L02-fill',
                f'{sid} · L02 环境光影补全',
                'image',
                at,
                n,
                opacity=0.45,
                assetId='ambient-fill',
                objectFit='fill',
            ))

            # L03: Behind-Person Environment Dynamic Typography (placed BEFORE L05 in editableLayers!)
            for j, l in enumerate(layers):
                if l.get('op') == 'type' and l.get('behind'):
                    self._append_text_layer(f'{sid}-L03-backtype-{j}', f'{sid} · L03 背后动态大字 · {l["text"]}', l, at, n)

            # L05 (+ L06 rim): Person Foreground Transparent WebM (VP9 yuva420p!)
            fg_id = f'{sid}-L05-person'
            fg_file = self.media / f'{fg_id}.webm'
            self._register_asset(fg_id, f'{sid} · L05 人物主体抠像 ({e["take"]})', 'video', f'media/{fg_id}.webm', 'video/webm', n)
            self.z_layers.append(self._make_layer(
                fg_id,
                f'{sid} · L05 人物主体 ({e["take"]})',
                'video',
                at,
                n,
                assetId=fg_id,
                mediaStartFrame=0,
            ))
            self._fg_proc = sp.Popen(
                ['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'bgra', '-s', f'{W}x{H}', '-r', '30', '-i', '-',
                 '-c:v', 'libvpx-vp9', '-pix_fmt', 'yuva420p', '-deadline', 'realtime', '-cpu-used', '6',
                 '-crf', '22', '-b:v', '0', '-auto-alt-ref', '0', '-threads', '3', str(fg_file)],
                stdin=sp.PIPE,
            )
        else:
            # Unlayered clean shot: single L01/L05 base video track + independent L04/L08/L09 overlays
            vid_id = f'{sid}-base'
            vid_file = self.media / f'{vid_id}.mp4'
            self._register_asset(vid_id, f'{sid} · 画面主轨 ({e["take"]})', 'video', f'media/{vid_id}.mp4', 'video/mp4', n)
            self.z_layers.append(self._make_layer(
                vid_id,
                f'{sid} · {e["take"]} · {(e["lines"][0][2][:18] if e["lines"] else "现场原景")}',
                'video',
                at,
                n,
                assetId=vid_id,
                mediaStartFrame=0,
            ))
            self._bg_proc = sp.Popen(
                ['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-s', f'{W}x{H}', '-r', '30', '-i', '-',
                 '-vf', 'scale=out_color_matrix=bt709:out_range=tv,format=yuv420p', '-colorspace', 'bt709',
                 '-c:v', 'libx264', '-preset', 'veryfast', '-threads', '3', '-crf', '15', str(vid_file)],
                stdin=sp.PIPE,
            )
            self._fg_proc = None

        if e.get('stack212',{}).get('mode') in ('mixed','contact','object','document','extracted','performance'):
            from panel212 import ProjectLayers
            self._panes212=ProjectLayers(self,e,sid)

        # L04: Product Cutout / Evidence Card RGBA PNG layers (above L05)
        crop_tiles = e.get('_crop_tiles', {})
        for j, l in enumerate(layers):
            if l.get('op') == 'crop' and j in crop_tiles:
                self._append_crop_layer(f'{sid}-L04-obj-{j}', f'{sid} · L04 实物/证据图层', l, crop_tiles[j], at, n)

        # L08: Foreground Emphasis Typography / Callout Pills (above L05 & L04)
        for j, l in enumerate(layers):
            if l.get('op') == 'type' and not l.get('behind'):
                self._append_text_layer(f'{sid}-L08-accent-{j}', f'{sid} · L08 强调文字 · {l["text"]}', l, at, n)

    def _append_text_layer(self, lid: str, title: str, l: dict, shot_at: int, shot_n: int) -> None:
        la = max(0, min(shot_n - 1, round(float(l['a']) * 30)))
        lb = max(la + 1, min(shot_n, round(float(l['b']) * 30)))
        ks = l.get('keys') or [[0.0, l.get('x', 0.5), l.get('y', 0.5), 1.0, 0.0, 1.0]]
        _, nx, ny, nz, rot, op = max(ks, key=lambda row: (float(row[5]), float(row[3])))
        op = max(0.85, float(op)) if any(float(r[5]) > 0.5 for r in ks) else float(op)
        sz = max(24, round(int(l.get('size', 90)) * float(nz)))
        txt = l['text']
        tw = min(W - 40, max(140, round(len(txt) * sz * 1.12 + sz * 1.4)))
        th = max(72, round(sz * 1.56))
        px = max(0, min(W - tw, round(nx * W - tw / 2)))
        py = max(0, min(H - th, round(ny * H - th / 2)))
        style = {
            'fontSize': sz,
            'color': l.get('color', '#FFFFFF'),
            'textAlign': 'center',
            'fontWeight': 800,
        }
        style['fontFamily']='Noto Sans SC'
        if l.get('style')=='editorial19':
            style['fontWeight']=l['weight']
            if l.get('serif11'):style['fontFamily']='Noto Serif SC'
            _,_,w,h=l['design_box']
            tw,th=w+32,h+32
            px,py=round(nx*W-tw/2),round(ny*H-th/2)
        extra = {
            'text': txt,
            'textStyle': style,
            'transitionIn': {'type': 'fade', 'durationMs': 180},
            'transitionOut': {'type': 'fade', 'durationMs': 160},
        }
        if l.get('pill') or l.get('style') == 'tag':
            style['backgroundColor'] = '#F9F1DF' if l.get('style')=='tag' else '#16151E'
            extra['backgroundOpacity'] = 0.88
            extra['borderRadius'] = f'{th // 2}px'
        self.z_layers.append(self._make_layer(lid, title, 'text', shot_at + la, lb - la, x=px, y=py, w=tw, h=th, rotation=rot, opacity=op, **extra))

    def _append_crop_layer(self, lid: str, title: str, l: dict, bgra: np.ndarray, shot_at: int, shot_n: int) -> None:
        png_path = self.media / f'{lid}.png'
        rgba = bgra[:, :, [2, 1, 0, 3]]
        Image.fromarray(rgba).save(png_path, format='PNG', compress_level=3)
        self._register_asset(lid, title, 'image', f'media/{lid}.png', 'image/png')
        la = max(0, min(shot_n - 1, round(float(l['a']) * 30)))
        lb = max(la + 1, min(shot_n, round(float(l['b']) * 30)))
        ks = l.get('keys') or [[0.0, 0.5, 0.5, 1.0, 0.0, 1.0]]
        _, nx, ny, nz, rot, op = max(ks, key=lambda row: (float(row[5]), float(row[3])))
        op = max(0.85, float(op)) if any(float(r[5]) > 0.5 for r in ks) else float(op)
        ih, iw = bgra.shape[:2]
        dw = max(64, min(W, round(iw * float(nz))))
        dh = max(64, min(H, round(ih * float(nz))))
        px = max(0, min(W - dw, round(nx * W - dw / 2)))
        py = max(0, min(H - dh, round(ny * H - dh / 2)))
        self.z_layers.append(self._make_layer(
            lid,
            title,
            'image',
            shot_at + la,
            lb - la,
            x=px,
            y=py,
            w=dw,
            h=dh,
            rotation=rot,
            opacity=op,
            assetId=lid,
            objectFit='contain',
            transitionIn={'type': 'push', 'durationMs': 220},
            transitionOut={'type': 'fade', 'durationMs': 160},
        ))

    def write_planes(self, bg_bgr: np.ndarray, person_bgra: np.ndarray | None, composite_clean_bgr: np.ndarray) -> None:
        if self._layered_mode:
            if self._bg_proc:
                self._bg_proc.stdin.write(bg_bgr.tobytes())
            if self._fg_proc:
                if person_bgra is None:
                    person_bgra = np.dstack([bg_bgr, np.full((H, W), 255, dtype=np.uint8)])
                self._fg_proc.stdin.write(person_bgra.tobytes())
        else:
            if self._bg_proc:
                self._bg_proc.stdin.write(memoryview(np.ascontiguousarray(bg_bgr)))

    def abort_shot(self):
        from panel212 import stop
        if self._panes212:
            self._panes212.abort()
            self._panes212=None
        for proc in (self._bg_proc,self._fg_proc):stop(proc)
        self._bg_proc=self._fg_proc=None

    def close_shot(self) -> None:
        for proc, label_name in ((self._bg_proc, '背景层'), (self._fg_proc, '人物透明层')):
            if proc is not None:
                proc.stdin.close()
                if proc.wait():
                    raise ValueError(label_name + '编码写入失败')
        self._bg_proc = None
        self._fg_proc = None
        if self._panes212:
            owner,self._panes212=self._panes212,None
            owner.close()

    def draw(self, im: np.ndarray, i: int) -> None:
        if self._panes212:self._panes212.write(i)
        for a, b, tile_im, cy, cx, spec in self.current:
            if a <= i < b:
                paste(im, tile_im, cx, cy)
                if spec.get('runs207'):
                    import ensemble212
                    ensemble212.caption_drawn(self._event212,i,spec)
                break

    def finish(self, n: int, events: list[dict]) -> None:
        parent = self.d.parent
        # Export independent A01 Voice, A02 SFX, A03 Stepped BGM audio tracks (plus full mix fallback)
        track_specs = [
            ('A01-voice', 'A01 人声原声主轨', parent / 'voice.raw'),
            ('A02-sfx', 'A02 动作与反差音效轨', parent / 'sfx.raw'),
            ('A03-bgm', 'A03 阶梯背景音乐轨', parent / 'bgm.raw'),
        ]
        wrote_split = False
        for aid, aname, raw_file in track_specs:
            if raw_file.is_file() and raw_file.stat().st_size > 0:
                wav_dest = self.media / f'{aid}.wav'
                sp.run(['ffmpeg', '-y', '-v', 'error', '-f', 'f32le', '-ar', '48000', '-ac', '2', '-i', str(raw_file), str(wav_dest)], check=True)
                self._register_asset(aid, aname, 'audio', f'media/{aid}.wav', 'audio/wav', n)
                self.audio_layers.append(self._make_layer(aid, aname, 'audio', 0, n, x=0, y=0, w=0, h=0, assetId=aid, mediaStartFrame=0))
                raw_file.unlink(missing_ok=True)
                wrote_split = True

        if not wrote_split and (parent / 'audio.raw').is_file():
            wav_dest = self.media / 'mix.wav'
            sp.run(['ffmpeg', '-y', '-v', 'error', '-f', 'f32le', '-ar', '48000', '-ac', '2', '-i', str(parent / 'audio.raw'), str(wav_dest)], check=True)
            self._register_asset('mix', 'A01 成片混音轨', 'audio', 'media/mix.wav', 'audio/wav', n)
            self.audio_layers.append(self._make_layer('mix', 'A01 成片混音轨', 'audio', 0, n, x=0, y=0, w=0, h=0, assetId='mix', mediaStartFrame=0))

        all_layers = self.z_layers + self.caps + self.audio_layers
        seed(self.d, n, self.assets, all_layers, parent.name)
        clean_events = [{k: v for k, v in e.items() if not str(k).startswith('_')} for e in events]
        (self.d / 'direction.json').write_text(json.dumps(clean_events, ensure_ascii=False, indent=2), 'utf8')
