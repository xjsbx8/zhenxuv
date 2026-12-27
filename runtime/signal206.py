"""Speech needs evidence even on a cache hit. Never reuse the old subtitle cache."""
import json, hashlib, subprocess as sp, os, tempfile
from pathlib import Path
import numpy as np

def write(path,value):
    with tempfile.NamedTemporaryFile(mode='w',encoding='utf8',dir=path.parent,delete=False) as f:
        json.dump(value,f,ensure_ascii=False)
    os.replace(f.name,path)

def listen(path,out,cache,reference=False):
    import media_color
    out.mkdir(parents=True,exist_ok=True)
    def finish(result):
        write(out/'speech.json',result['lines'])
        write(out/'words.json',result['words'])
        write(out/'audio206.json',result['audit'])
        return result['lines']
    def empty(reason):
        return finish(dict(lines=[],words=[],audit=dict(state=reason)))
    if not sp.check_output(['ffprobe','-v','error','-select_streams','a:0','-show_entries','stream=index','-of','csv=p=0',str(path)]).strip():
        return empty('no_track')
    raw=sp.check_output(['ffmpeg','-v','error','-nostdin','-threads','2','-i',str(path),'-map','0:a:0','-vn','-ac','1','-ar','16000','-f','f32le','-'])
    x=np.frombuffer(raw,'<f4')
    if not len(x) or not np.isfinite(x).all() or np.max(np.abs(x))<1e-6:
        return empty('digital_silence')
    from faster_whisper.vad import get_speech_timestamps
    spans=get_speech_timestamps(x.copy(),threshold=.48,min_speech_duration_ms=160,min_silence_duration_ms=240,speech_pad_ms=65)
    if not spans:return empty('no_speech_detected')
    cache.mkdir(parents=True,exist_ok=True)
    key=hashlib.sha256((b'teacher209.1' if reference else b'asr209.1')+raw).hexdigest()
    cp=cache/(key+'.json')
    def supported(a,b):
        l=max(0,round(a*16000));r=min(len(x),round(b*16000))
        if r<=l or np.max(np.abs(x[l:r]))<1e-6:return False
        return sum(max(0,min(r,w['end'])-max(l,w['start'])) for w in spans)>=min(4000,max(1,.24*(r-l)))
    if cp.exists():
        try:
            d=json.loads(cp.read_text('utf8'))
            if len(d['lines'])==len(d['words']) and all(supported(a,b) for a,b,_ in d['lines']):return finish(d)
        except (ValueError,OSError,TypeError,KeyError):pass
    from auto_asr import _get_model
    segs,_=_get_model('small').transcribe(x.copy(),language='zh',beam_size=4,word_timestamps=True,
            condition_on_previous_text=False,initial_prompt='以下是简体中文短视频口播逐字稿。')
    lines=[];words=[];low=[];rejected=[]
    for s in segs:
        if not s.text.strip():continue
        if not reference and ('逐字稿' in s.text or '字幕由' in s.text or (s.words and max(w.probability for w in s.words)<.12)):
            rejected.append([round(s.start,2),round(s.end,2)])
            continue
        a,b=round(s.start,2),round(s.end,2)
        if not supported(a,b):
            rejected.append([a,b]);continue
        ww=[[round(w.start,3),round(w.end,3),w.word,round(w.probability,3)] for w in s.words or []]
        # Break an overlong utterance only at a measured pause or punctuation.
        chunks=[]
        if b-a>6 and len(ww)>1:
            i=0
            for j in range(1,len(ww)):
                if ww[j-1][1]-ww[i][0]>=1.1 and (ww[j][0]-ww[j-1][1]>.16 or ww[j-1][2].strip().endswith(('，',',','。','！','？'))):
                    chunks.append(ww[i:j]);i=j
            chunks.append(ww[i:])
        for chunk in chunks if len(chunks)>1 else [ww]:
            start,end,txt=(chunk[0][0],chunk[-1][1],''.join(w[2] for w in chunk).strip()) if len(chunks)>1 else (a,b,s.text.strip())
            if not txt or not supported(start,end):continue
            if any(w[3]<.42 and w[2].strip() for w in chunk):low.append(len(lines))
            lines.append([start,end,txt]);words.append(chunk)
    d=dict(lines=lines,words=words,audit=dict(state='speech' if lines else 'unconfirmed',low=low,rejected=rejected,spans=len(spans),backend="word-aligned-serial"))
    write(cp,d)
    return finish(d)

