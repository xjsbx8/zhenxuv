"""Local RGB probes. No host, source clips, soundtrack or export."""
import sys,unittest,copy,tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'runtime'))
import cv2 as cv
import numpy as np
import continuity258 as q, work254 as w,vlog23_motion as dyn
from vlog23_track import Reject

class Audit(unittest.TestCase):
    def setUp(self):
        self.m=np.zeros((480,270),np.uint8)
        self.m[170:360,105:158]=255
        self.bg=np.tile(np.arange(270,dtype=np.uint8),(480,1))
        self.bg=cv.cvtColor(self.bg,cv.COLOR_GRAY2BGR)
    def test_grip(self):
        hand=np.zeros_like(self.m)
        hand[240:300,156:235]=255
        hand[100:190,20:49]=255
        full=q.connected(self.m,hand)
        self.assertEqual(full[285,230],255)
        self.assertEqual(full[150,35],0)
        self.assertIsNone(q.connected(self.m,np.zeros_like(hand)))
        self.assertTrue(q.held(dict(kind='object'),dict(beat=dict(detail='手握水杯'))))
        self.assertFalse(q.held(dict(kind='object'),dict(beat=dict(detail='空手走过'))))
    def test_rail(self):
        self.assertIsNone(q.ground([self.bg],[self.m],'步道'))
        self.assertTrue(q.ground([self.bg],[self.m],'湖面'))
        cv.line(self.bg,(0,347),(269,357),(0,0,0),5)
        self.assertTrue(q.ground([self.bg],[self.m],'街道'))
    def test_feet(self):
        bad=self.m.copy();bad[325:]=0
        with self.assertRaises(Reject):q.matte([self.bg]*3,[self.m,bad,self.m],True,{})
    def test_recover_edge(self):
        damaged=self.m.copy();damaged[223:270,105:108]=0
        report={}
        result=q.matte([self.bg]*3,[self.m,damaged,self.m],True,report)
        self.assertEqual(result[1][240,106],255)
        self.assertGreater(report['edge_repairs'],0)
    def test_change(self):
        self.assertTrue(q.composite([self.bg],[self.bg],[self.m]))
        self.assertIsNone(q.composite([self.bg],[255-self.bg],[self.m]))
    def test_text(self):
        self.assertTrue(q.urgency('开头就要开始快切'))
        self.assertFalse(q.urgency('「开头快切」'))
        self.assertFalse(q.urgency('开头不要快切'))
        self.assertFalse(q.urgency('中段快速换景'))
    def test_gate(self):
        p=dict(topic='开头立即快切，连续换景',frames=90,shots=[dict(id='a',n=90,take=0,motion=dict(first=54,last=80,layers=[{},{}]))])
        self.assertTrue(w.issues(p))
        p['shots'][0]['motion'].update(first=7,last=33)
        self.assertFalse(w.issues(p))
    def test_lead(self):
        s=dict(id='a',at=0,n=75,role='hook',speed=1.,take=0,start=2.,beat=dict(pressure=1))
        p=dict(topic='开头快速换景',provided=['A'],shots=[s],captions=[],bpm=90,arc='reflect')
        c={'a':dict(end=7.)}
        def read(name,s,proxy):return [self.bg]*s['n']
        r={}
        tail=q.lead(p,s,37,61,[self.m]*75,c,[],read,r)
        self.assertEqual(tail['n'],31)
        self.assertEqual(tail['start'],4.5)
        self.assertLessEqual(r['first'],9)
        c['a']['end']=4.6
        self.assertIsNone(q.lead(p,s,37,61,[self.m]*75,c,[],read,{}))
        c['a']['end']=7.
        p['shots'].append(dict(s,start=4.7))
        self.assertIsNone(q.lead(p,s,37,61,[self.m]*75,c,[],read,{}))
    def test_render_indices(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            m=dict(first=7,last=17,layers=[dict(offset=7,n=10,take=1,start=0)],alpha=dyn.save_masks(root,[self.m]*10))
            s=dict(n=44,motion=m,take=0,tail258=dict(n=12,take=2))
            frames=[np.full_like(self.bg,i) for i in range(44)]
            def read(src,s,proxy):return [np.full_like(self.bg,123 if src=='B' else 202)]*s['n']
            dyn.apply(frames,s,'ABC',root,read,True)
            self.assertEqual(len(frames),44)
            self.assertEqual(frames[0][0,0,0],12)
            self.assertEqual(frames[7][230,130,0],19)
            self.assertEqual(frames[7][0,0,0],123)
            self.assertEqual(frames[-1][0,0,0],202)
    def test_foot_requires_pixel_support(self):
        thin=self.m.copy()
        thin[354:360,105:158]=45
        other=self.m.copy()
        other[350:375,170:200]=255
        m=q.support([thin],[other])[0]
        self.assertEqual(m[357,130],255)
        self.assertEqual(m[359,173],0)
        self.assertEqual(m[360,130],0)
    def test_same_plate_continues_after_motion(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            m=dict(first=7,last=17,layers=[dict(offset=7,n=10,take=1,start=0)],alpha=dyn.save_masks(root,[self.m]*10))
            s=dict(n=44,motion=m,take=0,tail258=dict(n=27,trim=12,take=1))
            frames=[np.full_like(self.bg,i) for i in range(44)]
            def read(src,s,proxy):return [np.full_like(self.bg,200+i) for i in range(s['n'])]
            dyn.apply(frames,s,'AB',root,read,True)
            self.assertEqual(len(frames),44)
            self.assertEqual(frames[16][230,130,0],28)
            self.assertEqual(frames[17][230,130,0],200)
            self.assertEqual(frames[-1][0,0,0],226)
    def test_crosswalk(self):
        cv.line(self.bg,(0,347),(269,357),(0,0,0),5)
        self.assertIsNone(q.ground([self.bg],[self.m],'街口斑马线'))
        self.assertTrue(q.ground([self.bg],[self.m],'斑马线前有围栏'))
    def test_hold_and_plain_cuts(self):
        self.assertFalse(q.urgency('开场先空镜，后面快切'))
        self.assertFalse(w.issues(dict(topic='开头快切',frames=90,shots=[dict(n=90,take=0)])))
        self.assertEqual(w.seconds('开头前3秒，整条21秒'),21)
