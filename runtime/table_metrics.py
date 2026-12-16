"""Geometry-based label/value matching for compact integer dashboards."""
from collections import Counter
from pathlib import Path
from statistics import median
import tempfile,re
import live_media as lm
from metric_read import compact


def tokens(rows,w,h):
    for row in rows:
        s=compact(row['text'])
        if re.fullmatch('[0-9]{1,6}',s):
            kind='num'
        elif re.fullmatch(r'[a-z\u4e00-\u9fff]{2,15}',s):
            kind='label'
        else:
            kind='other'
        x,y=row['x']*w,row['y']*h
        a,b=row['w']*w,row['h']*h
        yield (s,kind,x,y,a,b)


def common_numbers(groups,w,h):
    # Only revisit areas where number boxes persist across time. Don't
    # require the heading to be readable in the first pass.
    found=[]
    for i in range(5):
        for s,kind,x,y,a,b in tokens(groups[i+1]+groups[i+6],w,h):
            if kind!='num' or b<6 or b>h*.13:continue
            track=next((t for t in found if abs(t['x']-x)<b and abs(t['y']-y)<.55*b),None)
            if track is None:
                track=dict(x=x,y=y,frames={})
                found.append(track)
            track['frames'].setdefault(i,(x,y,a,b))
    return [t for t in found if len(t['frames'])>=3]


def reread(frames,w,h,points,ocr):
    boxes=[b for t in points for b in t['frames'].values()]
    size=median(v[3] for v in boxes)
    l=max(0,int(min(b[0] for b in boxes)-16*size))
    r=min(w,int(max(b[0]+b[2] for b in boxes)+5*size))
    top=max(0,int(min(b[1] for b in boxes)-4*size))
    bottom=min(h,int(max(b[1]+b[3] for b in boxes)+2*size))
    cw,ch=r-l,bottom-top
    factor=min(4.,3100/max(cw,ch))
    sw,sh=2*round(cw*factor/2),2*round(ch*factor/2)
    with tempfile.TemporaryDirectory() as td:
        td=Path(td)
        file=td/'region.rgb'
        with file.open('wb') as dst:
            for frame in frames:
                for y in range(top,bottom):
                    dst.write(frame[3*(y*w+l):3*(y*w+r)])
        lm.ff('-f','rawvideo','-pix_fmt','rgb24','-s',f'{cw}x{ch}','-i',file,
              '-vf',f'scale={sw}:{sh},hue=s=0,normalize=smoothing=0','-q:v',1,td/'%04d.jpg')
        result=ocr(td)
    return [[(s,k,x+l,y+top,a,b) for s,k,x,y,a,b in tokens(result[i],cw,ch)] for i in range(1,6)]


def pairs(row):
    labels=[v for v in row if v[1]=='label']
    for value,kind,x,y,a,b in row:
        if kind!='num':continue
        candidates=[]
        for name,_,u,v,c,d in labels:
            if not .45<b/d<3:continue
            gap=x-u-c
            if abs(y+b/2-v-d/2)<.58*max(b,d) and 0<=gap<=14*d:
                # No intervening control, number, or slash.
                if any(u+c+1<xx<x-1 and abs(yy+bb/2-y-b/2)<.65*b for _,_,xx,yy,aa,bb in row):continue
                candidates.append((gap/d,'inline',name,u,v))
            elif 0<=y-v-d<3*d and (abs(x-u)<d or abs(x+a/2-u-c/2)<d):
                if any(v+d+1<yy<y-1 and abs(xx-x)<d for _,_,xx,yy,aa,bb in row):continue
                candidates.append(((y-v-d)/d,'stacked',name,u,v))
        if not candidates:continue
        candidates.sort()
        if len(candidates)>1 and candidates[0][1]!=candidates[1][1]:continue
        _,layout,label,l,t=candidates[0]
        yield dict(layout=layout,name=label,value=int(value),box=(round(x),round(y),round(x+a),round(y+b)),
                   left=round(l),top=round(t))


def refine(frames,groups,w,h,original,ocr):
    points=common_numbers(groups,w,h)
    if not points or len(points)>18:return original
    boxes=[v for t in points for v in t['frames'].values()]
    if len(points)<2 and min(b[3] for b in boxes)>18 and original:return original
    if all(any(t.get('samples') and None not in t['samples'] and
               any(b and abs(b[0]-p['x'])<9 and abs(b[1]-p['y'])<6 for b in t['boxes'])
               for t in original) for p in points) and min(b[3] for b in boxes)>15:return original
    rows=reread(frames,w,h,points,ocr)
    tracks=[]
    for i,row in enumerate(rows):
        for pair in pairs(row):
            x,y,r,b=pair['box']
            if not any(abs(t['x']-x)<b-y and abs(t['y']-y)<.6*(b-y) for t in points):continue
            key=next((t for t in tracks if t['layout']==pair['layout'] and abs(t['x']-x)<b-y
                      and abs(t['y']-y)<.6*(b-y)),None)
            if key is None:
                key=dict(layout=pair['layout'],x=x,y=y,rows={})
                tracks.append(key)
            key['rows'][i]=pair
    for t in tracks:
        values=t['rows']
        votes=Counter(k['name'] for k in values.values())
        name,n=votes.most_common(1)[0]
        if n<4:continue
        boxes=[values[i]['box'] if i in values and values[i]['name']==name else None for i in range(5)]
        samples=[values[i]['value'] if boxes[i] else None for i in range(5)]
        # Cross-check a numeric token with the unenhanced passes. An isolated
        # disputed sample must not silently become a directional result.
        confirmed=0
        for i,rect in enumerate(boxes):
            if not rect:continue
            x,y,r,b=rect
            readings=[int(s) for s,k,xx,yy,a,d in tokens(groups[i+1]+groups[i+6],w,h)
                      if k=='num' and abs(xx-x)<.6*(b-y) and abs(yy-y)<.45*(b-y)]
            if samples[i] in readings:confirmed+=1
            elif readings:samples[i]=None
        if confirmed<3 or sum(v is not None for v in samples)<4:continue
        overlaps=[existing for existing in original if any(b and abs(b[0]-t['x'])<10 and abs(b[1]-t['y'])<6
                  for b in existing['boxes'])]
        if any('/' in existing['header'] for existing in overlaps):continue
        if len(overlaps)>1:continue
        for item in overlaps:original.remove(item)
        original.append(dict(name=name,header=name,votes=votes,index=0,boxes=boxes,samples=samples,
                             layout=t['layout'],label_left=min(k['left'] for k in values.values()),
                             label_top=min(k['top'] for k in values.values()),confirmed=confirmed))
    return original
