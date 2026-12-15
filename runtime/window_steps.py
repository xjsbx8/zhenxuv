"""Local independent screen-state tracks for 30 fps recordings. Times never come from the host."""
from itertools import groupby
from statistics import median
import json,math,re
import live_media as lm
import media_color
from screen_index import norm

W,H,STEP=192,144,9
SIZE=W*H*3
REV='window-8.0'
PHONE=re.compile('停止镜像|屏幕镜像|控制中心|投屏|镜像输出')
HOME=re.compile('手机主屏|手机桌面|主屏幕|无日程')
FAIL=re.compile('正在加载|加载中|请稍候|请重试|发送失败|操作失败|网络错误|请求失败|失败|未成功|没有成功|不成功|未完成|未找到|没有找到|无结果|无权限|未通过|错误|loading|failed',re.I)


def roles(steps):
    # Legacy transcripts sometimes only describe what is visible inside the handset.
    cues=[' '.join(norm(x) for x in s.get('visible',[])) for s in steps]
    mirrored=any(PHONE.search(x) or s.get('interaction','').startswith('phone_')
                 for x,s in zip(cues,steps))
    def infer(s,q):
        if s.get('interaction'):return s['interaction']
        if mirrored and PHONE.search(q):return 'phone_controls'
        if mirrored and HOME.search(q):return 'phone_home'
        return 'desktop'
    return [infer(s,q) for s,q in zip(steps,cues)]


def panels(frame):
    # Columns of a narrow, darker window on a lighter desktop. Bridge small icon holes.
    dark=[x for x in range(W) if sum(frame[(y*W+x)*3+1]<208
          for y in range(24,94,3))>=12]
    spans=[]
    for x in dark:
        if not spans or x-spans[-1][1]>5:spans.append([x,x+1])
        else:spans[-1][1]=x+1
    windows=[]
    for left,right in spans:
        width=right-left
        if not W*.14<width<W*.5:continue
        top=next((y for y in range(0,49) if sum(frame[(y*W+x)*3+1]<160
                  for x in range(left,right))>.54*width),None)
        if top is None:continue
        red=green=blue=warm=low=0
        count=0
        for y in range(top+17,min(top+98,140)):
            for x in range(left,right):
                k=3*(y*W+x)
                r,g,b=frame[k:k+3]
                count+=1
                low+=max(r,g,b)<137
                if max(r,g,b)-min(r,g,b)>76 and max(r,g,b)>144:
                    red+=r-max(g,b)>38
                    green+=g-max(r,b)>24
                    blue+=b-max(r,g)>38
                    warm+=min(g,r)-b>36
        if count==0:continue
        rich=min(red,green,warm)/count
        dim=low/count
        state='change'
        if rich>.004 and blue/count>.022 and .12<dim<.56:state='home'
        elif dim>.51 and blue/count>.008 and rich<.004:state='controls'
        windows.append(dict(x=left/W,w=width/W,top=top/H,state=state))
    return windows


def features(p,ref):
    m=p.pool[ref]
    path=media_color.preview_file(m,p.folder)
    store=p.folder/'Screen'
    store.mkdir(exist_ok=True)
    cache=store/('windows-'+lm.digest([m['media_key'],REV])+'.json')
    if cache.is_file():
        try:return json.loads(cache.read_text('utf8'))
        except (ValueError,OSError):pass
    frames=[]
    for start in range(0,math.ceil(m['duration']),60):
        raw=lm.ff(*lm.RESTRICT,'-ss',start,'-t',60,'-i',path,'-an','-vf',
                  "select='not(mod(n,9))',scale=192:144:flags=area",'-fps_mode','passthrough',
                  '-pix_fmt','rgb24','-f','rawvideo','pipe:1')
        if len(raw)%SIZE:raise ValueError('窗口取帧失败')
        frames.extend(panels(raw[i:i+SIZE]) for i in range(0,len(raw),SIZE))
    media_color.write(cache,frames)
    return frames


def inside(h,box):
    return box['x']<=h['x']+h['w']/2<=box['x']+box['w'] and box['top']<=h['y']<=.92


def link(frames,rows):
    tracks=[]
    for i,boxes in enumerate(frames[:len(rows)]):
        hits=rows[i][1]
        available=[t for t in tracks if t[-1]['i']==i-1]
        for box in boxes:
            x=box['x']+box['w']/2
            candidates=[(abs(t[-1]['cx']-x)+abs(t[-1]['top']-box['top']),j)
                        for j,t in enumerate(available)]
            dist,idx=min(candidates,default=(1,0))
            if dist<min(.17,box['w']*.48):
                track=available.pop(idx)
            else:
                track=[]
                tracks.append(track)
            visible=[norm(h['text']) for h in hits if inside(h,box)]
            mirror=any(PHONE.search(v) or v=='airplay' for v in visible)
            track.append(dict(box,i=i,cx=x,mirror=mirror))
    return tracks


def phone_groups(frames,rows,kinds,lengths,total,explicit=False):
    out=[]
    for track_id,track in enumerate(link(frames,rows)):
        anchored=sum(r['mirror'] for r in track)>=2
        # A generic dark strip cannot establish that a phone is being mirrored.
        if not anchored and (not explicit or not any(r['state']=='home' for r in track)):continue
        widest=max(r['w'] for r in track)
        for r in track:r['occluded']=r['w']<widest*.84
        for state,members in groupby(track,key=lambda r:r['state']):
            segment=list(members)
            if state not in ('controls','home') or len(segment)<3:continue
            event=segment[0]['i']*STEP
            end=min(total,(segment[-1]['i']+1)*STEP)
            for i,kind in enumerate(kinds):
                if kind!='phone_'+state:continue
                n=lengths[i]
                first=event
                if state=='home':
                    # Show the change into the home screen, never splice in a different window.
                    prior=[r for r in track if event-27<=r['i']*STEP<event]
                    if not any(r['state']=='controls' for r in prior):continue
                    first=max(prior[0]['i']*STEP,event-min(round(n*.44),max(0,n-(end-event))))
                else:
                    # Prefer a clear view, even if it starts later than the first OCR hit.
                    def cost(a):
                        return sum(max(0,min(a+n,(r['i']+1)*STEP)-max(a,r['i']*STEP))
                                   for r in segment if r['occluded'])
                    if end-first>n:
                        first=min([first,end-n]+[r['i']*STEP for r in segment if r['i']*STEP+n<=end],key=cost)
                # If the other window moves away, use the clear tail and a few
                # frames of the transition, without replaying the following shot.
                if state=='controls' and cost(first)>0:
                    clear=next((r['i']*STEP for r in segment if not r['occluded'] and r['i']*STEP>=first),None)
                    following=[r for r in track if r['i']*STEP>=end and r['i']*STEP<end+STEP]
                    if clear and end-clear>=n-19 and following and following[0]['state']=='home':
                        first=clear
                        end+=min(STEP,max(0,n-10-(end-clear)))
                stop=min(first+n,end)
                shown=[r for r in segment if r['i']*STEP<stop and (r['i']+1)*STEP>first]
                blocked=sum(r['occluded'] for r in shown)/len(shown)
                if blocked>.6:continue
                cx=median(r['cx'] for r in shown)
                out.append(dict(step=i,start=first,end=stop,score=round(1.18-.42*blocked,4),
                        width=widest,anchor=[round(cx,4),.5],status='candidate',window='phone',
                        track=track_id,state=state,visible_from=max(first,event),
                        centers=[[r['i']*STEP,round(r['cx'],4)] for r in shown],
                        occluded=round(blocked,3),corroborated=anchored))
    return out


def chat_context(rows,steps,kinds):
    # Require the composer to share its window with the preceding app state.
    # A message visible only in history or in another foreground app is not a command.
    keep={}
    for i,kind in enumerate(kinds):
        if kind!='chat_input':continue
        previous=next((s for j,s in reversed(list(enumerate(steps[:i])))
                       if kinds[j]=='desktop' and s.get('visible')),None)
        if not previous:continue
        anchors=[norm(v) for v in previous['visible'] if len(norm(v))>=3]
        if not anchors:continue
        keep[i]=set()
        for f,hits in rows:
            if any(any(q in norm(h['text']) for q in anchors) for h in hits):
                keep[i].add(f)
    return keep


def desktop_rows(rows,frames):
    return [(f,[h for h in hits if not any(inside(h,b) for b in frames[i])])
            if i<len(frames) else (f,hits) for i,(f,hits) in enumerate(rows)]


def review(hit):
    if not hit:return ''
    issues=[]
    if hit.get('observation'):issues.append('请核对无文字画面的操作与结果')
    if hit.get('sent') and hit['receipt'].get('processing'):issues.append('已显示发送内容，未验证执行结果')
    if hit.get('approx'):issues.append('OCR 存在漏字，请核对指令')
    if hit.get('occluded',0)>.05:issues.append('投屏有局部遮挡')
    if hit.get('window')=='phone' and not hit.get('corroborated'):issues.append('仅有形态证据，请核对投屏')
    return '，'.join(issues)

def receipt(rows, start, message, wait, total):
    """Verify the same command has moved from composer to thread, excluding busy frames."""
    from difflib import SequenceMatcher
    original=norm(message)
    if len(original)<6:return None
    stable=[]
    for frame,hits in rows:
        if frame<start:continue
        if frame>=start+90:break
        texts=[norm(h['text']) for h in hits]
        if any(re.search('发送失败|网络错误|重试|失败|异常',v) for v in texts):break
        # A sent bubble is evidence of submission only. A worker status elsewhere
        # in the thread does not undo that evidence. Never use it as a success result.
        busy=any((wait.search(v) or FAIL.search(v)) and v not in ('正在工作中','正在工作') for v in texts)
        found=next((h for h,v in zip(hits,texts) if h['y']<.45 and len(v)>=6 and
                    SequenceMatcher(None,original,v,autojunk=False).ratio()>=.78),None)
        if not found or busy or (stable and abs(stable[-1][1]['y']-found['y'])>.12):
            if len(stable)>=2:break
            stable=[]
            continue
        stable.append((frame,found,any(v in ('正在工作','正在工作中') for v in texts)))
        if len(stable)==4:break
    if len(stable)<2:return None
    first,h,_=stable[0]
    return dict(start=first,end=min(total,stable[-1][0]+STEP),processing=any(r[2] for r in stable),
                anchor=[round(h['x']+h['w']/2,4),round(h['y']+h['h']/2,4)])


def use_receipt(g,n):
    """Reserve time for a verified acknowledgement without repeating or stretching the clip."""
    start=g['start']
    amount=min(n,g['input_frames'])
    runs=[[start,start+amount]]
    receipt=g.get('receipt')
    if receipt and n>=30:
        take=min(max(15,n-amount),receipt['end']-receipt['start'],n-15)
        if take>0:
            runs[0][1]=start+min(amount,n-take)
            runs.append([receipt['start'],receipt['start']+take])
    return dict(g,runs=runs,sent=len(runs)>1,frames=[start,runs[-1][1]])
