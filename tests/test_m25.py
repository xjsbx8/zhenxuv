"""No original assets, video export, audio calls or network."""
import unittest,sys,json,copy
from pathlib import Path
import numpy as np
sys.path[:0]=[str(Path(__file__).resolve().parents[1]/'runtime'),str(Path(__file__).resolve().parent)]
import choice25 as c,design25 as d,layout19 as layout,ensemble212 as en
import vlog23_render as vr,vlog245 as director, rhythm217, creative21
import test_ensemble212 as objects,test_interaction22 as interaction,test_vlog248 as travel
from types import SimpleNamespace

def subject():
    e,index=objects.held()
    e.update(intent='product',keyword='杯子',captions=['这是杯子'],lines=[[0,.8,'这是杯子']],
        _tracking_rows=interaction.stable(),_shot_objects=[],start=0,end=24,layers=[],_phrase=[(x,i/10,True) for i,x in enumerate('这是杯子')])
    e['layout19']=dict(presentation='auto',captions=[dict(cx=540,cy=1424,size=48,text='这是杯子',box=[444,1400,192,48])])
    take=index['takes']['A01']
    take['lines']=e['lines']
    take['creative_moments'][0].update(text='这是杯子')
    take['creative_moments'][0]['active_objects'][0].update(category='cup',box=[47/270,190/480,30/270,50/480],showcase_t=.2)
    for r in e['_tracking_rows']:
        p=r['held214'][0]
        p.update(area=2400,poly=[[42,185],[82,185],[82,245],[42,245]])
    take['creative_moments'][0]['active_objects'][0]['box']=[42/270,185/480,40/270,60/480]
    return e,index

class Choose(unittest.TestCase):
    def test_product_without_reference(self):
        e,index=subject()
        en.plan({},index,[e])
        self.assertEqual(e['stack212']['kind'],'shape')
        self.assertFalse(en.validate(e))
        rhythm217.arrange([e])
        self.assertIn(c.record(e)['selected'],['performance','trace'])
        self.assertNotIn('sound_cues',e)
    def test_position_independent(self):
        for at in [0,450,980]:
            e,index=subject()
            e['at']=at
            en.plan({},index,[e])
            self.assertEqual(e['stack212']['mode'],'performance')
    def test_no_synthetic_proof(self):
        for key,value in [('verified206',False),('showcase_t',2.),('category','phone'),
                          ('box',[.7,.6,.2,.3]),('ocr_labels',['隐私'])]:
            e,index=subject()
            index['takes']['A01']['creative_moments'][0]['active_objects'][0][key]=value
            en.plan({},index,[e])
            self.assertFalse(e.get('stack212',{}).get('mode')=='performance')
    def test_ambiguous_or_cut(self):
        for kind in ('ambiguous','cut','missing','changed'):
            e,index=subject()
            row=e['_tracking_rows'][3]
            if kind=='cut':row['cut22']=True
            if kind=='ambiguous':row['held214']*=2
            if kind=='missing':e['_phrase']=[]
            if kind=='changed':e['captions']=['这是茶壶']
            self.assertIsNone(c.discover_shape(e,index))
    def test_incompatible_narrative(self):
        for ctx in [dict(hold=True),dict(repeated=True),dict(intent='reaction')]:
            e,index=subject()
            e['_narrative20']=ctx
            self.assertIsNone(c.discover_shape(e,index))
    def test_partial_outline(self):
        e,index=subject()
        for r in e['_tracking_rows']:
            r['held214'][0]['poly'][0][0]=0
        en.plan({},index,[e])
        self.assertNotEqual(e.get('stack212',{}).get('mode'),'performance')
    def test_position_conflict(self):
        e,index=subject()
        for r in e['_tracking_rows']:
            r['held214'][0]['poly']=[[94,180],[135,180],[135,240],[94,240]]
        en.plan({},index,[e])
        self.assertNotEqual(e.get('stack212',{}).get('mode'),'performance')
    def test_locks(self):
        for lock in (dict(intent='reaction'),dict(layers=[dict(op='privacy')]),dict(actions=['local_dof']),
                     dict(auto_direct=False),dict(arc='payoff'),dict(proof19=True),dict(screen212={'id':'abc'})):
            e,index=subject();e.update(lock)
            self.assertIsNone(c.discover_shape(e,index))
    def test_real_detail_displaces_optional_camera(self):
        e,index=objects.held()
        e.update(intent='demonstrate',layers=[])
        e['layout19'].update(presentation='auto',direction207=dict(camera=dict(start=2,end=18)))
        en.plan({},index,[e])
        self.assertEqual(e['stack212']['mode'],'object')
        self.assertNotIn('camera',e['layout19']['direction207'])
        self.assertFalse(en.validate(e))
        self.assertGreater(e['choice25']['magnification'],1.3)
    def test_camera_untouched_when_evidence_removed(self):
        e,index=objects.held()
        e['layout19'].update(presentation='auto',direction207=dict(camera=dict(start=2,end=18)))
        e['_shot_objects']=[]
        before=copy.deepcopy(e)
        self.assertIsNone(c.competing_detail(e,index))
        self.assertEqual(e,before)
    def test_same_pixels_changed_goal(self):
        results=[]
        for purpose in ['notice','relate','hold']:
            study=travel.Story('test_no_handwritten_points_or_effects')
            study.setUp();self.addCleanup(study.doCleanups)
            study.f.shot.update(n=39,evidence_frame=19)
            read=study.f.reader
            study.f.reader=lambda name,s,proxy: (travel.fixtures.sample(j-7)[0] for j in range(s['n'])) if name=='A' else read(name,s,proxy)
            study.subject['visual']=dict(purpose=purpose,why='追过去',cue='滚动',safe=True)
            results.append(study.decide()['method'])
        self.assertIn(results[0],['isolate','push'])
        self.assertEqual(results[1:],['exchange','hold'])
    def test_observation_only(self):
        study=travel.Story('test_no_handwritten_points_or_effects')
        study.setUp();self.addCleanup(study.doCleanups)
        for item in study.facts[1:]:item.pop('field')
        study.f.shot.update(n=39,evidence_frame=19)
        study.f.reader=lambda name,s,proxy:(travel.fixtures.sample(j-7)[0] for j in range(s['n']))
        result=study.decide()
        self.assertEqual(result.get('inferred'),'notice',result)
        self.assertEqual(result['method'],'isolate',result)
        self.assertNotIn('visual',study.subject)
    def test_short_detail_stays_clean(self):
        study=travel.Story('test_no_handwritten_points_or_effects')
        study.setUp();self.addCleanup(study.doCleanups)
        study.subject['visual']=dict(purpose='notice',why='追过去',cue='滚动',safe=True)
        self.assertEqual(study.decide()['method'],'hold')
    def test_quiet_distance(self):
        shot=dict(at=80,n=35)
        busy=dict(at=0,n=62,visual=dict(method='space'))
        load=lambda t:c.fatigue(dict(shot,at=t),[busy],'reflect',75)
        self.assertGreater(load(80),load(260))
        self.assertEqual(load(80),c.fatigue(dict(shot,at=1080),[dict(busy,at=1000)],'reflect',75))
    def test_report(self):
        a=creative21.capabilities(SimpleNamespace(TOOL_GROUPS={},tools={}))
        self.assertEqual(a['software_version'],'1.9.10')
        self.assertEqual(a['version'],'M25.8')
        self.assertFalse(a['choice25']['sfx'])
    def test_pressure(self):
        beat=dict(pressure=3,detail='手抬起来',gesture='抬起来')
        card=dict(quality=.9)
        self.assertGreater(c.demand(dict(beat=beat),dict(echo=True),card),c.demand(dict(beat=beat),{},card))

class Design(unittest.TestCase):
    def frames(self,value):
        return [np.full((480,270,3),value,np.uint8)]*31
    def preview(self,frames,**kwargs):
        job=dict(captions=[[0,30,.24,56,['慢一点']]])
        d.vlog(job,dict(at=0,n=31,**kwargs),frames)
        json.dumps(job,allow_nan=False)
        return job
    def test_polarity_and_pixels(self):
        for value,key in [(18,'light'),(236,'dark')]:
            plan=self.preview(self.frames(value))
            style=plan['design25']['0']
            self.assertEqual(style['polarity'],key)
            im=np.full((1920,1080,3),value,np.uint8)
            vr.stamp(im,list(map(vr.label,plan['captions'])),12,styles=plan['design25'])
            self.assertGreater(int(im.max())-int(im.min()),175)
            self.assertTrue((im[0]==value).all())
    def test_auto_tint(self):
        a,b=[self.preview(self.frames(v))['design25']['0'] for v in ([40,83,156],[156,83,40])]
        self.assertNotEqual(a['emphasis'],b['emphasis'])
    def test_clutter_repositions(self):
        frames=self.frames(50)
        frames[0][109:121]=np.random.default_rng(10).integers(0,255,(12,270,3),dtype=np.uint8)
        self.assertNotEqual(self.preview(frames)['captions'][0][2],.24)
        self.assertEqual(self.preview(frames,visual=dict(method='push'))['captions'][0][2],.24)
    def test_changes_and_backing(self):
        frames=self.frames(0)
        frames[15]=np.full_like(frames[0],255)
        self.assertGreater(self.preview(frames)['design25']['0']['backing'],.2)
    def test_spoken_tile(self):
        e,index=subject()
        cap=e['layout19']['captions'][0]
        cap.update(weight=540,color=layout.WHITE)
        d.spoken(e,d.analyze(self.frames(235)[:3]))
        self.assertEqual(cap['design25']['polarity'],'dark')
        self.assertGreater(layout.tile(cap)[:,:,3].max(),200)
    def test_emphasis(self):
        e,index=subject()
        cap=e['layout19']['captions'][0]
        cap.update(runs207=[('这是',38,540),('杯子',46,680)],emphasis207='杯子',accent207='#FFEEAA')
        d.spoken(e,d.analyze(self.frames(235)[:3]))
        self.assertEqual(cap['design25']['polarity'],'dark')
        self.assertGreater(layout.tile(cap)[:,:,3].max(),200)
    def test_manual_preserved(self):
        e,index=subject()
        e['_manual19']=True
        d.spoken(e,d.analyze(self.frames(120)[:3]))
        self.assertNotIn('design25',e['layout19'])
    def test_lens_finds_empty_side(self):
        for crowded in (0,1):
            e,index=objects.held()
            f=self.frames(55)[0]
            f[:,135*crowded:135*(crowded+1)]=np.random.default_rng(2).integers(0,255,(480,135,3),dtype=np.uint8)
            e['_field25']=d.analyze([f])
            x,y,w,h=en.kinetic(e,index)['box']
            self.assertEqual(x+w/2>540,crowded==0)
    def test_single_side(self):
        self.assertEqual(self.preview(self.frames(190),motion=dict(layers=[]))['captions'][0][2],.24)
    def test_empty(self):
        job={'captions':[]}
        d.vlog(job,dict(at=0,n=1),[])
        self.assertEqual(job,{'captions':[]})
