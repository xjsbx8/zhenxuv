import unittest
from unittest.mock import patch
import sys
from pathlib import Path
import types
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'runtime'))
import creative213 as policy
import page213 as page
import cutout213 as obj
import cv2 as cv
import numpy as np

def paper():
    im=np.full((960,540,3),20,np.uint8)
    im[160:655]=249
    for j in range(13):
        for k in range(2):
            cv.putText(im,('document %d line'%(j+2)) if not k else ('%d results'%(j*3)),(24+267*k,260+20*j+6*k),0,.53,(35,35,35),1,cv.LINE_AA)
    return im

def info():
    return dict(w=1080,h=1920,chain='test',color='ready',
        pages213=[dict(f=i,lines=[8,11],plane=[0,.2,1,.7],score=1) for i in range(0,361,15)])
def event(t,i):
    return dict(take='A',start=72*i,end=72*i+72,at=72*i,first=i,last=i,captions=[t],layout19={'captions':[{}]},
        focus='compose',_phrase=[[c,2.4*i+.1+j*.1,True] for j,c in enumerate(t)])

class Decision(unittest.TestCase):
    def setUp(self):
        self.lines=['一份完整文档','批量调整字号行距']
        self.data={'screens212':{'D':info()},'takes':{'A':{'lines':[[i,i+1,t] for i,t in enumerate(self.lines)]}}}
        self.cfg={'files':{'D':'temp'},'chains':{'D':'test'}}
        self.events=[event(t,i) for i,t in enumerate(self.lines)]
    def pick(self):
        return policy.author(self.data,self.events,self.cfg)
    def test_sequence(self):
        a,b=self.pick().values()
        self.assertEqual((a['kind'],b['kind']),('spread','cluster'))
        self.assertLessEqual(a['source_out'],b['source_in'])
        self.events.reverse()
        for i,v in enumerate(self.events):v['at']=72*i
        self.assertEqual([e['kind'] for e in self.pick().values()],['cluster','spread'])
    def test_opt_out(self):
        for bad in ['如果排版','批量调整客户名单格式','排版失败','已经完成','自己试试']:
            self.assertEqual(policy.intent(bad),{})
        self.events[0]['intent']='pause'
        self.events[1]['layers']=[{'op':'privacy'}]
        self.assertEqual(self.pick(),{})
    def test_wrong_source(self):
        self.data['screens212']['D']['chain']='changed'
        self.assertFalse(self.pick())
        self.data['screens212'].update(D=info(),D2=info())
        self.assertFalse(self.pick())
    def test_discontinuous(self):
        m=info()
        m['pages213']=m['pages213'][::2]
        self.assertIsNone(policy.choose_window(m,60,'cluster'))
    def test_repair(self):
        e=event('调行距',0)
        e['_phrase'][2][2]=False
        self.assertIsNone(policy.spoken_anchor(e,'调行具','行距'))
        e['_lexical213']=policy.edits('调行具',{'行具':'行距'})
        self.assertEqual(policy.spoken_anchor(e,'调行具','行距'),6)
        e['_phrase'][1][2]=False
        self.assertIsNone(policy.spoken_anchor(e,'调行具','行距'))
    def test_projection_and_guides(self):
        im=paper()
        self.assertIsNotNone(page.inspect(im))
        rect=page.plane(im)
        intro,shown=page.spread(im,rect,0)
        self.assertFalse(shown)
        self.assertTrue(np.array_equal(intro,im))
        posed,shown=page.spread(im,rect,.5)
        self.assertTrue(shown and np.abs(posed.astype(float)-im).mean()>5)
        guide=page.Guides()
        for i in range(11):out,count=guide.render(im.copy(),rect,i,60)
        self.assertGreaterEqual(count,3)
        self.assertEqual(guide.render(np.full_like(im,255),rect,12,60)[1],0)
        self.assertIsNone(page.inspect(np.full_like(im,255)))
    def test_cutout(self):
        im=np.zeros((128,128,4),np.uint8)
        cv.rectangle(im,(18,18),(110,110),(255,255,255,255),-1)
        self.assertFalse(obj.acceptable(im))
        e=event('这款包装',0)
        stack=dict(mode='object',start=0,end=70,object_id='X',declined=[],box=[12,20,180,180],layers=[dict(op='live_detail')])
        hit=dict(track_id='X',verified206=True,showcase_t=1.,box=[.2,.2,.3,.3])
        m=dict(sentence_index=0,text='这款包装',active_objects=[hit])
        idx={'takes':{'A':{'creative_moments':[m]}}}
        with patch.dict(sys.modules,scene18=types.SimpleNamespace(extract_object_rgba=lambda *a,**kw:im)):
            def choose():obj.consider(e,stack,{'files':{'A':'file'},'chains':{'A':''}},idx)
            choose()
            self.assertEqual(stack['mode'],'object')
            im[:]=0
            cv.circle(im,(64,64),50,(80,175,250,255),-1)
            self.assertTrue(obj.acceptable(im))
            hit['verified206']=False
            choose()
            self.assertEqual(stack['mode'],'object')
            hit['verified206']=True
            choose()
            self.assertEqual(stack['mode'],'extracted')
            e['stack212']=stack
            out=obj.compose(e,np.zeros((320,320,3),np.uint8),20,lambda op:None,None)
            self.assertTrue(out[110,102].any() and not out[0,0].any())

    def test_draws_required(self):
        import ensemble212
        v=self.events[0]
        for mode,op in (('spread','page_space'),('cluster','cursor_group')):
            v['stack212']=dict(start=10,end=80,mode='document',kind=mode,layers=[{'op':op}])
            v['_draw212']={i:{'document_live'} for i in range(10,80)}
            with self.assertRaises(ValueError):ensemble212.verify_draw(v,True)
            for i in range(25,61):v['_draw212'][i].add(op)
            ensemble212.verify_draw(v,True)
            v['_draw212'][80]={'document_live'}
            with self.assertRaises(ValueError):ensemble212.verify_draw(v,True)
    def test_pages(self):
        import story19
        t=story19.caption('按一下就能导出，工作区里有一份已经整理好的Word文档')
        self.assertNotIn('已|经',t)
        self.assertIn('Word',t)
    def test_ocr_filter(self):
        im=paper()
        safe='这是一份文档排版效果演示说明文字用于阅读和审片测试'
        def check(t):return policy.sample([(2,im)],[[{'text':t}]],0.)
        self.assertTrue(check(safe))
        self.assertFalse(check(safe+'客户名单'))
        self.assertFalse(check('文档'))

