"""Synthetic topic tests. No media or model calls."""
import unittest,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'runtime'))
import vlog23_transfer as t, vlog23_dialogue as dialogue

class Association(unittest.TestCase):
    def setUp(self):
        self.cards={k:dict(take=i,start=0,end=6,fps=60,energy=.4,quality=.8,signature=[i*25]) for i,k in enumerate('abcd')}
        self.req=dict(topic='自主发现选题',stamps=[])
        self.facts=[dict(id=k,early=a,late=b) for k,a,b in [
          ('a','桌上有电脑','屏幕亮起'),('b','鼠标点击按钮','进度条停在中间'),
          ('c','屏幕边缘','红灯亮起'),('d','手指离开键盘','人站起来')]]
        self.d=self.discover()
        self.bridge=dict(anchor=self.d['anchors'][0]['key'],entry='下班',concept='候补',field='出行',
                         mapping='进度条停在中间，和候补一样只能等结果',limit='进度条没有名额限制',point='有时做完了还得等')
        self.idea=dict(hook='下班也要候补吗？',viewer='想下班却得守着屏幕',opening='a',detail='电脑屏幕亮起',
                       turn='进度条停在中间',ending='人站了起来',closing='d',arc='quiet',question='你想起了哪一刻？',bridge=self.bridge)
    def discover(self,**kw):
        return t.discover(self.req,self.cards,dict(facts=self.facts,**kw),[])
    def pitch(self,*ideas):
        return t.enrich(self.d,dict(discovery=self.d['revision'],ideas=list(ideas)),self.req,self.cards)
    def test_choice(self):
        p=self.pitch(self.idea)
        a=dialogue.decide(p,dict(revision=p['revision'],choice=1,mode='skip'),'')['angle']['transfer']
        self.assertEqual(a['role'],'pivot')
        self.assertEqual(a['bridge']['evidence']['before'],'点击')
    def test_no_outcome(self):
        self.facts[1]['late']='鼠标划过'
        self.d=self.discover()
        self.assertFalse(self.d['anchors'])
        with self.assertRaises(ValueError):self.pitch(self.idea)
    def test_denied(self):
        self.facts[1]['late']='没有停在中间'
        self.assertFalse(self.discover()['anchors'])
    def test_transfer(self):
        self.facts[1].update(early='旅客进站',late='检票口排队')
        a=self.discover()['anchors'][0]
        self.assertEqual(a['relation'],'阻滞')
        self.assertNotIn('候补',[c['concept'] for c in a['concepts']])
    def test_host_extension(self):
        self.facts[1].update(early='白纸盖住桌面',late='墨迹慢慢显形')
        self.d=self.discover(anchors=[dict(id='b',before='白纸',after='墨迹',relation='延迟显现',question='什么时候才能看到变化？')])
        z=self.d['anchors'][0]
        a=dict(self.idea,hook='努力也有潜伏期吗？',viewer='努力很久才看到变化',turn='墨迹慢慢显形',
               bridge=dict(self.bridge,anchor=z['key'],entry='努力',concept='潜伏期',field='医学',mapping='墨迹慢慢出现，像潜伏期一样有延迟'))
        self.assertTrue(self.pitch(a)['ideas'])
    def test_bad_quote(self):
        with self.assertRaises(ValueError):self.discover(anchors=[dict(id='b',before='按钮',after='进度完成',relation='完成',question='结果如何？')])
    def test_wrong_relation(self):
        self.bridge.update(concept='退潮',field='自然',mapping='停在原地像退潮')
        with self.assertRaises(ValueError):self.pitch(dict(self.idea,hook='下班就是退潮？'))
    def test_no_boundary(self):
        del self.bridge['limit']
        with self.assertRaises(ValueError):self.pitch(self.idea)
    def test_generic(self):
        with self.assertRaises(ValueError):self.pitch(dict(self.idea,hook='今天真开心'))
    def test_counterfactual(self):
        self.facts[1].update(early='桌上有纸')
        self.assertFalse(self.discover()['anchors'])
    def test_repeat_support(self):
        self.facts[2].update(early='提交表单',late='屏幕开始加载')
        self.assertEqual(len(self.discover()['anchors'][0]['support']),1)
        self.cards['c']['take']=1
        self.assertFalse(self.discover()['anchors'][0]['support'])
    def test_alternative(self):
        alt=dict(self.idea,viewer='提交完还要等审批',hook='提交完还有冷静期？',
                 bridge=dict(self.bridge,entry='提交',concept='冷静期',field='制度',point='交出去才发现决定权不在自己手里',mapping='停在原地像冷静期一样不能马上结束'))
        self.assertEqual(len(self.pitch(self.idea,alt)['ideas']),2)
    def test_number(self):
        with self.assertRaises(ValueError):self.pitch(dict(self.idea,hook='下班候补了99天？',detail='99天'))


    def test_uncertain(self):
        self.facts[1].update(late='看不清是否停在一半')
        self.assertFalse(self.discover()['anchors'])
    def test_same_field(self):
        self.bridge.update(field='软件工程',concept='调试',mapping='停在原地像调试暂停')
        with self.assertRaises(ValueError):self.pitch(dict(self.idea,hook='下班需要调试？'))
    def test_study_route(self):
        import test_vlog236 as legacy
        fixture=legacy.Transfer('test_study_only')
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        fixture.facts=self.facts
        fixture.idea=self.idea
        fixture.test_study_only()

    def test_same_point(self):
        alt=dict(self.idea,viewer='提交完还要等审批',hook='提交完还有冷静期？',
                 bridge=dict(self.bridge,entry='提交',concept='冷静期',field='制度',mapping='停在原地像冷静期一样不能马上结束'))
        with self.assertRaises(ValueError):self.pitch(self.idea,alt)
