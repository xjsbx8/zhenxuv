"""Synthetic cards and mocked workers only. No user files or external models."""
from pathlib import Path
import sys,json,tempfile,os,unittest,random,copy
from types import SimpleNamespace
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'runtime'))
import host255,plan256,work254 as w,vlog23 as gate,render_book as book,flash,flow16,tutorial,kimi_flash

class Transfer(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.env=SimpleNamespace(PROJECTS=Path(temp.name),flash=flash,tools={},TOOL_GROUPS={})
        self.root=self.env.PROJECTS/'Vlog23'/('a'*32)
        self.root.mkdir(parents=True)
        self.req=dict(contract256=True,topic='约6秒，字幕「总想出去走走。」举杯连续换景。「却只走到门口。」「天亮了。」',provided=list('ABCDEFG'),stamps=[],skill=None)
        self.cards={k:dict(take=i,crop=None,quality=.8,signature=[35*i]*6,start=0,end=5.6,energy=.5,fps=30,cy=.24)
                    for i,k in enumerate('abcdefg')}
        self.cards['d']['quality']=.98
        self.rows=[dict(id=k,slot=i+1,seen='窗前举杯',meaning='放下牵挂',feeling='松一口气',pressure=0 if i==2 else 1)
                   for i,k in enumerate('abc')]
        self.rows.append(dict(self.rows[0],id='d'))
        self.rows[0].update(gesture='举杯',pressure=3,motion=dict(kind='held',subject='杯',thread='早晨',safe=True))
        for key,scene in [('e','车站'),('f','路口')]:
            self.rows.append(dict(id=key,slot=0,seen=scene,meaning='想到远方',feeling='期待',
                    motion=dict(kind='scene',subject=scene,thread='早晨',safe=True)))
        for name,data in [('request',self.req),('index',dict(cards=self.cards)),('state',dict(status='observed'))]:
            book.store(self.root/(name+'.json'),data)
    def plan(self):
        return w.timeline(self.req,self.cards,w.compile_script(self.req,self.cards,dict(observations=self.rows)))
    def call(self,args):
        return gate.command(self.env,dict(action='vlog',phase='script',job=self.root.name,args_json=json.dumps(args)))
    def test_permute(self):
        p=self.plan()
        self.assertEqual(p['shots'][0]['id'],'a')
        self.assertEqual(p['frames'],180)
        self.assertEqual(p['required256'],[1])
        self.assertEqual([''.join(c[-1]) for c in p['captions']],w.quotes(self.req['topic']))
        for seed in range(30):
            random.Random(seed).shuffle(self.rows)
            self.assertEqual(self.plan(),p)
    def test_no_overlap(self):
        for i,k in enumerate('abc'):
            self.cards[k].update(take=0,start=i*1.9,end=i*1.9+2.1)
        p=self.plan()
        for s,t in zip(p['shots'],p['shots'][1:]):
            self.assertLessEqual(s['start']+s['n']/30,t['start']+.00001)
    def test_no_stretch(self):
        self.req['topic']=self.req['topic'].replace('约6秒','6秒以内')
        self.assertLess(self.plan()['frames'],180)
        self.req['topic']=self.req['topic'].replace('6秒以内','约30秒')
        self.assertLessEqual(self.plan()['frames'],sum(plan256.need(x) for x in w.quotes(self.req['topic']))+72)
    def test_unusable(self):
        self.cards['e'].update(fps=24)
        self.cards['c']['intrusion']=1
        inv=plan256.inventory(self.req['topic'],self.cards)
        self.assertEqual(inv['excluded'],['c'])
        self.assertEqual(inv['below_30fps'],['e'])
        self.assertFalse(plan256.inventory(self.req['topic'],dict(a=self.cards['a']))['ready'])
        with self.assertRaises(ValueError):self.plan()
    def test_bad_plates(self):
        for field,value in [('fps',24),('signature',self.cards['e']['signature']),('intrusion',.5)]:
            c=self.cards['f'];before=c.copy();c[field]=value
            with self.assertRaisesRegex(ValueError,'连续换景'):self.plan()
            self.cards['f']=before
    def test_blank(self):
        self.rows[0]['pressure']=0
        with self.assertRaises(ValueError):self.plan()
        self.req['topic']=self.req['topic'].replace('连续换景','不要连续换景')
        self.assertFalse(self.plan()['required256'])
    def test_patch(self):
        bad=copy.deepcopy(self.rows)
        bad[0]['gesture']='奔跑'
        bad[2]['seen']='长'*46
        with patch.object(gate,'launch',return_value='ok') as run:
            r=self.call(dict(observations=bad))
            self.assertEqual(r['status'],'revise')
            self.assertEqual([e.get('id') for e in r['errors256'][:2]],['a','c'])
            self.assertFalse(run.called)
            self.assertNotIn('a',r['retained'])
            with self.assertRaises(ValueError):self.call(dict(fix256='wrong',changes=self.rows[:1]))
            with self.assertRaises(ValueError):
                gate.command(self.env,dict(action='vlog',phase='render',job=self.root.name,approved=True,args_json='{}'))
            fix=dict(fix256=r['draft256'],changes=[self.rows[0],self.rows[2]])
            self.assertEqual(self.call(fix),'ok')
            self.assertEqual(len(gate.checked(self.root/'script254.json')['observations']),6)
            run.assert_called_once()
    def test_replay_no_render(self):
        args=dict(observations=self.rows)
        book.store(self.root/'script254.json',args)
        book.store(self.root/'state.json',dict(job=self.root.name,status='proof',step='script',revision='x'))
        self.rows.reverse()
        with patch.object(gate,'fingerprints',return_value=[]),patch.object(gate,'launch',side_effect=AssertionError):
            info=json.loads(self.call(args)['content'][0]['text'])
            self.assertEqual(info['next255']['phase'],'render')
            self.assertNotIn('approved',info['next255'])
    def test_clip_limits(self):
        plan256.check_lines(self.req['topic'])
        with self.assertRaises(ValueError):plan256.check_lines('字幕「'+('长'*27)+'」「二」「三」')
        with self.assertRaises(ValueError):plan256.check_lines('6秒以内字幕'+'「短句」'*8)
    def test_no_unsafe(self):
        self.rows[0]['motion']['safe']=False
        with self.assertRaises(ValueError):self.plan()
    def test_foreign(self):
        bad=self.call(dict(observations=self.rows+[dict(self.rows[0],id='unknown',file='extra')]))
        self.assertEqual(bad['status'],'revise')
        self.assertNotIn('extra',str(gate.checked(self.root/'pending256.json')))
    def test_quoted_copy_is_not_direction(self):
        topic='字幕「在不同背景里。」「只有10秒。」「会有多久？」'
        self.assertIsNone(w.seconds(topic))
        self.assertFalse(w.exchange_requested(topic))
        self.assertFalse(w.exchange_requested(topic+'条件允许时连续换景'))
        self.assertTrue(w.exchange_requested(topic+'连续换景'))
    def test_optout(self):
        self.req['topic']=self.req['topic'].replace('连续换景','禁止连续换景')
        brief=w.compile_script(self.req,self.cards,dict(observations=self.rows))
        self.assertFalse(any('motion' in n for n in brief['observations']))
    def test_numeric_strings(self):
        self.rows[0].update(slot='1',pressure='3')
        normalized=plan256.normalize(dict(observations=self.rows))
        self.assertEqual(normalized['observations'][0]['pressure'],3)
        self.assertEqual(normalized['observations'][0]['slot'],1)
        self.rows[0]['motion']['safe']='true'
        self.assertTrue(plan256.screen(self.req,self.cards,plan256.normalize(dict(observations=self.rows))))
    def test_compact(self):
        cap=flow16.command(self.env,dict(action='capabilities',scene='vlog'))
        self.assertEqual(cap['version'],'M25.8')
        self.assertIn('script',cap['vlog23']['phases'])
        self.assertNotIn('actions',cap)
    def test_auto_wait(self):
        def launch(env,args):
            self.assertNotIn('wait_seconds',args)
            return tutorial.message(dict(job=self.root.name,status='running'))
        for profile in ('doubao-flash','minimax-m4','kimi-flash','flash'):
            with patch.dict(os.environ,FRAME_TOOL_PROFILE=profile):
                res=host255.dispatch(self.env,{},launch,book.read,gate.result)
                self.assertEqual(json.loads(res['content'][0]['text'])['status'],'observed')
                res=host255.dispatch(self.env,dict(wait_seconds=0),launch,book.read,gate.result)
                self.assertEqual(json.loads(res['content'][0]['text'])['status'],'running')
    def test_hint(self):
        for action in ('create','vlog'):
            info=dict(job=self.root.name,status='running')
            host255.hint(info,action)
            self.assertEqual(info['next255']['job'],self.root.name)
            self.assertEqual(info['next255'].get('phase'),'status' if action=='vlog' else None)
        info=dict(job=self.root.name,status='proof',issues254=['失败'],step='script')
        host255.hint(info)
        self.assertEqual(info['next255']['decision'],'revise')
        info=dict(job=self.root.name,status='m18_preview_ready',aesthetic_audit={'passed':False})
        host255.hint(info,'create')
        self.assertNotIn('phase',info['next255'])
