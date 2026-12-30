"""Offline recovery checks with generated pixel arrays only."""
import unittest
from unittest.mock import patch
import numpy as np
import test_vlog237 as clips
import intent26,vlog245,vlog248,vlog23_motion as dyn,vlog23_track as track,reconsider253 as retry,recover265 as R

class Recovery(unittest.TestCase):
    def setUp(self):
        f=self.f=clips.Transfer('test_native_tracking')
        f.setUp()
        self.addCleanup(f.doCleanups)
        f.plan.update(intent26=intent26.understand(dict(user_request='剪旅行Vlog')))
        f.spec.pop('point',None)
        self.assertTrue(R.enabled(f.plan))

    def test_recover(self):
        f=self.f
        with patch.object(vlog248,'locate',side_effect=track.Reconsider('ambiguous')):
            f.plan['intent26']['recovery265']=False
            self.assertEqual(f.decide(None)[0]['status'],'plain')
            f.plan['intent26']['recovery265']=True
            row=f.decide(None)[0]
        self.assertEqual(row['status'],'dynamic',row)
        self.assertEqual(f.shot['evidence_frame'],12)
        self.assertTrue(any(t['strategy']=='temporal_consensus' and t['accepted'] for t in row['trials253']))

    def test_pan(self):
        with self.assertRaises(track.Reject):
            R.wider_seed([clips.sample(j,pan=True)[0] for j in range(25)],12,dict(kind='object'))

    def test_held_requires_hand(self):
        with patch.object(track,'people',return_value=[np.zeros((480,270),np.uint8)]):
            with self.assertRaises(track.Reject):
                R.wider_seed([clips.sample(j)[0] for j in range(25)],12,dict(kind='held'))

    def test_multiple_people(self):
        a=clips.sample(12)[1]
        a[:70,:70]=255
        with patch.object(track,'people',return_value=[a]):
            with self.assertRaises(track.Reject):
                R.wider_seed([clips.sample(j)[0] for j in range(25)],12,dict(kind='person'))

    def test_placement(self):
        f=self.f
        f.plan['fallback265']={}
        with patch.object(retry,'place',return_value=[]):
            row=f.decide(None)[0]
        self.assertEqual(row['status'],'plain')
        self.assertEqual(f.plan['fallback265'].get('a',{}).get('method'),'isolate',row)

    def accent(self,avoid,concept='冲刺'):
        f=self.f
        f.shot.update(role='hook',n=55,beat=f.notes[0]['beat']|dict(pressure=3,feeling='惊讶'))
        f.plan.update(captions=[[3,50,.735,55,['冲刺也像慢跑']]],decision263={'selected':{'resonance264':{'association':{'concept':concept}}}})
        f.plan['intent26']['avoid']=avoid
        f.notes[0]['role']='hook'
        for n in f.notes[1:]:n['role']='build'
        with patch.object(dyn,'plan_changes',return_value=[dict(id='a',status='plain',reason='identity')]) as attempt:
            vlog245.direct(f.plan,f.cards,dict(observations=f.notes),f.root,f.reader,{})
            attempt.assert_called_once()
        return f.plan['visual_review'][0]['method']

    def test_accent(self):
        self.assertEqual(self.accent([]),'accent')

    def test_ban(self):
        self.assertNotEqual(self.accent(['accent']),'accent')

    def test_no_new_words(self):
        self.assertNotEqual(self.accent([],'快跑'),'accent')

    def test_caption_trial_no_side_effects(self):
        f=self.f
        frames=[np.zeros((480,270,3),np.uint8)]*25
        a=np.zeros((480,270),np.uint8)
        a[62:162,25:250]=255
        f.plan['captions']=[[0,24,.24,59,['出发']]]
        reason={}
        retry.window(frames,12,dict(point=[.4,.2],kind='object',safe=True),
                     lambda *x:([a]*25,np.ones(25)*2),f.shot,f.plan,0,reason)
        self.assertEqual(reason['trials253'][0]['strategy'],'caption_band')
        self.assertEqual(f.plan['captions'][0][2],.24)
