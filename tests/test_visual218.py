"""Synthetic BGR buffers only. No real footage, speech model, video writer or host."""
import unittest,json,sys,copy,tempfile
from pathlib import Path
from unittest.mock import patch
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'runtime')]
import visual218 as v,studio,cut20,layout19,narrative20,approval188,review20,rhythm217
from test_rhythm217 import shot

def item(kind='camera',at=0,n=36):
    e=shot(kind,at,n)
    e.update(why='test',intent='explain',keyword='',layers_json='[]')
    if kind=='camera':
        e['layout19']['direction207'].update(cue=12,beat='method',camera=dict(
            start=10,peak=12,hold=15,end=17,amount=.116,center=[.5,.5]))
        e['stack212']=dict(mode='native',layers=[dict(op='camera207',start=10,end=18)],review=[],declined=[])
    e['rhythm217']=dict(choice='accent',value=2)
    return e

def image(value=65):
    return np.full((256,144,3),value,np.uint8)

def sample(e,art,src=None):
    parts={i:v.record(src[i] if src is not None else image(),x,x) for i,x in enumerate(art)}
    return dict(v.scan(dict(e,end=e["start"]+len(art)),parts),indices=list(parts))

def codes(s):
    return {x['code'] for x in s['findings']}

class Signals(unittest.TestCase):
    def test_origin_exclusion(self):
        frames=[image(),image(202),image()]
        self.assertFalse(codes(sample(item(),frames,frames)))
        self.assertIn('pulse',codes(sample(item(),frames)))
    def test_small_flash(self):
        art=image()
        art[:124,:84]=200
        self.assertIn('pulse',codes(sample(item('quiet'),[image(),art,image()])))
    def test_scattered_regions(self):
        art=image()
        for y in (22,142):
            for x in (21,91):art[y:y+36,x:x+28]=224
        self.assertIn('crowd',codes(sample(item('quiet'),[art]*3)))
    def test_new_neon(self):
        art=image()
        art[:40]=[10,0,251]
        self.assertIn('chroma',codes(sample(item('quiet'),[art])))
        self.assertFalse(codes(sample(item('quiet'),[art],[art])))
    def test_caption_competition(self):
        art=image()
        art[140:170,10:104]=170
        final=art.copy();final[145:157,12:74]=255
        r=v.record(image(),art,final)
        self.assertIn('collision',codes(v.scan(item('quiet',n=2),{0:r,1:r})))
    def test_real_motion_no_zoom_error(self):
        frames=[image(15+i*15) for i in range(16)]
        self.assertNotIn('jump',codes(sample(item(),frames,frames)))
    def test_consecutive_indices_only(self):
        a=v.record(image(),image(),image())
        b=v.record(image(),image(150),image(150))
        self.assertFalse(codes(v.scan(item(n=31),{0:a,10:b,30:a})))
    def test_short_emphasis_and_join(self):
        es=[item('quiet',0,12),item('quiet',12,12)]
        rs=[sample(e,[image(88)]*12) for e in es]
        self.assertEqual(v.joins(es,rs)[0]['code'],'rush')
        es[1]['stack212']=dict(carry=True)
        self.assertFalse(v.joins(es,rs))
    def test_source_continuous_break(self):
        es=[item('quiet',0,40),item('quiet',40,40)]
        rs=[sample(es[0],[image(90)]*40),sample(es[1],[image()]*40)]
        self.assertEqual(v.joins(es,rs)[0]['owner'],0)
        es[1]['take']='other'
        self.assertFalse(v.joins(es,rs))
    def test_protected(self):
        for opts in (dict(actions=['type']),dict(layers=[dict(op='privacy')]),dict(_manual19=True),
                     dict(picture_take='S'),dict(proof19=['x']),dict(visual_span=[1,2])):
            with self.subTest(opts=opts):
                e=dict(item(),**opts)
                self.assertFalse(v.optional(e))
                with self.assertRaises(ValueError):v.change(e,'rest')
    def test_linked_subject(self):
        a,b=item('shape'),item('tool')
        b['stack212']['carry']=True
        self.assertEqual(v.options([a,b],0,{'crowd'}),['trace'])
    def test_rollback_no_improvement(self):
        e=item()
        r=sample(e,[image(),image(160),image()])
        before=copy.deepcopy(e)
        work,shots,actions,report=v.plan([e],[r],lambda *args:r)
        self.assertFalse(actions)
        self.assertTrue(report['attempts'])
        self.assertEqual(work,[before])
    def test_tint(self):
        e=item('quiet')
        e['layers']=[dict(op='type',color='#FF0000',text='sample')]
        v.change(e,'tint')
        self.assertEqual(json.loads(e['layers_json'])[0]['text'],'sample')
        self.assertNotEqual(e['layers'][0]['color'],'#FF0000')

class Master(unittest.TestCase):
    def test_encoded_deviation(self):
        inspector=v.Encoded([item()])
        inspector.expect(image())
        inspector.add(0,image(122))
        self.assertFalse(inspector.finish()['passed'])
    def test_flicker_inside_shot_only(self):
        for events,warn in [([item()],True),([item(),item(at=1)],False)]:
            inspector=v.Encoded(events)
            for i,im in enumerate([image(),image(168),image()]):
                inspector.expect(im)
                inspector.add(i,im)
            self.assertEqual(bool(inspector.finish()['warnings']),warn)
            self.assertTrue(inspector.finish()['passed'])

class Integration(unittest.TestCase):
    def test_native_compositor_preview_and_replay(self):
        e=item()
        narrative20.context([e])
        original=copy.deepcopy(e)
        cfg=dict(shots=[],font='test',files={'T':'virtual'})
        frames=[]
        def decode(path,start,indices,chain):
            frames.append(indices)
            base=np.zeros((1920,1080,3),np.uint8)
            base[:,::32]=210
            base[::42]=255
            base[:,7::32]=125
            for i in indices:yield i,base.copy()
        with tempfile.TemporaryDirectory() as tmp, patch('teach.read',return_value={'takes':{'T':{}}}), \
             patch('studio.mix',return_value=36),patch('studio.decisions',return_value=[e]), \
             patch('layout19.prepare'),patch('cut20.decode',side_effect=decode),patch('approval188.inputs',return_value='test'):
            result=studio.preview(cfg,Path(tmp))
            audit=result['aesthetic_audit']
            self.assertTrue(audit['passed'],audit['issues'])
            report=audit['visual218']
            self.assertIn('jump',{x['code'] for x in report['before']})
            self.assertEqual(report['actions'],[[0,'smooth']],report)
            self.assertEqual(frames[0],frames[1])
            self.assertFalse(report['pending'])
            panel=report['proof']['panels'][0]
            self.assertEqual(panel['action'],'smooth')
            self.assertIn(report['before'][0]['output_frame'],panel['frames'])
            pic=v.cv.imdecode(np.frombuffer((Path(tmp)/report['proof']['file']).read_bytes(),np.uint8),1)
            self.assertGreater(v.mae(pic[30:286],pic[316:572]),.5)
            cfg['approval']=result['approval']
            events=[original]
            review20.review(events,{})
            v.replay(events,cfg['approval']['repairs218'])
            checked=v.recheck(events,{})
            approval188.check_plan(cfg,Path(tmp),events,checked)
            v.camera(original)['amount']+=.01
            with self.assertRaises(ValueError):approval188.check_plan(cfg,Path(tmp),events,checked)


class Recovery(unittest.TestCase):
    def test_final_review_failure_rolls_back(self):
        e=item()
        old=copy.deepcopy(e)
        events=[e]
        def render(i,event,prior):
            frames=[image(),image(160),image()] if prior is None else [image()]*3
            return sample(event,frames)
        with patch.object(v,'recheck',return_value=dict(passed=False)):
            shots,audit,actions=v.review(events,{},dict(passed=True,issues=[],repairs=[]),render)
        self.assertFalse(actions)
        self.assertIn('rollback',audit['visual218'])
        self.assertTrue(audit['visual218']['pending'])
        self.assertEqual(events,[old])
        self.assertIn('pulse',codes(shots[0]))
    def test_hidden_flash_between_samples(self):
        e=item('quiet')
        inspector=v.Encoded([e])
        self.assertNotIn(18,v.samples(e))
        for i in range(36):
            art=image(80 if i==18 else 65)
            inspector.expect(art,e,i,image(),art)
            inspector.add(i,art)
        result=inspector.finish()
        self.assertEqual(result['compared'],36)
        self.assertEqual([(w['code'],w['frame']) for w in result['warnings']],[('pulse',18)])
    def test_receipt_binds_applied_action(self):
        e=item()
        v.change(e,'smooth')
        cfg={'shots':[]}
        with patch('approval188.inputs',return_value='test'):
            cfg['approval']=approval188.receipt(cfg,None,[e])
            cfg['approval']['repairs218'][0][1]='rest'
            with self.assertRaises(ValueError):
                approval188.check_plan(cfg,None,[e],dict(passed=True))
    def test_change_cannot_hide_new_join(self):
        es=[item('quiet',0,36),item('quiet',36,36)]
        before=sample(es[0],[image()]*34+[image(180),image()])
        neighbor=sample(es[1],[image()]*36)
        after=sample(es[0],[image(110)]*36)
        work,_,actions,report=v.plan(es,[before,neighbor],lambda *args:after)
        self.assertTrue(report['attempts'])
        self.assertFalse(actions)
        self.assertEqual(work,es)


    def test_join_repair_keeps_neighbor_and_timing(self):
        es=[item('quiet',0,36),item('quiet',36,36)]
        old=copy.deepcopy(es)
        def render(i,e,prior):
            art=image(108 if i==0 and prior is None else 65)
            return dict(sample(e,[art]*36),proof={f:art for f in range(36)})
        with tempfile.TemporaryDirectory() as tmp, patch.object(v,'recheck',return_value=dict(passed=True,issues=[],repairs=[])):
            shots,audit,actions=v.review(es,{},dict(passed=True,issues=[],repairs=[]),render,Path(tmp))
        self.assertEqual(actions,[[0,'rest']])
        self.assertFalse(audit['visual218']['pending'])
        self.assertEqual(audit['visual218']['proof']['panels'][0]['frames'],[34,35,36])
        self.assertEqual(es[1],old[1])
        for k in ['start','end','at','lines','take']:self.assertEqual(es[0][k],old[0][k])
    def test_trial_rejects_shifted_indices(self):
        e=item()
        r=sample(e,[image(),image(160),image()])
        wrong=dict(sample(e,[image()]*3),indices=[1,2,3])
        work,_,actions,report=v.plan([e],[r],lambda *args:wrong)
        self.assertTrue(report['attempts'])
        self.assertFalse(actions)
        self.assertEqual(work,[e])

