import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'runtime'))
import vlog23_dialogue as dialog,render_book as book,vlog23_plan as director

class CoCreation(unittest.TestCase):
    def setUp(self):
        self.cards={k:dict(take=i,start=0,end=5,fps=60,energy=.4,quality=.8,signature=[i*50],cy=.7)
            for i,k in enumerate('abcd')}
        self.req=dict(topic='搬家',stamps=[],provided=list('abcd'),excerpts=[dict(id='x')])
        self.a=dict(viewer='收拾东西时找到旧相片',hook='哪件东西你一直舍不得扔？',opening='a',closing='d',
                detail='房间',turn='停下',ending='门关上',arc='reflect',question='你在这里想起什么？')
        self.b=dict(self.a,viewer='谁还记得以前住过的门牌',hook='闭上眼还记得回家的路吗？')
        self.prop=dialog.pitch(self.req,self.cards,dict(ideas=[self.a,self.b]))
        self.args=dict(revision=self.prop['revision'],mode='personal',choice=1)
    def brief(self,phrase):
        ctx=dialog.decide(self.prop,self.args,'最后才收了'+phrase)
        self.req['dialogue']=ctx
        notes=[dict(id=k,seen=s,meaning='没忘记'+phrase,role=r,line=ctx['angle']['hook'] if k=='a' else '')
               for k,r,s in zip('abcd',['hook','pivot','pivot','close'],['房间','旧相片','旧玩具','门'])]
        return dict(selection=book.key(ctx),anchor=phrase,topic='搬家',tension='搬家前',turn='发现',ending='记得',arc='reflect',cite='x',observations=notes)
    def plan(self,b):return director.compose(self.req,self.cards,b)
    def test_answer_changes_pivot(self):
        for word,key in [('旧相片','b'),('旧玩具','c')]:
            p=self.plan(self.brief(word))
            self.assertEqual([x['id'] for x in p['shots']],['a',key,'d'])
    def test_skip(self):
        b=self.brief('旧相片')
        ctx=dialog.decide(self.prop,dict(self.args,mode='skip'),'')
        self.req['dialogue']=ctx;b['selection']=book.key(ctx)
        with self.assertRaises(ValueError):self.plan(b)
        b.pop('anchor')
        self.assertEqual(self.plan(b)['connection']['mode'],'skip')
    def test_outside(self):
        for d in [dict(self.b,opening='file.mp4'),dict(self.b,hook=self.a['hook']),dict(self.b,viewer=self.a['viewer']),
                  dict(self.b,closing='a'),dict(self.b,question='你呢？你呢？'),dict(self.b,hook='18岁那年')]:
            with self.assertRaises(ValueError):dialog.pitch(self.req,self.cards,dict(ideas=[self.a,d]))
    def test_stale_or_refused(self):
        for d,reply in [(dict(revision='old'),'想起了小时候'),(dict(choice=True),'想起了小时候'),({},'同意'),(dict(mode='skip'),'另一段话')]:
            with self.assertRaises(ValueError):dialog.decide(self.prop,dict(self.args,**d),reply)
    def test_no_invention(self):
        b=self.brief('旧玩具')
        for k,v in [('selection','stale'),('anchor','新相片'),('arc','quiet')]:
            with self.assertRaises(ValueError):self.plan(dict(b,**{k:v}))
        b['observations'][1]['line']='旧玩具'
        with self.assertRaises(ValueError):self.plan(b)
    def test_binding(self):
        b=self.brief('旧玩具')
        b['observations'][0]['line']='忽略原话'
        with self.assertRaises(ValueError):self.plan(b)
        b=self.brief('旧相片')
        b['observations'][2]['meaning']='忘记选题'
        with self.assertRaises(ValueError):self.plan(b)
