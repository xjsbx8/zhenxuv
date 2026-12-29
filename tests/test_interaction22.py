import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'runtime'))
import cv2 as cv
import numpy as np
import interaction22 as ui, discovery22 as d,visual218 as v
import stage215,story19,ensemble212

def stable(y=215):
    return [dict(t=i/15,face=dict(box=[.37,.1,.2,.14]),hands=[dict(index=[.23,.4])],
                 held214=[dict(cx=62,cy=y,area=1500,grip=True,shape=.93,tone=199,strength=2.3,
                               poly=[[47,y-25],[77,y-25],[77,y+25],[47,y+25]])]) for i in range(12)]
class Transfer22(unittest.TestCase):
    def test_still_show(self):
        self.assertTrue(ui.pick(stable(),'shape',4,24,True,None))
        rows=stable()
        for r in rows:r['held214'][0]['grip']=False
        self.assertFalse(ui.pick(rows,'shape',4,24,True,None))
    def test_no_text_overlap(self):
        self.assertFalse(ui.pick(stable(326),'shape',6,24,True,dict(y=1304,h=100)))
    def test_cut(self):
        rows=stable()
        rows[6]['cut22']=True
        self.assertFalse(ui.pick(rows,'shape',6,24,True,None))
    def test_clutter(self):
        rows=stable()
        for r in rows:r['held214'].append(dict(r['held214'][0],cx=166))
        self.assertFalse(ui.pick(rows,'shape',6,24,True,None))
    def test_no_ghost(self):
        rows=stable()
        self.assertFalse(ui.pick(rows,'shape',90,140,True,None))
    def test_baseline(self):
        frames=[]
        for n in [4,7,6,8]*4:
            a=np.full((640,360,3),125,np.uint8)
            for i in range(n):
                x=180-10*n+20*i
                a[441:464,x:x+19]=0
                a[443:462,x+2:x+17:3]=(0,220,255)
                a[450:453,x+2:x+17]=(0,220,255)
            frames.append(a)
        self.assertIsNotNone(ui.source_text(frames))
        self.assertIsNone(ui.source_text([frames[0]]*12))
    def test_baked_respects_lock(self):
        e=dict(focus='compose',performance215={'beat':'show'},layout19=dict(presentation='auto',captions=[{}]),layers=[dict(op='privacy')])
        ui.bake(e,{'y':1470})
        self.assertNotIn('source_text22',e['layout19'])
    def test_vis(self):
        bg=np.zeros((256,144,3),np.uint8)
        e=dict(stack212=dict(interaction22={'weight':1},kind='hand',start=0,end=18),at=31)
        frames={i:v.record(bg,bg,bg) for i in (4,6,7,9)}
        self.assertEqual(v.scan(e,frames)['findings'][0]['code'],'faint22')
        self.assertFalse(v.scan(e,dict(list(frames.items())[:3]))['findings'])
    def test_contact_repair(self):
        e=dict(stack212=dict(interaction22=dict(weight=1),kind='hand',mode='performance',path=[[0,[71,220],[]],[10,[85,220],[]]],anchor=5,
            start=0,end=11,ink='#FEEDD5',box=[150,760,300,240]),at=0,layers=[],layout19=dict(presentation='auto'),rhythm217=dict(choice='accent'),focus='compose',start=0,end=25)
        im=np.zeros((1920,1080,3),np.uint8)
        before=stage215.drawing(im,e,5,lambda op:None,None)
        v.replay([e],[[0,'clarify22']])
        after=stage215.drawing(im,e,5,lambda op:None,None)
        self.assertGreater(np.count_nonzero(after),np.count_nonzero(before))
        self.assertFalse(after[:700].any())
    def test_auto(self):
        words=['镜头刚开','重复一遍','这个小盒子给大家看','拿起来打开就能用','你们觉得效果怎么样','非常喜欢这种感觉','重新录','地址在哪里']
        source=dict(lines=[[2*i,2*i+1.95,w] for i,w in enumerate(words)],
          creative_moments=[dict(sentence_index=i,contact214=dict(hands=6,grip=4,face=5)) for i in range(2,6)])
        data=dict(takes={'T':source},examples=[dict(explain=0)],measured=[dict(id=0,confidence=.93,purpose='主体')],teacher=[[0,1,'产品出来要聚焦主体，跟随手势']])
        plan=story19.plan(data,{})
        self.assertEqual(plan['strategy'],'continuous_demo')
        self.assertTrue(all(i['last']<6 for i in plan['shots']))
        self.assertTrue(any(i['intent']=='product' for i in plan['shots']))
    def test_candidate(self):
        self.assertEqual('connect',d.cue('千万别打开这个包装',dict(grip=5))[0])
        self.assertEqual('connect',d.cue('打开这个包装',{})[0])
        self.assertTrue(d.windows([dict(text='这个包装打开',priority_score=1,scan_motion=18,sentence_index=i) for i in range(45)]))
    def test_local_band(self):
        band=dict(y=1380,h=90,support=.85)
        def event(t,n,src):
            return dict(take=t,first=n,performance215=dict(beat='show'),_tracking_rows=[dict(source_text22=src)])
        events=[event('a',0,band), event('a',1,None),event('a',2,band),event('b',1,None),event('a',8,None)]
        got=list(ui.text_bands(events,dict(takes=dict(a={},b={}))))
        self.assertEqual(got[1]['y'],1380)
        self.assertIsNone(got[3])
        self.assertIsNone(got[4])
    def test_contact_needs_evidence(self):
        rows=stable()
        g=[(round(r['t']*30),[47,215],None) for r in rows]
        self.assertTrue(ui.supported(rows,g))
        self.assertFalse(ui.supported(rows,[(t,[180,215],v) for t,_,v in g]))
        for r in rows[2:]:r['held214']=[]
        self.assertFalse(ui.supported(rows,g))
    def test_protect_band(self):
        e=dict(stack212=dict(interaction22=dict(weight=1),kind='hand',mode='performance',path=[[0,[71,220],[]],[10,[85,220],[]]],anchor=5,
            start=0,end=11,ink='#FEEDD5',box=[150,760,300,240]))
        im=np.zeros((1920,1080,3),np.uint8)
        pixels=stage215.drawing(im,e,5,lambda op:None,None)
        self.assertTrue(pixels[790:970].any())
        e['stack212']['protect_text22']=dict(y=880,h=180)
        self.assertFalse(stage215.drawing(im,e,5,lambda op:None,None)[790:970].any())
