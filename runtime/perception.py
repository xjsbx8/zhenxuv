"""M06.5. Evidence measured on the local 30 fps proxy. No host timecodes."""
from collections import defaultdict
from itertools import groupby
import math
import re

import live_media as lm
import media_color
import screen_index


def search_reveal(hits, total, length):
    """Require an observed empty search and a persistent new result, never a stale list."""
    rows = defaultdict(list)
    for hit in hits:
        rows[round(hit['time'] * 30)].append(screen_index.norm(hit['text']))
    states = []
    for t, row in sorted(rows.items()):
        text = '|'.join(row)
        result = re.search(r'搜索到([1-9]\d*)条', text)
        empty = re.search('没有找到|未找到|搜索到0条', text)
        if re.search('加载中|搜索中|请稍候|网络错误', text) or (empty and result):
            value = None
        else:
            value = int(result[1]) if result else 0 if empty else None
        states.append((t, value))
    for i, (t, count) in enumerate(states):
        if not count or i < 2 or t < 30 or t + length - 60 > total:
            continue
        if any(v != 0 for _, v in states[i-2:i]) or t - states[i-2][0] > 9:
            continue
        prior = [(k,v) for k,v in states[:i] if k>=t-30]
        if not prior or prior[0][0]>t-24 or any(v!=0 for _,v in prior):
            continue
        if any(b[0]-a[0]>6 for a,b in zip(prior,prior[1:])):
            continue
        after = [(k,v) for k,v in states[i:] if k < t + length - 60]
        if len(after) < 3 or after[-1][0] < t + length - 66:
            continue
        if any(v != count for _,v in after) or any(b[0]-a[0]>6 for a,b in zip(after,after[1:])):
            continue
        return dict(frames=[t-30,t+length-60], count=count, result_frame=t,
                    cut_at=1., reveal_at=2., method='empty_to_results')


def opening(p, seq, sources):
    """Use a single untouched audio interval. Reject unsupported openings."""
    a,b = next(iter(lm.frames_at(seq)))
    n = b-a
    first = seq[0]
    if not 75 <= n <= 180 or first['layout'] != 'solo' or not p.pool[first['source']]['w']:
        return None
    for ref in sources:
        m = p.pool[ref]
        hit = None
        # Keep the overlap longer than any opening, including across OCR chunk boundaries.
        for offset in range(0,math.ceil(m['duration']),60):
            if m['duration']-offset < (n-30)/30:
                break
            hits = screen_index.scan(p,ref,dict(interval=.1,start=offset,end=min(offset+70,m['duration'])))['hits']
            total = (m.get('proxy') or {}).get('frames') or math.floor(m['duration']*30)
            hit = search_reveal(hits,total,n)
            if hit:
                break
        if not hit:
            continue
        start,end = hit['frames']
        motion = dict(first.get('motion',{}),enabled=True,transition=0,stage_delay=1,
                      _screen_intro=30,screen_lead=0,screen_tail=0,_screen_runs=[[start,end]],
                      speaker_top=True,_quick_search=True,scale=1.66,push=.28,hold=1.18,release=.46,pullback=True)
        first.update(x=.24,y=.29,layout='pip',overlay=ref,overlay_start=round(start/30,4),motion=motion)
        return dict(hit,source=ref)

# The host names the foreground and the expected states, never a frame or shot number.
# Deliberately limited to distributed warm/gold and magenta foregrounds on darker canvases.
def classify(rgb, palette, region):
    x0,x1 = dict(full=(10,125),right=(71,125),left=(3,57))[region]
    xs,ys=[],[]
    bright=0
    area=(x1-x0)*64
    for y in range(12,76):
        for x in range(x0,x1):
            k=(128*y+x)*3
            r,g,b=rgb[k],rgb[k+1],rgb[k+2]
            bright += g>240 and r>240 and b>240
            selected = (r>135 and g>90 and r-b>55 and g-b>25) if palette=='gold' else (
                        r>100 and b>80 and r-g>22 and b-g>15)
            if selected:
                xs.append(x)
                ys.append(y)
    count=len(xs)
    if count<max(24,area*.006) or count>.47*area or bright>.017*area:
        return None
    xs.sort()
    trim=count//20
    width=(xs[-1-trim]-xs[trim])/(x1-x0)
    height=(ys[-1-trim]-ys[trim])/64
    density=count/area
    if width>.70 and height>(.47 if density<.08 else .53):
        return 'scatter'
    if height>.44 and width<.70 and density>.075:
        return 'cluster'
    if .21<height<.455 and width>.46 and density>.05:
        # Reject filled bars and edges. A ring must leave a hole in the middle.
        midx=(xs[-1-trim]+xs[trim])/2
        midy=(ys[-1-trim]+ys[trim])/2
        dx=max(2,int(width*(x1-x0)*.16))
        dy=max(1,int(height*64*.14))
        filled=0
        for y in range(int(midy)-dy,int(midy)+dy):
            for x in range(int(midx)-dx,int(midx)+dx):
                k=(128*y+x)*3
                r,g,b=rgb[k:k+3]
                filled += ((r>135 and g>90 and r-b>55 and g-b>25) if palette=='gold'
                           else (r>100 and b>80 and r-g>22 and b-g>15))
        if filled<dx*dy:
            return 'ring'
    return None


SIZE=128*80*3

def labels(raw,palette,region):
    if palette not in ('gold','magenta') or len(raw)%SIZE:
        raise ValueError('未知色系或取证帧不完整')
    return [classify(raw[i:i+SIZE],palette,region) for i in range(0,len(raw),SIZE)]


def groups(tags,steps,total,region):
    pos=0
    result=[]
    prior=None
    for tag,run in groupby(tags):
        start=pos
        before=prior
        prior=(tag,start)
        pos+=5*sum(1 for _ in run)
        end=min(pos,total)
        if not tag or end-start<15:
            continue
        for i,step in enumerate(steps):
            if step.get('visual')==tag:
                result.append(dict(step=i,start=start,end=end,score=.85,
                         status='candidate',before=before,visual=tag,region=region,width=1.,
                         anchor=[dict(full=.5,right=.77,left=.23)[region],.53]))
    return result


def inspect(p,asset,steps):
    ref=asset['source']
    m=p.pool[ref]
    path=media_color.preview_file(m,p.folder)
    region=asset.get('region','full')
    palette=asset['palette']
    tags=[]
    # Bound decode memory even on long screen captures. No OCR on this path.
    for start in range(0,math.ceil(m['duration']),90):
        raw=lm.ff(*lm.RESTRICT,'-ss',start,'-t',90,'-i',path,'-an','-vf',
                  'fps=6,scale=128:80:flags=area','-pix_fmt','rgb24','-f','rawvideo','pipe:1')
        tags.extend(labels(raw,palette,region))
    return groups(tags,steps,math.floor(m['duration']*30),region)
