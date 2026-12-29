"""Synthetic pixels and in-memory beat decisions only. No source files or video encoding."""
import sys,tempfile,unittest,json
from pathlib import Path
from unittest.mock import patch
import cv2 as cv
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'runtime'))
import vlog245 as director,vlog245_paint as paint,vlog23_render as render
import vlog23,render_book as book
cv.setNumThreads(2)

def sample(i):
    im=np.random.default_rng(234).integers(40,150,(480,270,3),np.uint8)
    x=135+2*(i-30)
    m=np.zeros((480,270),np.uint8)
    cv.circle(m,(x,240),31,255,-1)
    im[m>0]=(205,220,210)
    return im,m

def track(frames,peak,spec):
    return [sample(i-peak+30)[1] for i in range(len(frames))],np.full(len(frames),2.)

class Decisions(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.root=Path(tmp.name)
        self.s=dict(id='a',role='pivot',at=0,n=61,take=0,speed=1,start=0,evidence_frame=30,
                    beat=dict(pressure=3,detail='球滚过桌面',gesture='滚过',feeling='不安'),why='盯住球的去向')
        self.view=dict(purpose='notice',cue='球滚过',why='球的去向',safe=True,point=[.5,.5])
        self.notes=[dict(id='a',role='pivot',beat=self.s['beat'],meaning=self.s['why'],visual=self.view)]
        self.cards={'a':dict(quality=.8,signature=[128]*6,fps=60)}
        self.plan=dict(arc='reflect',shots=[self.s],captions=[],provided=['a','b'],bpm=78)
        self.angle={}
        self.reader=lambda name,s,proxy:(sample(i)[0] for i in range(s['n']))
    def decide(self):
        director.direct(self.plan,self.cards,dict(observations=self.notes),self.root,self.reader,self.angle,track)
        book.key(self.plan)
        return self.plan['visual_review'][0]['method']
    def mask(self):
        self.notes[0]['motion']=dict(kind='person',subject='球',point=[.5,.5],safe=True,thread='夜色')
    def test_local(self):
        self.assertEqual(self.decide(),'push')
        original=sample(30)[0]
        stack=[original]*61
        paint.apply(stack,self.s,self.root,{})
        self.assertTrue(np.array_equal(stack[0],original))
        self.assertFalse(np.array_equal(stack[-1],original))
        self.assertTrue(np.array_equal(stack[-1],stack[-2]))
    def test_no_motion(self):
        self.reader=lambda *args:[sample(30)[0]]*61
        self.assertEqual(self.decide(),'hold')
    def test_wrong_place(self):
        self.view.update(point=[.16,.16])
        self.assertEqual(self.decide(),'hold')
    def test_pan(self):
        im=sample(30)[0]
        self.reader=lambda *args:[np.roll(im,i,axis=1) for i in range(61)]
        self.assertEqual(self.decide(),'hold')
    def test_subject(self):
        self.mask()
        self.assertEqual(self.decide(),'isolate')
        stack=[sample(i)[0] for i in range(61)]
        before=stack[30]
        paint.apply(stack,self.s,self.root,{})
        self.assertTrue(np.array_equal(before[240,135],stack[30][240,135]))
        self.assertFalse(np.array_equal(before[:100],stack[30][:100]))
        next(self.root.glob('*.npz')).write_bytes(b'changed')
        with self.assertRaises(ValueError):paint.apply(stack,self.s,self.root,{})
    def test_never_override_hold(self):
        self.mask();self.view.pop('point');self.view.update(purpose='hold')
        self.reader=lambda *args:self.fail()
        self.assertEqual(self.decide(),'hold')
    def test_optout(self):
        self.view['safe']=False
        self.reader=lambda *args:self.fail()
        self.assertEqual(self.decide(),'hold')
    def test_wrong_meaning(self):
        self.view['why']='测试假设'
        with self.assertRaises(ValueError):self.decide()
    def test_reject_foreign(self):
        self.view['file']='external.jpg'
        with self.assertRaises(ValueError):self.decide()
    def test_rest(self):
        self.s.update(role='rest')
        self.assertEqual(self.decide(),'hold')
    def test_protect_caption(self):
        self.plan['captions']=[[3,54,.5,60,['一段话']]]
        self.assertEqual(self.decide(),'hold')
    def accent(self):
        self.view.pop('point')
        self.s.update(role='hook')
        self.plan['captions']=[[3,54,.24,60,['下班也要候补？']]]
        self.angle=dict(voice=dict(selected=dict(twist='候补')))
    def test_tint(self):
        self.accent()
        self.assertEqual(self.decide(),'accent')
        labels=list(map(render.label,self.plan['captions']))
        table=paint.accent_table(self.plan,render.ROOT/'fonts/NotoSerifSC-VF.ttf')
        img=np.zeros((1920,1080,3),np.uint8)
        for i,same in [(6,True),(40,False)]:
            a=render.stamp(img.copy(),labels,i)
            b=render.stamp(img.copy(),labels,i,table)
            self.assertEqual(np.array_equal(a,b),same)
            self.assertTrue(np.array_equal(a[:,:540],b[:,:540]))
    def test_across_lines(self):
        self.accent()
        self.plan['captions'][0][-1]=['下班也要候','补？']
        self.assertEqual(self.decide(),'hold')
    def test_no_adjacent(self):
        self.accent()
        self.plan['shots'].append(dict(self.s,id='b',at=61,motion={'kind':'object'}))
        self.notes.append(dict(id='b'))
        self.cards['b']=self.cards['a']
        self.assertEqual(self.decide(),'hold')
    def album(self):
        self.view.pop('point');self.view.update(purpose='relate')
        self.s.update(n=99,evidence_frame=69,role='close',at=100,motif='桌面')
        old=dict(self.s,id='b',role='hook',at=0,take=1,beat=dict(self.s['beat'],feeling='兴奋',pressure=1),why='球的去向改变')
        self.plan['shots'].insert(0,old)
        self.cards['b']=dict(quality=.8,signature=[38]*6,fps=60)
        self.notes.append(dict(id='b',role='hook',beat=old['beat'],meaning=old['why'],visual=dict(self.view)))
        self.notes[0]['role']='close'
        self.reader=lambda name,*args:[np.repeat(np.linspace(20 if name=='a' else 95,140 if name=='a' else 240,480,dtype=np.uint8)[:,None,None],270,1).repeat(3,2)]*99
        self.decide()
        return self.plan['visual_review'][-1]['method']
    def test_space(self):
        self.assertEqual(self.album(),'space')
        gallery=paint.collect(self.plan)
        stack=self.reader('a')
        with self.assertRaises(ValueError):paint.apply(stack,self.s,self.root,gallery)
        paint.apply(self.reader('b'),self.plan['shots'][0],self.root,gallery)
        orig=stack[0]
        paint.apply(stack,self.s,self.root,gallery)
        self.assertTrue(np.array_equal(stack[0],stack[-1]))
        self.assertFalse(np.array_equal(stack[18],orig))
        self.assertEqual(stack[18].shape,orig.shape)
    def test_space_text(self):
        self.plan['captions']=[[104,180,.24,60,['抬头']]]
        self.assertEqual(self.album(),'hold')
    def test_gate(self):
        book.store(self.root/'state.json',dict(status='proof',images=['visual.jpg']))
        p=self.root/'visual.jpg'
        p.write_bytes(b'mock');book.seal(p)
        with patch('tutorial.message',side_effect=lambda state,pictures:pictures):
            self.assertEqual(vlog23.result(self.root),[b'mock'])
        p.write_bytes(b'changed')
        with self.assertRaises(ValueError):vlog23.result(self.root)


    def test_priority(self):
        self.accent()
        self.s['beat']['pressure']=3
        self.angle['voice']['first']='球滚过'
        self.plan['shots'].append(dict(self.s,id='b',role='build',at=61,beat=dict(self.s['beat'],pressure=2)))
        self.notes.append(dict(self.notes[0],id='b',role='build',visual=dict(self.view,purpose='relate'),
                               motion=dict(kind='object',subject='球',point=[.5,.5],safe=True,thread='变化')))
        self.cards['b']=self.cards['a']
        with patch('vlog23_motion.plan_changes',side_effect=AssertionError):
            self.assertEqual(self.decide(),'accent')
        self.assertEqual(self.plan['visual_review'][1]['method'],'hold')
    def test_exchange(self):
        from test_vlog237 import Transfer,stub
        f=Transfer('test_native_tracking')
        f.setUp();self.addCleanup(f.doCleanups)
        f.notes[0].update(role='pivot',meaning='球滚过各处',visual=dict(purpose='relate',cue='向右滚动',why='各处',safe=True))
        director.direct(f.plan,f.cards,dict(observations=f.notes),f.root,f.reader,{},stub)
        self.assertEqual(f.plan['visual_review'][0]['method'],'exchange')
        self.assertIn('motion',f.shot)
        self.assertNotIn('visual',f.shot)
    def test_review_sheet(self):
        self.accent();self.decide()
        self.plan.update(frames=61)
        with patch.object(render,'scope',return_value=['a']),patch.object(render,'read',self.reader),patch.object(render.mc,'probe',return_value=dict(w=1080,h=1920,stream={})),patch.object(render.mc,'determine',return_value=dict(route='passthrough')),patch.object(render.journey,'soundtrack',side_effect=AssertionError):
            render.run(self.plan,self.root,True)
        arr=cv.imdecode(np.frombuffer((self.root/'visual.jpg').read_bytes(),np.uint8),1)
        self.assertEqual(arr.shape,(352,990,3))
    def test_missing_review(self):
        import vlog23_worker as worker
        self.accent();self.decide()
        book.store(self.root/'request.json',dict(provided=['a','b'],stamps=[]))
        book.store(self.root/'plan.json',self.plan)
        (self.root/'proof.jpg').write_bytes(b'mock');book.seal(self.root/'proof.jpg')
        with patch.object(worker,'fingerprints',return_value=[]),patch.object(render,'run',side_effect=AssertionError):
            with self.assertRaisesRegex(ValueError,'视觉编排'):worker.work(self.root,'render')
    def test_dependent_mask(self):
        self.mask()
        with patch('steady223.plan',return_value=dict(mode='steady',reason='measured_jitter',zoom=1.01,shifts=[[0.,0.]]*61)):
            self.assertEqual(self.decide(),'isolate')
        frames=[sample(i)[0] for i in range(61)]
        with patch('steady223.warp',side_effect=lambda im,*args:im) as warp:
            paint.apply(frames,self.s,self.root,{})
            self.assertEqual(warp.call_count,61)

    def test_topic_to_direction(self):
        from test_vlog244 import Opening
        o=Opening('test_selected')
        o.setUp()
        b=o.brief()
        b['arc']=o.req['dialogue']['angle']['arc']
        for i,n in enumerate(b['observations']):
            n.update(beat=dict(detail=n['seen'],pressure=3 if not i else 1,feeling='情绪'+str(i),sample='middle'))
            n['visual']=dict(purpose='hold' if i else 'notice',cue=n['seen'],why=n['meaning'],safe=True)
        plan=o.compose(b)
        director.direct(plan,o.cards,b,self.root,lambda *a:self.fail(),o.req['dialogue']['angle'])
        self.assertEqual(plan['shots'][0]['visual']['word'],'电脑')
        self.assertEqual([d['method'] for d in plan['visual_review']],['accent','hold','hold'])
        self.assertFalse(plan['sfx'])
