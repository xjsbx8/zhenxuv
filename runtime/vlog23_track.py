"""Continuous foreground evidence. No video I/O or clip-specific coordinates."""
from pathlib import Path

import cv2 as cv
import numpy as np


class Reject(ValueError):
    """Keep the original shot when evidence is insufficient."""


class Reconsider(Reject):
    """Recoverable uncertainty only. Safety, identity loss and user locks stay final."""


from functools import lru_cache
@lru_cache(maxsize=1)
def _session():
    import onnxruntime as ort
    path = Path(__file__).resolve().parents[1] / 'models/rvm_mobilenetv3_fp32.onnx'
    if not path.is_file():
        raise Reject('本地人物模型不可用')
    options = ort.SessionOptions()
    options.intra_op_num_threads = 3
    try:
        net = ort.InferenceSession(str(path), options, providers=['CPUExecutionProvider'])
    except Exception as exc:
        raise Reject('本地人物模型初始化失败') from exc
    return net

def people(frames):
    net=_session()
    state = [np.zeros((1, c, 1, 1), np.float32) for c in (16, 20, 40, 64)]
    masks = []
    for im in frames:
        x = np.ascontiguousarray(im[:, :, ::-1].transpose(2, 0, 1)[None], np.float32) / 255
        inputs = {f'r{i+1}i': r for i, r in enumerate(state)}
        try:
            out = net.run(None, dict(src=x, downsample_ratio=np.array([.75], np.float32), **inputs))
        except Exception as exc:
            raise Reject('人物轮廓推理失败') from exc
        state = out[2:]
        masks.append(np.uint8(np.clip(out[1][0, 0], 0, 1)*255))
    return masks


def flow(a, b):
    return cv.calcOpticalFlowFarneback(a, b, None, .5, 3, 17, 3, 5, 1.2, 0)


def background_flow(f, excluded):
    # Fit pan, zoom and rotation outside foreground. A pan is not an action.
    h, w = f.shape[:2]
    xy = np.indices((h, w), dtype=np.float32)[::-1].transpose(1, 2, 0)
    sel = excluded[::8, ::8] == 0
    p = xy[::8, ::8][sel]
    v = f[::8, ::8][sel]
    if len(p) < 30:
        raise Reject('缺少稳定的背景参照')
    M, valid = cv.estimateAffinePartial2D(p, p+v, ransacReprojThreshold=1.4)
    if M is None or valid.mean() < .42:
        raise Reject('相机运动无法分离')
    return cv.transform(xy, M)-xy


def part(mask, target, old=None):
    count, labels, stats, centers = cv.connectedComponentsWithStats(np.uint8(mask > 99))
    candidates = []
    for k in range(1, count):
        if stats[k, 4] < mask.size*.006:
            continue
        x, y, w, h, area = stats[k]
        if old is None:
            tx, ty = target
            if not (x-4 <= tx < x+w+4 and y-4 <= ty < y+h+4):
                continue
            distance = cv.pointPolygonTest(cv.convexHull(cv.findNonZero(np.uint8(labels == k))),
                                           (float(tx), float(ty)), True)
            if distance < -5:
                continue
            score = distance
        else:
            overlap = np.count_nonzero((labels == k) & old)
            score = overlap / max(1, area+old.sum()-overlap)
            if score < .53:
                continue
        candidates.append((score, k))
    if not candidates:
        raise Reject('主体丢失或遮挡')
    if len(candidates) > 1 and old is None and labels[target[1],target[0]] == 0:
        raise Reject('观察点指向多个主体')
    k = max(candidates)[1]
    keep = cv.dilate(np.uint8(labels == k), np.ones((5, 5), np.uint8))
    return mask*keep


def seed_object(im, gray, j, point, step):
    # Segment the moving island under the agent's observed point, not a fixed box.
    f = flow(gray[j], gray[j+step])
    mag = np.linalg.norm(f-background_flow(f, np.zeros_like(gray[j])), axis=2)
    active = np.uint8(mag > max(.65, float(np.median(mag))*2.8))*255
    active = cv.morphologyEx(active, cv.MORPH_CLOSE, np.ones((13, 13), np.uint8))
    contours, _ = cv.findContours(active, cv.RETR_EXTERNAL, cv.CHAIN_APPROX_SIMPLE)
    cv.drawContours(active, contours, -1, 255, -1)
    island = part(active, point)
    if np.mean(island > 0) > .68:
        raise Reject('物体与背景无法分开')
    return refine(im, island, point)


def refine(im, prior, point=None):
    # Only pixels close to the advected silhouette can enter the new object.
    kernel = np.ones((11, 11), np.uint8)
    init = np.zeros(prior.shape, np.uint8)
    init[cv.dilate(prior, kernel)>85] = cv.GC_PR_BGD
    init[prior>115] = cv.GC_PR_FGD
    if point is not None:
        cv.circle(init, point, 3, cv.GC_FGD, -1)
    else:
        init[cv.erode(prior, kernel)>190] = cv.GC_FGD
    if not np.any(init == cv.GC_FGD) or not np.any(init == cv.GC_BGD):
        raise Reject('物体边界不清晰')
    x,y,w,h=cv.boundingRect(init)
    roi=np.s_[max(0,y-14):y+h+14,max(0,x-14):x+w+14]
    cv.grabCut(im[roi], init[roi], None, None, None, 2, cv.GC_INIT_WITH_MASK)
    return cv.GaussianBlur((init % 2)*255, (5, 5), .9)


def trace(frames, peak, spec, segment=people):
    gray = [cv.cvtColor(im, cv.COLOR_BGR2GRAY) for im in frames]
    h, w = gray[0].shape
    point = (int(w*spec['point'][0]), int(h*spec['point'][1]))
    person = spec['kind'] == 'person'
    human = segment(frames) if spec['kind'] in ('person','held') else None
    masks = [None]*len(frames)
    action = np.zeros(len(frames))
    y, x = np.indices((h,w), dtype=np.float32)
    if person:
        masks[peak] = part(human[peak], point)
    else:
        masks[peak] = seed_object(frames[peak], gray, peak, point, 1 if peak+1<len(frames) else -1)
    for direction in (-1, 1):
        for j in range(peak+direction, len(frames) if direction>0 else -1, direction):
            prev = j-direction
            if cv.absdiff(gray[j], gray[prev]).mean() > 55:
                break
            try:
                f = flow(gray[j], gray[prev])
                warped = cv.remap(masks[prev], x+f[:,:,0], y+f[:,:,1], cv.INTER_LINEAR)
                new = human[j] if person else refine(frames[j], warped)
                m = part(new, point, warped>120)
                ratio = m.sum()/max(1., float(masks[prev].sum()))
                if not .73 < ratio < 1.36:
                    break
                focus = m>128
                if not focus.any():
                    break
                residual = f-background_flow(f, cv.dilate(m,np.ones((13,13),np.uint8)))
                past = cv.remap(gray[prev],x+f[:,:,0],y+f[:,:,1],cv.INTER_LINEAR)
                # Reject swaps even when two nearby silhouettes overlap.
                prev_color=cv.remap(frames[prev],x+f[:,:,0],y+f[:,:,1],cv.INTER_LINEAR)
                if np.median(np.max(cv.absdiff(frames[j],prev_color)[focus],axis=1))>44:
                    break
                if np.median(cv.absdiff(gray[j],past)[focus]) > 21:
                    break
                action[j] = np.percentile(np.linalg.norm(residual[focus],axis=1), 76)
                masks[j] = m
            except Reject:
                break
    action[peak] = max(action[max(0,peak-1):peak+2])
    for j, m in enumerate(masks):
        if m is None:
            continue
        if spec['kind']=='held':
            hand = human[j]
            if np.count_nonzero((hand>115) & (m<65)) < 100:
                masks[j]=None
                continue
            if np.count_nonzero((hand>110) & (cv.dilate(m,np.ones((13,13),np.uint8))>120)) < 45:
                masks[j] = None
                continue
            # Keep contacting hands, never unrelated bystanders.
            n, labels = cv.connectedComponents(np.uint8(hand>105))
            touch = np.unique(labels[cv.dilate(m,np.ones((13,13),np.uint8))>120])
            keep = np.uint8(np.isin(labels,touch[touch>0]))
            masks[j] = cv.max(m,hand*cv.dilate(keep,np.ones((5,5),np.uint8)))
        if not .012 < np.mean(masks[j]>128) < .71:
            masks[j] = None
    return masks, action

