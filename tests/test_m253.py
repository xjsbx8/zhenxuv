"""Offline decisions and RGB-array probes only. No external footage, encoding or audio."""
import unittest, sys, copy, json
from pathlib import Path
from unittest.mock import patch
import numpy as np
import cv2 as cv
sys.path[:0]=[str(Path(__file__).resolve().parents[1]/'runtime'),str(Path(__file__).resolve().parent)]
import reconsider253 as retry, vlog23_track as track, vlog23_motion as dyn
import vlog245, vlog248, visual218 as review, ensemble212, approval188, choice25
import test_vlog237 as clips, test_ensemble212 as item

def people(opposite=False,third=False,pan=False,cut=False):
    rng=np.random.default_rng(123)
    back=rng.integers(12,96,(480,270,3),dtype=np.uint8)
    actors=[rng.integers(110,230,(94,33,3),dtype=np.uint8) for _ in range(3)]
    frames=[];masks=[]
    for i in range(-12,13):
        a=np.roll(back,2*i,axis=1) if pan else back.copy()
        b=np.zeros((480,270),np.uint8)
        for k in range(3 if third else 2):
            x=[53,130,202][k]+(-2 if k==1 and opposite else 2)*i
            a[219:313,x:x+33]=actors[k] if not cut or i<1 else (240,0,90)
            b[219:313,x:x+33]=255
        frames.append(a);masks.append(b)
    return frames,masks

def fixture(test):
    f=clips.Transfer('test_native_tracking')
    f.setUp();test.addCleanup(f.doCleanups)
    return f

class Pair(unittest.TestCase):
    def decide(self,desc='两人并排走',**kwargs):
        f=fixture(self)
        frames,masks=people(**kwargs)
        note=f.notes[0]
        note['motion']=dict(kind='person',subject=desc,safe=True,thread='变化')
        note.update(role='pivot',meaning='从相遇到分别',beat=dict(detail=desc,gesture=desc,pressure=3,feeling='惦记',sample='middle'))
        f.shot['beat']=note['beat']
        for n in f.notes[1:]:n.update(role='build')
        def read(name,s,proxy):
            if name=='A':yield from frames
            else:yield from f.reader(name,s,proxy)
        with patch.object(track,'people',side_effect=lambda seq:[masks[next(i for i,z in enumerate(frames) if z is x)] for x in seq]):
            vlog245.direct(f.plan,f.cards,dict(observations=f.notes),f.root,read,{})
        json.dumps(f.plan,allow_nan=False)
        self.f=f
        return f.plan['visual_review'][0]
    def test_recover_pair_from_arrays(self):
        row=self.decide()
        self.assertEqual(row['method'],'exchange',row)
        self.assertEqual(row['trials253'][0]['strategy'],'co_motion')
        self.assertTrue(row['trials253'][0]['accepted'])
        masks=dyn.load_masks(self.f.root,self.f.shot['motion'])
        self.assertTrue(all(cv.connectedComponents(np.uint8(m>128))[0]==3 for m in masks))
    def test_no_pair_label(self):
        row=self.decide(desc='行人向前')
        self.assertNotIn('trials253',row)
        self.assertEqual(row['method'],'hold')
    def test_crossing(self):
        self.assertEqual(self.decide(opposite=True)['method'],'hold')
    def test_inconsistent_appearance(self):
        self.assertEqual(self.decide(cut=True)['method'],'hold')
    def test_pan(self):
        self.assertEqual(self.decide(pan=True)['method'],'hold')
    def test_bystander(self):
        self.assertEqual(self.decide(third=True)['method'],'hold')
    def test_explicit_point(self):
        self.assertFalse(retry.group_requested(dict(subject='两人',kind='person',point=[.4,.4]),dict(detail='两人走')))
    def test_uncertain(self):
        self.assertFalse(retry.group_requested(dict(subject='两人',kind='person'),dict(detail='疑似两人走')))
    def test_occluded(self):
        a,b=people()
        b[13][:]=0
        with patch.object(track,'people',return_value=b),self.assertRaises(track.Reject):
            retry.pair(a,12)

class Independent(unittest.TestCase):
    def test_consensus(self):
        f=fixture(self)
        frames=list(f.reader('A',f.shot,True))
        masks,energy=retry.agree(frames,12,dict(f.spec,kind='object'))
        self.assertGreater(sum(m is not None for m in masks),10)
        self.assertGreater(energy[12],.5)
    def test_point_disagreement(self):
        f=fixture(self)
        with self.assertRaises(track.Reject):
            retry.agree(list(f.reader('A',f.shot,True)),12,dict(f.spec,point=[.1,.1]))
    def test_disagreement(self):
        f=fixture(self)
        ms,energy=clips.stub(range(25),12,None)
        with patch.object(track,'trace',side_effect=[(ms,energy),([np.roll(x,52,axis=1) for x in ms],energy)]),self.assertRaises(track.Reject):
            retry.agree(list(f.reader('A',f.shot,True)),12,f.spec)
    def test_retry_current_pixels_only(self):
        f=fixture(self)
        f.spec.pop('point')
        original=vlog248.locate
        with patch.object(vlog248,'locate') as locate:
            def once(frames,p,spec):
                if locate.call_count==1:raise track.Reconsider('uncertain')
                return original(frames,p,spec)
            locate.side_effect=once
            row=f.decide(None)[0]
        self.assertEqual(row['status'],'dynamic',row)
        self.assertEqual(row['location'],'bidirectional')
        self.assertEqual(locate.call_count,3)
    def test_no_retry_hard_reject(self):
        f=fixture(self)
        with patch.object(vlog248,'locate',side_effect=track.Reject('identity lost')),patch.object(retry,'agree') as second:
            self.assertEqual(f.decide(None)[0]['status'],'plain')
            second.assert_not_called()
    def test_reassign(self):
        f=fixture(self)
        masks,energy=clips.stub(range(25),12,None)
        reason={}
        def read(name,s,proxy):return [np.full((48,27,3),80 if name=='B' else 120,np.uint8)]*s['n']
        def accepted(bg,mask,person):return bg[0].mean()==80 or mask[0] is masks[3]
        with patch.object(dyn,'compatible',side_effect=accepted):
            layers=retry.place(['b','c'],f.plan,f.cards,dict(observations=f.notes),read,masks,energy,f.shot,'object',3,22,reason)
        self.assertEqual([x['id'] for x in layers],['c','b'])
        self.assertTrue(reason['trials253'][0]['accepted'])
    def test_block_unsafe(self):
        f=fixture(self)
        for n in f.notes[1:]:n['motion']['safe']=False
        with patch.object(retry,'window') as window:
            self.assertEqual(f.decide(None)[0]['status'],'plain')
            window.assert_not_called()
    def test_duplicate_visible_background(self):
        f=fixture(self)
        read=f.reader
        f.reader=lambda name,s,proxy:read('A' if name=='A' else 'B',s,proxy)
        row=f.decide()[0]
        self.assertEqual(row['status'],'plain')
        self.assertFalse(row['trials253'][0]['committed'])
    def test_only_applied_demonstrations(self):
        f=fixture(self)
        f.decide()
        f.plan['visual_review']=[dict(id='a',method='exchange')]
        self.assertEqual(retry.proof(f.plan)[0]['frame'],12)
        f.shot.pop('motion')
        self.assertFalse(retry.proof(f.plan))

class Reframe(unittest.TestCase):
    def scenario(self,eligible,blocked=False):
        import test_vlog245
        f=test_vlog245.Decisions('test_space')
        f.setUp();self.addCleanup(f.doCleanups)
        f.mask()
        if blocked:f.plan['captions']=[[104,180,.24,60,['抬头']]]
        row=dict(id='a',status='plain',reason='unavailable',eligible_reframe=eligible)
        with patch.object(dyn,'selections',return_value=['c','d']),patch.object(dyn,'plan_changes',return_value=[row]):
            f.album()
        return f.plan['visual_review'][-1]
    def test_related_images(self):
        row=self.scenario(True)
        self.assertEqual(row['method'],'space')
        self.assertTrue(row['trials253'][-1]['committed'])
    def test_no_reframe_on_identity(self):
        self.assertEqual(self.scenario(False)['method'],'hold')
    def test_no_reframe_on_captions(self):
        self.assertEqual(self.scenario(True,True)['method'],'hold')

def lens():
    e,index=item.held()
    e['layout19'].update(presentation='auto')
    for c in e['layout19']['captions']:c.update(text='实物细节',cx=540,cy=1510)
    e.update(layers=[],rhythm217=dict(choice='accent'))
    for r in e['_tracking_rows']:r['face']['box']=[.425,.28,.15,.11]
    e['stack212']=ensemble212.kinetic(e,index)
    return e

class Repair(unittest.TestCase):
    def test_alt_edges_in_proof(self):
        e=lens()
        indices=review.samples(e)
        for key,value in review.timing(e).values():
            edge=value if key=='start' else value-1
            self.assertTrue({edge-1,edge,edge+1}.issubset(indices))
    def test_relocate(self):
        e=lens()
        self.assertIn('relocate',review.options([e],0,{'collision'}))
        draft=review.clone(e)
        review.change(draft,'relocate')
        self.assertNotEqual(e['stack212']['box'],draft['stack212']['box'])
        self.assertEqual(draft['stack212']['layers'][0]['box'],draft['stack212']['box'])
        self.assertEqual(e['stack212']['path'],draft['stack212']['path'])
        self.assertFalse(ensemble212.validate(draft))
        review.replay([e],[[0,'relocate']])
        self.assertEqual(approval188.visual_key([e]),approval188.visual_key([draft]))
    def test_avoid_caption(self):
        e=lens()
        e['layout19']['captions'][0]['box']=e['stack212']['alternate253']['box']
        self.assertNotIn('relocate',review.options([e],0,{'collision'}))
    def test_move_activation_only(self):
        for key in ('exit_earlier','enter_later'):
            e=lens()
            before=copy.deepcopy(e)
            review.replay([e],[[0,key]])
            self.assertEqual(e['lines'],before['lines'])
            self.assertEqual(e['stack212']['anchor'],before['stack212']['anchor'])
            self.assertFalse(ensemble212.validate(e))
            self.assertEqual(choice25.record(e)['repair253'],key)
    def test_locked(self):
        for lock in [dict(_manual19=True),dict(proof19=['x']),dict(actions=['type']),dict(layers=[dict(op='privacy')])]:
            e=lens();e.update(lock)
            self.assertEqual(review.options([e],0,{'collision','rush'}),[])
    def test_same_samples_required(self):
        e=lens()
        before=dict(findings=[dict(code='collision',frame=7)],indices=[7,8])
        def render(i,trial,indices):return dict(findings=[],indices=indices+[9])
        with patch.object(review,'check_trial',return_value=True):
            work,_,actions,report=review.plan([e],[before],render)
        self.assertEqual(actions,[])
        self.assertFalse(report['attempts'][0]['verified'])
        self.assertEqual(work,[e])
    def test_same_samples_pass(self):
        e=lens()
        before=dict(findings=[dict(code='collision',frame=7)],indices=[7,8])
        def render(i,trial,indices):return dict(findings=[],indices=indices)
        with patch.object(review,'check_trial',return_value=True):
            work,_,actions,report=review.plan([e],[before],render)
        self.assertEqual(actions,[[0,'relocate']])
        self.assertTrue(report['attempts'][0]['verified'])

if __name__=='__main__':unittest.main()
