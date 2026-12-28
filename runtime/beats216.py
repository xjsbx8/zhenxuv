"""Editorial timing for an observed reversal, without inventing a punchline."""
import re

TURN=re.compile('没想到|结果却|结果竟然|结果还是|居然|竟然|反而|白忙|翻车|尴尬|笑死|万万没想到|还是没|并没有')
VETO=re.compile('过敏|受伤|疼|医院|事故|急救|危险|警告|投诉|隐私|别笑|不好笑|千万别|不要|如果|假如|并非|不能|不是没想到')
def norm(t):
    return ''.join(c for c in t.lower() if c.isalnum())

def reveal(data,row,prev):
    """The speaker must own both the setup and the turn, in source order."""
    if not prev or prev['take']!=row['take'] or row['j']!=prev['j']+1:return
    if prev['role'] not in ('show','use') or not prev['action'] or row['role']!='response':return
    face=row.get('face_event')
    if not face or face.get('confidence',0)<.75:return
    take=data['takes'][row['take']]
    j=row['j']
    lo,hi,raw=take['lines'][j]
    if not 0<=lo-take['lines'][j-1][1]<=1.3:return
    if VETO.search(raw+take['lines'][j-1][2]+row['text']+prev['text']):return
    txt=norm(row['text'])
    if txt!=norm(raw) or len(TURN.findall(txt))!=1 or j>=len(take.get('words',[])):return
    hit=TURN.search(txt)
    k=hit.start()
    phrase=''
    for start,stop,word,conf in take['words'][j]:
        if len(phrase)==k and norm(word) and conf>=.68:
            if not lo<=start<hi or abs(start-face['apex_t'])>.75: return
            if hi-start<.55 or len(txt)-k>18:return
            if k and (k<3 or k>18 or start-lo<.55):return
            if not k and start-lo>.7:return
            return dict(cue=hit.group(),at=start,offset=k,source=prev['j'],
                        reason='原声出现反转，保留表情并等说到转折再显示后半句')
        phrase+=norm(word)

def apply(data,seq,shots):
    last=-10
    for i in range(1,len(shots)):
        if i-last<4:continue
        turn=reveal(data,seq[i],seq[i-1])
        if not turn:continue
        s=shots[i]
        text=s['captions'][0].replace('|','')
        k=turn['offset']
        if norm(text)!=norm(seq[i]['text']) or shots[i-1].get('take')!=s.get('take'):continue
        if k:
            cut=next(j for j in range(len(text)) if len(norm(text[:j]))==k)
            parts=[text[:cut].strip(),text[cut:].strip()]
            if any(len(t)>18 or not t for t in parts):continue
            s['captions']=['|'.join(parts)]
        elif '|' in s['captions'][0]:continue
        if not s['captions'][0].split('|')[-1].startswith(turn['cue']):continue
        s['performance215']['reveal216']=turn
        last=i

def quiet_start(power,a,first,event,limit,floor):
    if not event or round(event['release_t']*30)<a-5:return a
    begin=max(0,first,round(event['apex_t']*30)-2,a-limit)
    for j in range(a-1,begin-1,-1):
        if power[j]>max(.002,floor*1.55):break
        a=j
    return a

