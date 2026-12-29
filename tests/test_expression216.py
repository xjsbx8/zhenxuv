import sys,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'runtime')]
import numpy as np
import stage215,impact216 as art,beats216 as beats
from test_performance215 import records

class Subject(unittest.TestCase):
    def setup_scene(self,partial=False,face=(.2,.1,.35,.2)):
        rows=records()
        path=[]
        for i,row in enumerate(rows):
            row['face']={'box':face}
            v=row['held214'][0]
            path.append([i*2,[v['cx'],v['cy']],v['poly']])
        p=dict(start=0,end=19,anchor=8,path=path,partial=partial,word='物品',review=[],kind='shape',ink='#FFEAAC',box=stage215.bound(path,'shape'))
        e=dict(_tracking_rows=rows,stack212=p)
        art.plan(e,p,None)
        return e,p
    def test_partial_or_face(self):
        for e,p in (self.setup_scene(True),self.setup_scene(False,(.2,.4,.3,.4))):
            self.assertEqual(p['impact216']['style'],'trace')
            self.assertEqual(p['impact216']['gain'],0)
    def test_real_pixels_and_alpha(self):
        e,p=self.setup_scene()
        self.assertEqual(p['impact216']['style'],'settle')
        for t in (0,7,8,18):
            im=np.zeros((1920,1080,3),np.uint8)
            im[780:1100,240:540]=80+t
            ops=set()
            out=stage215.drawing(im,e,t,ops.add,lambda *_:None)
            self.assertEqual(ops,{'ink_edge','subject_lift'})
            self.assertFalse(out[:570].any())
            self.assertEqual(int(out[950,400,0]),80+t)
            if t==8:self.assertTrue(out[950,235].any())
            alpha=e['_accent212'][:,:,3]
            self.assertFalse(alpha[:2].any() or alpha[:,-2:].any())
    def test_continuity(self):
        _,p=self.setup_scene()
        nxt=dict(kind='tool',carry=True,start=1,end=19,path=[[1,[160,120],[]]],review=[])
        art.plan({},nxt,p)
        self.assertEqual(nxt['relay216']['from_word'],'物品')
        line=np.zeros((180,180),np.uint8)
        art.relay(line,nxt,lambda t:np.array([90,90]),4)
        self.assertTrue(line.any())
        self.assertFalse(line[78:102,78:102].any())
        line.fill(0)
        art.relay(line,nxt,lambda t:np.array([90,90]),13)
        self.assertFalse(line.any())
    def test_no_invented_relay(self):
        _,p=self.setup_scene()
        for carry,old in [(True,None),(False,p)]:
            nxt=dict(kind='tool',carry=carry)
            art.plan({},nxt,old)
            self.assertNotIn('relay216',nxt)

class Timing(unittest.TestCase):
    def setUp(self):
        self.text='我还没动它竟然自己打开了'
        self.data=dict(takes={'T':dict(lines=[[0,1,'我拿起这个杯子'],[1,3,self.text]],words=[[],[[1,1.9,'我还没动它',.9],[1.9,2.2,'竟然',.92],[2.2,3,'自己打开了',.9]]])})
        self.prev=dict(role='show',take='T',action=True,j=0,text='我拿起这个杯子')
        self.now=dict(role='response',take='T',j=1,text=self.text,face_event=dict(apex_t=2,confidence=.9))
    def test_timing(self):
        shots=[dict(take='T'),dict(take='T',captions=[self.text],performance215={})]
        beats.apply(self.data,[self.prev,self.now],shots)
        self.assertEqual(shots[-1]['captions'],['我还没动它|竟然自己打开了'])
        self.assertEqual(shots[-1]['performance215']['reveal216']['at'],1.9)
    def test_veto(self):
        for opt in [dict(face_event=None),dict(take='B'),dict(j=3),dict(text='我还没动它竟然自己关上了')]:
            self.assertIsNone(beats.reveal(self.data,dict(self.now,**opt),self.prev))
        self.data['takes']['T']['lines'][0][2]='不要这样打开'
        self.assertIsNone(beats.reveal(self.data,self.now,self.prev))
    def test_quiet_not_speech(self):
        event=dict(release_t=1.1,apex_t=.4)
        power=[.001]*34
        power[19]=.015
        self.assertEqual(beats.quiet_start(power,30,10,event,18,.002),20)
        self.assertEqual(beats.quiet_start(power,30,10,None,18,.002),30)

    def test_host_no_choices(self):
        import story19
        self.data.update(measured=[dict(id=0,confidence=.86,purpose='实物和反差')],teacher=[[0,2,'产品出来，聚焦主体，注意表情留白']],examples=[dict(explain=0)])
        self.data['takes']['T']['creative_moments']=[
            dict(sentence_index=0,contact214=dict(grip=3,face=3)),
            dict(sentence_index=1,contact214=dict(face=3),acting_events=[
                dict(kind='eye_widen',side='face',apex_t=2,release_t=2.5,confidence=.91)])]
        plan=story19.plan(self.data,{})
        self.assertEqual(plan['version'],'21.6')
        self.assertEqual(plan['shots'][-1]['performance215']['reveal216']['at'],1.9)
        self.assertEqual(plan['shots'][-1]['captions'],['我还没动它|竟然自己打开了'])


class Rechecks(unittest.TestCase):
    def test_reordered(self):
        old=dict(take='A',last=3,end=90,stack212=dict(kind='shape',word='杯子',ink='ivory',path=[[10,[150,120],[]]]))
        new=dict(take='A',first=4,start=90,stack212=dict(carry=True,ink='ivory',path=[[3,[70,120],[]]],relay216=dict(from_word='杯子',direction=[1,0])))
        self.assertIsNone(art.check_join([old,new],1))
        self.assertTrue(art.check_join([new],0))
        old['stack212']['path'][0][1]=[12,120]
        self.assertTrue(art.check_join([old,new],1))
    def test_stale_caption(self):
        old=dict(take='A',last=0)
        turn=dict(offset=3,cue='竟然',at=2,source=0,display_frame=30)
        new=dict(take='A',first=1,start=30,performance215=dict(reveal216=turn),lines=[[1,2,'一打开'],[2,3,'竟然空了']])
        self.assertIsNone(art.check_join([old,new],1))
        new['lines'][1][0]=1.6
        self.assertTrue(art.check_join([old,new],1))

