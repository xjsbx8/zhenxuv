"""Offline, deterministic M21.2 regressions. No credentials, history, or original media."""
import copy, json, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'runtime')]
import cv2 as cv
import numpy as np
import actions18
import approval188
import creative21
import ensemble212 as plan
import panel212
import screen212 as evidence
import speech212


class Groups(unittest.TestCase):
    def setUp(self):
        self.available=['person_outline','parallax_drift','local_dof','token_emphasis',
                'object_showcase','hand_follow_pop','multi_object_array','sudden_freeze',
                'behind_giant_type','detail_focus','before_after_split','action_match_cut']
        self.m=dict(sentence_index=0,executable_actions=self.available,has_hand_motion=True,
                    has_verified_object=False)
        self.take=dict(creative_moments=[self.m],scene_summary=dict(matte_coverage=.5))
        self.data=dict(takes=dict(A=self.take))
        self.s=dict(take='A',first=0,last=0,lines=[[0.,2.,'看一下手感']])
    def apply(self,*actions):
        creative21.attach(self.data,[self.s],[dict(take='A',first=0,actions=list(actions))])
    def test_group_compiles_coalesced_depth_and_caption(self):
        self.apply('person_outline','parallax_drift','token_emphasis')
        layers,_,sfx=actions18.compile_shot_actions(self.s,dict(creative_moments=[self.m],person=dict(matte_coverage=.5)))
        self.assertEqual([l['op'] for l in layers],['depth','type'])
        self.assertTrue(layers[0]['edge'])
        self.assertFalse(sfx)
    def test_reject_conflicting_instructions(self):
        for actions in ((),('unknown',),('detail_focus','parallax_drift'),
                ('token_emphasis','behind_giant_type'),('token_emphasis','token_emphasis'),
                ('sudden_freeze','person_outline'),('parallax_drift','local_dof','token_emphasis','person_outline'),
                ('hand_follow_pop','token_emphasis'),('action_match_cut',),('before_after_split',)):
            with self.subTest(actions=actions),self.assertRaises(ValueError):self.apply(*actions)
            self.assertNotIn('actions',self.s)
    def test_per_sentence_evidence(self):
        self.m.update(has_hand_motion=False)
        for name in ('object_showcase','hand_follow_pop','multi_object_array'):
            with self.assertRaises(ValueError):self.apply(name)
        self.take['scene_summary']['matte_coverage']=.98
        with self.assertRaises(ValueError):self.apply('person_outline')
        self.m.update(has_verified_object=True,active_objects=[dict(track_id='x',box=[0,0,.2,.3])]*2)
        with self.assertRaises(ValueError):self.apply('multi_object_array')
    def test_only_verified_track_can_be_composed(self):
        good=dict(track_id='real',category='bottle',box=[.2,.3,.2,.35],showcase_t=.9,verified206=True)
        other=dict(good,track_id='fake',box=[.3,.4,.2,.2],verified206=False)
        self.m.update(has_verified_object=True,span=[.25,2.],active_objects=[other,good,good])
        self.assertNotIn('multi_object_array',actions18.filter_executable_actions(self.m,{}))
        with self.assertRaises(ValueError):self.apply('multi_object_array')
        self.apply('object_showcase')
        scene=dict(creative_moments=[self.m])
        layers,_,_=actions18.compile_shot_actions(self.s,scene)
        self.assertEqual([l['rect'] for l in layers if l['op']=='crop'],[good['box']])
        self.s['lines'][0][0]=1.0
        with self.assertRaises(ValueError):actions18.compile_shot_actions(self.s,scene)

    def test_cannot_borrow_other_sentence_or_private_object(self):
        opts=actions18.filter_executable_actions(dict(has_hand_motion=False),dict(has_hand_motion=True,
                has_verified_object=True,objects=[{},{}]))
        for name in ('multi_object_array','object_showcase','hand_follow_pop','action_follow','evidence_magnify'):
            self.assertNotIn(name,opts)
        good=dict(track_id='real',category='bottle',box=[.2,.3,.2,.35],showcase_t=.9,verified206=True)
        for bad in (dict(verified206=False),dict(ocr_labels=['text']),dict(category='phone'),
                    dict(showcase_t=2),dict(box=[.8,.8,.5,.5]),dict(box=[0.,0.,float('nan'),.2])):
            self.m.update(has_verified_object=True,span=[.25,2.],active_objects=[dict(good,**bad)])
            self.assertFalse(actions18.verified_targets212(self.m))
            with self.assertRaises(ValueError):self.apply('object_showcase')

    def test_reject_stale_moment(self):
        self.apply('token_emphasis')
        with self.assertRaises(ValueError):
            actions18.compile_shot_actions(self.s,dict(creative_moments=[dict(self.m,sentence_index=1)]))
    def test_atomic_batch(self):
        another=dict(self.s,first=1)
        with self.assertRaises(ValueError):
            creative21.attach(self.data,[self.s,another],[dict(take='A',first=0,action='token_emphasis'),
                                                       dict(take='A',first=1,action='parallax_drift')])
        self.assertNotIn('actions',self.s)
    def test_protected_shots(self):
        for field,value in (('declined20','hold'),('document_context',True),('intent','pause'),
                            ('auto_direct',False),('presentation','classic'),('visual_span',[0,20]),
                            ('proof19',['P']),('picture_take','X'),('layers_json','[{}]')):
            self.s[field]=value
            with self.subTest(key=field),self.assertRaises(ValueError):self.apply('token_emphasis')
            self.s.pop(field)


def row(s,x=.36,y=.2,w=.19):
    return dict(text=s,x=x,y=y,w=w,h=.05)


def event(kind='mode',at=50,label='云端工作台',idx='S01.01',y=.27):
    return dict(id=idx,kind=kind,region=[0.,0.,1.,1.],sample=[at-25,at+32],change=at,verified_frames=57,
                labels=[[label,[.38,y,.31,.04]]],lost=[],onsets=[at],moved=label if kind=='transfer' else '')


def source(items):
    return dict(chain='',w=1920,h=1080,duration=12,color='ready',events=items,withheld=0,scanned=12)


def story(screens,lines):
    data=dict(screens212=screens,takes={'A':dict(lines=[[i*3,i*3+3,s] for i,s in enumerate(lines)])})
    return data,dict(shots=[dict(take='A',first=i,last=i,captions=[s]) for i,s in enumerate(lines)])


class Screen(unittest.TestCase):
    def test_privacy_and_busy_states(self):
        for text in ('手机号13800000012','联系人列表','api_key','验证码','保存失败','任务加载中'):
            with self.subTest(text=text):
                self.assertIsNone(evidence.visible_region([[row(text)]]*3))
        self.assertIsNone(evidence.visible_region([[row('保存失败',.03,w=.1)],[],[]]))
        self.assertIsNone(evidence.visible_region([[row('验证码',.03,w=.1)]]*3))
    def test_static_sidebar_is_never_in_source_crop(self):
        seen=[row('保存失败',.04,w=.14),row('正常画面',.5,w=.2)]
        allowed=evidence.visible_region([seen]*4)
        self.assertGreater(allowed[0],.18)
        self.assertFalse(evidence._inside(seen[0],allowed))
        self.assertTrue(evidence._inside(seen[1],allowed))
    def test_match_requires_intent_and_named_target(self):
        s=event()
        self.assertEqual(evidence._candidate('切换到云端工作台',s)['onset'],50)
        for t in ('切换到工作','切换到另一个平台','不用切换到云端工作台','切换到云端工作台成功',
                  '切换到云端工作台再切换到云端工作台','请搜索云端工作台'):
            self.assertIsNone(evidence._candidate(t,s),t)
        s['lost']=['云端工作台']
        self.assertIsNone(evidence._candidate('切换到云端工作台',s))
    def test_tie_and_verified_witness(self):
        screens={'S01':source([event()]),'S02':source([event(idx='S02.01')])}
        d,s=story(screens,['切换到云端工作台'])
        evidence.bind(d,s,{})
        self.assertEqual(s['screen_review212'][0]['status'],'ambiguous')
        ask=dict(take='A',line=0,event='S02.01',seen='云端工作台',privacy='clear')
        for bad in [dict(ask,seen='不存在的字'),dict(ask,privacy='unknown'),dict(ask,start=123),
                    dict(ask,line=True),dict(ask,event='S99')]:
            with self.assertRaises(ValueError):evidence.bind(d,s,dict(screens212=[bad]))
        evidence.bind(d,s,dict(screens212=[ask]))
        self.assertEqual(s['shots'][0]['screen212']['source'],'S02')
    def test_prevent_cherry_picking_and_duplicates(self):
        candidates={'S01':source([event()])}
        d,s=story(candidates,['切换到云端工作台','切换到云端工作台'])
        evidence.bind(d,s,{})
        self.assertEqual(s['screen_review212'][-1]['status'],'order')
        d,s=story(candidates,['切换到云端工作台'])
        s['shots'][0]['captions']=['切换到编辑器']
        evidence.bind(d,s,{})
        self.assertNotIn('screen212',s['shots'][0])
        for key in ('document_context','declined20','proof19','actions','motion20','space20'):
            d,s=story(candidates,['切换到云端工作台'])
            s['shots'][0][key]=True
            evidence.bind(d,s,{})
            self.assertNotIn('screen212',s['shots'][0])
    def test_hidden_tie_and_fair_budget(self):
        pool=[(22-i,'A',event(at=50+i),[]) for i in range(12)]+[(1,'B',event(),[])]
        a,b=evidence._reserve(pool,3)
        self.assertEqual({i[1] for i in a},{'A','B'})
        self.assertEqual(len(a)+len(b),len(pool))
        screens={'S01':dict(source([event()]),unresolved=[event()])}
        d,s=story(screens,['切换到云端工作台'])
        evidence.bind(d,s,{})
        self.assertNotIn('screen212',s['shots'][0])
    def test_prompt_needs_observed_sequence(self):
        text='请把这本说明书改成简明的介绍'
        m=event()
        t=event('text',150,text,'S01.02',.78)
        u=event('transfer',250,text,'S01.03',.15)
        for seq,ok in (([m,t,u],True),([t,u],False),([m,t],False),([m,u,t],False),
                ([m,t,dict(u,moved='把天空调成蓝色')],False),([m,t,dict(u,region=[.2,0,.8,1])],False)):
            d,s=story({'S01':source(seq)},['切换到云端工作台','接下来给它这行指令'])
            evidence.bind(d,s,{})
            self.assertEqual('screen212' in s['shots'][1],ok)
            if ok:self.assertEqual(s['shots'][1]['screen212']['kind'],'text')
    def test_observation_binding(self):
        with tempfile.TemporaryDirectory() as folder:
            for name in ('index.json','scenes18.json','screen212.jpg'):
                (Path(folder)/name).write_bytes(b'original')
            sess=dict(studio_dir=folder,files={'S01':'a.mp4'},observation212=evidence.fingerprint(folder))
            evidence.verify_index(sess)
            (Path(folder)/'screen212.jpg').write_bytes(b'changed')
            with self.assertRaises(ValueError):evidence.verify_index(sess)
            del sess['observation212']
            with self.assertRaises(ValueError):evidence.verify_index(sess)
    def test_color(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder)/'index.json').write_text(json.dumps(dict(screens212={'S01':dict(color='pending')})))
            session=dict(studio_dir=folder)
            evidence.check_color(session,[])
            with self.assertRaises(ValueError):evidence.check_color(session,[dict(screen212=dict(source='S01'))])
    def test_aligned_local_change(self):
        # A desktop change outside the text box may not validate this event.
        w,h=240,180
        rng=np.random.default_rng(212)
        seq=np.full((57,h,w),190,np.uint8)
        e=event(at=25)
        e['labels'][0][1]=[.15,.25,.45,.22]
        seq[25:,120:,140:]=48
        with patch.object(evidence.subprocess,'check_output',return_value=seq.tobytes()):
            self.assertFalse(evidence.refine('unused',dict(w=w,h=h,chain=''),copy.deepcopy(e)))
        seq[29:,46:83,40:140]=rng.integers(0,255,(37,100),dtype=np.uint8)
        with patch.object(evidence.subprocess,'check_output',return_value=seq.tobytes()):
            self.assertTrue(evidence.refine('unused',dict(w=w,h=h,chain=''),e))
        self.assertEqual(e['onsets'],[29])


class Placement(unittest.TestCase):
    def test_alignment_retains_evidence_and_refuses_unseen_frames(self):
        self.assertIsNone(plan.sync_window(24,16,8,25,53))
        self.assertIsNone(plan.sync_window(85,81,25,50,80))
        self.assertIsNone(plan.sync_window(90,22,80,62,120))
        hits=0
        for n in range(30,166,7):
            for peak in range(18,71,4):
                for time in range(0,n,3):
                    w=plan.sync_window(n,time,10,peak,94)
                    if not w:continue
                    at,lo,hi,src,end=w
                    hits+=1
                    self.assertLessEqual(abs(time-at),6)
                    self.assertTrue(0<=lo<=at-6 and at+12<=hi<=n)
                    self.assertEqual(at-lo,peak-src)
                    self.assertEqual(end-src,hi-lo)
                    self.assertTrue(10<=src<end<=94)
                    self.assertFalse(0<lo<6 or 0<n-hi<6)
        self.assertGreater(hits,2500)
    def test_viewport_inside_on_multiple_ratios(self):
        for w,h in [(2048,1152),(720,1280),(1024,1024),(1800,930)]:
            for b in ([.02,.05,.18,.08],[.34,.3,.17,.04],[.65,.87,.34,.12]):
                s=dict(screen=[0,0,1080,716],target=b,zoom=1.52,settle=7,land=23)
                prev=0
                for i in range(40):
                    k,x,y,box=panel212.viewport(s,i,w,h)
                    self.assertGreaterEqual(k,prev)
                    prev=k
                    self.assertGreaterEqual(min(box),-.01)
                    self.assertLessEqual(box[0]+box[2],1080.01)
                    self.assertLessEqual(box[1]+box[3],716.01)
    def test_explicit_automatic_protections(self):
        for obj in (dict(document_context=True),dict(presentation='classic'),dict(layers=[dict(op='privacy')]),
                    dict(proof19=[{}]),dict(auto_direct=False),dict(declined20='hold'),
                    dict(visual_span=[0,90]),dict(_narrative20=dict(hold=True))):
            self.assertIsNotNone(plan._gated(obj))
    def test_voice_must_be_uniquely_timed(self):
        x=dict(start=225,first=4,captions=['然后切换到工作台'])
        x['_phrase']=[(ch,7.5+i/10,True) for i,ch in enumerate(x['captions'][0])]
        self.assertEqual(plan._voice(x,'切换',4),6)
        x['_phrase'][2]=('切',7.7,False)
        self.assertIsNone(plan._voice(x,'切换',4))
        x['captions'][0]='请切换后再切换'
        x['_phrase']=[(ch,7.5+i/10,True) for i,ch in enumerate(x['captions'][0])]
        self.assertIsNone(plan._voice(x,'切换',4))
    def test_approval_includes_handoff(self):
        e=dict(stack212=dict(start=12,end=42,cue=26),take='A01')
        baseline=approval188.visual_key([e])
        e['_draw212']={25:{'real'}}
        self.assertEqual(baseline,approval188.visual_key([e]))
        e['stack212']['cue']+=1
        self.assertNotEqual(baseline,approval188.visual_key([e]))
    def test_collision_never_suppressed_for_named_action(self):
        e=dict(focus='compose',start=0,end=100,lines=[],layout19={'captions':[]},
               screen212=dict(checked=True),intent='hold')
        with self.assertRaises(ValueError):plan.plan({}, {}, [e])
    def test_frame_level_audit(self):
        p=dict(mode='mixed',id='S01.01',start=5,end=10,review=[5,7,9],
               layers=[plan.layer('layer',op,5,10) for op in ('recording','subject_matte','source_blur')])
        e=dict(stack212=p)
        rows=[dict(shot=1,status='matched',event='S01.01')]
        self.assertEqual(plan.reconcile(rows,[e])[0]['status'],'declined')
        with self.assertRaises(ValueError):plan.verify_draw(e)
        for i in p['review']:plan.note(e,i,['recording212','subject_matte212','source_blur212'])
        plan.verify_draw(e)
        with self.assertRaises(ValueError):plan.verify_draw(e,True)
        for i in (6,8):plan.note(e,i,['recording212','subject_matte212','source_blur212'])
        plan.verify_draw(e,True)
        self.assertEqual(plan.coverage(e)['concurrent'],3)
        p.update(cue=7,anchor=8)
        row=plan.reconcile(rows,[dict(e,render212=plan.coverage(e))])[0]
        self.assertEqual((row['status'],row['delta_frames'],row['sample_count']),('composed',-1,5))
    def test_collision_and_recovery(self):
        e=dict(_tracking_rows=[dict(t=.5,face=dict(box=[.25,.2,.5,.4]),hands=[dict(index=[.5,.75])])])
        self.assertFalse(plan._clear(e,[420,820,240,54],10,20))
        self.assertFalse(plan._clear(e,[420,1420,240,54],10,20))
        self.assertTrue(plan._clear(e,[70,1420,280,54],10,20))
        self.assertFalse(plan._clear(e,[70,1560,280,54],10,20))


def held():
    e=dict(start=30,end=120,first=0,last=0,take='A01',at=0,focus='compose',
           layout19={'captions':[dict(box=[200,1400,680,60])]},
           lines=[[1,4,'看一下包装细节']],_phrase=[('看',1.8,True)])
    obj=dict(category='bottle',confidence=.86,hand_owner='viewer_left',samples=14,track_id='dense-01',
             measured20=[1.2+i*4/30 for i in range(14)])
    obj['trajectory']=[[t,.32,.51,.072,.078] for t in obj['measured20']]
    e['_shot_objects']=[obj]
    e['_tracking_rows']=[dict(t=i/15,face=dict(box=[.4,.2,.2,.2]),hands=[dict(index=[.29,.50])]) for i in range(45)]
    m=dict(has_verified_object=True,active_objects=[dict(category='bottle',track_id='obj-01',verified206=True,showcase_t=2.,
           box=[.284,.471,.072,.078])],sentence_index=0,text='看一下包装细节')
    return e,dict(takes={'A01':dict(creative_moments=[m])})


class Object(unittest.TestCase):
    def test_no_live_lens_for_unverified_neighbour(self):
        e,data=held()
        m=data['takes']['A01']['creative_moments'][0]
        m['active_objects'][0]['verified206']=False
        self.assertFalse(plan._detail(e,e['_tracking_rows'],[m]))

    def test_no_object_for_a_bare_gesture_or_distant_track(self):
        for override in [dict(confidence=.26),dict(hand_owner=None),dict(ocr_labels=['private']),
                         dict(measured20=[]),dict(occlusion_gaps=[(1.5,2.2)]),
                         dict(category='mobile'),dict(trajectory=[[2.,.75,.75,.1,.10]])]:
            e,data=held()
            e['_shot_objects'][0].update(override)
            self.assertIsNone(plan.kinetic(e,data),override)
        e,data=held()
        e['_shot_objects']*=2
        self.assertIsNone(plan.kinetic(e,data))
    def test_verified_detail_uses_current_frame_only(self):
        e,index=held()
        plan.plan({},index,[e])
        p=e['stack212']
        self.assertEqual(p['mode'],'object')
        self.assertFalse(plan.validate(e))
        actor=panel212.Accent(e)
        x,y,w,h=p['box']
        center=(y+h//2,x+w//2)
        for i,value in enumerate((86,138,234)):
            frame=np.zeros((1920,1080,3),np.uint8)
            frame[895:1070,275:425]=value
            log=[]
            out=actor.draw(frame,p['anchor']+i,log.append,lambda *_:None)
            self.assertEqual(log,['live_detail212'])
            self.assertEqual(e.pop('_accent212').shape,(h,w,4))
            self.assertEqual(int(out[center][0]),value)
            self.assertEqual(int(frame[center][0]),0)
        self.assertIs(actor.draw(frame,p['start']-1,log.append,None),frame)
    def test_original_actor_pixels_and_motion_window(self):
        e,_=held()
        e.update(stack212=dict(mode='contact',start=1,end=41,sign=1),matte_frames=0)
        e['layout19']['interaction208']=dict(start=4,end=35,near=True,track=[[5,821,920],[35,851,931]])
        feed=panel212.Accent(e)
        alpha=np.zeros((1920,1080),np.float32)
        alpha[:,360:735]=1
        feed.net=lambda im:alpha.copy()
        frame=np.full((1920,1080,3),126,np.uint8)
        log=[]
        out=feed.draw(frame,16,log.append,lambda *_:None)
        self.assertIn('separation212',log)
        self.assertIn('background_drift212',log)
        self.assertIn('interaction208',log)
        self.assertTrue(np.array_equal(out[:,400:700],frame[:,400:700]))
        self.assertLess(int(out[600,20,0]),126)
        self.assertIs(feed.draw(frame,41,log.append,None),frame)
        feed.net=lambda im:np.zeros(alpha.shape,np.float32)
        with self.assertRaises(ValueError):feed.draw(frame,17,log.append,None)
        feed.close()


class Speech(unittest.TestCase):
    def test_never_drop_polarity_numerals_or_different_clause(self):
        full='今天介绍两个方法可以直接选择'
        self.assertTrue(speech212._prefix('今天介绍两个方法',full,full,.8))
        for text in ['今天介绍两个方法但不是','今天不介绍方法','今天介绍3个方法','今天介绍三个方法','今天介绍十个方法','换成其他的方法']:
            self.assertFalse(speech212._prefix(text,full,full,.9))
        self.assertFalse(speech212._prefix('今天介绍两个方法',full,full,.22))
    def test_repeat_confirmation(self):
        rng=np.random.default_rng(5)
        wave=rng.standard_normal(8000)
        sound=np.concatenate([wave,wave,rng.standard_normal(8000)])
        self.assertGreater(speech212.similarity(sound,(0,.5),(.5,1)),.95)
        self.assertLess(speech212.similarity(sound,(0,.5),(1,1.5)),.55)


class StateRetry(unittest.TestCase):
    def test_read_recovers_without_duplicate(self):
        import flash
        with tempfile.TemporaryDirectory() as tmp:
            q=Path(tmp)
            live={'job':q.name,'status':'running','start':flash.time.time()}
            (q/'request.json').write_text('{}',encoding='utf8')
            with patch.object(flash.book,'read',side_effect=[{}, {}, live]),patch.object(flash.time,'sleep'):
                self.assertEqual(flash._read_state(q,allow_new=True),live)
            with patch.object(flash.time,'sleep'),self.assertRaisesRegex(ValueError,'勿重复创建'):
                flash._read_state(q,allow_new=True)

    def test_unknown_or_changed_job(self):
        import flash
        with tempfile.TemporaryDirectory() as tmp:
            q=Path(tmp)
            self.assertEqual(flash._read_state(q,allow_new=True),{})
            with self.assertRaisesRegex(ValueError,'无此任务'):flash.state(q/'nonexistent')
            flash.write(q/'state.json',dict(job='other',status='ready',start=100))
            with self.assertRaisesRegex(ValueError,'不一致'):flash.state(q)

    def test_read_during_worker_exit(self):
        import flash
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            live=dict(job=p.name,status='running',start=flash.time.time()-30)
            complete=dict(live,status='ready',end=flash.time.time())
            with patch.object(flash.book,'read',side_effect=[live,{},complete]),patch.object(flash.time,'sleep'):
                self.assertEqual(flash.state(p),complete)

    def test_file_sharing_only(self):
        import flash
        transient=PermissionError()
        transient.winerror=32
        with patch.object(flash,'_atomic_write',side_effect=[transient,None]) as call,patch.object(flash.time,'sleep'):
            flash.write(Path('state.json'),{})
            self.assertEqual(call.call_count,2)
        with patch.object(flash,'_atomic_write',side_effect=PermissionError()) as call,self.assertRaises(PermissionError):
            flash.write(Path('state.json'),{})
        self.assertEqual(call.call_count,1)

    def test_start_failure_preserves_job_and_receipt(self):
        import flash
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            skill=root/'fixture'
            skill.write_text('directions',encoding='utf8')
            env=SimpleNamespace(ROOT=root,PROJECTS=root,RENDER_REV='x')
            args=dict(action='m18_observe',skill_path=str(skill),wait_seconds=0)
            with patch.object(flash,'request',return_value=(dict(action='m18_observe'),['v6'])), \
                 patch.object(flash.subprocess,'Popen',side_effect=OSError('launch failed')) as launch:
                failed=flash.command(env,args)
                self.assertEqual(failed['status'],'error')
                folder=root/'Flash'/failed['job']
                self.assertTrue(flash.book.valid(folder/'request.json'))
                self.assertEqual(flash.state(folder),failed)
                self.assertEqual(flash.command(env,args)['job'],failed['job'])
                self.assertEqual(launch.call_count,1)

    def test_replay_only_same_build_and_inputs(self):
        import flash
        with tempfile.TemporaryDirectory() as tmp:
            media=Path(tmp)/'take.mp4'
            media.write_bytes(b'abc')
            sig=(str(media),3,media.stat().st_mtime_ns)
            observe=dict(params=dict(action='m18_observe'),version='x',inputs=[sig,'v6'])
            perform=dict(params=dict(action='m18_perform'),version='x',inputs=['receipt',sig])
            for req in (observe,perform):
                flash._check_replay(req,'x')
                with self.assertRaisesRegex(ValueError,'引擎已变化'):flash._check_replay(req,'y')
            media.write_bytes(b'changed')
            for req in (observe,perform):
                with self.assertRaisesRegex(ValueError,'已变化'):flash._check_replay(req,'x')


if __name__=='__main__':
    unittest.main(verbosity=2)
