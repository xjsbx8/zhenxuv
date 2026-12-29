"""M23.7 synthetic arrays only. Never read footage or generate clips."""
import sys,tempfile,unittest
from pathlib import Path
import numpy as np
import cv2 as cv
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'runtime'))
import vlog23_motion as motion, vlog23_track as track
import render_book as book
cv.setNumThreads(2)


def sample(j, speed=3, pan=False):
    rng=np.random.default_rng(24)
    im=rng.integers(35,102,(480,270,3),np.uint8)
    x=135+(0 if pan else (j-12)*speed)
    mask=np.zeros((480,270),np.uint8)
    cv.circle(mask,(x,235),34,255,-1)
    obj=rng.integers(145,245,(69,69,3),np.uint8)
    roi=im[201:270,x-34:x+35]
    valid=mask[201:270,x-34:x+35]>0
    roi[valid]=obj[valid]
    if pan:
        return tuple(np.roll(a,(j-12)*speed,axis=1) for a in (im,mask))
    return im,mask


def stub(frames,peak,spec):
    return [sample(i)[1] for i in range(len(frames))],np.full(len(frames),3.)


class Transfer(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.shot=dict(id='a',role='pivot',take=0,start=0,n=25,at=0,speed=1,
                       beat=dict(pressure=3,gesture='向右滚动'),evidence_frame=12)
        self.plan=dict(arc='reflect',shots=[self.shot],provided=list('ABCDE'),captions=[],bpm=86)
        self.cards={k:dict(start=0,end=2,take=i,signature=[30+i*45]*9,fps=60,
                           quality=.8,energy=.25) for i,k in enumerate('abcde')}
        self.notes=[dict(id=k,motion=dict(kind='scene',subject='屋顶',safe=True,thread='变化'),
                         beat=dict(detail='屋顶',sample='middle')) for k in 'abcde']
        self.notes[0].update(motion=dict(kind='object',point=[.5,.49],safe=True,subject='球',thread='变化'),
                             beat=dict(detail='球向右滚动',gesture='向右滚动',sample='middle'))
        self.spec=self.notes[0]['motion']

    def reader(self,name,s,proxy):
        self.assertIn(name,self.plan['provided'])
        for j in range(s['n']):
            if name=='A':
                yield sample(j)[0]
            else:
                v=40+34*ord(name)%120
                yield np.repeat(np.linspace(v-33,v+33,480,dtype=np.uint8)[:,None,None],270,1).repeat(3,2)

    def decide(self,tracer=stub):
        return motion.plan_changes(self.plan,self.cards,dict(observations=self.notes),
                                   self.root,self.reader,tracer)

    def test_native_tracking(self):
        decisions=self.decide(None)
        self.assertEqual(decisions[0]['status'],'dynamic',decisions)
        self.assertGreater(decisions[0]['median_motion'],1)
        frames=list(self.reader('A',self.shot,True))
        motion.apply(frames,self.shot,self.plan['provided'],self.root,self.reader,True)
        for i in range(self.shot['motion']['first'],self.shot['motion']['last']):
            x=135+(i-12)*3
            self.assertGreater(frames[i][235,x].mean(),120)
            self.assertTrue(np.array_equal(frames[i][235,x],sample(i)[0][235,x]))

    def test_person_motion_and_pan(self):
        for pan in (True,False):
            a,m=zip(*(sample(i,pan=pan) for i in range(25)))
            masks,energy=track.trace(a,12,dict(self.spec,kind='person'),lambda _:m)
            if pan:
                with self.assertRaises(track.Reject):
                    motion.window(masks,energy,self.shot,self.plan,12)
            else:
                start,end=motion.window(masks,energy,self.shot,self.plan,12)
                self.assertLess(start,12)
                self.assertGreater(end,12)

    def test_contact_required(self):
        a,m=zip(*(sample(i) for i in range(15)))
        masks,_=track.trace(a,12,dict(self.spec,kind='held'),lambda _:[np.zeros_like(m[0])]*15)
        self.assertTrue(all(t is None for t in masks))

    def test_no_hidden_input(self):
        motion.validate(self.notes[0])
        for k,value in [('file','other'),('at',0),('effect','flash'),('point',[1,0]),('subject','树')]:
            with self.assertRaises(ValueError):
                motion.validate(dict(self.notes[0],motion=dict(self.spec,**{k:value})))

    def test_unsafe_mismatch_or_same_file(self):
        self.notes[1]['motion']['safe']=False
        self.notes[2]['motion']['thread']='其他'
        self.cards['d']['take']=0
        self.assertEqual(self.decide()[0]['status'],'plain')
        self.assertNotIn('motion',self.shot)

    def test_no_lookalikes(self):
        for c in self.cards.values():
            c['signature']=[110]*9
        self.assertEqual(self.decide()[0]['status'],'plain')

    def test_only_approved_plates(self):
        self.notes[4]['motion']['safe']=False
        result=self.decide()[0]
        self.assertEqual(result['status'],'dynamic')
        self.assertNotIn('e',result['backgrounds'])
        self.assertEqual(len(result['backgrounds']),len(set(result['backgrounds'])))

    def test_tamper(self):
        self.decide()
        path=next(self.root.glob('*.npz'))
        path.write_bytes(b'changed')
        with self.assertRaises(ValueError):
            motion.apply([],self.shot,self.plan['provided'],self.root,self.reader,False)

    def test_action_changes_cuts(self):
        x=np.full(40,1.)
        y=x.copy()
        y[13]=6
        y[27]=6
        self.assertNotEqual(motion.schedule(3,37,x,self.shot,self.plan,4),
                            motion.schedule(3,37,y,self.shot,self.plan,4))

    def test_quiet(self):
        self.shot['role']='rest'
        self.assertEqual(self.decide()[0]['status'],'plain')
        self.shot['role']='pivot'
        self.shot['beat']['pressure']=0
        self.assertEqual(self.decide()[0]['status'],'plain')

    def test_occlusion_and_duplicate_frames(self):
        m,a=stub(range(25),12,None)
        for i in (7,12,17):
            m[i]=None
        with self.assertRaises(track.Reject):
            motion.window(m,a,self.shot,self.plan,12)
        self.assertEqual(self.decide(lambda f,p,s:(stub(f,p,s)[0],a*0))[0]['status'],'plain')

    def test_caption_exclusion(self):
        self.plan['captions']=[[1,24,.49,55,['text']]]
        self.assertEqual(self.decide()[0]['status'],'plain')

    def test_grip_and_screen_must_travel_together(self):
        a,m=zip(*(sample(i) for i in range(20)))
        hand=[]
        for i in range(20):
            x=135+(i-12)*3
            h=np.zeros_like(m[i])
            cv.rectangle(h,(x+30,225),(x+65,275),255,-1)
            hand.append(h)
        masks,action=track.trace(a,12,dict(self.spec,kind='held'),lambda _:hand)
        for j in (7,12,17):
            x=135+(j-12)*3
            self.assertIsNotNone(masks[j])
            self.assertEqual(masks[j][235,x],255)
            self.assertEqual(masks[j][235,x+48],255)

    def test_missing_evidence_never_bridged(self):
        m,a=stub(range(25),12,None)
        m[12]=None
        with self.assertRaises(track.Reject):
            motion.window(m,a,self.shot,self.plan,12)

    def test_identity_swap(self):
        images,m=zip(*(sample(i) for i in range(25)))
        for i in range(16,25):
            images[i][m[i]>0]=(255,50,100)
        masks,_=track.trace(images,12,dict(self.spec,kind='person'),lambda _:m)
        self.assertIsNone(masks[16])
        self.assertIsNone(masks[24])

    def test_long_single_source_disjoint_windows(self):
        for i,card in enumerate(self.cards.values()):
            card.update(take=0,start=2*i,end=2*i+2)
        self.assertGreaterEqual(len(motion.selections(self.plan,self.cards,
            {n['id']:n['motion'] for n in self.notes},self.shot,self.spec,set())),2)

    def test_story_to_review(self):
        import vlog23_plan as director
        notes=[]
        for key,role,desc,feeling,line in [('b','hook','灯亮了','好奇','还记得那一天吗？'),
            ('a','pivot','球向右滚动','兴奋',''),('c','close','门关了','安静',''),
            ('d','build','屋顶','兴奋',''),('e','build','屋顶','兴奋','')]:
            note=dict(id=key,role=role,seen=desc,meaning=feeling+key,line=line,
                      beat=dict(detail=desc,feeling=feeling,sample='middle',pressure=3 if key=='a' else 1))
            if key in 'ade':
                note['motion']=next(x['motion'] for x in self.notes if x['id']==key)
            if key=='a':
                note['beat']['gesture']='向右滚动'
            notes.append(note)
            self.cards[key].update(cy=.72,end=4)
        brief=dict(topic='回忆',tension='不舍',turn='放手',ending='告别',arc='release',cite='x',observations=notes)
        req=dict(topic='回忆',provided=self.plan['provided'],excerpts=[dict(id='x')])
        plan=director.compose(req,self.cards,brief)
        self.assertEqual([s['id'] for s in plan['shots']],list('bac'))
        self.assertFalse(plan['sfx'])
        def read(name,s,proxy):
            for i in range(s['n']):
                yield sample(i%20)[0] if name=='A' else next(self.reader(name,dict(n=1),True))
        def tracks(frames,peak,spec):
            return [sample(i%20)[1] for i in range(len(frames))],np.full(len(frames),3.)
        report=motion.plan_changes(plan,self.cards,brief,self.root,read,tracks)
        self.assertEqual(report[0]['status'],'dynamic',report)
        self.assertEqual(set(report[0]['backgrounds']),set('de'))
        book.store(self.root/'plan.json',plan)
        self.assertEqual(book.key(plan),book.key(book.read(self.root/'plan.json')))

    def test_gate_recognizes_only_sealed_motion_review(self):
        from unittest.mock import patch
        import vlog23
        book.store(self.root/'state.json',dict(status='proof',images=['motion.jpg']))
        with self.assertRaises(ValueError):
            vlog23.result(self.root)
        (self.root/'motion.jpg').write_bytes(b'review fixture')
        book.seal(self.root/'motion.jpg')
        with patch('tutorial.message',side_effect=lambda state,pictures:pictures):
            self.assertEqual(vlog23.result(self.root),[b'review fixture'])
        (self.root/'motion.jpg').write_bytes(b'changed')
        with self.assertRaises(ValueError):
            vlog23.result(self.root)

    def test_replay_uses_current_pixels_and_same_timing(self):
        self.decide()
        layer=self.shot['motion']
        for proxy,scale in [(True,1),(False,2)]:
            size=(480*scale,270*scale,3)
            frames=[np.full(size,120+i,np.uint8) for i in range(self.shot['n'])]
            def read(name,s,small):
                self.assertEqual(small,proxy)
                for i in range(s['n']):
                    yield np.full(size,ord(name),np.uint8)
            motion.apply(frames,self.shot,self.plan['provided'],self.root,read,proxy)
            for entry in layer['layers']:
                for j in range(entry['offset'],entry['offset']+entry['n']):
                    x=135+3*(j-12)
                    self.assertEqual(int(frames[j][235*scale,x*scale,0]),120+j)
                    self.assertEqual(int(frames[j][0,0,0]),ord(self.plan['provided'][entry['take']]))
            self.assertTrue((frames[layer['last']]==120+layer['last']).all())

    def test_no_evidence_legacy(self):
        self.assertFalse(motion.plan_changes(self.plan,self.cards,dict(observations=[]),
                                             self.root,lambda *args:self.fail()))
        self.assertNotIn('motion_review',self.plan)

if __name__=='__main__':
    unittest.main()

