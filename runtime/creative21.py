"""Single MCP front door. No independent project, render queue or permission store."""
import json
import math
from pathlib import Path
import choice25

import host255
VLOG_GUIDE = host255.HELP + ('用户提供自定义编导附件时，无口播情绪 Vlog 可用 frame_flow(action="vlog",phase="observe",speakers=仅用户本次明确指定文件,user_request=原选题,skill_path=本次上传编导附件)。'
              '此时用 discover 按前后可见事实跨品类发现切入点，再 ideas 比较观众可参与的经历与情绪收获，可留白，respond 采纳本次个人补充或跳过（skip 不传 user_request），随后 compose。仅用真实反馈，feedback 核对后单独确认才 learn，禁止编造评论。禁止自行搜索素材、读旧项目或代用户同意。素材不足优先缩短，补充须先 phase=ask 传 job 和 args_json 的 directory、need，向用户原样提问，本次明确同意后才 expand。running 用 action=vlog phase=status 传原 job。')
import intent26
GUIDE = intent26.GUIDE + VLOG_GUIDE + choice25.GUIDE + ('沿用 M21.8 入口，新剪辑从 frame_flow(action="create",speakers=[...],screens=可选,reference=可选,'
         'skill_path=本次附件或电商 user_request) 开始。只看选择用 route。实拍与录屏、图片可混投，自动匹配操作并多层预审。'
         '返回 running 仅 create 加 job 等待。核对后 create 加 job、phase 和原附件续接。'
         'm18_indexed 用 m18_preview，按需用 brief.choices21 的 actions 数组在原句上组合兼容动作，录屏可用 brief.screens212 复核，核图通过才 m18_perform 加 approved=true。'
         '预审优先看 visual218 的对照图及 pending，正式合成后核对 encoded.warnings。'
         '无对白默认稳构图。只在同位置细节得到验证后迁移换景。交付前用 frame_flow(action="audit",job=正式任务) 核对 '
         'delivery223 文件、实测变化帧和复审。外部脚本结果不得标记为原生渲染。其他原生功能用 tool 和 args_json。不得用临时剪辑脚本替代，缺能力明确报告。')
BLOCKED = {'frame_flow','frame_batch','frame_monitor','frame_playback','frame_tools'}
STILLS = {'.jpg','.jpeg','.png'}
VIDEO = {'.mp4','.mov','.mkv','.webm','.m4v','.avi'}
AUDIO = {'.m4a','.mp3','.wav','.flac','.aac','.ogg'}
NEXT = {'running':'wait','m18_indexed':'m18_preview','m18_preview_ready':'m18_perform',
        'indexed':'direct','prepared':'finish','review_required':'revise'}
START = {'scan','prepare','m18_observe'}
FIELDS = {
    'm18_observe': {'speakers','screens','reference','fresh'},
    'm18_preview': {'job','brief_json','shots','objects20'},
    'm18_perform': {'job','shots','music_path','approved','remember'},
    'wait': {'job'},'status':{'job'},
    'prepare': {'speakers','screens','reference','actor_mode','style','fresh'},
    'scan': {'speakers','screens','fresh','auto_history','approved','history_root'},
}

def strict(raw):
    def pairs(items):
        result={}
        for k,v in items:
            if k in result:raise ValueError('重复参数 '+k)
            result[k]=v
        return result
    def number(s):
        v=float(s)
        if not math.isfinite(v):raise ValueError('数字无效')
        return v
    p=json.loads(raw,object_pairs_hook=pairs,parse_float=number,parse_constant=number)
    if not isinstance(p,dict):raise ValueError('args_json 需要参数对象')
    return p

def choose(p):
    if 'job' in p:
        if set(p)-{'job','wait_seconds'}:raise ValueError('续接请明确 phase。仅查询时只传 job 和可选 wait_seconds')
        return 'wait','等待原任务，不启动下一个创作阶段'
    sources=p.get('speakers') or []
    if not sources:raise ValueError('请提供 speakers 或明确指定原生 tool')
    screens=p.get('screens') or []
    main={Path(x).suffix.lower() for x in sources}
    extra={Path(x).suffix.lower() for x in screens}
    if not main <= VIDEO|AUDIO or not extra <= VIDEO|STILLS:
        raise ValueError('素材类型不明，请核对主素材和辅助素材')
    inputs=[*sources,*screens]+([p['reference']] if p.get('reference') else [])
    if len({str(Path(x)).casefold() for x in inputs})!=len(inputs):
        raise ValueError('主素材、录屏和参考片不能重复')
    if 'reference' in p and not p['reference'].strip():raise ValueError('请提供有效参考片或省略 reference')
    if main & AUDIO:
        if extra & STILLS or not screens:raise ValueError('独立配音需要录屏视频，通用素材配音请用 frame_narrative')
        return 'prepare','独立配音，保留语句、参考和操作证据'
    if p.get('auto_history'):
        if extra & STILLS or 'reference' in p:raise ValueError('补录检索请单独提交，不能丢弃参考片或图片')
        return 'scan','按声画匹配真实录屏动作，保留操作前后状态'
    if extra & VIDEO:
        return 'm18_observe','口播与真实录屏协同构图，独立核对操作、静帧与参考片'
    return 'm18_observe',('拆解示范并分析原片' if 'reference' in p else '依据实拍动作和原声编导，不虚构参考片')+('，静帧先核实再参与构图' if screens else '')

def resolve(e,a):
    if 'steps' in a:raise ValueError('steps 仅用于 plan 或 run')
    tool=a.get('tool','frame_flash')
    if tool in BLOCKED or tool not in e.tools:raise ValueError('不可调度 '+tool)
    p=strict(a.get('args_json','{}'))
    for k,v in a.items():
        if k in ('args_json','tool','action'):continue
        key='action' if k=='phase' else k
        if key in p:raise ValueError('重复参数 '+key)
        p[key]=v
    why='指定原生入口，保留原工具校验及权限'
    if tool=='frame_flash':
        if 'action' not in p:
            for name in ('speakers','screens','reference','job'):
                if name in p:e.validate(p[name],e.tools[tool]['inputSchema']['properties'][name])
            p['action'],why=choose(p)
        op=p['action']
        if not isinstance(op,str):raise ValueError('阶段必须为字符串')
        norm=e.flash.normalize(dict(p))
        if op in FIELDS:
            extra=set(norm)-FIELDS[op]-{'action','skill_path','scene','user_request','wait_seconds'}
            if extra:raise ValueError('此阶段不接收 '+','.join(sorted(extra)))
        if op in START and not p.get('speakers'):raise ValueError('缺少主素材')
        if op in ('m18_perform','direct','patch') and p.get('approved') is not True:
            raise ValueError('需要核对上一阶段并明确 approved=true')
        if op not in START|{'history','record'}:e.flash.clean_id(p.get('job',''))
    # Use the same schema, normalization and no-window policy as the existing flow.
    import flow16
    flow16.check(e,[dict(tool=tool,args_json=json.dumps(p,allow_nan=False))])
    plan=dict(version='M21.8',tool=tool,phase=p.get('action'),reason=why)
    if tool=='frame_flash' and p['action'] in START:
        import commerce_skill
        plan['skill']='attachment' if p.get('skill_path') else ('commerce' if commerce_skill.select(p) else 'required')
        plan['review']='核实原声与画面后再续接'
        if p['action']!='m18_observe':plan['scope']='录屏或快剪流程，不执行多层场景合成'
        plan['capabilities']='frame_flow capabilities'
        if any(t in p.get('user_request','') for t in ('鼠标集群','鼠标群','多鼠标','光标集群')):
            if any(Path(v).suffix.lower() in VIDEO for v in p.get('screens',[])):
                plan['guidance']='双页文档实拍可自动触发分行阅读指针，不模拟真实点击'
            else:plan['unavailable']=['缺少可核验的双页文档实拍']
    return plan,p

def dispatch(e,a):
    plan,p=resolve(e,a)
    if intent26.initial(a):
        plan['intent26']=intent26.understand(a)
        if plan['phase']=='m18_observe' and plan.get('skill')=='required':
            plan['skill']='native'
    if a['action']=='route':return dict(executed=False,workflow21=plan)
    res=e._call_serial(plan['tool'],p)
    if res.get('isError'):return res
    blocks=res.get('content') or []
    if blocks and blocks[0].get('type')=='text':
        try:data=json.loads(blocks[0]['text'])
        except ValueError:data=None
        if isinstance(data,dict):
            data['route21']=plan
            if plan['tool']=='frame_flash':host255.hint(data,'create')
            blocks[0]=dict(blocks[0],text=json.dumps(data,ensure_ascii=False))
            return res
    return dict(res,content=[dict(type='text',text=json.dumps(dict(route21=plan),ensure_ascii=False)),*blocks])

def record(data,params,root):
    import render_book as book
    op=params['action']
    phase=NEXT.get(data.get('status'))
    if phase=='m18_perform' and not data.get('aesthetic_audit',{}).get('passed'):
        phase=None
    row=dict(version='M21.8',tool='frame_flash',phase=op,status=data.get('status'),
             next_after_review=phase,engine='studio' if op.startswith('m18_') else
             'fast_direct' if op in ('scan','direct','patch') else 'tutorial')
    if op=='m18_observe':row['reference_supplied']=bool(params.get('reference'))
    if data.get('usage21'):row['usage']=data['usage21']
    if data.get('aesthetic_audit',{}).get('visual218'):
        row['visual218']=data['aesthetic_audit']['visual218']
    if op=='scan' and not params.get('screens'):
        row['scope']='本次使用旧快剪，未经过多层预审。需多层创作时从 frame_flow create 导入原片。'
    trace=data.pop('trace21',[])
    row['trace_available']=bool(trace)
    if op=='m18_perform':
        row['delivery223']=delivery(data,trace,root)
        data['delivery223']=row['delivery223']
        data['next']='交付前调用 frame_flow audit 核对本次 job 和复审结论。'+data.get('next','')
    elif op=='m18_preview':
        row['delivery223']=dict(state='preview_only',native_final=False)
    data['workflow21']=row
    book.store(root/'workflow21.json',dict(row,shots=trace))

def delivery(data,trace,root):
    import render_book as book
    usage=data.get('usage21',{})
    encoded=data.get('aesthetic_audit',{}).get('visual218',{}).get('encoded',{})
    file=root/'口播精剪.mp4'
    n=data.get('frames',0)
    if (data.get('status')!='review' or usage.get('scope')!='final_frames' or not n or
        len(trace)!=usage.get('shots') or not trace or not book.valid(file)
        or str(file)!=data.get('file') or encoded.get('frames')!=n or not encoded.get('passed')
        or not data.get('aesthetic_audit',{}).get('passed')):
        raise ValueError('原生交付记录不完整，需核对正式任务与编码复审')
    changed=0
    for row in trace:
        stats=row.get('frames223',{})
        if (not stats or stats['processed']!=row['duration_frames'] or
            not 0<=stats['changed']<=stats['processed'] or
            any(not 0<=v<=stats['changed'] for v in stats['by_op'].values())):
            raise ValueError('逐镜渲染计数不完整')
        changed+=stats['changed']
    if (sum(r['duration_frames'] for r in trace)!=n or
        usage.get('pixel_samples')!=dict(checked=n,changed=changed)):
        raise ValueError('逐帧合成计数与编码帧数不一致')
    warnings=len(encoded.get('warnings',[]))
    return dict(native_final=True,state='review_warnings' if warnings else 'checked',
        frames=n,changed_before_captions=changed,encoded_checked=n,warnings=warnings,
        compared_to_source=encoded.get('compared',0),
        layout_notes=sum(s.get('layout_warnings',0) for s in trace),
        match_cuts=sum(bool(s.get('steady223',{}).get('match')) for s in trace),
        stabilized_shots=sum(s.get('steady223',{}).get('mode')=='steady' for s in trace),
        sha256=book.read(file.with_name(file.name+'.receipt'))['sha'],
        note='字幕前变化帧去重统计。by_op 表示同帧执行，多个操作不可相加。静止保留原景也可通过。')

def usage(events,scope):
    import ensemble212
    totals={}
    for e in events:
        for k,v in e.get('_used21',{}).items():totals[k]=totals.get(k,0)+v
    pixels={k:sum(e.get('_pixels21',{}).get(k,0) for e in events) for k in ('checked','changed')}
    stacks=[ensemble212.coverage(e) for e in events if e.get('stack212')]
    import rhythm217
    return dict(scope=scope,rhythm217=rhythm217.summary(events),draw_calls=totals,pixel_samples=pixels,shots=len(events),
                composition212=dict(combined=sum(row['concurrent']>=2 for row in stacks),
                    declined=sum(row['mode']=='declined' for row in stacks),
                    peak=max((r['concurrent'] for r in stacks),default=0)),
                with_degradation=sum(bool(e.get('degraded_notes')) for e in events))


def capabilities(e):
    from catalog21 import ACTION_CATALOG
    return dict(natural26=dict(version=intent26.VERSION,action='auto',sfx=False,scope='explicit_files_only',
                     engines=['vlog','m18_observe','commerce'],guide=intent26.GUIDE),
                version=choice25.VERSION,software_version=(Path(__file__).resolve().parents[1]/'VERSION').read_text('utf8').strip(),
                workflow_schema='M21.8',actions=ACTION_CATALOG,
                choice25=dict(scope=['vlog','auto_composition'],sfx=False,
                    design=['negative_space','adaptive_ink','caption_contrast'],review=['visual_review','choice25','trials253','visual218'],
                    retry=['co_motion','bidirectional','reassign','space_reframe','relocate','enter_later','exit_earlier','caption_band','alternate254']),
                vlog23=dict(action='vlog',story=['viewers_room','emotional_payoff','pressure','visible_detail','echo','gesture','end_clear_frames'],phases=['observe','status','discover','feedback','learn','forget','insights','ideas','respond','script','compose','render','ask','expand','cancel'],
                    scope='explicit_files_only',format='SDR 原片直接取景为 9:16，横屏居中裁切，核对主体',sfx=False,
                      audience='feedback 传已完成 job，args_json 为 source=survey 与 counts(related/unrelated/confused/other) 或 source=comments 与 comments(去标识数组)，可附 metrics(starts/held3/completed)。只用本次真实数据，禁止模拟。counts 与 outcomes 不相加。insights 看汇总与同类策略建议。forget 传 job 和用户原话「忘记本条观众反馈」。',
                    extra='ask 的 args_json 仅传 directory 和 need。收到原样询问的明确用户同意前禁止 expand。'),
                relay224=dict(tool='frame_variants',action='autotravel',mode='reference + fast_paths',
                    requires=['active_skill','approved'],format='16:9 SDR',audio_effects=False),
                motion223=dict(default='hold',silent='bounded_stabilization',
                    reference='verified_detail_relay',audit='frame_flow audit with final job'),
                visual218=dict(preview='same_frame_trials',repairs=['smooth','tint','trace','rest'],encoded='verify_only'),
                rhythm217=dict(scope='auto_composition',choices=['accent','trace','rest','keep']),
                performance216=dict(automatic=['settle','trace','relay','spoken_reversal'],audio_effects=False),
                composition212=dict(automatic=['speaker','observed_change','subject_matte','panel_camera',
                    'spoken_accent','gesture','live_detail','cursor_group','page_space','isolated_subject','subject_lift','ink_edge','gesture_ink'],screen_input='screens',selection='automatic',
                    assisted='brief.choices21 uses take,first and action or actions',review='brief.screens212',
                    limitations='操作候选不证明业务成功，补录、历史检索和独立配音使用专项通道'),
                groups={k:sorted((set(v)&set(e.tools))-BLOCKED) for k,v in e.TOOL_GROUPS.items()},
                native=sorted(set(e.tools)-BLOCKED),
                specialized={'frame_motion':'运镜、指针与布局','frame_track':'真实录屏单指针跟踪',
                    'frame_portrait':'人物精剪与抠像','frame_narrative':'配音、字幕和多素材',
                    'frame_campaign':'商业批量','frame_variants':'多方案审片',
                    'frame_draft':'剪映草稿','frame_flash':'多层编导、录屏、局部返修'},
                constraints=['动作目录只表示可选项，能否采用由实拍、证据和预审决定',
                    '空间展示由 objects20 的真实对象关系驱动，不能按文件顺序推测前后',
                    '多光标仅用于核实的实拍文档阅读引导。录屏需有变化证据，配音或历史补录仍走专项路径'])

def trace(events,data):
    """Compact diagnostics, no speech, images, prompts, or absolute paths."""
    from catalog21 import ACTION_CATALOG
    import ensemble212
    result=[]
    for i,e in enumerate(events):
        moments=[] if e.get('insert284') else data['takes'][e['take']].get('creative_moments',[])
        candidates={a for m in moments if e['first']==m['sentence_index']
                    for a in m.get('executable_actions',[]) if a in ACTION_CATALOG}
        used=e.get('_used21',{})
        layout=e.get('layout19') or {}
        fx=layout.get('interaction208') or {}
        acting=layout.get('acting209') or {}
        result.append(dict(shot=i+1,duration_frames=e['end']-e['start'],frames223=e.get('_frames223',{}),
            steady223={k:v for k,v in (layout.get('steady223') or {}).items() if k!='shifts'},
            rhythm217=e.get('rhythm217'),choice25=choice25.record(e),design25=layout.get('design25'),candidates=sorted(candidates),
            requested=[a for a in (e.get('actions') or []) if isinstance(a,str) and a in ACTION_CATALOG],
            compiled=sorted({l['op'] for l in e.get('layers',[])}),
            tracked_gesture=bool(fx.get('track')),caption_emphasis=fx.get('mode')=='口播重音',
            layout_warnings=len(layout.get('notes',[])),
            acting=acting.get('mode'),draw_calls=used,pixel_samples=e.get('_pixels21',{}),
            take=e['take'],first=e['first'],degradations=len(e.get('degraded_notes',[])),
            stack212=e.get('stack212'),render212=ensemble212.coverage(e),
            mode='original_visual_change' if 'visual_span' in e else
                'source_only' if data.get('source_only21') else 'reference',
            reference_demo=e.get('demo')))
    return result

def audit(e,job):
    import render_book as book
    root=e.PROJECTS/'Flash'/e.flash.clean_id(job)
    final=e.flash.read_result(root)
    path=root/'workflow21.json'
    if not book.valid(path):raise ValueError('没有可校验的 M21 调用记录，请核对版本与任务')
    row=book.read(path)
    if {k:v for k,v in row.items() if k!='shots'}!=final.get('workflow21'):
        raise ValueError('调用记录与任务结果不一致')
    if row.get('delivery223',{}).get('native_final'):
        if delivery(final,row['shots'],root)!=row['delivery223']:raise ValueError('成片或渲染记录已变化')
    elif 'delivery223' not in row:
        row['delivery223']=dict(state='no_native_final_receipt',native_final=False)
    return dict(job=job,**row)

def _compatible(actions):
    """At most one instruction per visual responsibility and a single spatial move."""
    from catalog21 import ACTION_CATALOG
    if len(actions)<2:return
    slots=[]
    for a in actions:
        role=ACTION_CATALOG[a]['category']
        if a in ('person_freeze','sudden_freeze','reaction_hold','rhythm_break') or role=='transition':
            raise ValueError('停顿、定格或转场需单独编排')
        if a in ('hand_follow_pop','along_object_type'):role='typography'
        if a=='person_outline':role='edge'
        if a=='evidence_magnify':role='product'
        if a in ('person_isolate','local_dof'):role='depth'
        slots.append(role)
    if len(set(slots))!=len(slots):
        raise ValueError('同一职责只允许一个视觉动作')
    moves={'bg_pullback','parallax_drift','space_expand','person_advance'}
    if ('camera' in slots and any(r in slots for r in ('product','depth','space','person','edge'))
        or ('camera' in slots and any(a in actions for a in ('hand_follow_pop','along_object_type','occluded_interleave','behind_giant_type')))
        or len(set(actions)&moves)>1 or ('person_advance' in actions and 'product' in slots)
        or 'multi_object_array' in actions and 'typography' in slots):
        raise ValueError('全画面运动、主体尺度与实物定位冲突')


def attach(data,shots,choices):
    """Validate the entire batch before changing any selected vocal anchor."""
    from catalog21 import ACTION_CATALOG
    if not isinstance(choices,list) or len(choices)>len(shots):
        raise ValueError('choices21 每镜至多一组')
    pending={}
    for row in choices:
        if not isinstance(row,dict) or set(row) not in ({'take','first','action'},{'take','first','actions'}):
            raise ValueError('choices21 仅接收 take、first 和 action 或 actions')
        k,n=row['take'],row['first']
        actions=row.get('actions',[row.get('action')])
        if (not isinstance(k,str) or type(n)!=int or n<0 or not isinstance(actions,list)
            or not 1<=len(actions)<=3 or any(not isinstance(a,str) or a not in ACTION_CATALOG for a in actions)
            or len(set(actions))!=len(actions)):
            raise ValueError('核对原声句号和动作编号，每组一至三个不同动作')
        hits=[s for s in shots if s['take']==k and s['first']==n]
        if len(hits)!=1 or (k,n) in pending:
            raise ValueError('动作没有唯一入选原句，不能移到相邻镜头')
        shot=hits[0]
        if (shot.get('auto_direct') is False or shot.get('presentation')=='classic'
            or shot.get('intent') in ('hold','reaction','pause')
            or any(shot.get(x) for x in ('proof19','motion20','visual_span','actions','layers',
                       'document_context','evidence_take','picture_take','declined20','space20','screen212'))
            or shot.get('layers_json') not in (None,'[]')):
            raise ValueError('该镜头有留白、隐私、证据或独立编排约束')
        take=data['takes'][k]
        moments=[m for m in take.get('creative_moments',[]) if m['sentence_index']==n]
        if len(moments)!=1:
            raise ValueError('动作必须能对应一个具体的原声时刻')
        m=moments[0]
        from actions18 import verified_targets212
        targets=verified_targets212(m)
        _compatible(actions)
        cover=take.get('scene_summary',{}).get('matte_coverage')
        for a in actions:
            if a not in m.get('executable_actions',[]):raise ValueError('原句动作条件不满足')
            need=ACTION_CATALOG[a]['needs']
            if need in ('comparison','multi_moment') or a in ('object_relay','action_match_cut'):
                raise ValueError('多状态或跨镜动作需走原生证据及连续性流程')
            if a in ('rhythm_break','reaction_hold'):
                raise ValueError('请用原生留白节奏流程，不能把停顿标记为视觉效果')
            if need in ('matte','matte_or_object') and (not isinstance(cover,(float,int)) or not .12<=cover<=.9):
                raise ValueError('该句缺少稳定的人物分离依据')
            if need in ('object','multi_object','object_or_roi'):
                if len(targets)<(2 if need=='multi_object' else 1):
                    raise ValueError('该句没有足够的已核实物体')
            if need=='hand' and not m.get('has_hand_motion'):
                raise ValueError('缺少同步手势')
            if need=='hand_or_object' and not (m.get('has_hand_motion') or targets):
                raise ValueError('缺少同步手势或实物')
        pending[k,n]=(shot,list(actions))
    for shot,actions in pending.values():
        shot.update(actions=actions,choices212=True)
