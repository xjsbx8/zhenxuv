"""One line per speech cue. All renderers and exports share the same frame boundaries."""
import re,unicodedata
from functools import lru_cache

BASE=.74
HEIGHT=.066

def baseline(c,W,H,default=.83):
    if c.get("story_line"):return BASE
    dy=(c.get('motion') or {}).get('strip_dy',0)*min(W,H)/1080/H
    if H/W<=1.55:return max(.1,min(.92,default+dy))
    # Prior releases could push the presenter caption another 95 pixels down.
    return max(.10,min(BASE,BASE+dy))

def weight(ch):
    if ch.isspace():return .34
    if ch in '，。！？、；：…,.!?':return .65
    return 1 if unicodedata.east_asian_width(ch) in 'FW' else .6

def jianying_size(text, width, height, scale=1.0):
    """Map the preview's 56 px em to native rich text on a 1080 short edge."""
    # Jianying 12 exports about 6.2 px per size unit on the short edge.
    # A portrait canvas already has a 1080-wide short edge. Never shrink it
    # again by width/height. Full-width punctuation occupies a whole cell.
    import math
    cells = sum(1.0 if unicodedata.east_asian_width(ch) in 'FW' or ch in 'MW@'
                else .66 for ch in text)
    line_px = .865 * 1080 * width / min(width, height)
    em_px = min(56 * scale, line_px / max(1, cells))
    return max(1., math.floor(em_px * 10 / 6.2) / 10)

@lru_cache(1024)
def breaks(text):
    # Choose breaks globally so the last line is not a single character.
    n=len(text);cost=[0]+[float('inf')]*n;prev=[0]*(n+1)
    for end in range(1,n+1):
        width=0
        for start in range(end-1,-1,-1):
            width+=weight(text[start])
            if width>15.6:break
            if text[start].isspace() or not text[start:end].strip():continue
            penalty=65+(width-11)**2*.42+max(0,5-width)**2*5
            if start:
                a,b=text[start-1],text[start]
                if b in '，。！？、；：…,.!?）”’%':penalty+=500
                if a.isspace() or a in '，。！？、；：…,.!?':penalty-=30
                elif a.isascii() and a.isalnum() and b.isascii() and b.isalnum():penalty+=120
                elif text.startswith(('但是','然后','所以','如果','就可以','这个','比如','或者','可能','而且','还有','你之前','在什么','当时','我没有'),start):penalty-=18
                elif b in '的了过着吗呢嘛吧':penalty+=20
                if a in '某这那一几第每在把或' or b in '个条件份里':penalty+=24
                if any((text[:start].endswith(w[:i]) and text[start:].startswith(w[i:])) for w in ('消息','视频','同事','找到','保存','文档','录屏','字幕','时候','之前','看到','什么','可能','或者') for i in range(1,len(w))):penalty+=30
            if cost[start]+penalty<cost[end]:
                cost[end]=cost[start]+penalty;prev[end]=start
    ranges=[]
    while n:
        start=prev[n]
        ranges.append((start,n));n=start
    return tuple(reversed(ranges))

def spans(c,frames):
    if 'caption_window' not in c:return _spans(c,frames)
    lo,hi=c['caption_window']
    if not c.get('caption'):return []
    # Keep all original caption pages, mapping their relative word timing to the new range.
    data=_spans(c,frames)
    if len(data)>hi-lo:raise ValueError('字幕区域太短，无法保留所有分句')
    result=[]
    first=lo
    for i,(_,last,a,b) in enumerate(data):
        end=min(hi-len(data)+i+1,max(first+1,lo+round(last*(hi-lo)/frames)))
        result.append((first,end,a,b))
        first=end
    return result

def _spans(c,frames):
    text=c.get('caption','')
    if not text.strip():return []
    if c.get("story_line"):return [(0,frames,0,len(text))]
    parts=breaks(text)
    if c.get('timing')=='phrase' and c.get('lex') and ''.join(v[2] for v in c['lex'])==text:
        parts=[];pos=0
        for _,_,w,*_ in c['lex']:
            parts.extend((pos+a,pos+b) for a,b in breaks(w));pos+=len(w)
    if len(parts)>frames:raise ValueError('字幕过密，请拆分或缩短')
    if len(parts)==1:return [(0,frames,*parts[0])]
    from visual import letters
    start=c.get('start',0)
    items,_=letters(dict(c,start=start,end=c.get('end',start+frames/30)))
    result=[];lo=0
    for j,(a,b) in enumerate(parts):
        left=len(parts)-j-1
        hi=frames
        if left:
            stamp=items[b][1]
            hi=max(lo+1,min(frames-left,round(stamp*30)))
        result.append((lo,hi,a,b));lo=hi
    return result

def cues(c,frames):
    for lo,hi,a,b in spans(c,frames):
        yield lo,hi,' '.join(c['caption'][a:b].split())

