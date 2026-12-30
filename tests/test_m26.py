"""Offline only. No user media, encoding, network, or external model calls."""
import json,sys,unittest,tempfile
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'runtime')]
import intent26 as I,direct26 as D,host255,vlog23_plan,vlog245,flow16,vlog23
import test_vlog237 as fixtures
import agent, zhenxuv_cli

def policy(t):return I.understand(dict(user_request=t))
def route(t,**fields):
    a=dict(action='route',speakers=['x.mp4'],user_request=t)
    a.update(fields)
    return flow16.command(agent.ENV,a)

class Intent(unittest.TestCase):
    def test_user(self):
        p=route('帮我剪一条二十秒的旅行短片，开头要抓人，后半段慢下来，整体高级一点')
        self.assertFalse(p['executed'])
        self.assertEqual(p['workflow21']['action'],'vlog')
        self.assertEqual([p['intent26'][k] for k in ('opening','ending','seconds','restrained')],['impact','breathe',20,True])
    def test_separate_clauses(self):
        for t in ('开头抓人，后面慢下来','开头抓人后面慢点','开头有冲击力，结尾慢慢收住'):
            p=policy(t)
            self.assertEqual((p['opening'],p['ending']),('impact','breathe'))
        self.assertEqual(policy('开头留白，后面再快切')['opening'],'gentle')
        self.assertEqual(policy('开头留白，后面再快切')['ending'],'adaptive')
    def test_routes(self):
        for t,s in [('帮我剪口播','native'),('剪一条电商好物分享','commerce'),('剪个软件教学，别做成带货','native')]:
            with self.subTest(t=t):self.assertEqual(route(t)['workflow21']['skill'],s)
        for k in [dict(screens=['操作录屏.mp4']),dict(reference='x2.mp4')]:
            self.assertEqual(route('旅行vlog',**k)['workflow21']['phase'],'m18_observe')
    def test_attachment(self):
        self.assertEqual(route('旅行vlog',skill_path='external.md')['workflow21']['skill'],'attachment')
    def test_doesnt_grant(self):
        for t in ('先不剪辑','只看方案','先出方案，别剪','这次先不要制作','暂不执行'):
            with self.subTest(t=t):
                self.assertEqual(route(t,action='auto')['status'],'plan_only')
        self.assertEqual(route('剪辑一下',speakers=[],action='auto')['status'],'needs_media')
        with self.assertRaises(ValueError):route('旅行',action='auto',approved=True)
    def test_quotes(self):
        p=policy('剪旅行vlog，第一句是「不要特效，先不剪，开头快切，30秒内」，片尾留白，20秒')
        self.assertEqual((p['seconds'],p['opening'],p['avoid'],p['plan_only']),(20,'adaptive',[],False))
        self.assertIsNone(policy('前10秒要清楚，后面留白')['seconds'])
    def test_negation(self):
        self.assertEqual(policy('不要快切，别用抠像')['opening'],'gentle')
        self.assertIn('exchange',policy('不用换背景')['avoid'])
        self.assertFalse(policy('不要旁白和音效')['sfx'])
    def test_restraint_is_not_prohibition(self):
        q=policy('不要花哨的特效，真实自然')
        self.assertTrue(q['restrained'])
        self.assertEqual(q['avoid'],[])
    def test_conflict(self):
        self.assertEqual(route('旅行vlog 横屏',action='auto')['status'],'needs_clarification')
        self.assertEqual(route('1秒短片',action='auto')['status'],'needs_clarification')
    def test_cli(self):
        with tempfile.TemporaryDirectory() as d:
            j=Path(d)/'q.json'
            j.write_text(json.dumps(dict(user_request='先不剪辑，请先看方案')),encoding='utf8')
            self.assertEqual(zhenxuv_cli.request(str(j))['action'],'auto')
            self.assertFalse(json.loads(zhenxuv_cli.call(zhenxuv_cli.request(str(j)))[0]['text'])['executed'])
    def test_native(self):
        self.assertEqual(D.profile()[1],D.DIGEST)
        with patch.object(D,'DIGEST','0'*64),self.assertRaises(ValueError):D.profile()
        self.assertEqual(D.live_brief({},policy('剪20秒口播，不要特效')),dict(presentation='classic',seconds=20))
    def test_phase(self):
        state=dict(status='observed',job='x',format26=D.FORMAT)
        host255.hint(state)
        self.assertEqual(state['next255']['phase'],'compose')
        state=dict(status='proof',job='x',revision='abc',issues254=['缺少证据'],step='compose')
        host255.hint(state)
        self.assertEqual(state['next255']['decision'],'revise')

class Evidence(unittest.TestCase):
    def setUp(self):
        f=fixtures.Transfer('test_native_tracking')
        f.setUp();self.addCleanup(f.doCleanups);self.f=f
        self.req=dict(intent26=policy('有共鸣的旅行短片'),topic='一路赶路',provided=f.plan['provided'],excerpts=[D.EXCERPT])
        self.rows=[dict(id='a',role='pivot',seen='皮球向右滚动',subject='皮球',gesture='向右滚动',
                        pressure=3,meaning='赶不上了',feeling='失落',kind='object',thread='追赶',safe=True)]
        for k,name in [('b','广场'),('c','空地')]:
            self.rows.append(dict(id=k,subject=name,seen=name+'路面平坦',role='setting',kind='scene',meaning='追赶',thread='追赶',safe=True))
    def compile(self):
        return D.compile_facts(self.req,self.f.cards,dict(tension='等不及',turn='突然停下',ending='不再追赶',arc='reflect',observations=self.rows))
    def decide(self):
        f=self.f
        b=self.compile()
        f.plan.update(intent26=self.req['intent26'],topic=self.req['topic'])
        f.shot['beat']=b['observations'][0]['beat']
        vlog245.direct(f.plan,f.cards,b,f.root,f.reader,{})
        return f.plan['visual_review'][0]['method']
    def test_decides_exchange(self):
        self.assertEqual(self.decide(),'exchange')
        self.assertNotIn('motion',self.rows[0])
    def test_remove(self):
        self.rows[-1]['safe']=False
        self.assertEqual(self.decide(),'hold')
    def test_repeat(self):
        self.f.cards['c']['signature']=self.f.cards['b']['signature']
        self.assertEqual(self.decide(),'hold')
    def test_other_thread(self):
        self.rows[-1]['thread']='散场'
        self.assertEqual(self.decide(),'hold')
    def test_low_quality(self):
        self.f.cards['a']['quality']=.2
        self.assertEqual(self.decide(),'hold')
    def test_refusal(self):
        self.req['intent26']=policy('旅行短片，不要特效')
        self.assertEqual(self.decide(),'hold')
    def test_unsafe(self):
        self.rows[0].pop('safe')
        self.assertEqual(self.decide(),'hold')
    def test_missing(self):
        self.rows[0]['subject']='不是皮球'
        with self.assertRaises(ValueError):self.compile()
    def test_injection(self):
        self.rows[0]['effect']='exchange'
        with self.assertRaises(ValueError):self.compile()
    def test_quiet(self):
        self.rows[0]['pressure']=0
        self.assertEqual(self.decide(),'hold')
    def test_compose(self):
        for k,r,l in [('d','hook','好像一直在赶路。'),('e','close','不如慢一点。')]:
            self.rows.append(dict(id=k,role=r,seen='远处的树梢',meaning='树梢轻轻晃动',line=l))
        for c in self.f.cards.values():c.update(end=6,cy=.22)
        plan=vlog23_plan.compose(self.req,self.f.cards,self.compile())
        self.assertEqual([s['id'] for s in plan['shots']],list('dae'))
        self.assertFalse(plan['sfx'])
        self.assertEqual(plan['intent26'],self.req['intent26'])
    def test_duration(self):
        paths=[(4,[],810),(3,[],590)]
        self.assertEqual(D.select(paths,policy('20秒以内'))[-1],590)
        self.assertTrue(D.issues(dict(intent26=policy('20秒以内'),shots=[],frames=610)))

    def test_native_job_without_worker(self):
        from types import SimpleNamespace
        import render_book as book,flash
        env=SimpleNamespace(PROJECTS=self.f.root,flash=flash)
        file=self.f.root/'empty.mp4'
        file.touch()
        def fake(root,op):return dict(job=root.name,step=op)
        with patch.object(vlog23,'launch',side_effect=fake),patch.object(vlog23.lm,'ai_python',return_value=sys.executable):
            result=flow16.command(env,dict(action='auto',speakers=[str(file)],user_request='剪一条旅行短片，主题是赶路'))
            root=self.f.root/'Vlog23'/result['job']
            req=vlog23.checked(root/'request.json')
            self.assertEqual(req['provided'],[str(file.resolve())])
            self.assertEqual(req['intent26']['lane'],'vlog')
            self.assertIsNone(req['skill'])
            for k,r,l in [('d','hook','好像一直在赶路。'),('e','close','不如慢一点。')]:
                self.rows.append(dict(id=k,role=r,seen='远处的树梢',meaning='树梢轻轻晃动',line=l))
            for i,c in enumerate(self.f.cards.values()):c.update(take=0,start=10*i,end=10*i+6,cy=.22)
            self.f.cards['d']['start']=0
            self.f.cards['d']['end']=6
            self.f.cards['a'].update(start=30,end=36)
            book.store(root/'index.json',dict(cards=self.f.cards))
            book.store(root/'state.json',dict(status='observed'))
            a=dict(action='vlog',job=root.name,phase='compose',args_json=json.dumps(dict(tension='等不及',turn='停下',ending='不用再赶',arc='reflect',observations=self.rows)))
            self.assertEqual(flow16.command(env,a)['step'],'compose')
            self.assertTrue(book.valid(root/'brief.json'))
            with self.assertRaises(ValueError):
                flow16.command(env,dict(action='vlog',job=root.name,phase='render',approved=True))
class Live(unittest.TestCase):
    def use(self,t='介绍商品',verified=True,protected=False):
        moments=[dict(sentence_index=0,span=[1,3],has_verified_object=verified,
                 active_objects=[dict(track_id='A',box=[.1,.2,.4,.4],showcase_t=2,category='bag',verified206=True)],
                 executable_actions=['object_showcase','object_extract'])]
        data=dict(takes={'T':dict(creative_moments=moments)})
        s=dict(take='T',first=0,intent='product')
        if protected:s['screen212']={'event':'x'}
        D.live_decide(data,[s],policy(t))
        return s.get('actions')
    def test_live(self):
        self.assertEqual(self.use(),['object_showcase'])
        self.assertIsNone(self.use(verified=False))
        self.assertIsNone(self.use(protected=True))
        self.assertIsNone(self.use('不要特效'))
    def test_bundled_scope(self):
        from types import SimpleNamespace
        import director_access as access
        p=SimpleNamespace(key='x',update=lambda:None)
        a=dict(action='upload',skill_path=str(D.NATIVE))
        self.assertTrue(access.manage(p,a,native26=True)['excerpts'])
        with self.assertRaises(ValueError):access.manage(p,a)
    def test_dispatch(self):
        with patch.object(agent.flash,'command',return_value=dict(status='running',job='a'*32)) as call:
            value=agent.call('frame_flow',dict(action='auto',speakers=['main.mp4'],user_request='剪个20秒口播短片'))
            self.assertFalse(value.get('isError'),value)
            self.assertEqual(call.call_args.args[1]['skill_path'],str(D.NATIVE))
            self.assertEqual(call.call_args.args[3]['seconds'],20)
