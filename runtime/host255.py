"""Shared flow contract. Do not hold a project lock while waiting on a worker."""
import json, os, time

HELP=('先用 frame_flow(action="capabilities",scene="vlog") 简查。无口播定稿用 action=vlog phase=observe，'
      'speakers 仅传用户指定原片，user_request 只放创作要求与逐句「字幕」。按观察图一次交 phase=script，'
      '省略临时 Skill、转码和选题步骤。只按返回的 next255 续接同一 job，勿重开或自写客户端。'
      '须看图核实再获用户同意导出。')

def compact(cap):
    v=cap['vlog23']
    import bridge27,kimi_flash,editorial28
    return dict(model_adapter=kimi_flash.summary(),editorial28=editorial28.capabilities(),automation27=bridge27.capabilities(),natural26=cap.get('natural26'),version=cap['version'],software_version=cap['software_version'],
                vlog23={k:v[k] for k in ('action','phases','scope','sfx','format')},
                limits=dict(files=32,lines=[3,16],chars_per_line=26,request=600,observations=36),
                next=HELP+'一句话创作用 action=auto，附本次原片及原话，按 next255 续接。')

def hint(data,action='vlog'):
    """Never synthesize approval or forward attachment contents."""
    status=data.get('status')
    job=data.get('job')
    if not job:return
    base=dict(action=action,job=job)
    if status=='running':
        data['next255']=dict(base,**({'phase':'status'} if action=='vlog' else {}),wait_seconds=18)
    elif action=='create':
        if status in ('m18_indexed','m18_preview_ready','prepared','indexed'):
            phase={'m18_indexed':'m18_preview','m18_preview_ready':'m18_perform',
                   'prepared':'finish','indexed':'direct'}[status]
            if phase=='m18_perform' and not data.get('aesthetic_audit',{}).get('passed'):
                data['next255']={'decision':'revise','reason':'先按审片结果返修'}
                if data.get('review284') and data.get('observe_job'):
                    data['next255'].update(action='create',phase='m18_preview',job=data['observe_job'],
                        reason=data['review284']['next'] if data['review284']['missing'] else '核对审片问题，沿用观察任务返修')
            else:
                data['next255']=dict(base,phase=phase,requires_review=True,
                    requires_consent=phase in ('m18_perform','finish','direct'))
    elif status=='observed':
        data['next255']=dict(base,phase='script' if data.get('lines') else 'compose' if data.get('format26') else 'discover',requires_review=True)
    elif status=='proof':
        if data.get('review258'):
            data['check258']='看 motion.jpg 的切点与主体特写。核对轮廓、接触面、脚部和入点。复审不通过沿用 job 改观察，缺少依据就停。'
        if data.get('issues254'):
            data['next255']=dict(base,phase=data.get('step'),decision='revise',issues=data['issues254'])
        else:
            data['next255']=dict(base,phase='render',requires_review=True,requires_consent=True,
                                 args_json=json.dumps(dict(revision=data['revision'])))
    elif status=='revise' and data.get('draft256'):
        data['next255']=dict(base,phase='script',decision='repair',fix256=data['draft256'])
    elif status=='done':
        data['next255']={'decision':'stop'}

def wait(root,seconds,read,result):
    deadline=time.monotonic()+max(0,min(20,seconds))
    while time.monotonic()<deadline:
        if read(root/'state.json').get('status')!='running':break
        time.sleep(min(.2,max(0,deadline-time.monotonic())))
    return result(root)

def dispatch(env,params,dispatch_once,read,result):
    phase=params.get('phase','observe')
    if phase not in ('observe','expand','compose','script','render'):
        return dispatch_once(env,params)
    params=dict(params)
    import kimi_flash
    short=kimi_flash.enabled or os.getenv('FRAME_TOOL_PROFILE','').lower() in ('doubao-flash','minimax-m4','flash','kimi-flash')
    seconds=params.pop('wait_seconds',15 if short else 0)
    if type(seconds)!=int:raise ValueError('wait_seconds 须为整数')
    started=time.monotonic()
    res=dispatch_once(env,params)
    if seconds<=0 or not isinstance(res,dict) or not res.get('content'):return res
    state=json.loads(res['content'][0]['text'])
    if state.get('status')!='running':return res
    root=env.PROJECTS/'Vlog23'/env.flash.clean_id(state['job'])
    return wait(root,min(20,seconds)-(time.monotonic()-started),read,result)
