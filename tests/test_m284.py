"""No media decodes, audio synthesis, video generation, network or app access."""
import sys,unittest,copy,tempfile,json
from unittest.mock import patch
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'runtime')]
import intent26,host255,studio,creative21,editorial28,narrative284 as n

def evt(src,k='text',label='输入想看的路线',start=0,duration=75,number=1):
    return dict(id=src+'.'+str(number),sample=[start,start+duration],region=[0,0,1,1],
                labels=[[label,[.1,.2,.3,.1]]],kind=k,change=start+23,onsets=[start+23],
                verified_frames=duration)
def source(*events):
    return dict(duration=18,scanned=18,w=1200,h=902,color='ready',events=list(events))
def scene(*voice):
    if not voice:voice=('我想试试看这一段效果',)
    v=evt('S2',label='回家那条路还记得吗')
    v.update(lost=['00:02/00:30'],delta=['00:03/00:30'])
    return dict(source_only21=True,takes={'A':dict(lines=[[2*i,2*i+1.7,t] for i,t in enumerate(voice)])},
                screens212={'S1':source(evt('S1')),'S2':source(v)})
def plan(data,request='分享这次体验',notes=None,**kwargs):
    p=intent26.understand(dict(action='auto',user_request=request,speakers=['speaker.mp4'],screens=['demo.mp4']))
    st=dict(shots=[dict(take='A',first=i,last=i,focus='compose',intent='explain',captions=[t],
                   seen='真实原声与原画',why='保留实拍记录中能听清的原话',demo=None,reason=None,cue='none')
             for i,(_,_,t) in enumerate(data['takes']['A']['lines'])])
    n.arrange(data,st,dict(observations284=notes or [],**kwargs),p)
    return st
def note(key,role,group='g'):
    return dict(id=key,kind=role,privacy='clear',group=group,seen='预览窗里有一条山路')
def roles(st):
    return [s.get('insert284',{}).get('role','speech') for s in st['shots']]

class WholeStory(unittest.TestCase):
    def test_no_order_template(self):
        d=scene()
        self.assertEqual(roles(plan(d)),['speech','case','step'])
        d['screens212']=dict(reversed(d['screens212'].items()))
        self.assertEqual(roles(plan(d)),['speech','case','step'])
        self.assertEqual(roles(plan(d,'开头展示成片，然后分享教程')),['case','speech','step'])
        self.assertEqual(roles(plan(d,'先展示教程，再放案例')),['step','speech','case'])
    def test_negative(self):
        self.assertNotIn('step',roles(plan(scene(),'分享案例，不要教程')))
        self.assertNotIn('case',roles(plan(scene(),'只展示教程，不用案例')))
        self.assertEqual(roles(plan(scene(),'只保留口播')),['speech'])
        self.assertEqual(roles(plan(scene(),'先不剪辑')),['speech'])
    def test_interleave(self):
        st=plan(scene('给你看一下实际效果','输入自己的目的地','我喜欢回家这条路'))
        self.assertEqual(roles(st),['speech','case','speech','step','speech'])
        self.assertEqual([s['first'] for s in st['shots'] if s['take']=='A'],[0,1,2])
    def test_method_leads_if_voice_leads(self):
        st=plan(scene('输入目的地','再看这段效果'))
        self.assertEqual(roles(st),['speech','step','speech','case'])
    def test_overlap_exclusion(self):
        d=scene()
        d['screens212']['S1']['events'].append(evt('S1',start=30,number=2))
        rows=[dict(id='S1.1',skip=True)]
        self.assertNotIn('step',roles(plan(d,notes=rows)))
        self.assertNotIn('S1',n.speech_sources(d,dict(observations284=rows),{})['screens212'])
    def test_preserve_qualification(self):
        st=plan(scene('先看效果','不过细节还得我自己调整'))
        self.assertEqual(roles(st)[:2],['speech','speech'])
    def test_manual_scope(self):
        d=scene()
        d['source_only21']=False
        self.assertEqual(roles(plan(d)),['speech'])
        d=scene(*(['一段实拍']*12))
        self.assertEqual(roles(plan(d)),['speech']*12)
    def test_cannot_trust_name(self):
        d=scene()
        d['screens212']['S2']=source()
        d['screens212']['S2']['filename']='成片已导出.mp4'
        self.assertIn('case',plan(d,'介绍案例和教程')['narrative284']['missing'])
    def test_budget(self):
        st=plan(scene(),'介绍案例和教程',seconds=5)
        self.assertLessEqual(st['estimated_s'],5)
        self.assertTrue(st['narrative284']['missing'])
    def test_private_or_changed(self):
        for change in [dict(region=[.15,0,.85,1]),dict(verified_frames=4),dict(labels=[['验证码',[]]]),
                       dict(onsets=[]),dict(sample=[0,1200])]:
            d=scene()
            d['screens212']['S2']['events'][0].update(change)
            self.assertNotIn('case',roles(plan(d)))
    def test_unknown_color_or_not_scanned(self):
        for change in [dict(color='blocked'),dict(scanned=.2)]:
            d=scene()
            d['screens212']['S2'].update(change)
            self.assertNotIn('case',roles(plan(d)))
    def test_skip_and_retry(self):
        d=scene()
        d['screens212']['S3']=source(evt('S3',label='普通画面'))
        st=plan(d,notes=[dict(id='S2.1',skip=True),note('S3.1','case')])
        self.assertEqual([x['take'] for x in st['shots']],['A','S3','S1'])
        self.assertIn(['S2.1','excluded'],st['narrative284']['changes'])
    def test_observation_bounds(self):
        r=note('S2.1','case')
        for rows in [[dict(r,start=10)],[dict(r,privacy='unknown')],[dict(r,seen='账号密码是多少')],
                     [dict(r,seen='已经安装成功')],[r,r],[dict(r,id='other')],[dict(r,kind='cut')]]:
            with self.assertRaises(ValueError):plan(scene(),notes=rows)
    def test_real_role_pair(self):
        d=scene()
        d['screens212']['S3']=source(evt('S3',label='交付界面'))
        st=plan(d,notes=[note('S3.1','context'),note('S2.1','case')])
        self.assertEqual(roles(st),['speech','context','case','step'])
        st=plan(d,notes=[note('S3.1','context','other'),note('S2.1','case')])
        self.assertNotIn('context',roles(st))
    def test_transfer_and_order(self):
        d=scene()
        d['screens212']['S1']['events'].extend([evt('S1','transfer','提交这条路线',80,60,2),
                                               evt('S1','mode','上传资料',150,60,3)])
        st=plan(d,'分享案例和教程，到发送为止')
        self.assertEqual([x['id'] for x in st['narrative284']['plan']],['S2.1','S1.1','S1.2'])
        self.assertIn('send',plan(scene(),'教程到发送为止')['narrative284']['missing'])
    def test_non_ocr_window(self):
        import numpy as np
        frames=[(i*2,np.random.default_rng(i).integers(40,102,(72,128,3),'uint8')) for i in range(10)]
        sampled=n.sample(frames,[[] for _ in frames],0,5)
        self.assertTrue(sampled)
        self.assertFalse(n.sample(frames,[[dict(text='身份证号')] for _ in frames],0,5))
        d=scene()
        item=sampled[0][0]
        d['screens212']['S3']=dict(source(),visual284=[dict(item,id='S3.V1')],w=720,h=1280)
        self.assertNotIn('S3',[s['take'] for s in plan(d)['shots']])
        item.update(tokens=['回家那条路还记得吗'],id='S3.V1')
        d['screens212']['S3']['visual284']=[item]
        st=plan(d)
        self.assertEqual([s['take'] for s in st['shots']],['A','S3','S1'])
        item['witnesses']=[0,100]
        self.assertNotIn('S3',[s['take'] for s in plan(d)['shots']])
    def test_compile_and_qa(self):
        d=scene()
        st=plan(d)
        events=studio.decisions(d,st['shots'])
        self.assertEqual(events[1]['lines'],[])
        self.assertEqual(events[1]['cue'],'none')
        self.assertEqual(editorial28.live_report(d,st['shots'],[])['beats'][1]['picture'],'display')
        for s in st['shots'][1:]:
            saved=s['visual_span']['start']
            s['visual_span']['start']=saved+2
            with self.assertRaises(ValueError):studio.decisions(d,st['shots'])
            s['visual_span']['start']=saved
        with self.assertRaises(ValueError):studio.decisions(d,st['shots']+st['shots'][-1:])
    def test_review(self):
        st=plan(scene())
        audit=dict(estimated_frames=204,compiled_shots=[dict(take='A')],preview_keyframes=[],aesthetic_audit=dict(passed=True))
        for q in st['narrative284']['plan']:
            a,b=q['span']
            audit['compiled_shots'].append(dict(take=q['source'],insert284=st['shots'][q['shot']-1]['insert284'],
                                                  decision20=dict(source_range=[a,b])))
            for f in [a,q['peak'],b-1]:
                audit['preview_keyframes'].append(dict(shot=q['shot'],take=q['source'],source_s=round(f/30,2)))
        self.assertFalse(n.review(st,audit)['missing'])
        audit['preview_keyframes'].pop()
        audit.update(review284=n.review(st,audit),job='prev',observe_job='source',status='m18_preview_ready')
        self.assertFalse(audit['aesthetic_audit']['passed'])
        host255.hint(audit,'create')
        self.assertEqual(audit['next255']['job'],'source')
        self.assertEqual(audit['next255']['phase'],'m18_preview')
    def test_ordered_visual_match(self):
        a='f0'*20
        b='cc'*20
        self.assertFalse(n.sequence_match([[0,a],[20,a]],[[0,a],[20,a]]))
        self.assertFalse(n.sequence_match([[0,a],[20,b]],[[0,b],[20,a]]))
        d=scene()
        for key,ratio,at in [('S3',.5625,15),('S4',1.6,90)]:
            window=dict(kind='visual',id=key+'.V1',sample=[at,at+60],change=at+30,
                        witnesses=list(range(at,at+61,15)),region=[0,0,1,1],tokens=[],
                        track=[[at,a],[at+30,b]])
            d['screens212'][key]=dict(source(),w=ratio*1000,h=1000,visual284=[window])
        s=plan(d)['narrative284']['plan']
        self.assertEqual([(x['source'],x['basis']) for x in s if x['role']=='case'],[('S3','sequence')])
    def test_no_filler(self):
        self.assertIn('duration_short',plan(scene(),'做个50秒的介绍')['narrative284']['missing'])
        self.assertNotIn('duration_short',plan(scene(),'做个50秒以内的介绍')['narrative284']['missing'])
    def test_flash_path_and_local_retry(self):
        import flash18,render_book,media_color,screen212,approval188
        from types import SimpleNamespace
        d=scene()
        d['screens212']['S3']=copy.deepcopy(d['screens212']['S2'])
        d['takes']['A'].update(words=[[]],duration=2,creative_moments=[],scene_summary={})
        d['screens212']['S3']['events'][0]['id']='S3.1'
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            obs=root/('a'*32)
            folder=obs/'studio'
            folder.mkdir(parents=True)
            (folder/'index.json').write_text(json.dumps(d),'utf8')
            (folder/'scenes18.json').write_text('{}','utf8')
            skill=root/'test.txt'
            skill.write_text('local test','utf8')
            p=intent26.understand(dict(action='auto',user_request='做个分享，展示案例和教程',
                                     speakers=['voice.mp4'],screens=['sample.mp4']))
            name=obs.name
            cfg=dict(files={},chains={},studio_dir=str(folder),source_only21=True,project='test',
                     observation212=screen212.fingerprint(folder),intent26=p,skill_hash=media_color.sha256(skill),
                     source_hashes={str(skill):media_color.sha256(skill)})
            render_book.store(obs/'m18_session.json',cfg)
            render_book.store(obs/'result.json',dict(lane='18',observe_job=name))
            args=dict(action='m18_preview',job=name,skill_path=str(skill))
            params,_=flash18.validate_request(None,args,root)
            self.assertEqual(roles(params['auto_story']),['speech','case','step'])
            env=SimpleNamespace(bind_project=lambda name:SimpleNamespace(key=name))
            def fake_run(out,**kw):
                shots=kw['shots']
                events=studio.decisions(d,shots)
                compiled=[];marks=[]
                for i,e in enumerate(events,1):
                    meta=e.get('insert284')
                    row=dict(shot=i,take=e['take'],insert284=meta)
                    if meta:
                        row['decision20']=dict(source_range=[e['start'],e['end']])
                        for f in (e['start'],e['beat206']['peak'],e['end']-1):
                            marks.append(dict(shot=i,take=e['take'],source_s=round(f/30,2)))
                    compiled.append(row)
                bad=shots[1]['take']=='S2'
                stamp=dict(shots=approval188.shots_key(shots),inputs=approval188.inputs(kw,folder),visual='mock')
                info=dict(estimated_frames=210,approval=stamp,compiled_shots=compiled,preview_keyframes=marks,
                    aesthetic_audit=dict(passed=not bad,issues=[dict(shot_index=1,severity='error')] if bad else []))
                (out/'preview.json').write_text(json.dumps(info),'utf8')
                (out/'preview.jpg').write_bytes(b'mock')
            with patch('teach_bridge.run',side_effect=fake_run) as worker:
                result,_=flash18._process(env,params,root,lambda *args:None,obs,cfg,folder)
            self.assertEqual(worker.call_count,2)
            self.assertEqual(result['review284']['retry'],[['S2.1','S3.1']])
            self.assertEqual(result['review284']['missing'],[])
            prev=root/('b'*32)
            prev.mkdir()
            render_book.store(prev/'result.json',result)
            submit=dict(args,action='m18_perform',job=prev.name,approved=True)
            final,_=flash18.validate_request(None,submit,root)
            self.assertEqual(final['shots'][1]['take'],'S3')
            with self.assertRaises(ValueError):
                flash18.validate_request(None,dict(submit,approved=False),root)
            with self.assertRaises(ValueError):
                flash18.validate_request(None,dict(submit,shots=params['shots']),root)
    def test_mixed_in_memory(self):
        import numpy as np,layout19,review20
        d=scene()
        shots=plan(d)['shots']
        events=studio.decisions(d,shots)
        cfg=dict(files={'A':'voice'},font=str(layout19.FONT),limit=26)
        with tempfile.TemporaryDirectory() as folder,patch('studio.sp.check_output',return_value=np.zeros(2*48000,'f').tobytes()) as audio,patch('frames207.stage'):
            count=studio.mix(cfg,events,Path(folder))
            self.assertEqual(audio.call_count,1)
            self.assertEqual(count,events[0]['end']+150)
        with patch('layout19.samples',return_value=[np.zeros((1920,1080,3),'uint8')]*3):
            layout19.prepare(cfg,d,events)
            review20.review(events,{})
            trace=creative21.trace(events,d)
            self.assertEqual(len(trace),3)
            self.assertEqual(events[1]['decision20']['source_range'],[0,75])

if __name__=='__main__':unittest.main()
