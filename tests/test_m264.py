"""No media. Compare host readings, exact quotes and simulated shot metadata."""
import sys, unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'runtime')]
import agent, direct26, intent26, potential263, resonance264, vlog23_plan

class Resonance(unittest.TestCase):
    def setUp(self):
        raw='没想好主题，帮我剪一个旅行短片'
        self.req=dict(topic=raw,intent26=intent26.understand(dict(user_request=raw)),
                      provided=list('abcdef'),excerpts=[direct26.EXCERPT])
        self.cards={k:dict(start=0,end=6,take=i,signature=[10+i*36]*9,fps=60,cy=.24,
                           quality=.82,energy=.3) for i,k in enumerate('abcdef')}
        self.facts=[dict(id=k,seen=s) for k,s in zip('abcdef',
                    ['站台上人很多','列车停在原地','车门缓缓关上','桌上摆满了饭菜','人群散去','桌上空盘叠在一起'])]
        self.idea=dict(topic='站台上的时间',viewer='赶车时跑到站台却只能等',
            tension='赶车冲上站台',turn='列车停在原地',ending='车门关上，终于能歇一歇',
            arc='reflect',connection=dict(entry='赶车',answer='歇一歇',point='赶车的空当也能歇一歇',
                    alternatives=['赶车也能歇一歇']),
            readings=[dict(id='a',cue='站台',role='hook',meaning='着急',line='赶车跑到站台，列车还在歇着'),
                      dict(id='b',cue='停在',role='pivot',meaning='原来没那么赶',line='刚好有点时间'),
                      dict(id='c',cue='车门',role='close',meaning='可以歇一歇',line='')])
        self.c=self.idea['connection']
        self.ideas=[self.idea]
    def choose(self):
        return potential263.choose(self.req,self.cards,dict(facts=self.facts,ideas=self.ideas))
    def review(self):
        return self.choose()['decision263']['selected']['resonance264']
    def analogy(self):
        self.idea['readings'][0]['line']='赶车冲上站台，进入冷静期'
        self.c['analogy']=dict(concept='冷静期',field='制度',mapping='冲上站台又停在原地，像被迫进入冷静期',
                               limit='车站没有真的规定等待期限')
    def test_format_and_scope(self):
        self.assertIn('connection',direct26.observe(self.req,self.cards)['format26']['ideas'][0])
        p=intent26.understand(dict(user_request='剪旅行片，主题是赶车'))
        self.assertFalse(p['resonance264'])
        self.assertNotIn('ideas',direct26.observe(dict(intent26=p),self.cards)['format26'])
        self.assertFalse(intent26.understand(dict(user_request='剪口播',skill_path='x'))['resonance264'])
        self.assertTrue(intent26.understand(dict(user_request='没想好主题，先不剪辑'))['plan_only'])
    def test_analogy_bound(self):
        self.analogy()
        self.assertEqual(self.review()['association']['concept'],'冷静期')
        self.c['analogy']['mapping']='其他事情都一样'
        self.assertIsNone(self.review()['association'])
        self.assertIn('共同机制',self.review()['rejected'][0]['reason'])
    def test_unknown_domain_and_wrong_known(self):
        self.analogy()
        a=self.c['analogy']
        a.update(concept='中场休息',field='戏剧',mapping='冲上站台又停在原地，像中场休息')
        self.idea['readings'][0]['line']='赶车到站台，中场休息'
        self.assertEqual(self.review()['association']['field'],'戏剧')
        a.update(concept='接力棒',field='体育',mapping='站台上停在这里像接力棒')
        self.idea['readings'][0]['line']='赶车到站台，接力棒'
        self.assertIsNone(self.review()['association'])
    def test_literal_wins(self):
        self.analogy()
        self.c['alternatives']=['赶车到站台，列车还在等']
        self.assertIsNone(self.review()['association'])
    def test_bait_and_private(self):
        for line in ['赶车到站台，看到最后','赶车到站台，留下你的手机号','赶车到站台，评论区见',
                     '赶车到站台，人人都要等100年','在这个时代，赶车到站台','赶车，你肯定也想歇一歇']:
            with self.subTest(line=line):
                self.idea['readings'][0]['line']=line
                self.assertEqual(self.review()['line'],self.c['alternatives'][0])
    def test_bad_body(self):
        self.idea['readings'][1]['line']='记得点赞'
        with self.assertRaises(ValueError):self.choose()
    def test_readability(self):
        self.idea['readings'][0]['line']='赶车的时候以为冲上站台就能直接坐上列车了'
        self.assertEqual(self.review()['line'],self.c['alternatives'][0])
    def test_incomplete_claim(self):
        self.c['point']='赶车是件很累的事'
        with self.assertRaises(ValueError):self.choose()
    def test_duplicate_and_fabricated_response(self):
        self.c['alternatives']=[self.idea['readings'][0]['line']+'！']
        with self.assertRaises(ValueError):self.choose()
        self.c['alternatives']=['赶车也能歇一歇']
        self.c['likes']=99999
        with self.assertRaises(ValueError):self.choose()
    def test_no_figurative_only(self):
        self.analogy()
        self.c['alternatives']=['赶车到站台，冷静期开始了']
        with self.assertRaises(ValueError):self.choose()
    def test_no_reference_leak(self):
        self.facts[1]['seen']='食品摆在货架上'
        with self.assertRaises(ValueError):self.choose()
    def test_response_must_survive(self):
        self.idea['readings'][-1]['meaning']='车门关了'
        with self.assertRaises(ValueError):self.choose()
    def test_read_again(self):
        b=self.choose()
        plan=vlog23_plan.compose(self.req,self.cards,b)
        info=b['decision263']['selected']['resonance264']
        self.assertFalse(plan['sfx'])
        self.assertEqual(info['line'],''.join(plan['captions'][0][-1]))
        resonance264.verify_plan(plan,info)
        plan['captions'][0][1]=5
        with self.assertRaises(ValueError):resonance264.verify_plan(plan,info)
        plan['shots'][0]['id']='d'
        with self.assertRaises(ValueError):resonance264.verify_plan(plan,info)
    def test_cross_topic_ranking(self):
        meal=dict(topic='一顿饭吃完',viewer='吃完饭后总想再坐会儿',tension='吃完了桌上还有菜',
                  turn='人群散去',ending='空盘提醒我坐会儿',arc='reflect',
                  connection=dict(entry='吃完',answer='坐会儿',point='吃完还想再坐会儿',
                                  alternatives=['吃完再坐会儿吧']),
                  readings=[dict(id='d',cue='桌上',role='hook',meaning='聚会',line='吃完了还想坐会儿'),
                            dict(id='e',cue='散去',role='pivot',meaning='准备走'),
                            dict(id='f',cue='空盘',role='close',meaning='坐会儿')])
        self.ideas.append(meal)
        self.assertEqual(self.review()['entry'],'赶车')
        # Same images, different words. Stronger grounded opening now wins.
        self.c['alternatives']=['赶车也可以歇一歇吧']
        self.idea['readings'][0]['line']='赶车也能歇一歇'
        meal['readings'][0]['line']='吃完，桌上人都散去了'
        self.assertEqual(self.review()['entry'],'吃完')
        self.ideas.reverse()
        self.assertEqual(self.review()['entry'],'吃完')
        self.facts[4]['seen']='饭菜刚端上来'
        self.assertEqual(self.review()['entry'],'赶车')
    def test_dialogue(self):
        lines=[[0,1,'我以为赶上了'],[1,2,'门还开着'],[2,3,'结果还得等']]
        data=dict(takes={'A':dict(lines=lines,creative_moments=[dict(sentence_index=2,acting_events=['react'])])})
        pick=resonance264.dialogue(data)[0]
        self.assertEqual(pick['quotes'],[x[-1] for x in lines])
        self.assertEqual(pick['action_lines'],[2])
        data['takes']['B']=dict(lines=[lines.pop()])
        self.assertFalse(resonance264.dialogue(data))
    def test_empty_topic_and_generic_line(self):
        self.assertTrue(intent26.understand(dict(user_request='没有提供选题，帮我剪一条旅行片'))['resonance264'])
        self.idea.update(viewer='赶车时想起好多事情',topic='好好生活')
        self.c['alternatives']=['赶车也可以歇一歇吧']
        self.idea['readings'][0]['line']='赶车也能歇一歇'
        with self.assertRaises(ValueError):self.choose()
    def test_profile_integrity(self):
        direct26.profile()
        with patch.object(Path,'read_bytes',return_value=b'changed'):
            with self.assertRaises(ValueError):direct26.profile()
