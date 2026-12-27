"""Measure any local reference (including non-tutorial edits) without ASR."""
from pathlib import Path
import json, hashlib, sys, subprocess as sp
import cv2 as cv
import numpy as np
from design_refs19 import REV, LIB, store, profile

def ingest(path,folder=LIB):
    from study18 import _decode_window
    from live_media import media
    src=media(str(path),{'.mov','.mp4','.mkv','.m4v'})
    dur=float(sp.check_output(['ffprobe','-v','error','-show_entries','format=duration','-of','csv=p=0',src]))
    if not .5<=dur<=900:raise ValueError('请提供 0.5 至 900 秒的本地视频')
    frames=_decode_window(str(src),0,dur,2,108,176)
    # Grey-histogram breaks avoid splitting on every camera movement.
    hists=[cv.normalize(cv.calcHist([cv.cvtColor(im,cv.COLOR_BGR2GRAY)],[0],None,[32],[0,256]),None) for im in frames]
    breaks=[0]
    for i in range(1,len(frames)):
        if i-breaks[-1]>=12 or (i-breaks[-1]>=2 and cv.compareHist(hists[i-1],hists[i],cv.HISTCMP_BHATTACHARYYA)>.27):
            breaks.append(i)
    breaks.append(len(frames))
    cards=[]
    for a,b in zip(breaks,breaks[1:]):
        part=frames[a:b]
        if len(part)<2 or part.std()<4:continue
        ident=hashlib.sha256(REV.encode()+part.tobytes()).hexdigest()[:24]
        row=profile(list(part),ident,'library')
        store(row,folder)
        cards.append(dict(row,start=a/2,end=min(b/2,dur)))
    if not cards:raise ValueError('未找到可分析的连续画面')
    return cards

if __name__=='__main__':
    print(json.dumps(ingest(sys.argv[1]),ensure_ascii=False,indent=2))

