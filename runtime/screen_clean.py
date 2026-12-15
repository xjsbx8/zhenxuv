"""Detect gaps in the existing 10 Hz UI scan; playback ranges use half-open 30 fps frames."""
import re,statistics
import screen_index as idx

WAIT=re.compile(r'^(?:(?:正在)?(?:加载|缓冲|载入|连接|读取|请求|查询|初始化)(?:中|数据中)?(?:请稍候|请稍等)?|请稍候|请稍等|loading|buffering|pleasewait|connecting|justamoment)\d*$',re.I)
def metrics(f,x0,x1,y0,y1):
    rows=[f[i*80+x0:i*80+x1] for i in range(y0,y1)]
    crop=b''.join(rows)
    edges=sum(abs(a-b)>=9 for row in rows for a,b in zip(row,row[1:]))
    mid=statistics.median(crop)
    return edges/len(crop),sum(abs(v-mid)>8 for v in crop)/len(crop),max(crop)-min(crop)

def detect(raw,data):
    frames=[raw[i:i+3840] for i in range(0,len(raw),3840)]
    if not frames:return []
    base=round(data['start']*30);end=round(data['end']*30)
    tags=['']*len(frames)
    # Ignore sidebars only when the left pane has persistent content and
    # the main pane visibly transitions from rich content to empty (or back).
    values=[]
    for f in frames:
        whole=metrics(f,4,76,6,43)
        right=metrics(f,32,74,8,40)
        center=metrics(f,42,68,16,32)
        left=metrics(f,1,26,7,43)
        values.append((whole,right,center,left))
    rich=sum(r[0]>.105 and c[0]>.10 for _,r,c,_ in values)>=3
    for i,(w,r,c,l) in enumerate(values):
        if w[2]<17 or (w[0]<.009 and w[1]<.024):
            tags[i]='blank'
        elif rich and l[0]>.05 and (r[0]<.024 and r[1]<.095 or c[2]<40 and c[0]<.03 and r[0]>.06):
            tags[i]='empty_pane'
    # A compact spinner can turn on top of an already drawn page. Only mark
    # localized, sustained motion immediately after an empty pane or on open.
    for i in range(len(frames)-4):
        if tags[i] or (i and tags[i-1] not in ('blank','empty_pane')):continue
        seen=set();j=i+1
        while j<len(frames) and not tags[j] and j-i<=40:
            moving=[n for n,(x,y) in enumerate(zip(frames[j-1],frames[j]))
                    if abs(x-y)>=9 and 15<=n//80<=32 and 22<=n%80<=58]
            if not 2<=len(moving)<=30:break
            coords=seen|{(n%80,n//80) for n in moving}
            xs,ys=zip(*coords)
            if max(xs)-min(xs)>10 or max(ys)-min(ys)>10:break
            seen=coords;j+=1
        if j-i>=5 and j-i<=40 and len(seen)>=9:
            xs,ys=zip(*seen)
            if min(max(xs)-min(xs),max(ys)-min(ys))>=3:
                tags[i:j]=['loading']*(j-i)
    for hit in data['hits']:
        word=idx.norm(hit['text'])
        if not WAIT.fullmatch(word):continue
        if not (.13<hit['x']+hit['w']/2<.9 and .12<hit['y']+hit['h']/2<.89):continue
        if word in ('加载','连接','查询','读取','请求','初始化','缓冲','载入') and not re.search(r'\.\.|…',hit['text']):continue
        j=min(len(frames)-1,max(0,round((hit['time']-data['start'])*10)))
        # Extend only across visually similar neighbors. A static "loading" label
        # on one page must not suppress the newly visible result.
        for side in (-1,1):
            for h in range(1+round(data['interval']*10)):
                k=j+h*side
                if k<0 or k>=len(frames):break
                if h and sum(abs(x-y)>14 for x,y in zip(frames[k],frames[j]))>48:break
                tags[k]='loading'
    gaps=[];i=0
    while i<len(tags):
        if not tags[i]:i+=1;continue
        j=i+1
        while j<len(tags) and tags[j]:j+=1
        reason='loading' if 'loading' in tags[i:j] else tags[i]
        if j-i>=2 or reason=='loading':
            a=max(base,base+3*i-2);b=min(end,base+3*j)
            if gaps and a<=gaps[-1]['last']:
                gaps[-1]['last']=b
            else:gaps.append(dict(first=a,last=b,reason=reason))
        i=j
    return gaps

def choose(opt,d,data,gaps):
    """Keep the event at its spoken frame; skip waits and bound any trailing hold."""
    if not gaps:return
    first=round(data['start']*30);stop=round(data['end']*30)
    event=round(opt['event']*30);frames=round(d*30)
    if any(g['first']<=event<g['last'] for g in gaps):
        opt.update(status='review',conflict='event_in_gap');return
    offset=round((opt['event']-opt['at'])*30)
    if not any(g['last']>event-offset and g['first']<event-offset+frames+1 for g in gaps):return
    spans=[];pos=first
    for g in gaps:
        if pos<g['first']:spans.append((pos,g['first']))
        pos=g['last']
    if pos<stop:spans.append((pos,stop))
    at=next((i for i,(a,b) in enumerate(spans) if a<=event<b),None)
    if at is None:opt.update(status='review',conflict='outside_scan');return
    a,b=spans[at]
    # Do not jump to another operation after the result. Only bridge a wait
    # before the result, or immediately after an observed click.
    if opt['basis']=='click_response' and at+1<len(spans) and b-event<25:
        if spans[at+1][0]-b<=150:beyond=spans[at+1]
        else:beyond=None
    else:beyond=None
    # Once waits are removed we can hold a short result at EOF. Do not
    # compensate for missing tail frames by starting in the previous operation.
    offset=round(opt['speech_offset']*30)
    before=min(event-a,offset)
    runs=[];missing=offset-before
    if missing and at and a-spans[at-1][1]<=150:
        left,right=spans[at-1]
        take=min(missing,right-left)
        runs.append([right-take,right]);missing-=take
    actual=offset-missing
    needed=frames-actual
    runs.append([event-before,min(b,event+needed)])
    if beyond and event+needed>b:
        left,right=beyond
        runs.append([left,min(right,left+event+needed-b)])
    hold=frames-sum(y-x for x,y in runs)
    error=actual/30-opt['speech_offset']
    if abs(error)>.32 or hold>min(24,frames*.35) or frames-actual-hold<min(9,frames*.2):
        opt.update(status='review',conflict='short_clean_window');return
    opt.update(at=round(runs[0][0]/30,6),runs=runs,offset=round(actual/30,5),
               error=round(error,4),hold_frames=hold,post_seconds=round((frames-actual-hold)/30,4))

def trim(step,u,c):
    """Map an optional narration trim to source ranges. Never expose discarded frames."""
    runs=step.get('runs')
    if not runs:return None
    lo=round((c['start']-u['start'])*30);hi=round((c['end']-u['start'])*30)
    kept=[];pos=0
    for a,b in runs:
        left=max(0,lo-pos);right=min(b-a,hi-pos)
        if right>left:kept.append([a+left,a+right])
        pos+=b-a
    return kept

def offset(step,u,c):
    return step.get('offset',step['event']-step['at'])-(c['start']-u['start'])


def windows(data,events):
    """Offer whole clean runs to a visual host when speech has no literal UI match."""
    start=round(data['start']*30);end=round(data['end']*30)
    gaps=events.get('gaps',[])
    bounds={start,end}
    for g in gaps:bounds.update((g['first'],g['last']))
    for change in events['changes']:
        n=round(change['t']*30)
        if change['mass']>.20 and not any(g['first']-3<=n<=g['last']+3 for g in gaps):
            bounds.add(n)
    out=[]
    marks=sorted(bounds)
    for a,b in zip(marks,marks[1:]):
        if b-a<20 or any(a<g['last'] and g['first']<b for g in gaps):continue
        # Sample across the interval. Never infer a sustained result across a long recording.
        for lo in range(a,b,150):
            hi=min(lo+150,b)
            if hi-lo<20:continue
            times=[(lo+2)/30,((lo+hi)//2)/30,(hi-3)/30]
            out.append(dict(start=lo/30,end=hi/30,times=times,screen=True,quality=round(min(1,(hi-lo)/90),3)))
    return sorted(out,key=lambda v:-v['quality'])[:8]
