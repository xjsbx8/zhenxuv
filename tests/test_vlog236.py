"""Synthetic evidence and reports only. Never open a real video or the user's audience store."""
import sys,os,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'runtime'))
import vlog23 as gate, flash, render_book as book
import vlog23_transfer as t, vlog23_feedback as f, vlog23_dialogue as dialog, vlog23_plan as plan

def report(yes=15,no=0,genre='travel',thread='wait'):
    return dict(source='survey',counts=dict(related=yes,unrelated=no,confused=0,other=0),domain=genre,thread=thread)

def survey(n=15):
    return dict(source='survey',counts=report(n)['counts'])

class Transfer(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.base=Path(temp.name)
        env=patch.dict(os.environ,ZHENXUV_TASTE_DIR=str(self.base/'profiles'),ZHENXUV_PROFILE='fixture')
        env.start();self.addCleanup(env.stop)
        self.cards={k:dict(take=i,start=0,end=5.6,fps=60,energy=.4,quality=.8,signature=[42*i],cy=.7)
            for i,k in enumerate('abcd')}
        self.req=dict(topic='下班之后',skill='TEST',provided=[],stamps=[],excerpts=[dict(id='x')])
        self.facts=[dict(id=k,early=first,late=last) for k,first,last in [
            ('a','窗户','暮色'),('b','站台上有人','等待列车'),('c','树叶','影子'),('d','车站','挥手离开')]]
        self.idea=dict(viewer='赶不上最后一班车',hook='上一次绕路是什么时候？',opening='a',detail='暮色',
            turn='在等什么，等待列车',closing='d',ending='有人挥手',arc='quiet',question='你想起了哪一天？',thread='wait')
        self.other=dict(self.idea,viewer='送别老朋友',hook='下一次见面是什么时候？',thread='parting',ending='挥手离开')
        self.job='e'*32
        self.root=self.base/'Vlog23'/self.job;self.root.mkdir(parents=True)
        self.env=SimpleNamespace(PROJECTS=self.base,flash=flash)
    def discover(self,history=()):
        return t.discover(self.req,self.cards,dict(facts=self.facts),history)
    def ideas(self,d,*choices):
        return t.enrich(d,dict(discovery=d['revision'],ideas=list(choices)),self.req,self.cards)
    def test_6_domains(self):
        for name,a,b,lens in [('software','鼠标移到按钮','进度条停住','wait'),
                   ('commerce','商品包装','再次拧开瓶盖','retry'),('travel','车站站台','排队等待列车','wait'),
                   ('data','图表折线','曲线突然回落','change'),('conversation','对坐的受访者','递给对方话筒','company'),
                   ('daily','厨房里','把餐桌擦拭干净','care')]:
            with self.subTest(name=name):
                self.facts[3].update(early='天空',late='云朵')
                self.facts[1].update(early=a,late=b)
                r=self.discover()
                self.assertEqual(r['domain'],name)
                self.assertIn(lens,[v['thread'] for v in r['threads']])
    def test_unknown(self):
        self.facts[1].update(early='窗外',late='风吹起布帘')
        self.facts[3].update(early='暗处',late='阳光')
        r=self.discover([report()]*5);self.assertEqual(r['threads'],[])
        a=dict(self.idea,turn='风吹起布帘',thread='original',proof=dict(id='b',cue='吹起布帘'))
        self.assertEqual(self.ideas(r,a)['ideas'][0]['transfer']['feedback']['adjustment'],0)
        with self.assertRaises(ValueError):self.ideas(r,dict(a,proof=dict(id='b',cue='开门')))
    def test_no_false_action(self):
        self.facts[1]['late']='没有等待列车'
        self.assertNotIn('wait',[v['thread'] for v in self.discover()['threads']])
    def test_input_contract(self):
        for kw in [dict(id='x'),dict(role='hook'),dict(domain='travel'),dict(file='test')]:
            with patch.dict(self.facts[0],kw):
                with self.assertRaises(ValueError):self.discover()
    def test_order(self):
        r=self.discover();self.facts.reverse();self.assertEqual(r,self.discover())
    def test_no_invented_reuse(self):
        d=self.discover()
        for v in [dict(self.idea,thread='care'),dict(self.idea,turn='不再等待'),dict(self.idea,opening='missing')]:
            with self.assertRaises(ValueError):self.ideas(d,v)
        with self.assertRaises(ValueError):t.enrich(d,dict(discovery='stale',ideas=[self.idea]),self.req,self.cards)
    def test_preference(self):
        for yes,no,expected in [(30,0,'wait'),(0,30,'parting')]:
            r=self.discover([report(yes,no),report(yes,no)])
            self.assertEqual(self.ideas(r,self.idea,self.other)['ideas'][0]['transfer']['thread'],expected)
    def test_same_lens_different_domain(self):
        r=self.discover([report(genre='daily'),report(genre='software'),report(genre='daily')])
        sig=self.ideas(r,self.idea)['ideas'][0]['transfer']['feedback']
        self.assertEqual(sig['basis'],'cross_domain')
        self.assertTrue(0<sig['adjustment']<.07)
        self.assertEqual(self.ideas(r,self.other)['ideas'][0]['transfer']['feedback']['adjustment'],0)
    def test_pivot_survives(self):
        d=self.ideas(self.discover(),self.idea)
        ctx=dialog.decide(d,dict(revision=d['revision'],mode='skip',choice=1),'')
        self.req.update(dialogue=ctx)
        notes=[dict(id=k,role=r,seen=x,meaning=x,line=self.idea['hook'] if k=='a' else '')
            for k,r,x in zip('abcd',['hook','pivot','pivot','close'],['暮色','等待列车','树叶','挥手离开'])]
        b=dict(topic=self.req['topic'],tension='晚点',turn='等待',ending='送别',arc='quiet',cite='x',observations=notes,selection=book.key(ctx))
        self.cards['c']['fit']=5
        self.assertEqual(plan.compose(self.req,self.cards,b)['shots'][1]['id'],'b')
        notes[1]['seen']='站台'
        with self.assertRaises(ValueError):plan.compose(self.req,self.cards,b)
    def test_study_only(self):
        book.store(self.root/'request.json',dict(self.req,study_only=True))
        book.store(self.root/'index.json',dict(cards=self.cards))
        book.store(self.root/'state.json',dict(status='observed'))
        def call(phase,**args):
            return gate.command(self.env,dict(action='vlog',phase=phase,job=self.job,skill_path='test',args_json=json.dumps(args)))
        with patch.object(gate.skill,'load',return_value=({},'TEST',{})),patch.object(gate,'launch',side_effect=AssertionError):
            d=call('discover',facts=self.facts)
            i=call('ideas',discovery=d['revision'],ideas=[self.idea])
            x=call('respond',revision=i['revision'],mode='skip',choice=1)
            self.assertEqual(x['status'],'chosen')
            for mode in ['compose','render']:
                with self.assertRaises(ValueError):call(mode)
        self.assertFalse(f.path().exists())
    def test_confusion_not_rejection(self):
        item=report(0,0);item['counts']['confused']=10
        a=f.prior([item]*2,'travel','wait')
        self.assertEqual(a['adjustment'],0.)
        self.assertEqual(a['unclear_works'],2)
        self.assertIn('看不懂',a['tips'][0])
        self.assertFalse(f.prior([item]*2,'commerce','wait')['tips'])
    def test_revoked_before_commit(self):
        self.fixture()
        p=self.cmd('feedback',**survey())
        self.cmd('forget','忘记本条观众反馈')
        with self.assertRaises(ValueError):
            self.cmd('learn','确认学习真实反馈',ticket=p['ticket'],summary=p['summary'])
        self.assertFalse(f.path().exists())
    def test_small_or_skewed(self):
        for history in [[report(9900000)],[report(4)]*50,[report(genre='software')]*30]:
            self.assertEqual(f.prior(history,'travel','wait')['adjustment'],0)
        self.assertEqual(f.prior([report(30),report(0,80000)],'travel','wait')['adjustment'],0)
    def test_comments(self):
        z=f.summarize(dict(source='comments',comments=['我也经历过！','我也经历过','并没有共鸣','没看懂','不错','我也一样？']))
        self.assertEqual(z['counts'],dict(related=1,unrelated=1,confused=1,other=2))
        for x in ['@路人','https://test','123456789']:
            with self.assertRaises(ValueError):f.summarize(dict(source='comments',comments=[x]))
    def test_metrics(self):
        for x in [dict(source='ai'),dict(source='self'),dict(metrics=dict(starts=3,held3=2,completed=3)),
                  dict(source='survey',counts=dict(survey()['counts'],other=True)),dict(path='draft')]:
            with self.assertRaises(ValueError):f.summarize(dict(survey(),**x))
        r=report(0,15)
        self.assertLess(f.prior([dict(r,metrics=dict(starts=99,held3=99,completed=99))]*3,'travel','wait')['adjustment'],0)
    def test_unfinished(self):
        with self.assertRaises(ValueError):f.dispatch(self.root,dict(status='proof'),self.req,'feedback',survey(),'')
        self.assertFalse(f.path().exists())
    def fixture(self):
        link=self.ideas(self.discover(),self.idea)['ideas'][0]['transfer']
        book.store(self.root/'request.json',dict(self.req,dialogue=dict(angle=dict(transfer=link))))
        book.store(self.root/'plan.json',dict(transfer=link))
        book.store(self.root/'state.json',dict(status='done',review=dict(qa=dict(passed=True))))
        # Simulate the already validated receipt in an isolated unit test. No media is produced.
        book.store(self.root/'vlog.mp4.receipt',dict(sha='test-only-output'))
        valid=book.valid
        fake=patch.object(book,'valid',side_effect=lambda p:p.name=='vlog.mp4' or valid(p))
        fake.start();self.addCleanup(fake.stop)
    def cmd(self,phase,reply='',**obj):
        opts=dict(action='vlog',phase=phase,job=self.job)
        if reply:opts.update(user_request=reply)
        if obj:opts.update(args_json=json.dumps(obj))
        return gate.command(self.env,opts)
    def test_commit_replace_isolation_forget(self):
        self.fixture()
        def review():
            draft=self.cmd('feedback',source='comments',comments=['我也经历过测试样本','没有共鸣'])
            return dict(ticket=draft['ticket'],summary=draft['summary'])
        q=review();self.assertFalse(f.path().exists())
        for reply in ['','可以','允许导出','同意查找']:
            with self.assertRaises(ValueError):self.cmd('learn',reply,**q)
        with self.assertRaises(ValueError):self.cmd('learn','确认学习真实反馈',ticket=q['ticket'],summary={})
        self.cmd('learn','确认学习真实反馈',**q)
        with self.assertRaises(ValueError):self.cmd('learn','确认学习真实反馈',**q)
        self.assertNotIn('测试样本'.encode(),f.path().read_bytes())
        self.cmd('learn','确认学习真实反馈',**review())
        self.assertEqual(f.insights()['works'],1)
        with patch.dict(os.environ,ZHENXUV_PROFILE='second'):self.assertEqual(f.rows(),[])
        with self.assertRaises(ValueError):self.cmd('forget','同意导出')
        self.cmd('forget','忘记本条观众反馈')
        self.assertEqual(f.rows(),[])
    def test_expiry(self):
        self.fixture()
        with patch.object(f.time,'time',return_value=10):draft=self.cmd('feedback',**survey())
        with self.assertRaises(ValueError):
            self.cmd('learn','确认学习真实反馈',ticket=draft['ticket'],summary=draft['summary'])
    def test_concurrent(self):
        f.change('a',report(),book.key(None))
        with self.assertRaises(ValueError):f.change('a',report(0,5),book.key(None))
        self.assertEqual(f.rows(),[report()])
