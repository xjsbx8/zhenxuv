"""Local smoke test. Run in the AI environment, without a host, network or production project."""
import tempfile, json
from pathlib import Path
import numpy as np
import cv2 as cv
import design_refs19 as refs
import layout19 as design
import proof19
import approval188

def reject(fn):
    try:fn()
    except ValueError:return
    raise AssertionError('expected rejection')

def run():
    design.check_font(design.FONT)
    reject(lambda:design.check_font(refs.ROOT/'VERSION'))
    reject(lambda:design.covered(chr(0x10ffff)))
    reject(lambda:proof19.region(np.zeros((10,10,3)),[.8,.2,.4,.1]))
    gray=np.zeros((3,480,270),np.uint8)
    cards=refs.candidates([],None)
    for v,c in [(0,design.WHITE),(255,design.INK)]:
        assert design.place(gray+v,[],cards[0],'字体123 ABC','caption')['color']==c
    assert design.place(gray,[[0,0,1080,1920]],cards[0],'标题','lead') is None
    assert design.place(gray,[[0,1390,1080,60]],cards[0],'字幕','caption')['cy']!=1424
    def event(intent):
        return dict(take='A01',start=0,end=45,lines=[[0,1.5,'这是一张照片']],layers=[],intent=intent,keyword='照片')
    frames=np.zeros((3,480,270,3),np.uint8)
    lead=event('introduce')
    design.plan(lead,{},frames,cards)
    assert len(lead['layers'])==1
    assert design.tile(lead['layers'][0]).shape[2]==4
    quiet=event('reaction')
    design.plan(quiet,{},frames,cards)
    assert not quiet['layers']
    k=approval188.visual_key([lead])
    lead['layout19']['captions'][0]['cy']+=8
    assert approval188.visual_key([lead])!=k
    with tempfile.TemporaryDirectory() as tmp:
        t=Path(tmp)
        img=np.zeros((176,1080,3),np.uint8)
        img[32:128,30:80]=245
        (t/'ref0.jpg').write_bytes(cv.imencode('.jpg',img)[1])
        ex=[dict(id=i,frames=[0,1]) for i in range(3)]
        data=refs.learn(t,ex,[dict(id=0),dict(id=1,pedagogical_only=True),dict(id=2,replay_of=0)],t/'library')
        assert len(data)==1 and len(refs.candidates(data,t/'library'))==len(cards)+1
        assert len(refs.candidates([],t/'library'))==len(cards)+1
    print('PASS M19 typography, safe zones, contrast, font, reference recall, approval')

if __name__=='__main__':run()

