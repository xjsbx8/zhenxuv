"""M18.8.6 Nine-Dimension Continuous Dynamic Visual Reviewer & Targeted Local Auto-Repair.

Replaces static single-frame layout scoring (which gave 100/100 to ceiling shots) with continuous
output-frame geometry and tracked observation auditing across all 9 editorial dimensions:
1. action_sync            (动作同步: 文字是否在手势形成前提前出现)
2. product_correspondence (商品对应: 名称是否贴到正确举高的商品上)
3. camera_motivation      (运镜动机: 突然放大是否有足够情绪/动作依据)
4. tracking_stability     (跟踪稳定: 商品/手移动后文字是否抖动漂移)
5. spatial_occlusion      (空间遮挡: 连续帧中文字是否遮挡眼睛、嘴部、指尖、商品核心包装)
6. action_completeness    (动作完整与有效画面: 是否误选天花板/空镜，是否在动作完成前切走)
7. emotion_continuity     (情绪连续: 是否打断犹豫停顿、笑点反应或反转余韵)
8. creative_variety       (创意重复: 是否频繁连续使用同一种视觉表达)
9. muted_comprehension    (观众静音理解: 静音观看时能否看懂核心商品与结论)

When issues are detected, mutates ONLY the affected shot/time-window layers in place (`auto_repair=True`)
and emits a transparent `repairs` receipt.
"""
from __future__ import annotations
import json
import math
import numpy as np
import compose18


def _rect_overlap_ratio(box_a: list[float], box_b: list[float]) -> float:
    ax, ay, aw, ah = box_a
    bx, by, bw, bh = box_b
    ix0, iy0 = max(ax, bx), max(ay, by)
    ix1, iy1 = min(ax + aw, bx + bw), min(ay + ah, by + bh)
    if ix1 <= ix0 or iy1 <= iy0:
        return 0.0
    inter = (ix1 - ix0) * (iy1 - iy0)
    return inter / max(1e-5, min(aw * ah, bw * bh))


def _layer_bbox_at(layer: dict, rel_t: float) -> tuple[list[float], float]:
    """Return normalized [x0, y0, w, h] and opacity of a type/crop layer at relative offset rel_t."""
    x, y, z, _, op = compose18.key(layer, rel_t)
    if layer.get('style')=='editorial19' and layer.get('design_box'):
        _,_,w,h=layer['design_box']
        return [x-w/2160,y-h/3840,w/1080,h/1920],float(op)
    if layer.get('op') == 'type':
        sz = float(layer.get('size', 84)) * max(0.5, float(z))
        txt_len = max(1, len(str(layer.get('text', '字'))))
        w = min(0.92, (txt_len + 0.42) * sz / 1080.0)
        h = min(0.32, (sz + 26.0) / 1920.0)
    else:
        w = float(layer.get('width', 0.42)) * max(0.5, float(z))
        h = w * 0.75
    return [x - w * 0.5, y - h * 0.5, w, h], float(op)


def _find_clear_shift(
    layer: dict,
    forbidden_by_step: list[list[list[float]]],
    step_rel_ts: list[float],
) -> tuple[float, float] | None:
    """Search minimal (dx, dy) shift that clears eyes/mouth/fingertip/packaging/caption across ALL active frames."""
    candidates = [
        (0.0, -0.08), (0.0, -0.14), (0.0, 0.09), (-0.14, 0.0), (0.14, 0.0),
        (-0.18, -0.08), (0.18, -0.08), (-0.22, 0.04), (0.22, 0.04),
        (0.0, -0.22), (-0.24, -0.14), (0.24, -0.14),
    ]
    for dx, dy in candidates:
        ok = True
        for rel_t, forb_list in zip(step_rel_ts, forbidden_by_step):
            box, op = _layer_bbox_at(layer, rel_t)
            if op <= 0.12:
                continue
            sx, sy, sw, sh = box[0] + dx, box[1] + dy, box[2], box[3]
            if sx < 0.035 or (sx + sw) > 0.965 or sy < 0.055 or (sy + sh) > 0.685:
                ok = False
                break
            shifted = [sx, sy, sw, sh]
            if any(_rect_overlap_ratio(shifted, fb) > 0.10 for fb in forb_list):
                ok = False
                break
        if ok:
            return dx, dy
    return None


def _safe_tag(layer, obj, start, times, forbidden):
    # Keep one reading position through a rapid lift instead of swapping sides mid-word.
    if obj is None:
        return False
    observed = []
    for t, obstacles in zip(times,forbidden):
        _,_,scale,_,alpha = compose18.key(layer,t)
        if alpha <= .12:
            continue
        x,y,w,h = _box(obj,start+layer['a']+t)
        observed.append((x+w/2,y+h/2,scale,obstacles))
    if not observed:
        return False
    mx,my = np.median([row[:2] for row in observed],axis=0)
    owner = obj.get('hand_owner')
    for size in sorted({int(layer.get('size',84)),min(64,int(layer.get('size',84)))},reverse=True):
        peak = max(1.,max(r[2] for r in observed))
        w = (len(layer.get('text',''))+.55)*size*peak/1080.
        h = (size+30.)*peak/1920.
        xs = [x/100 for x in range(6,95,2) if .045+w/2<=x/100<=.955-w/2
              and not (owner=='viewer_left' and x>49 or owner=='viewer_right' and x<51)]
        ys = [y/100 for y in range(9,68,2) if .06+h/2<=y/100<=.68-h/2]
        positions = sorted(((x,y) for x in xs for y in ys),
                           key=lambda p:(p[0]-mx)**2+1.6*(p[1]-my-.06)**2)
        for x,y in positions:
            rect=[x-w/2,y-h/2,w,h]
            if any(math.hypot(cx-x,cy-y)>.435 or any(_rect_overlap_ratio(rect,b)>.08 for b in boxes)
                   for cx,cy,_,boxes in observed):
                continue
            layer.update(x=x,y=y,size=size)
            for k in layer.get('keys',[]):
                k[1:3]=[x,y]
            return True
    return False


def _samples(layer,rows):
    a,b = float(layer['a']),float(layer['b'])
    span = max(0., b-a)
    ts = {0., span/2., max(0.,span-1e-6)}
    ts.update(i/30.-a for i in range(math.ceil(a*30),math.ceil(b*30)))
    ts.update(float(row['t'])-a for row in rows)
    ts.update(float(k[0]) for k in layer.get('keys',[]))
    return sorted(t for t in ts if 0 <= t < span)


def _box(obj, t):
    traj = obj.get('trajectory') or []
    if not traj:
        return obj['best_box']
    _,x,y,w,h = min(traj,key=lambda p:abs(p[0]-t))
    return [x-w/2,y-h/2,w,h]


def _aligned(layer, obj, start, rows):
    shifts = []
    for dt in _samples(layer,rows):
        box,alpha = _layer_bbox_at(layer,dt)
        if alpha <= 0.15:
            continue
        t=start+layer['a']+dt
        life=obj.get('lifecycle',{})
        if (t < life.get('first_seen_t',-math.inf)-0.15
                or t > life.get('handoff_or_exit_t',math.inf)+0.15
                or any(lo+0.12<t<hi-0.12 for lo,hi in obj.get('occlusion_gaps',[]))):
            return None
        x,y,w,h = _box(obj,t)
        dx=x+w/2-(box[0]+box[2]/2)
        dy=y+h/2-(box[1]+box[3]/2)
        if math.hypot(dx,dy)>0.44:
            shifts.append((dx,dy))
    if not shifts:
        return ()
    return tuple(float(x) for x in np.median(shifts,axis=0))


def review_and_repair(
    events: list[dict],
    scenes_by_take: dict,
    auto_repair: bool = True,
) -> dict:
    """Run 9-dimension continuous temporal visual review across all shots, applying targeted local repairs."""
    issues: list[dict] = []
    repairs: list[dict] = []
    shot_audits: list[dict] = []

    # Dimension 8 pre-pass: Creative Variety across adjacent shots
    prev_arch = None
    repeat_run = 0
    for idx, e in enumerate(events):
        p = e.get('pulse') or {}
        arch = p.get('design', 'natural')
        if arch not in ('natural', 'explicit', 'evidence', 'multi_product_handoff', 'single_product_track'):
            if arch == prev_arch:
                repeat_run += 1
            else:
                repeat_run = 0
            prev_arch = arch
            if repeat_run >= 1:
                if auto_repair and e.get('_proof19') is None and not e.get('_manual19') and not any(l.get('op')=='privacy' for l in e.get('layers',[])) and e.get('intent') not in ('introduce', 'result', 'product'):
                    e['layers'] = []
                    e['layers_json'] = '[]'
                    p['design'] = 'natural'
                    p['note'] = 'auto_repaired_variety_breathing'
                    repairs.append({
                        'shot_index': idx,
                        'take': e['take'],
                        'dimension': 'creative_variety',
                        'action': f'相邻镜头重复使用 {arch}，自动将本段恢复为自然表演留白以拉开呼吸对比',
                    })
                    prev_arch = 'natural'
                    repeat_run = 0
                else:
                    issues.append({
                        'shot_index': idx,
                        'take': e['take'],
                        'dimension': 'creative_variety',
                        'severity': 'info',
                        'detail': f'连续使用了相同视觉构式 ({arch})，建议交替使用不同编排或留白',
                    })
        else:
            if arch == 'natural':
                prev_arch = 'natural'
                repeat_run = 0

    muted_clear_key_shots = 0
    muted_total_key_shots = 0

    for idx, e in enumerate(events):
        pic_take = e.get('picture_take', e['take'])
        sc = scenes_by_take.get(pic_take, {})
        rows = e.get('_tracking_rows') or []
        acting_evs = e.get('_acting_events', sc.get('performance_events')) or []
        shot_objs = e.get('_shot_objects', sc.get('objects')) or []
        dur = round((e['end'] - e['start']) / 30.0, 3)
        shot_base_s = e.get('picture_start',e['start']) / 30.0
        layers = list(e.get('layers') or [])
        layers_mutated = False

        dim_flags = {
            'action_sync': True,
            'product_correspondence': True,
            'camera_motivation': True,
            'tracking_stability': True,
            'spatial_occlusion': True,
            'action_completeness': True,
            'emotion_continuity': True,
        }

        # ---------------------------------------------------------------------
        # 6. Action Completeness & Valid Subject Check (Fixes M18.7 Ceiling Bug!)
        # ---------------------------------------------------------------------
        def subject_ratio(samples):
            if not samples:
                return None
            return sum(bool(r.get('face') or r.get('subjects') or (r.get('hands') and (r.get('objects') or shot_objs))) for r in samples)/len(samples)

        subj_ratio = subject_ratio(rows)
        if (subj_ratio is None or subj_ratio < .35) and e.get('picture_take') and auto_repair:
            old = e.pop('picture_take')
            e.pop('picture_start',None)
            original = e.pop('_fallback_bundle',{})
            for name in ('rows','acting_events','shot_objects','shot_relations'):
                e['_tracking_rows' if name=='rows' else '_'+name] = original.get(name,{} if name=='shot_relations' else [])
            e.setdefault('pulse',{}).update(design='natural',proof_rejected=True,note='invalid cutaway '+old)
            for key in ('picture_source','picture_start','verified_face_samples'):
                e['pulse'].pop(key,None)
            pic_take = e['take']
            sc = scenes_by_take.get(pic_take,{})
            shot_base_s = e['start']/30.
            rows,acting_evs,shot_objs = e['_tracking_rows'],e['_acting_events'],e['_shot_objects']
            subj_ratio = subject_ratio(rows)
            repairs.append(dict(shot_index=idx,take=pic_take,dimension='action_completeness',
                                action='已撤掉无效补画面，回退原镜并重新检查主体'))
        if e.get('_proof19') is None and (subj_ratio is None or subj_ratio < .35):
            dim_flags['action_completeness'] = False
            issues.append(dict(shot_index=idx,take=pic_take,dimension='action_completeness',
                               severity='error' if subj_ratio is not None or e.get('picture_take') or (e.get('pulse') or {}).get('proof_rejected') or 'tracking unavailable' in str((e.get('pulse') or {}).get('note','')) or '_tracking_rows' in e else 'warn',
                               detail='缺少连续跟踪证据，主体待核对' if subj_ratio is None else f'有效主体占比仅 {subj_ratio:.0%}'))

        # Check if an active hand gesture is severed right before its apex at shot tail
        for act in acting_evs:
            if act.get('side') in ('viewer_left', 'viewer_right', 'both'):
                if dur - 0.06 <= float(act['apex_t']) <= dur + 0.15:
                    issues.append({
                        'shot_index': idx,
                        'take': e['take'],
                        'dimension': 'action_completeness',
                        'severity': 'info',
                        'detail': f"手势 ({act['kind']}) 接近剪口尾端才达峰值，如后续无抢话可微延尾帧保留完整动作",
                    })

        # ---------------------------------------------------------------------
        # 3. Camera Motivation Audit (Strips unmotivated mid-sentence zooms!)
        # ---------------------------------------------------------------------
        cam_gate = (e.get('pulse') or {}).get('camera_gate') or {}
        kept_layers = []
        for l in layers:
            if l.get('op') == 'focus':
                if 'allowed' in cam_gate:
                    has_mot = bool(cam_gate['allowed'])
                else:
                    has_mot = bool(
                        l.get('motivation')
                        or acting_evs
                        or shot_objs
                        or e.get('intent') in ('product', 'contrast', 'result')
                    )
                if not has_mot:
                    dim_flags['camera_motivation'] = False
                    if auto_repair:
                        layers_mutated = True
                        repairs.append({
                            'shot_index': idx,
                            'take': e['take'],
                            'dimension': 'camera_motivation',
                            'action': '剥离无情绪转折或手势依据的突兀放大运镜，保持稳定平实口播景别',
                        })
                        dim_flags['camera_motivation'] = True
                        continue
                    issues.append({
                        'shot_index': idx,
                        'take': e['take'],
                        'dimension': 'camera_motivation',
                        'severity': 'warn',
                        'detail': '检测到缺少情绪或手势动机的镜头缩放',
                    })
            kept_layers.append(l)
        layers = kept_layers

        # ---------------------------------------------------------------------
        # 1, 2, 4, 5, 7: Per-Layer Temporal Sync, Product Binding, Stability, Occlusion & Emotion Tail
        # ---------------------------------------------------------------------
        pinch_or_raise = [a for a in acting_evs if a['kind'] in ('pinch_emphasis', 'hand_raise_present', 'circular_loop')]
        emo_prof = (e.get('pulse') or {}).get('emotion_profile') or {}

        valid_layers = []
        for li, l in enumerate(layers):
            la, lb = float(l['a']), float(l['b'])

            # 1. Action Sync: finger_perch / around_hand_arc must NOT appear before gesture onset/formation!
            if l.get('interaction') in ('finger_perch', 'around_hand_arc') and pinch_or_raise:
                g0 = pinch_or_raise[0]
                min_allowed_a = float(g0.get('formed_t', g0['apex_t'])) - 0.05 if l.get('interaction') == 'finger_perch' else float(g0['onset_t']) - 0.04
                if la < min_allowed_a - 0.04:
                    dim_flags['action_sync'] = False
                    if auto_repair and (lb - min_allowed_a) >= 0.34:
                        shift_dt = round(min_allowed_a - la, 3)
                        l['a'] = round(min_allowed_a, 3)
                        l['b'] = round(min(dur - 0.04, lb + min(0.18, shift_dt * 0.5)), 3)
                        la, lb = float(l['a']), float(l['b'])
                        layers_mutated = True
                        dim_flags['action_sync'] = True
                        repairs.append({
                            'shot_index': idx,
                            'take': e['take'],
                            'dimension': 'action_sync',
                            'action': f"文字「{l.get('text','')}」早于手势成形出现，已自动推迟 {shift_dt:.2f}s 对齐动作峰值",
                        })
                    else:
                        issues.append({
                            'shot_index': idx,
                            'take': e['take'],
                            'dimension': 'action_sync',
                            'severity': 'warn',
                            'detail': f"文字「{l.get('text','')}」在手势形成前提前出现",
                        })

            # 2. Product Correspondence: verify product tag binds to a real tracked product & right side!
            if l.get('interaction') in ('object_track_tag', 'multi_object_handoff'):
                tid = l.get('object_track')
                found = [o for o in shot_objs if tid and o.get('track_id') == tid and
                         (not l.get('hand_owner') or o.get('hand_owner')==l['hand_owner'])]
                target_obj = found[0] if len(found)==1 else None
                delta = _aligned(l,target_obj,shot_base_s,rows) if target_obj else None
                if delta != ():
                    dim_flags['product_correspondence'] = False
                    if not auto_repair:
                        issues.append(dict(shot_index=idx,take=pic_take,dimension='product_correspondence',
                                           severity='error',detail='商品轨迹不存在、归属错误或标签偏离'))
                    else:
                        layers_mutated = True
                        if delta:
                            dx,dy=delta
                            for key in l.get('keys',[]):
                                key[1]=round(max(.10,min(.90,key[1]+dx*.70)),4)
                                key[2]=round(max(.10,min(.65,key[2]+dy*.70)),4)
                            if not l.get('keys'):
                                l['x']=round(max(.10,min(.90,l.get('x',.5)+dx*.70)),4)
                                l['y']=round(max(.10,min(.65,l.get('y',.5)+dy*.70)),4)
                        fixed = bool(delta) and _aligned(l,target_obj,shot_base_s,rows)==()
                        repairs.append(dict(shot_index=idx,take=pic_take,dimension='product_correspondence',
                                            action='已调整商品标签并复核位置' if fixed else '无法验证目标，已撤下标签'))
                        if not fixed:
                            continue

            # 4. Tracking Stability: check keyframe acceleration / jitter & remove risky blind optical-flow follow on tight shots
            ks = l.get('keys') or []
            if len(ks) >= 4:
                xs = np.array([float(r[1]) for r in ks])
                ys = np.array([float(r[2]) for r in ks])
                jerk = float(max(np.max(np.abs(np.diff(xs, 2))), np.max(np.abs(np.diff(ys, 2)))))
                if jerk > 0.045:
                    dim_flags['tracking_stability'] = False
                    if auto_repair:
                        # Keep endpoints and timing fixed. Stop before excessive smoothing.
                        for _ in range(8):
                            points = np.asarray([row[1:3] for row in ks],dtype=float)
                            if np.max(np.abs(np.diff(points,2,axis=0)))<=.045:
                                break
                            for ki,xy in enumerate((points[:-2]+2*points[1:-1]+points[2:])*.25,1):
                                ks[ki][1:3] = xy.round(4).tolist()
                        layers_mutated = True
                        dim_flags['tracking_stability'] = True
                        repairs.append({
                            'shot_index': idx,
                            'take': e['take'],
                            'dimension': 'tracking_stability',
                            'action': f"平滑了动态图层「{l.get('text', l['op'])}」的高频轨迹抖动 (jerk={jerk:.3f})",
                        })

                    else:
                        issues.append(dict(shot_index=idx,take=pic_take,dimension='tracking_stability',
                                           severity='warn',detail='关键帧位置仍有突变，请复核'))

            # 5. Continuous Spatial Occlusion across [a, b] (eyes, mouth, pinching fingertips, product packaging core, L09 caption)
            if l.get('op') in ('type', 'crop') and not l.get('behind'):
                span = max(0.1, lb - la)
                step_ts = _samples(l,rows)
                forbidden_steps: list[list[list[float]]] = []
                occluded_what = None

                for rel_t in step_ts:
                    abs_t = la + rel_t
                    baseline=e.get('layout19',{}).get('grid',{}).get('caption_y',1420)
                    if e.get('layout19',{}).get('captions'):baseline=e['layout19']['captions'][0]['cy']
                    forb = [[0.04, baseline/1920-.04, 0.92, .08]]  # L09 base subtitle band
                    if rows and '_proof19' not in e:
                        near_r = min(rows, key=lambda r: abs(float(r['t']) - abs_t))
                        f_inf = near_r.get('face')
                        if f_inf:
                            if f_inf.get('eyes_box'):
                                forb.append(f_inf['eyes_box'])
                            if f_inf.get('mouth_box'):
                                forb.append(f_inf['mouth_box'])
                        for hd in (near_r.get('hands') or []):
                            if hd.get('gesture') in ('pinching_detail', 'pointing', 'pointing_camera'):
                                px, py = hd.get('pinch_anchor', hd['index'])
                                forb.append([px - 0.03, py - 0.03, 0.06, 0.06])
                    elif '_proof19' not in e and sc.get('person', {}).get('primary_face_box'):
                        fx, fy, fw, fh = sc['person']['primary_face_box']
                        forb.append([fx + fw * 0.12, fy + fh * 0.16, fw * 0.76, fh * 0.66])

                    # Protect inner 64% core of active product packaging so packaging label isn't covered!
                    for ob in ([] if '_proof19' in e else shot_objs):
                        life = ob.get('lifecycle') or {}
                        if not life.get('first_seen_t',-math.inf)-.12 <= shot_base_s+abs_t <= life.get('handoff_or_exit_t',math.inf)+.12:
                            continue
                        bx, by, bw, bh = _box(ob,shot_base_s+abs_t)
                        if l.get('op') == 'type':
                            forb.append([bx + bw * 0.18, by + bh * 0.18, bw * 0.64, bh * 0.64])

                    forbidden_steps.append(forb)
                    lbox, op = _layer_bbox_at(l, rel_t)
                    if op > 0.15:
                        if _rect_overlap_ratio(lbox, forb[0]) > 0.12:
                            occluded_what = '底部口播字幕带'
                        elif any(_rect_overlap_ratio(lbox, fb) > 0.14 for fb in forb[1:]):
                            occluded_what = '眼睛/口部/指尖或商品包装核心区'

                if occluded_what is not None:
                    dim_flags['spatial_occlusion'] = False
                    if auto_repair:
                        tag = l.get('interaction') in ('object_track_tag','multi_object_handoff')
                        shift = None if tag else _find_clear_shift(l, forbidden_steps, step_ts)
                        if tag and _safe_tag(l,target_obj,shot_base_s,step_ts,forbidden_steps):
                            layers_mutated = True
                            repairs.append(dict(shot_index=idx,take=pic_take,dimension='spatial_occlusion',
                                                action='已在商品同侧重新排版，避让五官、包装与字幕'))
                        elif tag:
                            layers_mutated = True
                            repairs.append(dict(shot_index=idx,take=pic_take,dimension='spatial_occlusion',
                                                action='商品同侧净空不足，已撤下遮挡标签'))
                            continue
                        elif shift is not None:
                            dx_s, dy_s = shift
                            if l.get('keys'):
                                for k_row in l['keys']:
                                    k_row[1] = round(float(k_row[1]) + dx_s, 4)
                                    k_row[2] = round(float(k_row[2]) + dy_s, 4)
                            else:
                                l['x'] = round(float(l.get('x', 0.5)) + dx_s, 4)
                                l['y'] = round(float(l.get('y', 0.5)) + dy_s, 4)
                            layers_mutated = True
                            dim_flags['spatial_occlusion'] = True
                            repairs.append({
                                'shot_index': idx,
                                'take': e['take'],
                                'dimension': 'spatial_occlusion',
                                'action': f"图层「{l.get('text', l['op'])}」存在遮挡 ({occluded_what})，已自动避让偏移 ({dx_s:+.2f}, {dy_s:+.2f})",
                            })
                        elif any(d.get('op') == 'depth' for d in layers) and l.get('op') == 'type':
                            l['behind'] = True
                            layers_mutated = True
                            dim_flags['spatial_occlusion'] = True
                            repairs.append({
                                'shot_index': idx,
                                'take': e['take'],
                                'dimension': 'spatial_occlusion',
                                'action': f"前景无足够净空，已将文字「{l.get('text','')}」移至 RVM 人物背后层 (L03) 避免遮挡五官",
                            })
                        else:
                            issues.append({
                                'shot_index': idx,
                                'take': e['take'],
                                'dimension': 'spatial_occlusion',
                                'severity': 'warn',
                                'detail': f"图层「{l.get('text', l['op'])}」部分帧与 {occluded_what} 重叠",
                            })
                    else:
                        issues.append({
                            'shot_index': idx,
                            'take': e['take'],
                            'dimension': 'spatial_occlusion',
                            'severity': 'warn',
                            'detail': f"图层「{l.get('text', l['op'])}」与 {occluded_what} 重叠",
                        })

            # 7. Emotion Continuity: preserve clean facial reaction tail after gesture/punchline when natural reaction follows
            if (
                l.get('op') == 'type'
                and not l.get('behind')
                and emo_prof.get('emotion') in ('snark_aside', 'hesitation', 'self_deprecation')
                and dur >= 2.1
                and (dur - lb) < 0.16
                and (lb - la) > 0.85
            ):
                if auto_repair:
                    l['b'] = round(max(la + 0.55, dur - 0.30), 3)
                    layers_mutated = True
                    repairs.append({
                        'shot_index': idx,
                        'take': e['take'],
                        'dimension': 'emotion_continuity',
                        'action': f"提前 0.25s 收起文字「{l.get('text','')}」，为句尾神态反应留出干净余韵",
                    })

            valid_layers.append(l)

        if layers_mutated:
            e['layers'] = valid_layers
            e['layers_json'] = json.dumps(valid_layers, ensure_ascii=False)

        # Estimate visible anchors only. Actual viewer understanding requires human review.
        hints = [e.get(k) for k in ('keyword','sub_keyword','anchor') if e.get(k)]
        visible_text = any(
            l.get('op')=='type' and l.get('text') and not l.get('behind')
            and (not hints or any(h in l['text'] or l['text'] in h for h in hints))
            and min(dur,l['b'])-max(0.,l['a']) >= .32
            and any(compose18.key(l,t)[4]>.5 for t in _samples(l,[]))
            for l in valid_layers)
        sustained = any(o.get('samples',0)>=2 and
                        not str(o.get('track_id','')).startswith('scene:') for o in e.get('_shot_objects',[]))
        has_visual_story = bool(e.get('_proof19') is not None or visible_text or (subj_ratio is not None and subj_ratio >= .35 and
            (sustained or (e.get('picture_take') and any(r.get('hands') for r in rows))
             or (e.get('intent')=='contrast' and e.get('_acting_events')))))
        if e.get('intent') in ('product', 'result', 'contrast', 'demonstrate'):
            muted_total_key_shots += 1
            if has_visual_story:
                muted_clear_key_shots += 1
            else:
                issues.append({
                    'shot_index': idx,
                    'take': e['take'],
                    'dimension': 'muted_comprehension',
                    'severity': 'info',
                    'detail': '关键展示/结论镜在静音状态下缺少实物动作或视觉关键词锚点',
                })

        shot_audits.append({
            'shot_index': idx,
            'take': e.get('picture_take', e['take']),
            'duration_s': dur,
            'design': (e.get('pulse') or {}).get('design', 'natural'),
            'beat_count': (e.get('pulse') or {}).get('beat_count', 1 if valid_layers else 0),
            'emotion': emo_prof.get('emotion', 'sincere_plain'),
            'layer_count': len(valid_layers),
            'subject_valid_ratio': round(subj_ratio, 2) if subj_ratio is not None else 0.0,
            'subject_evidence': 'measured' if subj_ratio is not None else 'unknown',
            'face_clear': dim_flags['spatial_occlusion'],
            'caption_clear': dim_flags['spatial_occlusion'],
            'dimensions_ok': dim_flags,
            'degraded_notes': e.get('degraded_notes', []),
        })

    if auto_repair and repairs:
        verified = review_and_repair(events,scenes_by_take,auto_repair=False)
        for item in repairs:
            check = verified['shots'][item['shot_index']]['dimensions_ok']
            item['verified'] = check.get(item['dimension'],True)
            if not item['verified']:
                item['action'] = '修复后复核未通过，请检查该镜头'
        verified['repairs'] = repairs
        verified['auto_repairs_applied'] = sum(x['verified'] for x in repairs)
        return verified

    muted_ratio = round(muted_clear_key_shots / max(1, muted_total_key_shots), 2) if muted_total_key_shots else 1.0
    penalty = sum(25 if x['severity'] == 'error' else (10 if x['severity'] == 'warn' else 3) for x in issues)
    score = max(0, 100 - penalty)

    return {
        'engine': 'M18.8-9D-DynamicReview',
        'aesthetic_score': score,
        'passed': not any(x['severity'] == 'error' or (x['severity']=='warn' and x['dimension'] in ('spatial_occlusion','tracking_stability','action_sync','camera_motivation')) for x in issues),
        'muted_comprehension_ratio': muted_ratio,
        'muted_evidence': dict(key_shots=muted_total_key_shots, supported=muted_clear_key_shots,
                               scope='仅估算可见线索覆盖率，观众理解程度需另行确认'),
        'auto_repairs_applied': len(repairs),
        'repairs': repairs,
        'issues': issues,
        'shots': shot_audits,
    }
