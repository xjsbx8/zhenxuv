"""No files, encoders, speech models or real footage needed."""
from pathlib import Path
import sys,unittest,copy,json
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'runtime')]
import rhythm217 as rhythm,ensemble212,creative21

def shot(kind,at=0,n=45):
    e=dict(take='T',at=at,start=at,end=at+n,first=0,last=0,focus='compose',
        layout19=dict(presentation='auto',captions=[],notes=[]),layers=[],pulse={'design':'sample'},
        lines=[[at/30,(at+n)/30,'看这里']])
    if kind=='camera':
        e['layout19']['direction207']=dict(camera=dict(start=0,end=n-1),mode='靠近')
    elif kind=='reaction':e['intent']='reaction'
    elif kind!='quiet':
        e['stack212']=dict(mode='performance',kind=kind,start=2,end=n-2,anchor=n//2,
            ink='#FFEED0',word='产品',review=[],layers=[],declined=[])
        if kind=='shape':e['stack212']['impact216']=dict(style='settle',gain=.15,reserve=53)
    return e

def plan(es):
    rhythm.arrange(es)
    return [e['rhythm217']['choice'] for e in es]

class Rhythm(unittest.TestCase):
    def test_reserve_later_peak(self):
        self.assertEqual(plan([shot('camera')]),['accent'])
        events=[shot('camera'),shot('shape',45)]
        self.assertEqual(plan(events),['rest','accent'])
        self.assertNotIn('direction207',events[0]['layout19'])
    def test_rest_when_nothing_to_explain(self):
        self.assertEqual(plan([shot('quiet',i*60) for i in range(20)]),['rest']*20)
    def test_continuous_pair_and_original_sound(self):
        events=[shot('shape'),shot('tool',45),shot('reaction',90)]
        events[1]['stack212'].update(carry=True,ink='#FFCCAA')
        saved=[(e['lines'],e['start'],e['end']) for e in events]
        self.assertEqual(plan(events),['accent','accent','rest'])
        self.assertEqual(events[0]['stack212']['ink'],events[1]['stack212']['ink'])
        self.assertEqual(saved,[(e['lines'],e['start'],e['end']) for e in events])
        self.assertFalse(any(e.get('sound_cues') for e in events))
    def test_orphaned_link(self):
        e=shot('tool');e['stack212']['carry']=True
        self.assertEqual(plan([e]),['rest'])
        self.assertNotIn('stack212',e)
    def test_protected(self):
        for extra in [dict(actions=['zoom']),dict(layers=[dict(op='privacy')]),dict(_manual19=True),
                      dict(proof19=['x']),dict(screen212={'source':'S'}),dict(auto_direct=False),dict(visual_span=[1,2])]:
            e=dict(shot('camera'),**extra)
            before=copy.deepcopy(e)
            self.assertEqual(plan([e]),['keep'])
            e.pop('rhythm217')
            self.assertEqual(before,e)
    def test_too_dense(self):
        e=shot('camera')
        e['lines']=[[0,.7,'这句话的信息量本来就比较大']]
        self.assertEqual(plan([e]),['rest'])
    def test_no_repeated_closeups(self):
        es=[shot('shape',i*40,40) for i in range(8)]
        ops=plan(es)
        self.assertIn('rest',ops)
        self.assertNotIn('accent accent',' '.join(ops))
        self.assertEqual(rhythm.summary(es)['rest'],ops.count('rest'))
    def test_recovered_after_gap(self):
        self.assertEqual(plan([shot('camera'),shot('quiet',45,240),shot('camera',285)]),['accent','rest','accent'])
    def test_quiet_caption_reconstituted(self):
        e=shot('camera')
        e['intent']='reaction'
        e['layout19']['captions']=[dict(text='看这里',cx=540,cy=1424,headline_only=True,runs207=[1])]
        self.assertEqual(plan([e]),['rest'])
        c=e['layout19']['captions'][0]
        self.assertNotIn('headline_only',c)
        self.assertNotIn('runs207',c)
        self.assertEqual(c['text'],'看这里')
    def test_deterministic_and_explained(self):
        es=[shot('camera'),shot('shape',45)]
        twin=copy.deepcopy(es)
        self.assertEqual(plan(es),plan(twin))
        self.assertEqual(es,twin)
        d={}
        ensemble212.finish(es[0],d)
        self.assertEqual(d['chosen'],'留白')
        self.assertTrue(d['rhythm217']['reason'])
        json.dumps(d)

    def test_protected_peak_softens_next_product(self):
        a,b=shot('camera'),shot('shape',45)
        a['_manual19']=True
        self.assertEqual(plan([a,b]),['keep','trace'])
        self.assertEqual(b['stack212']['impact216']['gain'],0.)
        self.assertEqual(b['stack212']['impact216']['style'],'trace')
    def test_semantic_boundary(self):
        es=[shot(k,i*45) for i,k in enumerate(['camera','shape','reaction','camera','shape'])]
        plan(es)
        self.assertEqual([e['rhythm217']['section'] for e in es],[1,1,1,2,2])
        self.assertEqual([e['rhythm217']['focus_shot'] for e in es],[2,2,2,5,5])
    def test_reference_bounded(self):
        for ref,value in [(12,.76),(180,1.32),(None,1.),(600,1.)]:
            e=shot('shape')
            e['reference_frames']=ref
            plan([e])
            self.assertEqual(e['rhythm217']['pace_scale'],value)
    def test_evidence_is_not_an_optional_effect(self):
        e=shot('shape')
        e['stack212']['mode']='document'
        e['stack212']['kind']='cluster'
        original=copy.deepcopy(e['stack212'])
        self.assertEqual(plan([e]),['keep'])
        self.assertEqual(original,e['stack212'])
    def test_mixed_section(self):
        es=[shot(k,i*45) for i,k in enumerate(['camera','camera','shape','tool','reaction','camera','quiet','shape','reaction'])]
        es[3]['stack212']['carry']=True
        self.assertEqual(plan(es),['rest','rest','accent','accent','rest','rest','rest','accent','rest'])

