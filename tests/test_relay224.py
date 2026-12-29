import sys,unittest,tempfile
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'runtime'))
import cv2 as cv,numpy as np
import lock224,match224,cut224,master224,trip224

def item(k,x=144,scale=.41):
    return dict(k=k,rank=1,ratio=.62,scale=scale,center=(x/270,.5),
                path=np.tile([float(x),240.],(7,1)),box=[x-35,185,70,110],height=480)
class Relay(unittest.TestCase):
    def test_distinct(self):
        self.assertFalse(match224.family({'v':[item('a')]*7+[item('b')]}))
        self.assertFalse(match224.family({'v':[item('a'),item('b')],'w':[item('c')]}))
    def test_scale(self):
        self.assertFalse(match224.family({'v':[item('a'),item('b'),item('c',scale=.2)]}))
    def test_lock(self):
        a=lock224.register([item('a',140),item('b',144),item('c',147)])
        self.assertEqual(len(a),3)
        for s in a:
            self.assertLess(s['error'],.0361)
            for x,y,w in s['crop']:
                self.assertTrue(x>=0 and x+w<=270.001 and y>=0 and y+w*.5625<=480.001)
    def test_far(self):
        self.assertLess(len(lock224.register([item('a',50),item('b'),item('c',221)])),3)
    def test_jerk(self):
        v=item('d');v['path'][2,0]+=60
        self.assertNotIn('d',[s['k'] for s in lock224.register([item('a'),item('b'),v])])
    def test_lost(self):
        self.assertIsNone(lock224.track([np.zeros((80,120),np.uint8)]*3,[12,14,50,35],1))
    def test_track(self):
        g=np.random.default_rng(2).integers(0,255,(140,180),np.uint8)
        q=lock224.track([np.roll(g,i,axis=1) for i in range(-3,4)],[50,30,70,80],3)
        np.testing.assert_allclose(q[:,0],np.arange(82,89),atol=.15)
    def test_cadence(self):
        self.assertEqual(cut224.align_groups(dict(n=400,cuts=[45,83,90,94,99,104,160,255])),[[90,94,99,104]])
        self.assertFalse(cut224.align_groups(dict(n=400,cuts=[45,83,160,255])))
    def test_recap(self):
        ref=dict(n=600,cuts=[540,560,570,585],closing_detail=[8,10])
        seq=[dict(at=i*60,n=60,kind='scene',merit=1,texture=.17,k=str(i)) for i in range(10)]
        self.assertEqual(len(master224.recall(ref,seq)),5)
        self.assertFalse(master224.recall(ref,seq[:3]))
        self.assertFalse(master224.recall(dict(ref,cuts=[]),seq))
    def test_no_labels_and_auth(self):
        with patch('director_access.require',side_effect=ValueError('skill')):
            with self.assertRaisesRegex(ValueError,'skill'):trip224.command(None,{})
        with patch('director_access.require'):
            with self.assertRaisesRegex(ValueError,'导出许可'):trip224.command(None,{})
            for name in ('scenes','subjects','shots','bpm','lyrics','plan_json'):
                with self.assertRaisesRegex(ValueError,'标注'):trip224.command(None,{'approved':True,name:[]})
    def test_review_separate_from_codec(self):
        self.assertEqual(master224.movement_review([])['status'],'not_used')
        review=master224.movement_review([dict(at=30,tracked=True,excursion_pct=4.2),
            dict(at=37,tracked=True,join_pct=4.1),dict(at=50,tracked=False)])
        self.assertEqual(review['status'],'needs_review')
        self.assertEqual(len(review['alerts']),3)
        self.assertEqual(master224.movement_review([dict(at=15,tracked=True,excursion_pct=.6)])['status'],'within_tolerance')
    def test_no_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);(p/'index').mkdir()
            with self.assertRaisesRegex(ValueError,'空目录'):trip224.execute(dict(reference='test'),p)
