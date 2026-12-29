"""No media. Exercise topic selection and the actual in-memory shot planner."""
import unittest,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'runtime'))
import vlog23_transfer as transfer,vlog23_dialogue as dialog,vlog23_plan as plan,render_book as book
import vlog244 as voice

class Opening(unittest.TestCase):
    def setUp(self):
        self.req=dict(topic='下班',voice_version=1,stamps=[],provided=[],excerpts=[dict(id='x')])
        self.cards={k:dict(take=i,start=0,end=6,fps=60,energy=.4,quality=.8,signature=[i*40],cy=.6) for i,k in enumerate('abcd')}
        self.facts=[dict(id=k,early=a,late=b) for k,a,b in [('a','工位旁','电脑亮起'),('b','点击按钮','进度条停在中间'),('c','窗外','路灯亮起'),('d','手离开键盘','人坐回椅子')]]
        self.d=transfer.discover(self.req,self.cards,dict(facts=self.facts),[])
        self.v=dict(first='电脑',change='进度条',last='坐回椅子',point='下班还得等电脑',entry='下班',answer='等电脑',pivot='b',twist='电脑',
                    alternatives=[dict(line='下班还得等电脑。',twist='')])
        self.i=dict(viewer='下班时还在等导出',hook='下班得先问电脑？',voice=self.v,thread='wait',opening='a',closing='d',detail='工位电脑亮起',
                    turn='进度条停在中间',ending='坐回椅子等电脑',arc='quiet',question='你在等什么？')
    def pitch(self):
        return transfer.enrich(self.d,dict(ideas=[self.i],discovery=self.d['revision']),self.req,self.cards)
    def brief(self):
        p=self.pitch()
        ctx=dialog.decide(p,dict(choice=1,revision=p['revision'],mode='skip'),'')
        self.req['dialogue']=ctx
        self.cards['c']['fit']=10
        notes=[dict(id=i,role=r,seen=a,meaning=m,line=ctx['angle']['hook'] if i=='a' else '') for i,r,a,m in
               [('a','hook','电脑亮起','准备下班'),('b','pivot','进度条停在中间','又停了'),('c','pivot','灯亮了','天黑了'),('d','close','坐回椅子','继续等电脑')]]
        return dict(selection=book.key(ctx),observations=notes,cite='x',topic=self.req['topic'],tension='想下班',turn='进度条不动',ending='继续等电脑',arc='quiet')
    def compose(self,b):return plan.compose(self.req,self.cards,b)
    def test_selected(self):
        m=self.compose(self.brief())
        self.assertEqual(m['connection']['review']['proof'],['a','b','d'])
        self.assertTrue(m['connection']['review']['within_3s'])
    def test_bait(self):
        self.i['hook']='震惊！下班得先问电脑？'
        self.assertEqual(self.pitch()['ideas'][0]['hook'],'下班还得等电脑。')
    def test_ai(self):
        self.i['hook']='今天带你重新定义下班和电脑'
        self.assertEqual(self.pitch()['ideas'][0]['hook'],'下班还得等电脑。')
    def test_long(self):
        self.i['hook']='下班前总要问问这台电脑究竟什么时候能走'
        self.assertIn('三秒内读不完',self.pitch()['ideas'][0]['voice']['rejected'])
    def test_user(self):
        self.req['topic']=self.i['hook']='下班前总要问问这台电脑究竟什么时候能走'
        self.assertFalse(self.compose(self.brief())['connection']['review']['within_3s'])
    def test_fake(self):
        self.i['hook']='下班等电脑花了30天'
        self.v['alternatives'][0]['line']='下班必看'
        with self.assertRaises(ValueError):self.pitch()
    def test_wrong_quote(self):
        self.v['last']='关门'
        with self.assertRaises(ValueError):self.pitch()
    def test_echo(self):
        self.v['alternatives'][0]['line']='下班得先问电脑！'
        with self.assertRaises(ValueError):self.pitch()
    def test_missing(self):
        del self.i['voice']
        with self.assertRaises(ValueError):self.pitch()
    def test_lost(self):
        b=self.brief();b['observations'][1]['seen']='停在门口'
        with self.assertRaises(ValueError):self.compose(b)
    def test_offtopic(self):
        b=self.brief();b['ending']='去旅行'
        with self.assertRaises(ValueError):self.compose(b)
    def test_negative(self):
        b=self.brief();b['observations'][-1]['meaning']='不再等电脑'
        with self.assertRaises(ValueError):self.compose(b)
    def test_mislead(self):
        b=self.brief();b['observations'][-1]['line']='下集必看，等电脑'
        with self.assertRaises(ValueError):self.compose(b)
    def test_late(self):
        b=self.brief();b['observations'][-1]['line']='欢迎来看我的其他视频'
        with self.assertRaises(ValueError):self.compose(b)
    def test_literal_fallback(self):
        del self.i['thread']
        self.i['bridge']=dict(entry='下班',point=self.v['point'],concept='候补',field='出行',mapping='停在原地如同候补',limit='并没有名额')
        self.i['bridge']['anchor']=self.d['anchors'][0]['key']
        self.i['hook']='下班候补必看！'
        self.v['twist']='候补'
        a=self.pitch()['ideas'][0]
        self.assertNotIn('bridge',a['transfer'])
        self.assertEqual(a['transfer']['evidence']['id'],'b')


    def test_unrelated_twist(self):
        self.i['hook']='下班就能暴富？'
        self.v['twist']='暴富'
        self.assertEqual(self.pitch()['ideas'][0]['hook'],'下班还得等电脑。')
    def test_visual_payoff(self):
        b=self.brief();b['observations'][-1]['line']='我又坐回椅子了。'
        self.assertTrue(self.compose(b)['connection']['review']['within_3s'])
