import sys,json,tempfile,unittest,copy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'runtime'))
import vlog23 as gate,vlog23_plan as director,render_book as book,flash

class Permission(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.folder=self.root/'scope'
        self.folder.mkdir()
        self.src=self.root/'in.mp4'
        self.src.touch()
        self.req=dict(provided=[str(self.src)])
        self.env=SimpleNamespace(PROJECTS=self.root,flash=flash)
    def ask(self):
        a=gate.confirm(self.root,self.req,'ask',dict(directory=str(self.folder),need='找到另一侧的场地'),now=10)
        return dict(ticket=a['ticket'])
    def test_no_implicit_lookup(self):
        with patch.object(Path,'iterdir',side_effect=AssertionError):
            self.assertEqual(gate.sources([str(self.src)]),self.req['provided'])
            self.ask()
    def test_user_files_only(self):
        for src in ([],[str(self.root)],['relative.mp4'],[str(self.src)]*2):
            with self.assertRaises(ValueError):gate.sources(src)
    def test_refuse(self):
        with patch.object(Path,'iterdir',side_effect=AssertionError):
            for reply in ('','上次同意','同意吗','不可以','同意导出','可以，别查了','如果同意','true'):
                ticket=self.ask()
                with self.assertRaises(ValueError):gate.confirm(self.root,self.req,'expand',ticket,reply,11)
                with self.assertRaises(ValueError):gate.confirm(self.root,self.req,'expand',ticket,'同意',12)
    def test_route(self):
        import flow16
        route=flow16.command(self.env,dict(action='route',scene='vlog'))
        self.assertFalse(route['executed'])
        self.assertEqual(route['workflow21']['scope'],'explicit_files_only')
        with self.assertRaisesRegex(ValueError,'Skill'):
            flow16.command(self.env,dict(action='create',scene='vlog',user_request='出门的一天'))
    def test_insufficient_can_ask_without_reading(self):
        root=self.root/'Vlog23'/('a'*32);root.mkdir(parents=True)
        book.store(root/'request.json',self.req)
        book.store(root/'state.json',dict(status='insufficient'))
        with patch.object(Path,'iterdir',side_effect=AssertionError):
            x=gate.command(self.env,dict(action='vlog',job=root.name,phase='ask',
                args_json=json.dumps(dict(directory=str(self.folder),need='缺少远景'))))
            self.assertEqual(x['status'],'needs_confirmation')
    def test_expired_scope(self):
        with patch.object(Path,'iterdir',side_effect=AssertionError):
            t=self.ask()
            with self.assertRaises(ValueError):gate.confirm(self.root,self.req,'expand',t,'同意',9999)
            with self.assertRaises(ValueError):gate.confirm(self.root,self.req,'expand',dict(t,directory='elsewhere'),'同意',12)
            gate.confirm(self.root,self.req,'cancel',t,now=12)
            with self.assertRaises(ValueError):gate.confirm(self.root,self.req,'expand',t,'同意',14)
    def test_grant(self):
        (self.folder/'ok.mov').touch()
        (self.folder/'a').mkdir()
        (self.folder/'a'/'other.mp4').touch()
        (self.folder/'no.txt').touch()
        t=self.ask()
        v=gate.confirm(self.root,self.req,'expand',t,'同意',11)
        self.assertEqual(v['provided'],[str(self.src),str(self.folder/'ok.mov')])
        with self.assertRaises(ValueError):gate.confirm(self.root,self.req,'expand',t,'同意',12)
    def test_requires_skill_before_any_media(self):
        with patch.object(gate,'sources',side_effect=AssertionError):
            with self.assertRaisesRegex(ValueError,'Skill'):
                gate.command(self.env,dict(action='vlog',user_request='旅行的一天',speakers=['outside.mp4']))
    def test_no_additional_inputs(self):
        for phase in ('compose','ask','status','expand','render'):
            with self.assertRaises(ValueError):
                gate.command(self.env,dict(action='vlog',phase=phase,speakers=['outside.mp4']))
    def test_frozen(self):
        record=self.root/'test.json';book.store(record,dict(allowed=True))
        record.write_text('{}')
        with self.assertRaises(ValueError):gate.checked(record)
    def test_reapproval(self):
        root=self.root/'Vlog23'/('a'*32);root.mkdir(parents=True)
        book.store(root/'request.json',dict(skill='s'))
        book.store(root/'state.json',dict(status='proof',revision='latest'))
        with patch.object(gate.skill,'load',return_value=({},'s',{})),patch.object(gate,'launch',side_effect=AssertionError):
            for approved,revision in ((False,'latest'),(True,'earlier')):
                with self.assertRaises(ValueError):gate.command(self.env,dict(action='vlog',phase='render',
                    job=root.name,approved=approved,skill_path='a',args_json=json.dumps(dict(revision=revision))))

class Montage(unittest.TestCase):
    def setUp(self):
        self.cards={str(i):dict(take=i,start=1,end=6.5,fps=60,energy=e,quality=.8,signature=[i*28],cy=.72)
           for i,e in enumerate([.2,.48,.8,.08,.15,.78])}
        self.req=dict(topic='最后一班车',provided=['x']*6,excerpts=[dict(id='s')])
        self.b=dict(topic=self.req['topic'],tension='想走又想留',turn='车开了',ending='想念',cite='s',arc='reflect',
          observations=[dict(id=str(i),seen='车窗'+str(i),meaning='这一刻'+str(i),motif='车窗',role=r,line='' if r=='rest' else '心里想起了'+str(i)) for i,r in enumerate(['hook','build','pivot','rest','close','close'])])
    def plan(self):return director.compose(self.req,self.cards,self.b)
    def test_emotion(self):
        quiet=self.plan();self.b['arc']='release';up=self.plan()
        self.assertNotEqual(quiet['shots'][-1]['take'],up['shots'][-1]['take'])
        self.assertNotEqual(quiet['frames'],up['frames'])
        self.assertTrue(quiet['callback'])
    def test_unordered(self):
        a=self.plan();self.b['observations'].reverse();self.assertEqual(self.plan(),a)
    def test_silence(self):
        p=self.plan();self.assertFalse(p['sfx'])
        for s in p['shots']:
            if s['role']=='rest':self.assertFalse(any(a<s['at']+s['n'] and b>s['at'] for a,b,*_ in p['captions']))
            if s['role']=='pivot':self.assertGreaterEqual(s['at']+s['n']-next(b for a,b,*_ in p['captions'] if a==s['at']+3),20)
    def test_duplicate_message(self):
        self.b['observations'][1]['meaning']=self.b['observations'][0]['meaning']
        self.assertNotIn('build',[s['role'] for s in self.plan()['shots']])
    def test_optional_weak(self):
        self.cards['1']['fit']=-1
        self.assertNotIn('build',[s['role'] for s in self.plan()['shots']])
    def test_callback(self):
        a=self.b['observations']
        self.cards['5']['energy']=self.cards['4']['energy']
        a[4]['motif']='另一个地方'
        self.assertEqual(self.plan()['shots'][-1]['id'],'5')
        a[4]['motif'],a[5]['motif']=a[5]['motif'],a[4]['motif']
        self.assertEqual(self.plan()['shots'][-1]['id'],'4')
    def test_no_reuse(self):
        self.cards['2']['take']=0
        with self.assertRaises(ValueError):self.plan()
    def test_no_unseen_claims(self):
        for field,value in [('id','outside'),('start',44),('sfx',True),('line','那年30岁'),('file','a.mp4')]:
            with self.subTest(field=field):
                with patch.dict(self.b['observations'][0],{field:value}):
                    with self.assertRaises(ValueError):self.plan()
    def test_mismatch(self):
        for fld in ('cite','topic','arc'):
            with patch.dict(self.b,{fld:'unknown'}):
                with self.assertRaises(ValueError):self.plan()
    def test_no_pivot(self):
        self.b['observations'].pop(2)
        with self.assertRaises(ValueError):self.plan()
    def test_no_motion_match(self):
        for v in self.cards.values():v['signature']=[1]
        with self.assertRaises(ValueError):self.plan()
    def test_readability(self):
        self.cards['2']['end']=2
        self.b['observations'][2]['line']='没有足够的画面展示这么长的文字'
        with self.assertRaises(ValueError):self.plan()
    def test_wrap(self):
        self.assertEqual(director.wrap('晚风温柔地吹过，我却开始有些舍不得。'),['晚风温柔地吹过，','我却开始有些舍不得。'])
