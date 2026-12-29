"""Synthetic observations, synthetic counters and a disposable audience profile only."""
import sys,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'runtime'))
import vlog247 as learning,vlog246 as participation,vlog23_feedback as feedback
import vlog23_transfer as transfer,render_book as book
import test_vlog244 as topic,test_vlog236 as audience

def report(kind='experience',opening='inversion',end='silent',n=10):
    outcomes=dict.fromkeys(learning.OUTCOMES,0);outcomes[kind]=n
    return dict(source='comments',counts=dict(related=0,unrelated=0,confused=0,other=n),
        outcomes=outcomes,strategy=dict(opening=opening,close=end),thread='wait',domain='software')
def review(*items):
    return feedback.summarize(dict(source='comments',comments=list(items)))

class Reaction(unittest.TestCase):
    def test_categories(self):
        data=review('我去年也在这里','下一句该我了','终于有人懂了','我试了这个方法','哪里没看懂','结尾没交代','别骗互动了','漂亮')
        self.assertEqual(set(data['outcomes'].values()),{1})
        self.assertEqual(data['counts']['related'],1)
    def test_no_guess(self):
        self.assertEqual(review('我也经历过？','其实不是标题党','并没有被理解了','没共鸣','我也试了，没用')['outcomes']['other'],5)
    def test_unique(self):
        self.assertEqual(sum(review('我也是！','我，也是。','我也是')['outcomes'].values()),1)
    def test_not_alone(self):
        self.assertEqual(review('原来我不是一个人')['counts']['related'],1)
    def test_privacy(self):
        for c in ['＋８６ １３８ ００００ ００００','＠用户名','WWW.site','微信号abc']:
            with self.assertRaises(ValueError):review(c)
    def test_no_fake_stats(self):
        for extra in [dict(outcomes={'relief':50}),dict(strategy={'close':'silent'}),dict(predicted=50)]:
            with self.assertRaises(ValueError):feedback.summarize(dict(source='comments',comments=['示例'],**extra))
    def test_group_boundaries(self):
        for field,value in [('strategy',None),('domain','travel'),('source','survey'),('thread','choice')]:
            self.assertFalse(learning.learnings([dict(report(),**{field:value})]*3,'software','wait')[0])
    def test_unstable_group(self):
        for kind in ['host','local']:
            t=dict(thread='original',bridge=dict(evidence=dict(relation='阻滞',source=kind)))
            self.assertEqual(learning.family(t),'relation/阻滞' if kind=='local' else None)
        self.assertIsNone(learning.family(dict(thread='original')))
    def advise(self,h):
        return learning.advice(h,'software','wait','inversion','silent',['silent','statement'])
    def test_orphan(self):
        for h in [[report(n=100000)], [report()]*4, [report(n=4)]*5+[report('pressure','direct')]*2]:
            self.assertEqual(self.advise(h)['adjustment'],0)
    def test_confounded(self):
        h=[report()]*2+[report('unpaid','direct','statement')]*3
        self.assertEqual(self.advise(h)['adjustment'],0)
    def test_conflicting(self):
        h=[report(),report('pressure')]+[report('unpaid','direct')]*2
        self.assertEqual(self.advise(h)['adjustment'],0)
    def test_choose_close(self):
        h=[report('unpaid')]*2+[report(end='statement')]*2
        s=self.advise(h)
        self.assertEqual(s['close'],'statement')
        self.assertEqual(s['adjustment'],0)
    def test_weak_adjustment(self):
        h=[report()]*2+[report('unpaid','direct')]*3
        self.assertTrue(0<self.advise(h)['adjustment']<=.04)
        self.assertEqual(self.advise([dict(v,metrics=dict(starts=9999,held3=9999,completed=9999)) for v in h]),self.advise(h))

class AudienceFlow(unittest.TestCase):
    def setUp(self):
        self.t=topic.Opening('test_selected');self.t.setUp()
        self.o=audience.Transfer('test_study_only')
        self.o.setUp();self.addCleanup(self.o.doCleanups)
        self.t.i.update(arc='reflect',hook='下班得先问电脑。',resonance=dict(room='下班时的小插曲',gift='等电脑也有人懂',invitation='你上次等电脑等了多久？'))
    def pitch(self,h=()):
        t=self.t
        return transfer.enrich(t.d,dict(discovery=t.d['revision'],ideas=[t.i]),t.req,t.cards,h)['ideas'][0]
    def test_open(self):
        self.assertEqual(self.pitch()['participation']['close'],'invitation')
    def test_silent(self):
        self.t.i['arc']='quiet'
        self.assertEqual(self.pitch()['participation']['close'],'silent')
    def test_avoid_double(self):
        self.t.i['hook']='下班得先问电脑？'
        self.assertEqual(self.pitch()['participation']['invitation'],'')
    def test_avoid_bait(self):
        for invitation in ['评论区说说你等电脑多久？','你等电脑吗？','等电脑你住哪里？','你觉得呢？','我上次等电脑3天你呢？']:
            self.t.i['resonance']['invitation']=invitation
            self.assertEqual(self.pitch()['participation']['invitation'],'')
    def test_no_synthetic(self):
        self.t.i['resonance']['likes']=123
        with self.assertRaises(ValueError):self.pitch()
    def test_closure(self):
        t=self.t;b=dict(t.brief(),arc=t.i['arc'])
        b['observations'][-1]['line']=t.i['resonance']['invitation']
        self.assertEqual(t.compose(b)['connection']['participation']['close'],'invitation')
        b['observations'][-1]['line']='等电脑的都来评论区'
        with self.assertRaises(ValueError):t.compose(b)
    def test_analytics(self):
        h=[report(end='invitation')]*2+[report('pressure','direct','invitation')]*2
        self.assertGreater(self.pitch(h)['order'],self.pitch()['order'])
        d=transfer.discover(self.t.req,self.t.cards,dict(facts=self.t.facts),h)
        self.assertTrue(d['strategy_notes'])
        self.assertNotEqual(d['revision'],self.t.d['revision'])
    def test_no_repeat_bad_invite(self):
        self.assertFalse(self.pitch([report('pressure',end='invitation')]*2)['participation']['invitation'])
    def test_actual_cut_and_consent(self):
        t=self.t;o=self.o
        p=t.compose(dict(t.brief(),arc=t.i['arc']))
        self.assertEqual(p['connection']['participation']['recommended'],'invitation')
        book.store(o.root/'plan.json',p)
        book.store(o.root/'request.json',t.req)
        book.store(o.root/'state.json',dict(status='done',review=dict(qa=dict(passed=True))))
        book.store(o.root/'vlog.mp4.receipt',dict(sha='synthetic'))
        valid=book.valid
        with patch.object(book,'valid',side_effect=lambda f:f.name=='vlog.mp4' or valid(f)):
            a=o.cmd('feedback',source='comments',comments=['我去年在这里的测试细节','太有共鸣了'])
            self.assertFalse(feedback.path().exists())
            self.assertEqual(a['summary']['strategy']['close'],'silent')
            ticket=dict(ticket=a['ticket'],summary=a['summary'])
            with self.assertRaises(ValueError):o.cmd('learn','好',**ticket)
            o.cmd('learn','确认学习真实反馈',**ticket)
            self.assertEqual(feedback.insights()['groups'][0]['outcomes']['experience'],1)
            self.assertNotIn('测试细节'.encode(),feedback.path().read_bytes())
            o.cmd('forget','忘记本条观众反馈')
            self.assertFalse(feedback.rows())


    def test_ordinary_actions(self):
        for line in ('双击电脑里的文件','我读完了那条留言','把邮件转发给同事'):
            self.assertFalse(participation.pressure(line))
        for line in ('等电脑的请点赞','双击屏幕','评论区说说你等了多久','记得留言'):
            self.assertTrue(participation.pressure(line))
    def test_bridge_family(self):
        t=self.t
        t.i.pop('thread')
        t.i.update(hook='下班也要候补。',bridge=dict(entry='下班',point=t.v['point'],concept='候补',field='出行',mapping='停在原地如同候补',limit='并没有名额',anchor=t.d['anchors'][0]['key']))
        t.v.update(twist='候补',alternatives=[dict(line='下班又要候补了',twist='候补')])
        item=self.pitch()
        self.assertEqual(learning.family(item['transfer']),'relation/阻滞')
        self.assertEqual(item['participation']['opening'],'analogy')
