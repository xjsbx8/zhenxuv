"""Repair timestamps only when a collapsed speech restart is independently confirmed."""
import difflib
import json
import re
import subprocess
from pathlib import Path
import speech165


def _prefix(left,right,original,acoustic=0.):
    """Reject different subjects, polarity, enumerations and non-repeated asides."""
    a,b,c=map(speech165.norm,(left,right,original))
    if not 6<=len(a)<len(b) or len(b)<len(a)+3 or a[:4]!=b[:4] or c[:4]!=b[:4]:return False
    meaningful=r'没有|失败|不要|不是|不能|不|别|没|无|\d+|[零〇一二两三四五六七八九十百千万亿]+|但是|而是'
    if re.findall(meaningful,a)!=re.findall(meaningful,b[:len(a)]) or re.findall(meaningful,b)!=re.findall(meaningful,c):return False
    score=difflib.SequenceMatcher(None,a,b[:len(a)],autojunk=False).ratio()
    return ((score>=.72 and acoustic>=.56 or score>=.57 and acoustic>=.70) and
            difflib.SequenceMatcher(None,b,c,autojunk=False).ratio()>=.78)


def similarity(x,left,right):
    """Short time log-energy fingerprint with band-limited monotone alignment."""
    import numpy as np
    def features(start,end):
        clip=x[round(16000*start):round(16000*end)]
        if len(clip)<1600:return
        blocks=np.lib.stride_tricks.sliding_window_view(clip,512)[::240]
        fft=np.abs(np.fft.rfft(blocks*np.hanning(512),axis=1))**2
        bins=np.rint(np.geomspace(4,218,22)).astype(int)
        raw=np.log(np.add.reduceat(fft,bins,axis=1)[:,:-1]+1e-8)
        raw-=raw.mean(axis=1,keepdims=True)
        raw-=raw.mean(axis=0,keepdims=True)
        return raw/np.maximum(1e-6,np.linalg.norm(raw,axis=1,keepdims=True))
    a,b=features(*left),features(*right)
    if a is None or b is None or not .7<=len(a)/len(b)<=1.45:return 0
    n,m=len(a),len(b)
    cost=1-a@b.T
    total=np.full((n+1,m+1),np.inf)
    total[0,0]=0.
    for i in range(1,n+1):
        mid=round(i*m/n)
        for j in range(max(1,mid-15),min(m,mid+15)+1):
            total[i,j]=cost[i-1,j-1]+min(total[i-1,j-1],total[i-1,j]+.06,total[i,j-1]+.06)
    return round(float(1-total[n,m]/max(n,m)),4)


def recover(file,folder,lines):
    import numpy as np
    import signal206
    folder=Path(folder)
    words=json.loads((folder/'words.json').read_text('utf8'))
    candidates=[i for i,group in enumerate(words) if
                any(b-a>1.35*max(1,len(speech165.norm(t))) for a,b,t,_ in group)
                and 3.3<=lines[i][1]-lines[i][0]<=10]
    if not candidates:return lines
    from faster_whisper.vad import get_speech_timestamps
    from auto_asr import _get_model
    raw=subprocess.check_output(['ffmpeg','-v','error','-nostdin','-threads','2','-i',str(file),
                                 '-map','0:a:0','-vn','-ar','16000','-ac','1','-f','f32le','-'])
    x=np.frombuffer(raw,'<f4').copy()
    spans=get_speech_timestamps(x,threshold=.48,min_speech_duration_ms=160,min_silence_duration_ms=240,speech_pad_ms=65)
    audit=json.loads((folder/'audio206.json').read_text('utf8'))
    changed=[]
    for i in candidates:
        a,b,text=lines[i]
        runs=[(s['start']/16000,s['end']/16000) for s in spans if a-.14<=s['start']/16000<b]
        if len(runs)!=2:continue
        (first,stop),(again,until)=runs
        if first-a>.86 or not .22<=again-stop<=1.1 or again-first>4 or b-again<1.7:continue
        def read(lo,hi):
            origin=max(0,lo-.12)
            part=x[round(16000*origin):round(16000*(hi+.12))]
            segments,_=_get_model('small').transcribe(part,language='zh',word_timestamps=True,beam_size=4,
                condition_on_previous_text=False,temperature=0,initial_prompt='以下是简体中文短视频口播逐字稿。')
            return [[round(float(w.start)+origin,3),min(hi,round(float(w.end)+origin,3)),w.word,round(float(w.probability),3)]
                    for seg in segments for w in (seg.words or []) if w.word.strip() and w.start+origin<hi]
        left,right=read(first,stop),read(again,min(until,b))
        if not left or not right:continue
        if any(w[0]>w[1] for w in right) or abs(right[-1][1]-b)>.38:continue
        before=''.join(w[2] for w in left)
        size=len(speech165.norm(before))
        offset=0
        for _,end,word,_ in right:
            offset+=len(speech165.norm(word))
            if offset>=size:break
        if offset!=size:continue
        score=similarity(x,(first,stop),(again,end))
        if not _prefix(before,''.join(w[2] for w in right),text,score):continue
        if any(a!=t and conf>=.85 for a,(t,conf) in zip(speech165.norm(''.join(w[2] for w in right)),
                [(char,w[3]) for w in left for char in speech165.norm(w[2])])):continue
        # Retain the original caption, including uncertainty. Only the timing
        # shifts to the complete repetition. It still needs a transcript review.
        head=round(max((stop+again)/2,again-.09),3)
        lines[i]=[head,b,text]
        right[0][0]=max(head,right[0][0])
        if right[0][0]>right[0][1]:
            lines[i]=[a,b,text]
            continue
        words[i]=right
        changed.append(dict(line=i,previous_start=a,recovered_start=head,acoustic_similarity=score,gap=round(again-stop,3)))
    if changed:
        audit['restarts212']=changed
        audit['low']=sorted(set(audit.get('low',[]))|{r['line'] for r in changed})
        signal206.write(folder/'audio206.json',audit)
        signal206.write(folder/'words.json',words)
        signal206.write(folder/'speech.json',lines)
    return lines

