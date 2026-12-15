"""Locate a social-app list, not the outer search panel, message pane or entire display."""
import re
import statistics
from collections import Counter
import media_color
import screen_index

W,H=384,216
HINT=re.compile(r'微信|weixin|wechat|通讯录|联系人|会话列表|聊天列表|聊天记录|群聊|文件传输助手|订阅号|企业微信|钉钉|飞书|lark|telegram|whatsapp|discord|messenger|qq聊天|qq群|contacts|chats')


def columns(rgb):
    """Look for narrow rows of coloured avatars with regularly spaced centres."""
    hits=[]
    for x in range(2,W-5):
        start=None
        runs=[]
        for y in range(H):
            i=(y*W+x)*3
            r,g,b=rgb[i],rgb[i+1],rgb[i+2]
            if max(r,g,b)-min(r,g,b)>=38:
                if start is None:start=y
            elif start is not None:
                if 3<=y-start<=H*.17:runs.append((start,y))
                start=None
        if len(runs)<3:continue
        centres=[(a+b)*.5 for a,b in runs]
        votes=Counter()
        for j,(a,b) in enumerate(runs[:-1]):
            d=centres[j+1]-centres[j]
            if 7<=d<=H*.23 and .20*d<=b-a<=.97*d:
                for v in range(round(d)-1,round(d)+2):votes[v]+=1
        if not votes:continue
        pitch=max(votes,key=lambda v:(votes[v],-abs(v-statistics.median(votes))))
        if votes[pitch]<2:continue
        anchors=[c for c,(a,b) in zip(centres,runs) if .23*pitch<=b-a<=.97*pitch]
        if not anchors:continue
        aligned=max(([v for v in anchors if abs((v-c)/pitch-round((v-c)/pitch))<.20]
                     for c in anchors),key=len)
        if len(aligned)>=3:hits.append((x,pitch,aligned))
    return hits


def locate(rgb,rows,window=None):
    """Confirm a neighbouring name column. Coordinates are relative to the source frame."""
    hits=columns(rgb)
    if not hits:return
    social=any(HINT.search(screen_index.norm(r['text'])) for r in rows)
    groups=[]
    for x,pitch,anchors in hits:
        if not groups or x-groups[-1][-1][0]>2 or abs(pitch-groups[-1][-1][1])>3:
            groups.append([])
        groups[-1].append((x,pitch,anchors))
    candidates=[]
    for group in groups:
        l=group[0][0];r=group[-1][0]+1
        pitch=statistics.median(v[1] for v in group)
        if not .20*pitch<=r-l<=1.15*pitch:continue
        anchors=max((q[2] for q in group),key=len)
        texts=[(v['x']*W,(v['y']+v['h']/2)*H,(v['x']+v['w'])*W) for v in rows
               if r-1<=v['x']*W<=r+pitch and v['h']*H<.85*pitch and v['w']*W<4.4*pitch]
        names=[v for v in texts if anchors[0]-.75*pitch<=v[1]<=anchors[-1]+.75*pitch]
        matched=sum(any(abs(y-a)<pitch*.45 for _,y,_ in names) for a in anchors)
        if matched<2 or (not social and (matched<5 or len(anchors)<6)):continue
        # A selected row may be green all the way across. Include it and adjacent
        # monochrome avatars if the aligned text column continues.
        first=min(y for _,y,_ in names)
        last=max(y for _,y,_ in names)
        top,bottom=max(anchors[0],first-pitch*.6),min(anchors[-1],last+pitch*.2)
        # A first/last name may fail OCR. Trust a row supported by several
        # neighbouring avatar columns, not a single bright spot in the player.
        for y in anchors:
            support=sum(any(abs(c-y)<pitch*.26 for c in centres) for _,_,centres in group)
            if support>len(group)/2:
                top=min(top,y)
                bottom=max(bottom,y)
        for _,y,_ in sorted(texts,key=lambda v:v[1],reverse=True):
            if top-1.42*pitch<=y<top:top=y
        for _,y,_ in sorted(texts,key=lambda v:v[1]):
            if bottom<y<=bottom+1.42*pitch:bottom=y
        ends=sorted(z for _,y,z in texts if top<=y<=bottom)
        if not ends:continue
        left=l-max(1.0,pitch*.17)
        right=max(r+pitch*1.18,ends[int(.9*(len(ends)-1))]+pitch*.27)
        right=min(right,left+min(W*.305,4.65*pitch))
        if window:
            wx,wy,wr,wb=window
            if l/W<wx or l/W>wx+(wr-wx)*.43:continue
            right=min(right,W*(wx+(wr-wx)*.46))
        if right<=r+pitch*.55:continue
        # Refuse broad selections rather than guessing the width of a conversation.
        box=(max(0,left/W),max(0,(top-pitch*.55)/H),
             min(1,right/W),min(1,(bottom+pitch*.55)/H))
        candidates.append((matched,len(group),box))
    if candidates:return max(candidates)[2]


def scan(p,m,observed,windows,cuts,first,last,hop):
    """Track only narrow local detections. Never replace lost tracks with FULL."""
    import live_media as lm
    from auto_privacy import remap,mix,fit
    src=media_color.preview_file(m,p.folder)
    stamps=sorted(observed)
    found={}
    for start in range(0,len(stamps),45):
        ns=stamps[start:start+45]
        expr='+'.join(f'eq(n,{n-ns[0]})' for n in ns)
        buf=lm.ff(*lm.RESTRICT,'-threads',2,'-ss',ns[0]/30,'-i',src,'-an',
                  '-vf',f"select='{expr}',scale={W}:{H}:flags=area",'-fps_mode','vfr',
                  '-frames:v',len(ns),'-pix_fmt','rgb24','-f','rawvideo','pipe:1')
        size=W*H*3
        if len(buf)!=size*len(ns):raise ValueError('联系人列表抽帧不完整，请复查')
        for j,n in enumerate(ns):
            b=locate(buf[j*size:(j+1)*size],observed[n],windows[n])
            if b:found[n]=b
    frames={};uncertain=set()
    good=sorted(found)
    for i,n in enumerate(good):
        prev=good[i-1] if i else None
        after=good[i+1] if i+1<len(good) else None
        box=found[n]
        limit=min(n+hop,last,after if after is not None else last)
        bridge=after is not None and after-n<=3*hop and not any(n<c<=after for c in cuts)
        if bridge:limit=after
        start=n
        if prev is None or n-prev>3*hop or any(prev<c<=n for c in cuts):
            start=max(first,n-hop+1,max((c for c in cuts if c<=n),default=first))
        for t in range(start,limit):
            if t>n and t in cuts:break
            q=box
            if windows[n] and windows[t]:
                q=remap(box,windows[n],windows[t])
            elif bridge and t>=n:
                end=found[after]
                if max(abs(x-y) for x,y in zip(box,end))<=.15:
                    q=mix(box,end,(t-n)/(after-n))
                else:uncertain.add(t)
            elif t!=n and bool(windows[n])!=bool(windows[t]):uncertain.add(t)
            a,b,c,d=fit(q)
            if 0<c-a<=.32 and d>b:frames[t]=('contacts',(a,b,c,d))
            else:uncertain.add(t)
    return frames,uncertain
