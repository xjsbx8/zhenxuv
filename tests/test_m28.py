"""M28 metadata fixtures. No media, network, generative services or rendering."""
import copy,json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'runtime')]
import agent,editorial28 as ed,direct26,intent26,story19,screen212,ensemble212
import potential263,vlog23_plan,bridge27,host255

def take(*lines):
    return dict(source_only21=True,takes={'A':dict(lines=[[i*2,i*2+1.8,t] for i,t in enumerate(lines)],
                    creative_moments=[],scene_summary={})})

def pool(data):
    return [dict(take=k,j=j,i=j,lo=l,hi=h,text=s,t=ed.clean(s),cost=h-l+.12)
            for k,v in data['takes'].items() for j,(l,h,s) in enumerate(v['lines'])]

def policy(raw):
    return intent26.understand(dict(user_request=raw))

class Editorial(unittest.TestCase):
    def setUp(self):
        raw='没想好选题，帮我剪一条轻松幽默的旅行片'
        self.req=dict(topic=raw,intent26=policy(raw),provided=list('abc'),excerpts=[direct26.EXCERPT])
        self.cards={k:dict(start=0,end=6,take=i,signature=[10+i*36]*9,fps=60,cy=.24,
                           quality=.82,energy=.3) for i,k in enumerate('abc')}
        self.facts=[dict(id=k,seen=s) for k,s in zip('abc',['站台上人很多','列车停在原地','车门缓缓关上'])]
        self.idea=dict(topic='站台上的时间',viewer='赶车时跑到站台却只能等',
            tension='赶车冲上站台',turn='列车停在原地',ending='车门关上，终于能歇一歇',
            arc='reflect',connection=dict(entry='赶车',answer='歇一歇',point='赶车的空当也能歇一歇',
                    alternatives=['赶车也能歇一歇']),
            readings=[dict(id='a',cue='站台',role='hook',meaning='着急',line='赶车到站台，列车倒先歇着了'),
                      dict(id='b',cue='停在',role='pivot',meaning='刚好能喘口气',line='你应该学会放慢脚步',
                           options28=['我倒能喘口气了','你们必须慢下来']),
                      dict(id='c',cue='车门',role='close',meaning='终于歇一歇',line='')])
    def compose(self):
        brief=potential263.choose(self.req,self.cards,dict(facts=self.facts,ideas=[self.idea]))
        return vlog23_plan.compose(self.req,self.cards,brief)
    def test_real_flow(self):
        plan=self.compose()
        first=plan['decision263']['selected']['resonance264']
        self.assertEqual(first['review28']['angle'],'reversal')
        self.assertIn('我倒能喘口气了',[''.join(c[-1]) for c in plan['captions']])
        self.assertEqual(plan['review28']['changes'][0]['choice'],1)
        self.assertEqual(plan['review28']['beats'][-1]['channel'],'picture')
        self.assertFalse(plan['sfx'])
    def test_change_one_fact(self):
        self.compose()
        self.facts[1]['seen']='列车已经驶离'
        with self.assertRaises(ValueError):self.compose()
    def test_direct_fallback(self):
        self.idea['readings'][0]['line']='你们必须赶车到站台'
        self.assertEqual(self.compose()['decision263']['selected']['resonance264']['line'],'赶车也能歇一歇')
    def test_no_scolding_fallback(self):
        self.idea['readings'][1].pop('options28')
        with self.assertRaisesRegex(ValueError,'b 正文'):self.compose()
    def test_options_never_edit_rest(self):
        self.idea['readings'][-1]['options28']=['改了']
        with self.assertRaises(ValueError):self.compose()
    def test_unearned_analogy(self):
        c=self.idea['connection']
        self.idea['readings'][0]['line']='赶车冲上站台，进入冷静期'
        c['analogy']=dict(concept='冷静期',field='制度',mapping='冲上站台又停在原地，像被迫进入冷静期',
                          limit='车站没有真的规定等待期限')
        self.assertTrue(self.compose()['decision263']['selected']['resonance264']['association'])
        self.req['intent26']=policy('帮我剪旅行片，不要玩梗')
        self.assertFalse(self.compose()['decision263']['selected']['resonance264']['association'])
    def test_fixed_topic(self):
        self.req['intent26']=policy('主题是赶车，帮我剪旅行片')
        obs=[dict(f,**{k:v for k,v in r.items() if k not in ('cue','id')})
             for f,r in zip(self.facts,self.idea['readings'])]
        args={k:self.idea[k] for k in ('tension','turn','ending','arc')}
        b=direct26.compile_facts(self.req,self.cards,dict(args,observations=obs))
        self.assertEqual(b['observations'][1]['line'],'我倒能喘口气了')
    def test_no_unrequested_generation(self):
        self.assertTrue(policy('先不剪辑，只给我清晰的表达方案')['plan_only'])
        self.assertFalse(policy('剪口播')['sfx'])
        self.assertEqual(ed.capabilities()['extra_calls'],0)
    def test_privacy_and_numbers(self):
        self.idea['readings'][1]['options28']=['我倒能喘口气了500次','留下你的手机号']
        with self.assertRaises(ValueError):self.compose()
    def test_conservative_duplication(self):
        self.assertTrue(ed.duplication('打开文件夹','鼠标打开文件夹后选择文档'))
        for s in ['不要打开文件夹','为什么打开文件夹','我想打开文件夹','打开文件夹2']:
            self.assertFalse(ed.duplication(s,'打开文件夹1'))
    def test_optional_redundancy(self):
        row=dict(id='k',role='build',meaning='备份作业',seen='在桌面双击打开文件夹',line='双击打开文件夹')
        self.assertFalse(ed.revise([row],'',{})[0][0]['line'])
        for raw in ['逐字保留','详细教程']:
            self.assertEqual(ed.revise([row],raw,ed.preferences(raw))[0][0]['line'],row['line'])
    def test_safety(self):
        row=dict(id='k',role='build',seen='亲人去世',meaning='我想念他',line='哈哈笑死我了',options28=['我想念他'])
        self.assertEqual(ed.revise([row],'',{})[0][0]['line'],'我想念他')
        self.assertIn('shame',ed.flags('你连这个都不会'))
        self.assertIn('promise',ed.flags('保证成功'))
    def test_order_invariant(self):
        a=self.compose()
        self.idea['readings'].reverse()
        self.facts.reverse()
        self.assertEqual(self.compose(),a)
    def test_no_invented_relationships(self):
        self.idea['readings'][1]['options28']=['我朋友终于能喘口气了','等了十年能喘口气了']
        with self.assertRaisesRegex(ValueError,'unverified_claim'):self.compose()
    def test_no_lost_boundary(self):
        r=dict(id='x',role='pivot',line='你必须记住这里只支持预览',meaning='预览',seen='预览画面',
               options28=['我已经能直接预览了','这里只支持预览'])
        out,changes=ed.revise([r],'',{})
        self.assertEqual(out[0]['line'],'这里只支持预览')
        self.assertIn([1,'lost_qualification'],changes[0]['rejected'])
    def test_product_and_knowledge(self):
        for seen,base,replacement in [('背包里塞满了充电器','你们必须带好充电器','我只想给充电器找个家'),
                                      ('光标停在空白表格','大家应该学会填表格','我最怕的就是这张空白表格')]:
            row=dict(id='d',role='hook',line=base,meaning='熟悉的麻烦',seen=seen,options28=[replacement])
            self.assertEqual(ed.revise([row],'',{})[0][0]['line'],replacement)
    def test_locked_no_alternatives(self):
        row=dict(id='d',role='hook',line='已定稿',seen='候选',options28=['新候选'])
        with self.assertRaises(ValueError):ed.revise([row],'',dict(protect=True))
    def test_same_body_failure_mentioned_once(self):
        self.idea['readings'][1].pop('options28')
        with self.assertRaises(ValueError) as err:self.compose()
        self.assertEqual(str(err.exception).count('b 正文'),1)
        self.assertIn('原 job',str(err.exception))

class Live(unittest.TestCase):
    def setUp(self):
        self.data=take('我本来只想找出上周的文件','结果打开文件夹就找到了','点击发送文件','我终于不用再翻文件了')
        self.p=pool(self.data)
        ed.annotate(self.p,self.data,ed.preferences('做一条软件分享'))
    def test_pair(self):
        self.assertTrue(self.p[0]['editorial28']['pair'])
        self.data['takes']['A']['audio206']=dict(low=[1])
        p=pool(self.data)
        ed.annotate(p,self.data,{})
        self.assertFalse(p[0]['editorial28']['pair'])
    def test_cross_take(self):
        d=take('我以为能赶上车')
        d['takes']['B']=take('结果车走了')['takes']['A']
        p=pool(d)
        ed.annotate(p,d,{})
        self.assertFalse(any(r['editorial28']['pair'] for r in p))
    def test_screen_context(self):
        core=self.p[1:3]
        self.assertEqual([r['j'] for r in ed.context_edges(core,self.p,5,self.data)],[0,1,2,3])
        self.assertEqual(ed.context_edges(core,self.p,.5,self.data),core)
        ed.annotate(self.p,self.data,ed.preferences('逐步讲解'))
        self.assertEqual(ed.context_edges(core,self.p,5,self.data),core)
    def test_screen_planner(self):
        d=dict(self.data,screens212=dict(S=dict(events=[dict(id='e')])))
        with patch.object(screen212,'_rank',side_effect=lambda s,_:[dict(id='e',score=3,source='S')] if '发送' in s else []),\
             patch.object(screen212,'_hidden_match',return_value=False),\
             patch.object(screen212,'_witness',return_value={'sample':[0,9]}):
            plan=story19.plan(d,dict(seconds=12),policy('做一条录屏分享'))
        self.assertEqual(plan['strategy'],'witnessed_steps212')
        self.assertEqual([r['first'] for r in plan['shots']],[0,1,2,3])
    def test_actual_composition(self):
        s=dict(take='A',first=2,last=2,screen212=dict(id='e'))
        log=[dict(shot=1,status='matched',event='e')]
        sample=dict(stack212=dict(mode='mixed',id='e',cue=3,anchor=2))
        declined=ensemble212.reconcile(log,[sample])
        report=ed.live_report(self.data,[s],declined)
        self.assertEqual(report['shown_events'],0)
        self.assertIn('check_proof',report['beats'][0]['risks'])
        sample.update(render212=dict(drawn=dict(recording=12)))
        ready=ensemble212.reconcile(log,[sample])
        report=ed.live_report(self.data,[s],ready)
        self.assertEqual(report['shown_events'],1)
        self.assertIn('avoid_extra_label',report['beats'][0]['risks'])
        self.assertNotIn('发送文件',json.dumps(ed.summary(report),ensure_ascii=False))
    def test_proof_once(self):
        shots=[dict(take='A',first=0),dict(take='A',first=3)]
        report=ed.live_report(self.data,shots,[dict(shot=i,status='composed',event='a',sample_count=5) for i in [1,2]])
        self.assertIn('repeat_proof',report['beats'][1]['risks'])
        self.assertEqual(report['shown_events'],1)
    def test_preserve_original(self):
        d=take('你们必须记住这个动作')
        s=dict(take='A',first=0,last=0,captions=['你们必须记住这个动作'])
        before=copy.deepcopy(s)
        self.assertIn('lecture',ed.speech_beat(d,s)['risks'])
        direct26.live_decide(d,[s],policy('剪一个口播'))
        self.assertEqual(s,before)
    def test_silent_no_words(self):
        self.assertEqual(ed.speech_beat(take(),dict(take='A',first=0))['voice'],'none')
    def test_adapter_scoped(self):
        q=ed.live_guide(dict(source_only21=True),False)
        self.assertIn('无对白',q)
        self.assertNotIn('screens212',q)
        s=ed.live_guide(dict(orientation223=['A'],screens212=['S']),True)
        for token in ['reference223','orientation223','screens212','原声','获同意','next255']:
            self.assertIn(token,s)
        self.assertLess(len(s),240)
    def test_personal_recap_not_product_evidence(self):
        d=take('时间有限，后半段我用几句话概括')
        d['screens212']={'S':{}}
        s=dict(take='A',first=0,last=0,captions=[d['takes']['A']['lines'][0][2]])
        with patch.object(screen212,'_rank',side_effect=AssertionError('do not bind a narration')):
            screen212.bind(d,dict(shots=[s]),{},editorial=True)
        self.assertNotIn('screen212',s)
        report=ed.live_report(d,[s],[dict(shot=1,status='composed',event='x',sample_count=8)])
        self.assertIn('recap_attribution',report['beats'][0]['risks'])
        self.assertEqual(report['beats'][0]['voice'],'personal_recap')
    def test_delegated_recap(self):
        for s in ['我让软件概括一下报告','帮我总结一下','输入帮我概括全文','我请它帮忙复述']:
            self.assertFalse(ed.personal_recap(s))
    def test_middle_gap(self):
        d=take('打开账单','我最怕的是账单寄错人','点击发送')
        p=pool(d)
        ed.annotate(p,d,{})
        seq=[p[0],p[2]]
        self.assertEqual([x['j'] for x in ed.context_edges(seq,p,3,d)],[0,1,2])
        p[2]['lo']+=4
        self.assertEqual(ed.context_edges(seq,p,3,d),seq)
    def test_cross_domain_boundaries(self):
        for action,boundary in [('选择模板','但是字号还得自己调'),('打开尺码表','不过尺寸要自己核对'),
                                ('导出草稿','细节再自己调一调')]:
            d=take(action,boundary)
            p=pool(d)
            ed.annotate(p,d,{})
            self.assertEqual([r['j'] for r in ed.context_edges(p[:1],p,3,d)],[0,1])
            self.assertEqual(ed.speech_beat(d,dict(take='A',first=1))['voice'],'boundary')
    def test_qualification_not_optional(self):
        d=take('我本来只想打开文件夹','结果文件夹还没同步','所以文件不能发送')
        p=pool(d)
        ed.annotate(p,d,{})
        self.assertTrue(p[0]['editorial28']['pair'])
        self.assertNotIn('editorial28',pool(d)[0])
    def test_limits_before_asides(self):
        d=take('我只想找回文件','打开文件夹','点击发送','不过细节还得自己调')
        p=pool(d)
        ed.annotate(p,d,{})
        seq=ed.context_edges(p[1:3],p,2,d)
        self.assertEqual([x['j'] for x in seq],[1,2,3])
        shots=[dict(take='A',first=1,last=2)]
        self.assertIn('lost_context',ed.live_report(d,shots,[])['beats'][0]['risks'])
        shots.append(dict(take='A',first=3,last=3))
        self.assertNotIn('lost_context',ed.live_report(d,shots,[])['beats'][0]['risks'])
    def test_protected_or_unrelated(self):
        d=take('我本来只想逛街','打开文件夹','输入指令')
        p=pool(d)
        ed.annotate(p,d,{})
        self.assertEqual(ed.context_edges(p[1:],p,9,d),p[1:])
        p=pool(d)
        ed.annotate(p,d,dict(protect=True))
        self.assertFalse(any('editorial28' in x for x in p))
    def test_compact_keeps_gates(self):
        with tempfile.TemporaryDirectory() as tmp:
            out=dict(engine27='M27.4',job='job',status='proof',revision='x',issues254=['review'],step='compose',
                     review_files=[str(Path(tmp)/'proof.jpg')],review28=dict(beats=[dict(id='k',risks=['literal'])],check=['k']),
                     visual_review=[dict(id='k',note='x'*2400)])
            host255.hint(out)
            compact=bridge27.compact_result(out)
            self.assertEqual(compact['next255']['decision'],'revise')
            self.assertEqual(compact['review28']['check'],['k'])
            self.assertEqual(json.loads(Path(compact['evidence27']).read_text('utf8'))['review28'],out['review28'])
            self.assertNotIn('approved',compact['next255'])
