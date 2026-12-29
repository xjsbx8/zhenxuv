import sys, unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'runtime')]
import numpy as np
import performance214 as motion, sequence215 as seq, stage215 as stage, ensemble212 as en

def records():
    return [dict(t=i/15,held214=[dict(cx=95+i,cy=235,tone=161,area=5600,shape=.92,grip=True,strength=2.3,
       poly=[[60+i,195],[130+i,195],[130+i,275],[60+i,275]])]) for i in range(10)]

class Performance(unittest.TestCase):
    def test_replay_is_not_instruction(self):
        d=dict(teacher=[[0,1,'产品出来'],[1,2,'跟动作']],examples=[dict(explain=0)],measured=[dict(id=0,confidence=.8)])
        self.assertEqual(set(seq.lessons(d)),{'shape','tool'})
        d['measured'][0]['replay_of']=0
        self.assertEqual(seq.lessons(d),{})
    def test_negative_and_private(self):
        self.assertIsNone(seq.beat('这是我的微信号'))
        self.assertNotEqual(seq.beat('不要拿起这个杯子')[0],'show')
        self.assertEqual(seq.beat('我用这个水杯')[0],'show')
    def test_no_identity_across_track_break(self):
        r=records()
        self.assertIsNone(motion.select(r[:3]+r[-3:],'shape',9,20))
        self.assertIsNone(motion.select(r,'shape',90,100))
        for v in r:v['held214'][0]['grip']=False
        self.assertIsNone(motion.select(r,'shape',9,20))
    def test_ambiguous(self):
        r=records()
        for v in r:
            o=v['held214'][0]
            v['held214'].append(dict(o,cx=o['cx']+85))
        self.assertIsNone(motion.select(r,'shape',9,20))
    def test_same_frame_alpha(self):
        r=records()
        g=motion.select(r,'shape',9,20)
        path=[[t,p,v['poly']] for t,p,v in g]
        a,b,c=stage.phase(r,g,9,20)
        e=dict(stack212=dict(mode='performance',kind='shape',box=stage.bound(path,'shape'),ink='#FFEB90',start=a,anchor=b,end=c,path=path))
        for k in (b,b+1):
            im=np.zeros((1920,1080,3),np.uint8);im[800:1080,310:510]=k*8
            ops=set()
            out=stage.drawing(im,e,k,ops.add,lambda *_:None)
            self.assertEqual(ops,{'ink_edge','subject_lift'})
            self.assertTrue(e['_accent212'][:,:,3].any())
            self.assertGreater(int(out.max()),k*8)
            self.assertEqual(int(out[930,410,0]),k*8)
            self.assertFalse(out[:600].any())
    def test_word_bound(self):
        x=[.07]*24
        x[8:11]=[.001]*3
        self.assertEqual(seq.isolated_onset(x,2,15),8)
        self.assertEqual(seq.isolated_onset(x,2,4),2)
    def test_unpainted_track_is_blocked(self):
        e=dict(stack212=dict(mode='performance',kind='shape',start=1,end=4,review=[1,2,3]))
        with self.assertRaises(ValueError):en.verify_draw(e,True)

    def test_gated_shots(self):
        for extra in (dict(layers=[dict(op='privacy')]),dict(intent='reaction'),dict(auto_direct=False),dict(visual_span=True)):
            e=dict(performance215=dict(beat='show'),layout19={'manual':False},focus='compose',start=0,end=20,_tracking_rows=records(),**extra)
            stage.compose_plan([e],{})
            self.assertNotIn('stack212',e)
    def test_missing_or_broken_extension(self):
        v=records()[0]['held214'][0]
        self.assertGreaterEqual(len(stage.clean_path(v)),4)
        v['poly']=[[100,100],[101,101],[101,115],[100,115]]
        self.assertFalse(stage.clean_path(v))
    def test_cropped_visibility_requires_more_evidence(self):
        r=records()
        for i,v in enumerate(r):
            o=v['held214'][0]
            o.update(grip=False,cx=210+i,poly=[[150+i,195],[269,195],[269,275],[150+i,275]])
        r.append(dict(t=1.55,hands=[{}]))
        self.assertIsNone(motion.select(r,'shape',12,50))
        self.assertIsNotNone(motion.select(r,'shape',12,50,confirmed=True))
        for v in r[:-1]:v['held214'][0]['tone']=70
        self.assertIsNone(motion.select(r,'shape',12,50,confirmed=True))
    def test_expression_must_be_bracketed(self):
        e=dict(_tracking_rows=[dict(t=i/15,face=dict(arousal=float(i==4))) for i in range(9)])
        self.assertEqual(stage.cadence(e),8)
        e['_tracking_rows']=e['_tracking_rows'][4:]
        self.assertIsNone(stage.cadence(e))

