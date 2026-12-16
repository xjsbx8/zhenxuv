"""Unprompted dashboard discovery on the source, using local Windows OCR."""
from collections import Counter,defaultdict
from pathlib import Path
from statistics import median
import json,re,tempfile
import live_media as lm
import table_metrics
from metric_read import compact


def ocr(td):
    lines=lm.cmd([lm.ROOT/'runtime/screen_ocr.exe'],cwd=td,timeout=65)
    out=defaultdict(list)
    for s in lines.decode('utf-8-sig').splitlines():
        if s.strip():
            row=json.loads(s)
            out[row['i']].append(row)
    return out


def runs(flags):
    a=None
    for j,active in enumerate([*flags,False]):
        if active and a is None:a=j
        if not active and a is not None:
            yield a,j
            a=None


def find_digits(frame,w,h,anchor):
    # Search immediately below the heading. Group strokes by height and
    # horizontal spacing; a smaller capacity denominator is a separate field.
    left,top,size=anchor
    x0=max(0,round(left-size*.95))
    x1=min(w,round(left+size*15))
    y0=max(0,round(top+size*1.1))
    y1=min(h,round(top+size*4.9))
    if y1-y0<8 or x1-x0<12:return []
    bg=median(frame[3*(y0*w+x0):3*(y0*w+x1):3])
    def ink(rgb):
        return max(rgb)>max(108,bg+64) if bg<128 else min(rgb)<bg-64
    grid=[]
    for y in range(y0,y1):
        line=frame[(y*w+x0)*3:(y*w+x1)*3]
        grid.append([ink(line[i:i+3]) for i in range(0,len(line),3)])
    bands=[(a,b) for a,b in runs([sum(row)>=2 for row in grid]) if b-a>=.86*size]
    if not bands:return []
    a,b=max(bands,key=lambda u:u[1]-u[0])
    height=b-a
    cols=list(zip(*grid[a:b]))
    spans=[]
    for i,j in runs([any(c) for c in cols]):
        ys=[k for k,row in enumerate(grid[a:b]) if any(row[i:j])]
        if not ys or max(ys)-min(ys)+1<height*.73 or j-i<.12*height:continue
        if spans and i-spans[-1][1]<.38*height:spans[-1][1]=j
        else:spans.append([i,j])
    return [(x0+i,y0+a,x0+j,y0+b) for i,j in spans if .18*height<=j-i<=5*height]


def scan(path,start,end,w,h):
    rate=5/(end-start)
    raw=lm.ff('-threads',2,'-ss',start,*lm.RESTRICT,'-i',path,'-an','-vf',
              f'fps={rate:.10f},scale={w}:{h},format=rgb24','-frames:v',5,'-f','rawvideo','pipe:1')
    step=w*h*3
    if len(raw)!=step*5:raise ValueError('找不到完整五帧')
    frames=[raw[i*step:(i+1)*step] for i in range(5)]
    with tempfile.TemporaryDirectory() as td:
        td=Path(td)
        source=td/'scenes.rgb'
        source.write_bytes(raw)
        for n,fx in enumerate(['eq=gamma=2.2,negate','eq=gamma=2.8,negate']):
            lm.ff('-f','rawvideo','-pix_fmt','rgb24','-s',f'{w}x{h}','-i',source,
                  '-vf',f'scale={w*(4+n)//2}:{h*(4+n)//2},{fx}','-start_number',1+n*5,'-q:v',1,td/'%04d.jpg')
        groups=ocr(td)
    return frames,groups


def labels(groups,w,h):
    tracks=[]
    for i in range(5):
        for row in groups[i+1]+groups[i+6]:
            label=compact(row['text'])
            if not re.fullmatch(r'[a-z\u4e00-\u9fff]{2,14}(/[a-z\u4e00-\u9fff]{1,12}){0,3}',label):continue
            pos=(row['x']*w,row['y']*h,row['h']*h)
            if pos[2]<6:continue
            close=[t for t in tracks if t['parts']==label.count('/')+1
                and abs(pos[0]-t['last'][0])<w*.048 and abs(pos[1]-t['last'][1])<h*.024]
            if not close:
                t=dict(parts=label.count('/')+1,names=Counter(),positions={},last=pos)
                tracks.append(t)
            else:t=min(close,key=lambda t:abs(pos[0]-t['last'][0])+abs(pos[1]-t['last'][1]))
            t['names'][label]+=1
            t['positions'].setdefault(i,pos)
            t['last']=pos
    for t in tracks:
        ps=t['positions']
        if len(ps)<3:continue
        name,n=t['names'].most_common(1)[0]
        if n<2:
            # Recover a heading only if independently observed character votes
            # converge to a word actually read in one of the source frames.
            words=list(t['names'].elements())
            if len(words)<3 or len({len(v) for v in words})!=1:continue
            columns=[Counter(c).most_common(1)[0] for c in zip(*words)]
            if any(count*2<=len(words) for _,count in columns):continue
            name=''.join(c for c,_ in columns)
            if name not in words:continue
            t['names'][name]+=1
        yield name,t["names"],[ps[min(ps,key=lambda j:abs(j-i))] for i in range(5)]


def identify(frames,groups,w,h):
    out=[]
    for name,votes,ps in labels(groups,w,h):
        spans=[find_digits(f,w,h,p) for f,p in zip(frames,ps)]
        parts=name.split('/')
        # Require all columns; no left shift when OCR misses one.
        good=[b if len(b)>=len(parts) and abs(b[0][0]-p[0])<p[2]*1.4 else []
              for b,p in zip(spans,ps)]
        if sum(bool(b) for b in good)<4:continue
        for j,label in enumerate(parts):
            boxes=[b[j] if b else None for b in good]
            out.append(dict(name=label,header=name,votes=votes,index=j,boxes=boxes))
    return out[:10]


def crop(frame,w,box):
    x,y,r,b=box
    return b''.join(frame[3*(j*w+x):3*(j*w+r)] for j in range(y,b))


def recognize(frames,tracks,w):
    # OCR often discards isolated one-digit words. Repeat the same crop,
    # then check the transcribed copies for consistency.
    cells=[]
    for t in tracks:
        for i,box in enumerate(t['boxes']):
            if not box:continue
            x,y,r,b=box
            data=crop(frames[i],w,box)
            cols,rows=r-x,b-y
            if cols>rows*3.5:continue
            dark=frames[i][3*(max(y-2,0)*w+x)]<128
            width=min(146,round(cols*48/rows))
            count=5 if width<50 else 2
            for pad in [0,1]:
                dst=bytearray([255])*400*92
                for v in range(48):
                    for u in range(width):
                        k=3*(v*rows//48*cols+u*cols//width)
                        pix=max(data[k:k+3])
                        val=255-pix if dark else pix
                        if pad:val=0 if val<142 else 255
                        for n in range(count):
                            dst[(v+22)*400+200-(width+10)*count//2+n*(width+10)+u]=val
                cells.append((t,i,dst,count))
    if not cells:return
    with tempfile.TemporaryDirectory() as td:
        td=Path(td)
        raw=td/'digits.gray'
        raw.write_bytes(b''.join(c[2] for c in cells))
        lm.ff('-f','rawvideo','-pix_fmt','gray','-s','400x92','-i',raw,
              '-vf','gblur=sigma=1.1','-q:v',1,td/'%04d.jpg')
        rows=ocr(td)
    for j,(t,i,_,count) in enumerate(cells,1):
        text=compact(''.join(x['text'] for x in sorted(rows[j],key=lambda x:x['x'])))

        samples=t.setdefault('samples',[None]*5)
        if not re.fullmatch('[0-9]{2,12}',text) or len(text)%count:continue
        word=text[:len(text)//count]
        if text!=word*count:continue
        samples[i]=int(word) if samples[i] in (None,int(word)) else None


def shape(frame,w,box):
    # An observed glyph can be matched only to samples of the same typeface
    # that OCR read in this clip. Never interpolate a missing count.
    x,y,r,b=box
    pix=crop(frame,w,box)
    cols=r-x
    rows=b-y
    dark=frame[3*(max(0,y-2)*w+x)]<128
    mask=[(max(pix[i:i+3])>120)==dark for i in range(0,len(pix),3)]
    spans=list(runs([any(mask[j::cols]) for j in range(cols)]))
    out=[]
    for l,right in spans:
        if right-l<.2*rows:continue
        out.append(bytes(mask[(i*rows//24)*cols+l+j*(right-l)//16] for i in range(24) for j in range(16)))
    return out


def distance(a,b):
    # One-pixel registration tolerance after raster normalization.
    def shift(dx,dy):
        return sum(a[i]!=(b[i+dy*16+dx] if 0<=i%16+dx<16 and 0<=i//16+dy<24 else 0)
                   for i in range(384))
    return min(shift(dx,dy) for dy in (-1,0,1) for dx in (-1,0,1))


def match_missing(items):
    refs=defaultdict(list)
    for t in items:
        if t.get('layout'):continue
        for value,shapes in zip(t['samples'],t['shapes']):
            if value is not None and len(str(value))==len(shapes):
                for digit,s in zip(str(value),shapes):refs[digit].append(s)
    for t in items:
        for i,shapes in enumerate(t['shapes']):
            if t.get('layout') or t['samples'][i] is not None or len(shapes)!=1:continue
            scores=sorted((min(distance(shapes[0],s) for s in ref),digit)
                          for digit,ref in refs.items())
            if len(scores)<3:continue
            best,digit=scores[0]
            margin=scores[1][0]-best
            # A second independent reading can support a moderate raster
            # difference, but only with greater separation from the runner-up.
            support=sum(distance(shapes[0],s)<=54 for s in refs[digit])
            if (best<=36 and margin>=22) or (support>=2 and margin>=30):
                t['samples'][i]=int(scores[0][1])
                t.setdefault('matched',[]).append(i+1)


def detect(p,x):
    m=p.pool[x['source']]
    w,h=(
        (1280,2*round(640*m['h']/m['w'])) if m['w']>=m['h'] else (2*round(640*m['w']/m['h']),1280))
    frames,g=scan(lm.verified(m),x['lo']/30,x['hi']/30,w,h)
    tracks=identify(frames,g,w,h)
    recognize(frames,tracks,w)
    tracks=table_metrics.refine(frames,g,w,h,tracks,ocr)
    result=[]
    for t in tracks:
        if sum(v is not None for v in t.get('samples',[]))<2:continue
        t['shapes']=[shape(frames[i],w,b) if b else [] for i,b in enumerate(t['boxes'])]
        t['regions']=[[round(100*a/b,2) for a,b in zip((l,y,r-l,z-y),(w,h,w,h))]
                      if rect else None for rect in t['boxes'] for l,y,r,z in [rect or (0,0,0,0)]]
        result.append(t)
    if result:
        boxes=[b for t in result for b in t['boxes'] if b]
        left=max(0,min([b[0] for b in boxes]+[t.get('label_left',w) for t in result])-25)
        top=max(0,min([b[1] for b in boxes]+[t.get('label_top',h) for t in result])-65)
        right=min(w,max(b[2] for b in boxes)+25)
        base=min(h,max(b[3] for b in boxes)+20)
        with tempfile.TemporaryDirectory() as td:
            f=Path(td)/'area.rgb'
            f.write_bytes(b''.join(crop(frame,w,(left,top,right,base)) for frame in frames))
            jpg=lm.ff('-f','rawvideo','-pix_fmt','rgb24','-s',f'{right-left}x{base-top}','-i',f,
                      '-vf','scale=384:216:force_original_aspect_ratio=decrease,pad=384:216:(ow-iw)/2:(oh-ih)/2,tile=5x1',
                      '-frames:v',1,'-q:v',1,'-f','image2pipe','-c:v','mjpeg','pipe:1')
        sheet=p.folder/('auto-'+lm.digest([m['sha256'],x['lo'],x['hi']])[:16]+'.jpg')
        sheet.write_bytes(jpg)
        for t in result:t['evidence']=str(sheet)
    return result


def summarize(tracks):
    match_missing(tracks)
    result=[]
    for t in tracks:
        # Vote across neighbouring frames for the same moving heading.
        votes=t['votes'].copy()
        for other in tracks:
            if other is t or other['index']!=t['index'] or other['id']==t['id']:continue
            if abs(other['start']-t['start'])>10:continue
            if not set(other['votes'])&set(t['votes']):continue
            a,b=[next(r for r in v['regions'] if r) for v in (t,other)]
            if abs(a[0]-b[0])<=7 and abs(a[1]-b[1])<=4:votes.update(other['votes'])
        header=votes.most_common(1)[0][0]
        name=header.split('/')[t['index']]
        vals=t['samples']
        valid=[v for v in vals if v is not None]
        trend='uncertain'
        if len(valid)>=4 and vals[0] is not None and vals[-1] is not None:
            trend=('flat' if len(set(valid))==1 else 'up' if valid==sorted(valid)
                   else 'down' if valid==sorted(valid,reverse=True) else 'mixed')
        result.append(dict(id=t['id'],name=name,heading=header,column=t['index']+1,
            layout=t.get('layout','stacked'),cross_checked=t.get('confirmed'),samples=vals,trend=trend,verified=trend in ('up','down'),
            delta=None if trend=='uncertain' else valid[-1]-valid[0],
            regions=t['regions'],evidence=t['evidence'],glyph_matches=t.get('matched',[])))
    return result


def automatic(row,plan):
    return (plan.get('auto_metrics',True) and row.get('mode') in ('simulation','ui')
            and row.get('view') in ('change','operation')
            and row.get('metric',{}).get('expect')!='text')


def verify(p,plan,nodes,rows,reasons):
    from concurrent.futures import ThreadPoolExecutor
    from copy import deepcopy
    import metric_read
    facts={row['id']:row for row in rows}
    targets=[x for x in nodes if automatic(facts[x['id']],plan)]
    manual=[x for x in nodes if x not in targets]
    checks=metric_read.verify(p,plan,manual,[f for f in rows if not automatic(f,plan)],reasons)
    nodes[:]=[x for x in nodes if x in manual or x in targets]
    if not targets:return checks
    cache=plan.setdefault('dashboard',{})
    def job(x):
        try:return detect(p,x)
        except (OSError,ValueError,RuntimeError,IndexError,KeyError,ZeroDivisionError):return None
    unseen=[x for x in targets if x['id'] not in cache][:8]
    with ThreadPoolExecutor(max_workers=2) as pool:
        for x,items in zip(unseen,pool.map(job,unseen)):
            if items is not None:cache[x['id']]=items
    groups=defaultdict(list)
    for x in targets:
        key=(x['source'],x['product'],x['mode'],x['thread'])
        for t in cache.get(x['id'],[]):
            groups[key].append(dict(deepcopy(t),id=x['id'],start=x['start']))
    readings=defaultdict(list)
    for items in groups.values():
        for item in summarize(items):readings[item['id']].append(item)
    for x in targets:
        k=x['id']
        facts_k=facts[k]
        vals=readings[k]
        required=bool(x.get('subtle') or facts_k.get('metric') or not x['before'] or not x['after'] or
                      re.search('计数|数字|数量|读数|统计|数值|counter|count|[0-9]',x['seen']+x['after'],re.I))
        if not vals and not required and k in cache and x['before']!=x['after']:continue
        eligible=[v for v in vals if v['verified']]
        selected=max(eligible or vals,key=lambda v:(abs(v['delta'] or 0),-v['column']),default=None)
        if selected:
            report=dict(selected,auto=True,metrics=vals,
                source_times_s=[round((x['lo']+(x['hi']-x['lo'])*(i+.5)/5)/30,3) for i in range(5)])
            checks[k]=report
        if not eligible:
            reasons[k]='未找到可复核的变化指标，需补充画面' if k in cache else '本地识别失败或超出单轮 8 镜预算'
            nodes.remove(x)
            continue
        x['measurement']=report
        x['seen']='；'.join(v['name']+f" {v['samples'][0]}→{v['samples'][-1]}" for v in eligible)
        if not x['before'] or not x['after']:
            x['before']=selected['name']+' '+str(selected['samples'][0])
            x['after']=selected['name']+' '+str(selected['samples'][-1])
    # Only an unbroken source interval with a common independently read
    # metric can bridge two change rows. This proves progression, not cause.
    ordered=sorted(targets,key=lambda x:x['sig'])
    for a,b in zip(ordered,ordered[1:]):
        if a not in nodes or b not in nodes or b['view']!='change':continue
        if any(a[key]!=b[key] for key in ('source','mode','product','thread')) or abs(a['end']-b['start'])>.001:continue
        if 'measurement' not in a or 'measurement' not in b:continue
        pairs=[]
        for u in a['measurement']['metrics']:
            for v in b['measurement']['metrics']:
                if not u['verified'] or not v['verified']:continue
                if any(u[key]!=v[key] for key in ('name','heading','column','trend')):continue
                if abs(u['regions'][-1][0]-v['regions'][0][0])>10 or abs(u['regions'][-1][1]-v['regions'][0][1])>7:continue
                gap=v['samples'][0]-u['samples'][-1]
                if gap*u['delta']<0 or abs(gap)>max(abs(u['delta']),abs(v['delta'])):continue
                pairs.append((u,v))
        if not pairs:continue
        u,v=max(pairs,key=lambda pair:abs(pair[0]['delta'])+abs(pair[1]['delta']))
        a['view']='operation'
        a['after']=b['before']=u['name']+f" 连续采样 {u['samples'][-1]}→{v['samples'][0]}"
        a['before']=u['name']+' '+str(u['samples'][0])
        b['after']=v['name']+' '+str(v['samples'][-1])
        a['progression']=b['id']
    return checks
