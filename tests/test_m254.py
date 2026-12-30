"""MCP adapter regression. In-memory footage and disposable boards only."""
import sys, unittest, tempfile, json, copy
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'runtime'))
import work254 as w, intake254 as intake, vlog23 as gate, vlog23_worker as worker
import render_book as book, vlog23_render as render, flash, media_color as mc, reconsider253, vlog23_track as track

class Flow(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.env=SimpleNamespace(PROJECTS=Path(tmp.name),flash=flash)
        self.root=self.env.PROJECTS/'Vlog23'/('a'*32)
        self.root.mkdir(parents=True)
        self.req=dict(topic='字幕「天亮了。」「我推开窗。」「风终于停了。」',provided=list('ABCD'),stamps=[],skill=None,excerpts=[])
        self.cards={k:dict(take=i,crop=None,quality=.8,signature=[50*i]*6,start=0,end=5.6,energy=.5,fps=30,cy=.24)
                    for i,k in enumerate('abcd')}
        self.args=dict(observations=[dict(id=k,seen='手在推窗',feeling='轻松',meaning='感到放松',slot=i+1)
                                        for i,k in reversed(list(enumerate('abc')))])
        for name,obj in [('request',self.req),('index',dict(cards=self.cards)),('state',dict(status='observed'))]:
            book.store(self.root/(name+'.json'),obj)
        b=self.root/'board0.jpg';b.write_bytes(b'test');book.seal(b)
    def plan(self):
        return w.timeline(self.req,self.cards,w.compile_script(self.req,self.cards,self.args))
    def call(self,phase,args,**kw):
        return gate.command(self.env,dict(action='vlog',phase=phase,job=self.root.name,args_json=json.dumps(args),**kw))
    def test_exact(self):
        p=self.plan()
        self.assertEqual([''.join(c[4]) for c in p['captions']],w.quotes(self.req['topic']))
        self.assertEqual([s['id'] for s in p['shots']],list('abc'))
        self.assertFalse(w.issues(p))
        self.assertFalse(p['sfx'])
    def test_missing(self):
        self.args['observations'].pop(1)
        with self.assertRaisesRegex(ValueError,'2'):self.plan()
    def test_skip(self):
        self.args['slots']=[1,3]
        with self.assertRaises(ValueError):self.plan()
    def test_only_registered(self):
        self.args['observations'][1]['id']='X'
        with self.assertRaises(ValueError):self.plan()
    def test_no_external(self):
        self.args['observations'][0]['file']='new.mp4'
        with self.assertRaises(ValueError):self.plan()
    def test_cannot_invent(self):
        self.args['observations'][0].update(gesture='推窗',seen='没有人推窗',motion=dict(subject='人',safe=True,kind='person',thread='天气'))
        with self.assertRaises(ValueError):self.plan()
    def test_protect_scene(self):
        self.cards['b']['intrusion']=1.
        with self.assertRaisesRegex(ValueError,'第 2 句'):self.plan()
    def test_no_padding(self):
        p=self.plan()
        for s in p['shots']:s.update(take=1,n=55)
        self.assertTrue(w.issues(p))
    def test_demand(self):
        self.req['topic']+='连续换景'
        self.assertTrue(w.issues(self.plan()))
        self.req['topic']='不要连续换景。'+self.req['topic']
        self.assertFalse(w.issues(self.plan()))
    def test_local_requirement(self):
        self.req['topic']='字幕「蓝天。」背景在变。「推开窗。」走过不同背景。「好安静。」'
        p=self.plan()
        p['shots'][0]['motion']=dict(layers=[{},{}],first=5,last=32)
        self.assertIn('[2]',w.issues(p)[0])
    def test_no_effect_no_export(self):
        book.store(self.root/'state.json',dict(status='proof',revision='r',issues254=['未实现换景']))
        with self.assertRaisesRegex(ValueError,'未实现换景'):
            self.call('render',dict(revision='r'),approved=True)
    def test_duplicate(self):
        book.store(self.root/'script254.json',self.args)
        book.store(self.root/'state.json',dict(status='proof',step='script'))
        with patch.object(gate,'fingerprints',return_value=[]),patch.object(gate,'result',return_value='resumed'),patch.object(gate,'launch',side_effect=AssertionError):
            self.assertEqual(self.call('script',self.args),'resumed')
    def test_partial_revision(self):
        book.store(self.root/'script254.json',self.args)
        with patch.object(gate,'launch',return_value='launched'):
            self.call('script',dict(replace=[dict(self.args['observations'][0],feeling='犹豫')]))
        new=gate.checked(self.root/'script254.json')['observations']
        self.assertEqual(new[0]['feeling'],'犹豫')
        self.assertEqual(new[1:],self.args['observations'][1:])
    def test_proof_pipeline(self):
        with patch.object(gate,'launch',return_value='launched'):
            self.assertEqual(self.call('script',self.args),'launched')
        frames=np.random.default_rng(21).integers(35,170,(480,270,3),np.uint8)
        def read(src,s,proxy):
            self.assertTrue(proxy)
            return iter([frames]*s['n'])
        with patch.object(worker,'fingerprints',return_value=[]),patch.object(render,'read',side_effect=read),patch.object(render,'scope',side_effect=lambda x:x),patch.object(mc,'probe',return_value=dict(w=1080,h=1920,stream={})),patch.object(mc,'determine',return_value=dict(route='passthrough')):
            result=worker.work(self.root,'script')
        self.assertTrue(book.valid(self.root/'proof.jpg'))
        self.assertFalse(result['issues254'])
        self.assertFalse((self.root/'vlog.mp4').exists())
        self.assertEqual(result['revision'],book.key(gate.checked(self.root/'plan.json')))
    def test_alternate(self):
        a=self.args['observations'][1]
        a.update(gesture='推窗',pressure=3,motion=dict(subject='手',kind='person',safe=True,thread='风'))
        self.args['observations'].append(dict(a,id='d'))
        def simulate(p,*args):
            p['motion_review']=[];p['visual_review']=[]
            for s in p['shots']:
                report=dict(id=s['id'],method='hold')
                if s['id']=='b':report.update(declined='遮挡')
                if s['id']=='d':s.update(motion=dict(layers=[{},{}]))
                p['visual_review'].append(report)
        with patch('vlog245.direct',side_effect=simulate):
            p=w.direct_plan(self.req,self.cards,self.args,self.root,None)
        self.assertTrue(p['alternate254'][0]['accepted'])
        self.assertEqual(p['shots'][1]['id'],'d')
    def test_caption_retry(self):
        p=self.plan();s=p['shots'][0];n=s['n']
        masks=[np.zeros((480,270),np.uint8) for _ in range(n)]
        for m in masks:m[62:162,25:250]=255
        frames=[np.zeros((480,270,3),np.uint8)]*n
        reason={}
        def tracer(*args):return masks,np.ones(n)*2
        reconsider253.window(frames,s['evidence_frame'],dict(point=[.4,.2],kind='object',safe=True),tracer,s,p,0,reason)
        self.assertEqual(reason['trials253'][0]['strategy'],'caption_band')
        self.assertEqual(p['captions'][0][2],.24)
    def test_scope_locked(self):
        book.store(self.root/'request.json',dict(self.req,study_only=True))
        with self.assertRaisesRegex(ValueError,'仅选题分析'):self.call('script',self.args)

class Intake(unittest.TestCase):
    def test_sparse_accurate(self):
        with patch('intake254.sp.check_output',return_value=bytes(3*20*10)) as fetch:
            self.assertEqual(intake.sample('x',2,8,20,10,'scale=20:10',True).shape,(3,10,20,3))
            self.assertEqual([float(v.args[0][v.args[0].index('-ss')+1]) for v in fetch.call_args_list],[3,5,7])
            self.assertTrue(all('-noaccurate_seek' not in v.args[0] for v in fetch.call_args_list))
    def test_geometry(self):
        self.assertIsNone(intake.framing(1080,1920))
        x,y,w,h=intake.framing(3840,2160)
        self.assertLess(abs(w/h-9/16),.001)
        self.assertLessEqual(abs(x+w/2-1920),2)
        self.assertTrue(intake.filter_for([x,y,w,h]).startswith('crop='))
        with self.assertRaises(ValueError):intake.filter_for([0,0,'1',2])
    def test_proxy(self):
        called=[]
        def read(*a):
            called.append(1);return [np.zeros((6,4,3),np.uint8)]
        replay=intake.Replay(read,72)
        for v in (1,1,2,1):list(replay('A',dict(start=v,n=1,speed=1),True))
        self.assertEqual(len(called),3)
        self.assertEqual(replay.hits,1)
    def test_cache_invalidation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'job';root.mkdir()
            req=dict(provided=['one'],stamps=['first'])
            meta=dict(w=3840,h=2160,duration=10,stream=dict(avg_frame_rate='60/1'))
            with patch.object(mc,'probe',return_value=meta),patch.object(mc,'determine',return_value=dict(route='passthrough')),patch.object(intake,'sample',return_value=np.zeros((3,224,126,3),np.uint8)) as dec:
                for val in ('first','first','changed','changed'):
                    req['stamps'][0]=val
                    intake.frames(root,req,0,lambda *a:[(0,3)],{})
                self.assertEqual(dec.call_count,2)
                for p in root.parent.glob('_observations254/*.npz'):p.write_bytes(b'broken')
                intake.frames(root,req,0,lambda *a:[(0,3)],{})
                self.assertEqual(dec.call_count,3)
