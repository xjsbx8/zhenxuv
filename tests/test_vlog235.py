"""Plan-only tests. No decoder, media lookup, renderer or soundtrack."""
import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'runtime'))
import vlog23_plan as plan

class Story(unittest.TestCase):
    def setUp(self):
        self.cards={k:dict(take=i,start=10,end=15.6,fps=60,energy=.5,quality=.8,signature=[i*44],cy=.7)
                    for i,k in enumerate('abcde')}
        self.req=dict(topic='末班车',provided=[],excerpts=[dict(id='x')])
        self.notes=[]
        for k,role,seen,feel,pressure,line in [
            ('a','hook','车窗映着人群','期待',1,'什么时候开始想回家的？'),
            ('b','pivot','车站挤满人','犹豫',3,'我一直以为还早'),
            ('c','close','车窗映着人群','期待',1,'还有多久？'),
            ('d','close','车窗只剩倒影','放松',0,'车窗只剩倒影'),
            ('e','build','提起行李','着急',2,'')]:
            self.notes.append(dict(id=k,role=role,seen=seen,meaning=feel,motif='车窗' if '车窗' in seen else '',
                line=line,beat=dict(detail=seen,sample='middle',feeling=feel,pressure=pressure)))
        self.b=dict(topic='末班车',arc='quiet',cite='x',tension='等车',turn='进站',ending='回家',observations=self.notes)
    def run_plan(self):return plan.compose(self.req,self.cards,self.b)
    def test_picture_answers(self):
        p=self.run_plan()
        self.assertTrue(p['callback'])
        self.assertEqual(p['shots'][-1]['id'],'d')
        self.assertEqual(p['story']['echo'],['车窗映着人群','车窗只剩倒影'])
        self.assertIn('d',p['story']['picture_only'])
        self.assertGreaterEqual(p['story']['end_clear_frames'],p['shots'][-1]['n'])
    def test_no_forced_echo(self):
        self.notes.pop(3)
        self.assertFalse(self.run_plan()['callback'])
    def test_tail_and_reading(self):
        for arc,minimum in [('release',24),('quiet',41),('reflect',34)]:
            self.b['arc']=arc
            self.notes[3]['line']='这回不赶时间了'
            p=self.run_plan()
            self.assertGreaterEqual(p['story']['end_clear_frames'],minimum)
            self.assertTrue(all(b-a>=37 for a,b,*_ in p['captions']))
    def test_visible_sample(self):
        for sample,fraction in [('first',1/6),('middle',.5),('last',5/6)]:
            self.notes[1]['beat']['sample']=sample
            s=next(x for x in self.run_plan()['shots'] if x['id']=='b')
            self.assertAlmostEqual(s['start']+s['evidence_frame']*s['speed']/30,10+fraction*5.6,delta=.04)
    def test_pressure_changes_sequence(self):
        self.assertIn('e',[x['id'] for x in self.run_plan()['shots']])
        self.notes[-1]['beat'].update(pressure=1,feeling='期待')
        self.assertNotIn('e',[x['id'] for x in self.run_plan()['shots']])
    def test_invalid_beats(self):
        b=self.notes[0]['beat']
        for k,v in [('detail','海边'),('pressure',True),('pressure',5),('sample','later'),('feeling','')]:
            old=b[k];b[k]=v
            with self.assertRaises(ValueError):self.run_plan()
            b[k]=old
        self.notes[1].pop('beat')
        with self.assertRaises(ValueError):self.run_plan()
    def test_no_invented_symbol(self):
        self.notes[0]['motif']='雨伞'
        with self.assertRaises(ValueError):self.run_plan()
    def test_action_parallel(self):
        for i,s in [(0,'电梯门合上'),(3,'日记本合上')]:
            self.notes[i].update(seen=s,motif='')
            self.notes[i]['beat'].update(detail=s,gesture='合上')
        p=self.run_plan()
        self.assertFalse(p['callback'])
        self.assertEqual(p['story']['parallels'][0]['pair'],['a','d'])
        self.notes[3]['beat']['gesture']='打开'
        with self.assertRaises(ValueError):self.run_plan()
    def test_legacy(self):
        for v in self.notes:v.pop('beat')
        self.assertIsNone(self.run_plan()['story'])
