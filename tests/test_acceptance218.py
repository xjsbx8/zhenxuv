import sys,unittest
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'runtime'))
import sequence215 as s,visual218 as v,compose18

class Transfer(unittest.TestCase):
    def test_visible_unknown_noun(self):
        self.assertEqual(s.held_name('我用这款弹力带',dict(grip=1,outline=2)),'弹力带')
        self.assertFalse(s.held_name('我用这款弹力带',dict(grip=0,outline=2)))
        self.assertFalse(s.held_name('我用这种方法',dict(grip=1,outline=2)))
    def test_prefix_needs_reliable_word(self):
        r=dict(text='第三种我用这支笔',j=0)
        for conf,bad in ((.27,True),(.93,False)):
            self.assertEqual(s.orphan_risk(r,{'words':[[[0,.5,'第三种',.88],[.5,.9,'我用',conf]]]}),bad)
    def test_fixed_translation_not_motion(self):
        e=dict(layout19=dict(rise208=84))
        pic=np.random.default_rng(0).integers(0,255,(1920,1080,3),dtype=np.uint8)
        art=v.small(compose18.rise_frame(pic,84))
        record=v.record(v.baseline(e,pic),art,art)
        self.assertEqual(record['area'],0.)
        self.assertEqual(record['energy'],0.)

