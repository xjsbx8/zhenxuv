"""Generated pixel arrays and fake workers only."""
import json,tempfile,sys,unittest
from pathlib import Path
from unittest.mock import patch
from copy import deepcopy
import numpy as np
import test_m256 as script
import test_vlog237 as clips
import audit27 as qc,bridge27 as bridge,render_book as book,work254,vlog23,host255
import intake254,vlog23_worker as worker,vlog23_motion as dyn

class Suite(unittest.TestCase):
    def setUp(self):
        f=self.f=script.Transfer('test_permute')
        f.setUp()
        self.addCleanup(f.doCleanups)
        self.root=f.root
        self.state={'status':'running','job':f.root.name}
        host255.hint(self.state)
        f.req['engine27']=bridge.VERSION
        book.store(self.root/'request.json',f.req)

    def test_budget(self):
        calls=[]
        def status(a):
            calls.append(a)
            return dict(self.state)
        r=bridge.until_decision(self.state,self.root.parent,status,0)
        self.assertIn('waiting27',r)
        self.assertEqual(calls,[dict(action='vlog',phase='status',job=self.root.name,wait_seconds=0)])

    def test_no_approval(self):
        done=dict(job=self.root.name,status='proof',revision='hash')
        book.store(self.root/'state.json',done)
        host255.hint(done)
        r=bridge.until_decision(self.state,self.root.parent,lambda a:done)
        self.assertTrue(r['next255']['requires_consent'])
        self.assertNotIn('approved',r['next255'])

    def test_unknown_job(self):
        z=dict(self.state,job='../')
        self.assertIs(bridge.until_decision(z,self.root.parent,None),z)

    def test_counter(self):
        bridge.mark(self.root,'observe',100)
        bridge.mark(self.root,'status',101)
        bridge.mark(self.root,'compose',111)
        book.store(self.root/'timing254.json',dict(stages=[
            dict(step='observe',seconds=1,finished=102),
            dict(step='compose',seconds=3,started=112,finished=115)]))
        v=bridge.clock(self.root,dict(status='done'),300)
        self.assertEqual((v['wall_seconds'],v['completed_worker_seconds'],v['outside_worker_seconds']),(15,4,11))
        self.assertEqual((v['status_calls'],v['flow_calls']),(1,3))
        self.assertEqual(v['stages'][1]['before_seconds'],10)
        self.assertIsNone(bridge.clock(self.root,self.state,112)['outside_worker_seconds'])

    def test_wrong_card(self):
        with self.assertRaisesRegex(ValueError,'inverted27'):
            self.f.call(dict(observations=self.f.rows,inverted27=['foreign']))

    def test_unchanged_revision(self):
        f=self.f
        with patch.object(vlog23,'launch',return_value={'status':'running'}):
            f.call(dict(observations=f.rows,inverted27=['c']))
            self.assertEqual(book.read(self.root/'script254.json')['inverted27'],['c'])

    def test_contact_persists(self):
        # A still-visible held object cannot be declared offscreen by cutting to a plate.
        a=np.random.default_rng(2).integers(0,255,(120,80,3),np.uint8)
        mask=np.zeros((120,80),np.uint8)
        mask[25:100,40:]=255
        shot=dict(n=109,take=1,start=0,speed=1)
        other=dict(take=2,start=0,id='b',n=57,trim=57,speed=1)
        report={'trim':57}
        self.assertIsNone(qc.guard_tail(shot,98,[mask]*109,[a]*109,0,other,report))
        self.assertEqual(report['exit27']['cut'],52)
        self.assertFalse(report['exit27']['verified'])
        self.assertNotIn('trim',report)
        self.assertIsNone(qc.guard_tail(shot,98,[mask]*109,[a]*101,0,other,{}))
        same=dict(other,take=1,start=109/30)
        self.assertIs(qc.guard_tail(shot,98,[],[],0,same,{}),same)

    def test_boundary(self):
        a=np.zeros((55,80,3),np.uint8)
        mask=np.zeros((55,80),np.uint8)
        mask[10:24,20:40]=255
        b=255-a
        b[mask>0]=0
        self.assertFalse(qc.boundary(a,b,mask,mask)[2])
        self.assertTrue(qc.boundary(a,255-a,mask,mask)[2])
        self.assertTrue(qc.boundary(a,b,mask,np.roll(mask,25,axis=0))[2])

    def test_retime(self):
        a=np.zeros((55,80,3),np.uint8)
        frames=[a]*10+[255-a]*10
        mask=np.ones((55,80),np.uint8)*255
        reason={}
        new=qc.retime([0,10,20],(frames,0),[mask]*20,reason)
        self.assertEqual(new,[0,9,20])
        self.assertTrue(reason['trials253'][0]['accepted'])
        self.assertEqual(qc.retime([5,10,15],(frames,0),[mask]*20,{}),[])

    def test_orientation(self):
        rng=np.random.default_rng(18)
        a=rng.integers(0,255,(3,224,126,3),np.uint8)
        b=np.ascontiguousarray(a[:,::-1,::-1])
        cards={k:{'take':i} for i,k in enumerate('abc')}
        q=qc.orientation({'a':a,'b':b,'c':b},cards)
        self.assertEqual([r['id'] for r in q],['a'])
        cards['c']['take']=1
        self.assertFalse(qc.orientation({'a':a,'b':b,'c':b},cards))
        p={'shots':[dict(id='a')]}
        qc.prepare(p,[],q)
        self.assertTrue(p['audit27']['issues'])
        qc.prepare(p,['a'],q)
        self.assertFalse(p['audit27']['issues'])
        self.assertEqual(p['audit27']['repairs'][0]['action'],'rotate180')

    def test_replay(self):
        a=np.arange(12,dtype=np.uint8).reshape(2,2,3)
        reader=intake254.Replay(qc.oriented(lambda *x:[a],['a']))
        shot=dict(id='a',start=0,speed=1,n=1)
        for proxy in [True,False]:
            np.testing.assert_array_equal(next(iter(reader('x',shot,proxy))),a[::-1,::-1])
            np.testing.assert_array_equal(next(iter(reader('x',dict(shot,id='b'),proxy))),a)

    def test_scan_block(self):
        mask=np.zeros((480,270),np.uint8);mask[50:150,30:130]=255
        alpha=dyn.save_masks(self.root,[mask]*12)
        m=dict(first=0,last=12,alpha=alpha,layers=[dict(offset=0),dict(offset=6)])
        report=dict(issues=[],cuts=[])
        a=np.zeros((480,270,3),np.uint8)
        qc.scan(dict(id='x',at=11,motion=m),[a]*6+[255-a]*6,self.root,report)
        self.assertTrue(report['issues'])
        self.assertEqual(report['cuts'][0]['frame'],17)
        plan=self.f.plan()
        plan['audit27']=report
        self.assertIn(report['issues'][0],work254.issues(plan))

    def test_alternates(self):
        f=self.f
        for key in ['d','g']:
            row=dict(deepcopy(f.rows[0]),id=key)
            if key=='d':f.rows[3]=row
            else:f.rows.append(row)
        brief=work254.compile_script(f.req,f.cards,dict(observations=f.rows))
        plan=work254.timeline(f.req,f.cards,brief)
        def evaluate(p):
            s=p['shots'][0]
            p['visual_review']=[dict(id=s['id'],declined='missing')]
            if s['id']=='g':s['motion']=dict(first=4,last=32,layers=[{},{}])
        evaluate(plan)
        out=qc.alternates(plan,f.req,f.cards,brief,evaluate,lambda p:{1} if not p['shots'][0].get('motion') else set())
        self.assertEqual(out['shots'][0]['id'],'g')
        self.assertEqual([r['accepted'] for r in out['alternate254']],[False,True])
        self.assertEqual([r[-1] for r in out['captions']],[r[-1] for r in plan['captions']])

    def test_real_tracking_to_proof(self):
        f=clips.Transfer('test_native_tracking')
        f.setUp()
        self.addCleanup(f.doCleanups)
        f.plan.update(engine27=bridge.VERSION)
        self.assertEqual(f.decide(None)[0]['status'],'dynamic')
        qc.prepare(f.plan,[],[])
        a=list(f.reader('A',f.shot,True))
        dyn.apply(a,f.shot,f.plan['provided'],f.root,f.reader,True)
        qc.scan(f.shot,a,f.root,f.plan['audit27'])
        self.assertTrue(f.plan['audit27']['cuts'])
        self.assertFalse(f.plan['audit27']['issues'])

    def test_flat_and_consent(self):
        f=self.f
        data=deepcopy(f.rows)
        for row in data:
            row.update(row.pop('motion',dict(kind='record')))
            row.pop('pressure',None)
        args=bridge.facts(f.req,dict(observations=data))
        self.assertEqual(args['observations'][0]['pressure'],3)
        self.assertFalse(script.plan256.screen(f.req,f.cards,args))
        data[0]['safe']='true'
        self.assertTrue(script.plan256.screen(f.req,f.cards,bridge.facts(f.req,dict(observations=data))))
        data[0].pop('safe')
        self.assertNotIn('motion',bridge.facts(f.req,dict(observations=data))['observations'][0])

    def test_worker_with_synthetic_board(self):
        import vlog23_render as r
        f=self.f
        f.req['topic']=f.req['topic'].replace('连续换景','不要连续换景')
        book.store(self.root/'request.json',f.req)
        rows=deepcopy(f.rows[:3])
        for row in rows:
            row.pop('motion',None)
            row['pressure']=0
        rows[0].pop('gesture')
        book.store(self.root/'script254.json',dict(observations=rows,inverted27=['c']))
        board=self.root/'board0.jpg'
        board.write_bytes(b'fixture')
        book.seal(board)
        def read(src,s,proxy):
            self.assertTrue(proxy)
            im=np.full((480,270,3),50+30*s['take'],np.uint8)
            im[:60]=240
            return [im]*s['n']
        with patch.object(worker,'fingerprints',return_value=[]),patch.object(r,'scope',side_effect=lambda x:x),              patch.object(r.mc,'probe',return_value={'w':1080,'h':1920,'stream':{}}),              patch.object(r.mc,'determine',return_value={'route':'passthrough'}),patch.object(r,'read',side_effect=read):
            proof=worker.work(self.root,'script')
        self.assertEqual(proof['status'],'proof')
        self.assertEqual(proof['audit27']['repairs'][0]['id'],'c')
        self.assertEqual(proof['revision'],book.key(vlog23.checked(self.root/'plan.json')))
        self.assertTrue(book.valid(self.root/'proof.jpg'))
        self.assertFalse((self.root/'vlog.mp4').exists())

    def test_compact_preserves_warnings(self):
        full=dict(status='proof',engine27=bridge.VERSION,issues254=['review'],revision='r',
                  review_files=[str(self.root/'p.jpg')],next255={'decision':'revise'},
                  visual_review=[dict(id='a',method='hold',declined='unsafe',notes='x'*3000)])
        out=bridge.compact_result(full)
        self.assertEqual(out['decisions27'][0]['declined'],'unsafe')
        for k in ('revision','issues254','next255'):self.assertEqual(out[k],full[k])
        self.assertEqual(book.read(Path(out['evidence27']))['visual_review'],full['visual_review'])
        self.assertIs(bridge.compact_result(full),full)

    def test_status_poll_only_once(self):
        fake=[{'status':'running'}]*7+[{'status':'observed'}]
        count=[]
        with patch.object(Path,'read_text',side_effect=[json.dumps(x) for x in fake]),patch.object(bridge.time,'sleep'):
            result=bridge.until_decision(self.state,self.root.parent,lambda a:count.append(a) or fake[-1])
        self.assertEqual(len(count),1)
        self.assertEqual(result['status'],'observed')
