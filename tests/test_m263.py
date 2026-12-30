"""Metadata and synthetic observations only."""
import sys,unittest,json
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
root=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(root),str(root/'runtime')]
import agent,flow16,vlog23,flash,render_book,direct26,intent26,potential263 as P
from tempfile import TemporaryDirectory

class Potential(unittest.TestCase):
    def setUp(self):
        self.cards={k:dict(start=0,end=6,take=i,signature=[10+i*30]*9,fps=60,cy=.22,
                           quality=.9 if i<3 else .65,energy=.25) for i,k in enumerate('abcdefgh')}
        self.raw='没有选题，帮我剪一条旅行短片'
        self.req=dict(intent26=intent26.understand(dict(user_request=self.raw)),topic=self.raw,
                      provided=list(self.cards),excerpts=[direct26.EXCERPT])
        # M26.3 jobs saved before the new observation contract still resume.
        self.req['intent26'].pop('resonance264',None)
        self.req['intent26']['version']='M26.3'
        facts=[dict(id=k,seen=name) for k,name in zip(self.cards,
               ['球场的人散去','皮球向右滚动','空空的球门','饭店的菜单','桌上两双筷子','最后一盏灯','广场路面平坦','巷口路面平坦'])]
        facts[1].update(kind='object',subject='皮球',gesture='向右滚动',thread='追赶',safe=True)
        for f in facts[-2:]:f.update(kind='scene',subject=f['seen'][:2],thread='追赶',safe=True)
        def idea(i,topic,viewer):
            rows=[dict(id=f['id'],role=r,cue=f['seen'][:2],pressure=3,meaning=m,line=l)
                  for f,r,m,l in zip(facts[i:i+3],['hook','pivot','close'],['等待','失落','释然'],
                                     ['怎么又只剩我了','我总是最后一个','再等一下吧'])]
            return dict(topic=topic,viewer=viewer,tension='等一个人',turn='只剩自己',ending='学会独处',arc='reflect',readings=rows)
        self.args=dict(facts=facts,ideas=[idea(0,'散场后的球场','皮球还在滚，人已经散了'),idea(3,'饭店快打烊了','两双筷子只用了一双')])
        for f in facts[-2:]:
            self.args['ideas'][0]['readings'].append(dict(id=f['id'],role='setting',cue=f['seen'][:2],meaning='附近空地'))
    def result(self):
        return P.choose(self.req,self.cards,self.args)['decision263']
    def test_order(self):
        self.assertTrue(self.req['intent26']['discover263'])
        first=self.result()
        self.assertEqual(len(first['alternatives']),1)
        self.args['ideas'].reverse()
        self.args['facts'].reverse()
        self.assertEqual(first,self.result())
    def test_replace(self):
        self.assertIn('球场',self.result()['selected']['topic'])
        self.cards['b']['quality']=.42
        self.assertIn('饭店',self.result()['selected']['topic'])
    def test_negated(self):
        self.args['facts'][1]['seen']='没有皮球向右滚动'
        self.assertTrue(self.result()['declined'])
        self.assertIn('饭店',self.result()['selected']['topic'])
    def test_remove_plate(self):
        def motion():return next(v['candidate'] for v in self.result()['selected']['opportunities'] if v['id']=='b')
        self.assertEqual(motion(),'exchange')
        self.cards['g']['signature']=self.cards['h']['signature']
        self.assertEqual(motion(),'detail')
        self.args['facts'][1]['safe']=False
        self.assertEqual(motion(),'hold')
    def test_silent(self):
        self.args['ideas'][0]['readings'][1]['pressure']=0
        self.assertTrue(all(v['candidate']=='hold' for v in self.result()['selected']['opportunities']))
    def test_unfounded(self):
        for item in self.args['ideas']:item['topic']='我今年24岁'
        with self.assertRaises(ValueError):self.result()
    def test_inject(self):
        self.args['facts'][1]['effect']='exchange'
        with self.assertRaises(ValueError):self.result()
    def test_duplicate(self):
        self.args['ideas']*=1
        self.args['ideas'][1]=self.args['ideas'][0]
        self.assertFalse(self.result()['alternatives'])
    def test_speech(self):
        data=dict(takes=dict(x=dict(lines=[[0,1,'这是一段介绍'],[1,3,'你有没有以为能赶上']],creative_moments=[dict(sentence_index=1,has_hand_motion=True)])))
        self.assertEqual(P.speech(data)[0]['quote'],data['takes']['x']['lines'][1][2])
        self.assertEqual(P.speech(dict(takes={})),[])
    def test_explicit(self):
        self.assertFalse(P.open_topic('围绕那年夏天剪一段'))
        self.assertFalse(P.open_topic('主题是球场'))
        self.assertTrue(P.open_topic('剪个好看的，主题你定'))
    def test_gateway(self):
        with TemporaryDirectory() as d,patch.object(vlog23,'launch',side_effect=lambda r,o:dict(job=r.name,step=o)),patch.object(vlog23.lm,'ai_python',return_value=sys.executable):
            env=SimpleNamespace(PROJECTS=Path(d),flash=flash)
            files=[Path(d)/(x+'.mp4') for x in self.cards]
            for f in files:f.touch()
            result=flow16.command(env,dict(action='auto',speakers=list(map(str,files)),user_request=self.raw))
            job=Path(d)/'Vlog23'/result['job']
            req=vlog23.checked(job/'request.json')
            self.assertIn('ideas',direct26.observe(req,self.cards)['format26'])
            render_book.store(job/'index.json',dict(cards=self.cards))
            render_book.store(job/'state.json',dict(status='observed'))
            self.args['ideas']=self.args['ideas'][:1]
            i=self.args['ideas'][0]
            i.update(viewer='散场后还想多打会儿',tension='球场散场后谁也不想先走',
                     turn='皮球没有停',ending='空空的球门也在等人',
                     connection=dict(entry='散场',point='散场后还想等人',answer='等人',
                                     alternatives=['散场了，皮球还在跑']))
            i['readings'][0]['line']='散场了，球场还在等人'
            i['readings'][2]['meaning']='等人不必着急'
            flow16.command(env,dict(action='vlog',job=job.name,phase='compose',args_json=json.dumps(self.args)))
            brief=vlog23.checked(job/'brief.json')
            self.assertIn('球场',P.compose(req,self.cards,brief)['decision263']['selected']['topic'])
