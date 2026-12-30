"""No footage, soundtrack, or encoding. Exercise real flow on synthetic arrays."""
import sys, unittest, json
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'runtime'))
import test_vlog237 as fixtures
import vlog248 as context, vlog245 as director, vlog23_motion as motion
import vlog23_transfer as transfer, vlog23_track as track, vlog23_plan as planner

def observe(key,word,kind='scene',thread='一直赶路'):
    return dict(id=key,early=word+'在画面中',late=word+'出现在光下',
                field=dict(subject=word,kind=kind,thread=thread,safe=True))

class Story(unittest.TestCase):
    def setUp(self):
        f=fixtures.Transfer('test_native_tracking')
        f.setUp();self.addCleanup(f.doCleanups)
        self.f=f
        self.facts=[observe('a','球','object'),observe('b','广场'),observe('c','空地')]
        self.req=dict(topic='等一等',stamps=[],provided=f.plan['provided'],excerpts=[dict(id='s')])
        self.subject=dict(id='a',role='pivot',seen='球向右滚动',meaning='一路追过去',
             beat=dict(detail='球向右滚动',gesture='向右滚动',pressure=3,feeling='追赶',sample='middle'))
        f.shot['beat']=self.subject['beat']
        self.notes=[self.subject]
    def assemble(self):
        self.req['discovery']=transfer.discover(self.req,self.f.cards,dict(facts=self.facts),[])
        b=context.prepare(self.req,dict(observations=self.notes))
        for n in b['observations']:motion.validate(n)
        return b
    def decide(self,tracer=None):
        f=self.f
        director.direct(f.plan,f.cards,self.assemble(),f.root,f.reader,{},tracer)
        json.dumps(f.plan,allow_nan=False)
        return f.plan['visual_review'][0]
    def test_no_handwritten_points_or_effects(self):
        r=self.decide()
        self.assertEqual(r['method'],'exchange',r)
        self.assertEqual(self.f.plan['motion_review'][0]['location'],'flow')
        self.assertNotIn('motion',self.subject)
    def test_remove_one_proof(self):
        self.facts[-1]['field']['safe']=False
        r=self.decide()
        self.assertEqual(r['method'],'hold')
        self.assertIn('recheck',r)
    def test_unrelated_locations(self):
        self.facts[-1]['field']['thread']='午睡'
        self.assertEqual(self.decide()['method'],'hold')
    def test_high_pressure_with_occlusion(self):
        def occluded(frames,p,s):
            m,a=fixtures.stub(frames,p,s)
            m[p]=None
            return m,a
        r=self.decide(occluded)
        self.assertEqual(r['method'],'hold')
        self.assertIn('丢失',r['declined'])
    def test_same_action_silence(self):
        self.subject['beat']['pressure']=0
        self.f.reader=lambda *args:self.fail()
        self.assertEqual(self.decide()['method'],'hold')
    def test_missing_action_reported(self):
        del self.facts[0]['field']
        self.assertIn('recheck',self.decide())
    def test_pause_is_not_a_backdrop(self):
        self.subject['visual']=dict(purpose='hold',why='追过去',cue='滚动',safe=True)
        self.f.reader=lambda *a:self.fail()
        self.assertEqual(self.decide()['method'],'hold')
    def test_pan_is_not_motion(self):
        frames=[fixtures.sample(i,pan=True)[0] for i in range(25)]
        with self.assertRaises(track.Reject):context.locate(frames,12,dict(kind='object'))
    def test_ambiguous(self):
        frames=[np.hstack([fixtures.sample(i)[0]]*2) for i in range(25)]
        with self.assertRaises(track.Reject):context.locate(frames,12,dict(kind='object'))
    def test_unconfirmed(self):
        self.facts[0].update(early='没有球',late='看不到球')
        with self.assertRaises(ValueError):self.assemble()
    def test_no_hidden_instruction(self):
        self.facts[-1]['field']['source']='foreign'
        with self.assertRaises(ValueError):self.assemble()
    def full_planner(self):
        for k,r,t in [('d','hook','人群聚集'),('e','close','灯光暗下')]:
            self.notes.append(dict(id=k,role=r,seen=t,meaning=t+'的含义',line='等一等。' if r=='hook' else '',
                                   beat=dict(detail=t,sample='middle',pressure=1,feeling='安静')))
        for c in self.f.cards.values():c.update(cy=.7,end=4)
        b=self.assemble()
        b.update(topic=self.req['topic'],cite='s',arc='reflect',tension='出发',turn='追上去',ending='停下了')
        p=planner.compose(self.req,self.f.cards,b)
        self.assertEqual([s['id'] for s in p['shots']],list('dae'))
        self.assertFalse(p['sfx'])
        return b

    def test_full_planner(self):
        self.full_planner()

    def test_compose_entry_carries_discovered_fields(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        import vlog23 as gate,render_book as book,flash
        b=self.full_planner()
        job='a'*32
        env=SimpleNamespace(PROJECTS=self.f.root,flash=flash)
        folder=self.f.root/'Vlog23'/job
        folder.mkdir(parents=True)
        book.store(folder/'request.json',dict(self.req,skill='demo'))
        book.store(folder/'state.json',dict(status='chosen'))
        book.store(folder/'index.json',dict(cards=self.f.cards))
        with patch.object(gate.skill,'load',return_value=(None,'demo',None)),patch.object(gate,'launch') as launch:
            gate.command(env,dict(action='vlog',phase='compose',job=job,skill_path='dummy',
                                  args_json=json.dumps(dict(b,observations=self.notes))))
        launch.assert_called_once_with(folder,'compose')
        self.assertEqual(gate.checked(folder/'brief.json'),b)

    def test_pressure_changes_cadence(self):
        s=self.f.shot
        a=motion.schedule(0,48,np.ones(48),s,self.f.plan,10)
        self.f.plan.update(direction={'a':dict(release=3)})
        b=motion.schedule(0,48,np.ones(48),s,self.f.plan,10)
        self.assertGreater(len(a),len(b))
    def test_earned_priority_over_accent(self):
        p=self.f.plan
        h=dict(self.f.shot,id='d',role='hook',take=3,n=62,beat=dict(detail='倒数开始',pressure=3,feeling='等待'))
        self.f.shot.update(at=62)
        p['shots'].insert(0,h)
        p['captions']=[[1,59,.2,50,['倒数开始了']]]
        self.notes.append(dict(id='d',role='hook',meaning='紧张起来',beat=h['beat'],
                               visual=dict(purpose='notice',why='紧张',safe=True,cue='倒数')))
        director.direct(p,self.f.cards,self.assemble(),self.f.root,self.f.reader,
                        dict(voice=dict(first='倒数',selected=dict(twist='倒数'))),fixtures.stub)
        self.assertEqual([x['method'] for x in p['visual_review']],['hold','exchange'])
    def setup_rest(self):
        self.facts.append(observe('d','球场'))
        f=self.f
        f.shot.update(n=43,evidence_frame=21)
        rest=dict(id='d',take=3,at=43,start=.95,n=28,speed=1.,role='rest',
                  beat=dict(detail='球场',pressure=0,feeling='松开',sample='middle'))
        f.plan['shots'].append(rest)
        self.notes.append(dict(id='d',role='rest',meaning='最后的空地',beat=rest['beat']))
        # Different plates must have distinct visible pixels as well as separate IDs.
        f.reader=lambda name,s,proxy: ([fixtures.sample(j-9)[0] for j in range(s['n'])] if name=='A'
                      else [np.repeat(np.linspace(20,120,480,dtype=np.uint8)[:,None,None],270,axis=1).repeat(3,2)
                            + 22*(ord(name)-ord('B'))]*s['n'])
    def test_real_continuation(self):
        self.setup_rest()
        r=self.decide(fixtures.stub)
        self.assertEqual(r.get('continuation'),'d',r)
        f=self.f;m=f.shot['motion']
        layer=m['layers'][-1]
        self.assertAlmostEqual(layer['start']+layer['n']*layer['speed']/30,.95)
        self.assertEqual(m['last'],43)
        self.assertFalse(motion.load_masks(f.root,m)[-1].any())
        frames=list(f.reader('A',f.shot,True))
        motion.apply(frames,f.shot,f.plan['provided'],f.root,f.reader,True)
        self.assertTrue(np.array_equal(frames[-1],f.reader('D',layer,True)[-1]))
    def test_no_preroll(self):
        self.setup_rest()
        self.f.plan['shots'][1]['start']=0
        self.assertNotIn('continuation',self.decide(fixtures.stub))
    def test_protect_words(self):
        self.setup_rest()
        self.f.plan['captions']=[[40,43,.1,55,['等一等']]]
        self.assertNotIn('continuation',self.decide(fixtures.stub))
    def test_unrelated_rest(self):
        self.setup_rest()
        self.facts[-1]['field']['thread']='午睡'
        self.assertNotIn('continuation',self.decide(fixtures.stub))

    def test_adjacent_depends_on_actual_breath(self):
        d=dict(priority=4,echo=True)
        a=dict(at=0,n=99,motion=dict(first=10,last=45))
        b=dict(at=99,n=110,evidence_frame=81)
        self.assertFalse(context.conflicts(b,a,d,'release',72))
        self.assertTrue(context.conflicts(b,a,d,'quiet',72))
        a['motion']['last']=95
        b['evidence_frame']=19
        self.assertTrue(context.conflicts(b,a,d,'release',72))

    def test_same_pixels_change_of_feeling(self):
        f=self.f
        following=dict(id='d',role='build',at=25,n=50,take=3,beat=dict(pressure=3,feeling='追赶'))
        self.notes.append(following)
        f.plan['shots'].append(following)
        self.assertEqual(self.decide()['method'],'hold')
        following['beat']['feeling']='释然'
        self.assertEqual(self.decide()['method'],'exchange')

    def test_subject_retained_when_host_skips_motion(self):
        b=self.assemble()
        self.assertEqual(context.inventory(self.req['discovery']),{'一直赶路':dict(subjects=['a'],settings=['b','c'])})
        self.assertEqual(len(b['observations']),3)
        self.assertNotIn('point',b['observations'][0]['motion'])
        self.assertEqual(b,context.prepare(self.req,b))

    def test_explicit_unsafe_and_forged_safety(self):
        self.facts[0]['field']['safe']=False
        self.subject['motion']=self.f.spec
        with self.assertRaises(ValueError):self.assemble()

    def test_no_continuation_when_rest_has_words(self):
        self.setup_rest()
        self.f.plan['captions']=[[47,59,.5,55,['后来的事情']]]
        self.assertNotIn('continuation',self.decide(fixtures.stub))

    def test_carry_across_different_experiences(self):
        # Test semantic contracts, not a claim of recognition on unseen footage.
        for subject,gesture,link,locations in [('车轮','滚过','赶最后一班车',['站台','隧道']),
                ('杯子','移向','忙完喝一口',['餐桌','厨房']),('行李箱','滑出','赶路',['站台','出口'])]:
            with self.subTest(link=link):
                self.facts=[observe('a',subject,'object',link),observe('b',locations[0],thread=link),
                            observe('c',locations[1],thread=link)]
                self.subject['seen']=subject+gesture+'画面'
                self.subject['beat'].update(detail=self.subject['seen'],gesture=gesture)
                b=self.assemble()
                self.assertEqual([n['motion']['subject'] for n in b['observations']],[subject]+locations)
                self.assertEqual(self.decide()['method'],'exchange')
                self.f.shot.pop('motion')

    def test_auto_location_person_at_evidence_frame(self):
        from unittest.mock import patch
        frames,masks=zip(*(fixtures.sample(i) for i in range(25)))
        with patch.object(track,'people',return_value=masks[9:13]) as segment:
            spec=context.locate(frames,12,dict(kind='person'))
        self.assertEqual(len(segment.call_args.args[0]),4)
        self.assertAlmostEqual(spec['point'][0],.5,delta=.03)
        with patch.object(track,'people',return_value=[np.zeros_like(masks[0])]):
            with self.assertRaises(track.Reject):context.locate(frames,12,dict(kind='person'))

