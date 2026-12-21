"""Flag repeated aligned headings. Persist boxes and times only, never OCR text."""
from pathlib import Path
import json,re,tempfile,unicodedata
import live_media as lm

def hits(lines):
    observed={};matches={}
    for r in lines:
        key=re.sub(r'[\W_]+','',unicodedata.normalize('NFKC',r['text']).casefold())
        if len(key)<6 or r['w']<.14 or r['h']<.012:continue
        group=(r['i'],key)
        for prev in observed.get(group,[]):
            if (abs(r['x']-prev['x'])<=.08 and min(r['w'],prev['w'])>=.75*max(r['w'],prev['w'])
                and max(r['h'],prev['h'])*1.05<=abs(r['y']-prev['y'])<=.22):
                boxes=[[round(line[f],4) for f in 'xywh']for line in (prev,r)]
                matches.setdefault(key,{})[r['i']]=boxes
        observed.setdefault(group,[]).append(r)
    result=[]
    for samples in matches.values():
        for i in sorted(samples):
            if i-1 in samples or i+1 not in samples:continue
            end=i+1
            while end+1 in samples:end+=1
            result.append(dict(start=(i-1)*.5,end=end*.5,boxes=samples[i],samples=end-i+1))
    return sorted(result,key=lambda r:r['start'])

def check(path,duration):
    if duration>180:raise ValueError('文字专项每条限 180 秒')
    with tempfile.TemporaryDirectory() as td:
        lm.ff('-xerror',*lm.RESTRICT,'-threads',2,'-i',path,'-an','-vf',
              "fps=2,scale=w='min(1280,iw)':h='min(1280,ih)':force_original_aspect_ratio=decrease",
              '-frames:v',360,'-q:v',2,Path(td)/'%04d.jpg')
        count=len(list(Path(td).glob('*.jpg')))
        if not count:raise ValueError('文字检查未提取到帧')
        import host
        raw=lm.cmd([host.ocr_helper()],cwd=td,timeout=300)
        rows=[json.loads(x) for x in raw.decode('utf-8-sig').splitlines()]
        return dict(frames=count,lines=len(rows),hits=hits(rows))
