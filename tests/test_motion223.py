import sys, unittest, tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'runtime'))
import numpy as np
import cv2 as cv
import steady223 as motion, anchor223 as anchor, editor206, creative21, flash, render_book as book


class Camera(unittest.TestCase):
    def setUp(self):
        self.scene=np.random.default_rng(223).integers(20,240,(180,120),np.uint8)
    def test_uniform_pan_held(self):
        p=motion.plan(np.stack([np.roll(self.scene,i,axis=1) for i in range(25)]))
        self.assertEqual(p['mode'],'hold')
        self.assertEqual(p['zoom'],1)
    def test_correction_measured_after_warp(self):
        seq=np.stack([np.roll(self.scene,2*(i%2),axis=1) for i in range(30)])
        p=motion.plan(seq)
        self.assertEqual(p['mode'],'steady')
        self.assertLessEqual(p['zoom'],1.11)
        self.assertLess(p['after'],p['matched_before']*.86)
        self.assertEqual(len(p['shifts']),30)
    def test_no_tracks(self):
        p=motion.plan(np.zeros((20,90,90),dtype=np.uint8))
        self.assertEqual(p['reason'],'insufficient_tracks')
    def test_cut_not_smoothed(self):
        seq=np.stack([self.scene]*12+[255-self.scene]*12)
        self.assertEqual(motion.plan(seq)['mode'],'hold')
    def test_opposite_metadata(self):
        self.assertEqual(motion.orientation_review(dict(A=270,B=270,C=90,D=0)),['C'])
        self.assertEqual(motion.orientation_review(dict(A=90,B=0)),[])


class Relay(unittest.TestCase):
    def setUp(self):
        rng=np.random.default_rng(223)
        self.frames=rng.integers(0,255,(3,72,72),np.uint8)
        self.frames[:,27:45,27:45]=self.frames[0,27:45,27:45]
    def test_changed_background_repeat(self):
        a,b,c=self.frames
        self.assertEqual(anchor.study([a,b,b,c],12)['intent'],'anchor_cut')
        self.assertEqual(anchor.study([a,b,b,b],12)['intent'],'hold')
        self.assertIsNone(anchor.correspondence(a,a))
        self.assertIsNone(anchor.correspondence(a,255-b))
        self.assertIsNone(anchor.correspondence(a*0,b))
    def test_verify_relay_then_reject_reorder_or_trim(self):
        a,b,c=self.frames
        def take(f):
            token=anchor.token(f)
            beat=dict(id='b',start=0,end=45,score=2,peak=20,settled=False,head223=token,tail223=token)
            return dict(lines=[],duration=1.5,visual206=dict(beats=[beat]),audio206=dict(state='no_track'))
        data=dict(takes=dict(A=take(a),B=take(b),C=take(c)))
        self.assertFalse(anchor.relay(data,1000))
        data['reference223']=anchor.study([a,b,b,c],12)
        data['relay223']=[dict(take=k,id=v['id']) for k,v in anchor.relay(data,1000)]
        story=editor206.silent_plan(data,10)
        self.assertEqual(story['strategy'],'matched_detail')
        shots=story['shots']
        self.assertEqual(len(editor206.silent_events(data,shots)),3)
        with self.assertRaises(ValueError):editor206.silent_events(data,shots[::-1])
        shots[0]['visual_span']['start']=1
        with self.assertRaises(ValueError):editor206.silent_events(data,shots)
    def test_failed_exact_cut(self):
        frames=[np.full((40,72,72),100,np.uint8),np.full((40,72,72),180,np.uint8)]
        with patch.object(motion,'proxy',side_effect=frames):
            self.assertFalse(motion.prepare({},[dict(visual_span=True,relay223=True,layout19={}) for _ in frames]))


class Audit(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.env=SimpleNamespace(PROJECTS=Path(td.name),flash=flash)
        self.root=Path(td.name)/'Flash'/('b'*32)
        self.root.mkdir(parents=True)
    def test_preview_no_final(self):
        d=dict(status='m18_preview_ready')
        creative21.record(d,dict(action='m18_preview'),self.root)
        book.store(self.root/'result.json',d)
        row=creative21.audit(self.env,self.root.name)
        self.assertFalse(row['delivery223']['native_final'])
    def test_accounting_and_file_change(self):
        file=self.root/'口播精剪.mp4'
        file.write_bytes(b'unit fixture')
        book.seal(file)
        row=dict(duration_frames=2,frames223=dict(processed=2,changed=1,by_op=dict(op1=1,op2=1)))
        d=dict(status='review',file=str(file),frames=2,
          usage21=dict(scope='final_frames',shots=1,pixel_samples=dict(checked=2,changed=1)),
          trace21=[row],aesthetic_audit=dict(passed=True,visual218=dict(encoded=dict(passed=True,frames=2))))
        creative21.record(d,dict(action='m18_perform'),self.root)
        book.store(self.root/'result.json',d)
        self.assertEqual(creative21.audit(self.env,self.root.name)['delivery223']['changed_before_captions'],1)
        row['frames223']['processed']=1
        with self.assertRaises(ValueError):creative21.delivery(d,[row],self.root)
        file.write_bytes(b'changed file')
        with self.assertRaises(ValueError):creative21.audit(self.env,self.root.name)


if __name__=='__main__':unittest.main()
