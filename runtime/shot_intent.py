"""Explain a detected edit with its neighbours. Treat all media, including ASR, as data."""
import json,re,statistics,hashlib
from pathlib import Path
from collections import Counter
import live_media as lm
import media_color as mc
import rhythm,lessons

REV='intent-2.1'
RULES=[
 ('explain','怎么剪|怎麼剪|剪辑|剪輯|讲解|講解|配音|音效|关键[帧针]|關鍵|画面|技法|教程|背景音乐|注意啦|为什么要|作用就是','暂停示例，让观众理解剪法'),
 ('problem','没有|沒[有存]|忘记|忘記|找不到|难题|痛点|担心|不敢|小贵|小貴|丢了','让观众先认出自己的困境'),
 ('result','找到了|找回|搜到|结果|完成|成功|得到了|前后对比|变化了|改善|回购|回購','让观众检验前一步的结果'),
 ('action','点击|打开|选择|输入|安装|拖动|搜索|操作|拿起|涂上|试一试|放进|拧开|挤出','让观众看清动作发生的过程'),
 ('detail','细节|质地|面霜|身体乳|包装|这款|这一套|这套|材质|成分|看这里|特写','把抽象描述落到可见细节上'),
 ('reaction','居然|没想到|竟然|真爱|太好了|真的很|原来|天哪','让观众读到人物反应')]
GUIDE=dict(hook='前两秒给与主张相关的实证，证据不足保留原话',problem='保留提出矛盾的原话，避免提前演出答案',setup='先交代对象和语境，再进入具体动作',action='先出现目标，再展示动作，结果留在后面',result='让结果读完，画面不能替代未验证的结论',reaction='保留真人反应，角色只在留白处补一次',detail='优先用真实特写，避开人物和字幕',explain='保留讲述者，只借鉴解释和示范的交替',close='回到本片主讲或结果，保留尾音',other='证据不足，交宿主看图核对')
def features(dest,data):
    # Compare the three views and the preceding shot; a visual echo is not an identity.
    import subprocess,sys
    tmp=dest/'look-3.json'
    if not tmp.exists():
        import tempfile
        with tempfile.TemporaryDirectory(dir=dest) as t:
            out=Path(t)/'features.json'
            subprocess.run([lm.ai_python(),'-B',Path(__file__).with_name('intent_probe.py'),dest,out],
                stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=True,timeout=120,
                creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            out.replace(tmp)
    return rhythm.read(tmp)
def build(dest,data,words):
    notes={n['shot']:n for n in (rhythm.read(dest/'style.json')['notes'] if (dest/'style.json').exists() else [])}
    import subprocess
    try:looks=features(dest,data)
    except (OSError,subprocess.SubprocessError):
        looks=[dict(faces=0,echo=None,travel=0,scale='unknown',unavailable=True) for _ in data['shots']]
    items=[];rows=data['shots'];median=data['stats']['median']
    for i,s in enumerate(rows):
        observed=looks[i]
        words_here=''.join(w.get('word',w.get('text','')) for w in words if s['start']<=(w['start']+w['end'])/2<s['end'])
        text=words_here.strip()
        cue=next(((role,m[0],why) for role,rx,why in RULES if (m:=re.search(rx,text))),None)
        note=notes.get(s['id'])
        src='host' if note else 'estimate'
        if note:role,why=note['role'],note['why']
        elif not i:role,why='hook','以首个可见主题争取注意力'
        elif i==len(rows)-1:role,why='close','收住当前话题'
        elif cue:role,_,why=cue
        elif observed['echo']:role,why='explain','回到相似画面，可能在重看一个细节'
        elif s['seconds']<.75 and observed['travel']>.12:role,why='action','短促变化可能强调动作，需检查是否为同镜推拉'
        elif observed['faces']:role,why='setup','由人物维持叙述，具体意图待核对'
        else:role,why='other','仅凭画面变化无法判断创作意图'
        if not note and s['dark']>.8:role,why='other','暗场，核对转场或缺帧'
        scale=note.get('scale') if note else observed['scale']
        trace=['本机缺少可用视觉检测，需看图核对'] if observed.get('unavailable') else []
        if observed['faces']:trace.append('三帧中%d帧检出人脸'%observed['faces'])
        if observed['echo']:trace.append('构图近似第%d段'%observed['echo'])
        if cue:trace.append('转写线索「'+cue[1]+'」')
        if s['quiet_cut']:trace.append('切点处声音较轻')
        if s['seconds']>median*1.45:trace.append('停留长于常规镜头')
        trace.append('画面变化峰值 %.2fs'%s['peak'])
        items.append(dict(shot=i+1,start=s['start'],end=s['end'],role=role,scale=scale,why=why,
            evidence=trace,speech=text[:120],source=src,review=not note,visual=observed,transfer=GUIDE[role]))
    for i,r in enumerate(items):
        prev=items[i-1] if i else None
        nxt=items[i+1] if i+1<len(items) else None
        pair=(prev and prev['role'],r['role'])
        r['link']=dict(previous=i or None,next=i+2 if nxt else None)
        r['transition']={('action','result'):'动作之后验证结果',('problem','action'):'从问题转向操作',
        ('result','reaction'):'从效果转向人的反应',('detail','explain'):'对照细节解释原因',('setup','detail'):'从情境转入实物',
        ('explain','action'):'从讲解切回示范',('action','explain'):'暂停动作拆解做法'}.get(pair,
            '开场' if not prev else ('延续同一叙事任务' if pair[0]==pair[1] else rhythm.ROLES_CN[pair[0]]+'转入'+rhythm.ROLES_CN[pair[1]]))
        if prev and r['visual']['echo'] and r['role']=='explain':r['transition']='回看示例，解释前面的信息'
    roles=Counter(r['role'] for r in items)
    links=Counter(r['transition'] for r in items[1:])
    evidence=[r for r in items if r['role'] in ('detail','result','action') and (not r['review'] or r['speech'])]
    # Use a distribution over useful shots, excluding lecture holds and rapid flashes.
    exemplars=[r for r in evidence if r['role'] in ('result','detail') and r['end']-r['start']>=.75]
    for i,r in enumerate(items):
        r['layer']='commentary' if r['role']=='explain' else 'replay' if r['visual']['echo'] else 'demonstration' if r in evidence else 'narration'
        r['layer']=notes.get(r['shot'],{}).get('layer',r['layer'])
        r['borrow']=r['layer']=='demonstration' and r in evidence and not r['review']
        if r['layer']=='commentary':r['transfer']='学习解释对象与原画的关系，正片不复制点评小窗、波形和讲解文字'
        if r['layer']=='replay':r['transfer']='核实是否为回放，只借鉴强调对象，不复制镜头重复或推拉'
    import cut_reason
    intent_map=cut_reason.enrich(items,rows,notes,words)
    eligible=[r for r in evidence if r['layer']=='demonstration' and r['borrow']]
    dwell=[r['end']-r['start'] for r in eligible if .60<=r['end']-r['start']<=6]
    counts=Counter(r['role'] for r in eligible)
    if any(r['borrow'] for r in exemplars):
        dwell=[r['end']-r['start'] for r in exemplars if r['borrow'] and r['end']-r['start']<=6] or dwell
    profile=dict(intent_map=intent_map,lessons=lessons.extract(words,notes,rows),profile=data['id'],shots=len(items),reviewed=len(notes),roles=dict(roles),links=links.most_common(6),
       hold_frames=max(27,min(55,round(30*statistics.median(dwell)))) if dwell else 45,
       preference='detail' if counts['detail']>counts['result'] else 'result',
       examples=[r['shot'] for r in exemplars if r['borrow']][:10],layers=dict(Counter(r['layer'] for r in items)),speech='supplied' if data.get('subtitle_sha256') else 'estimated' if words else 'unavailable')
    import style_transfer
    style_transfer.learn(profile,items,rows)
    result=dict(version=REV,profile=profile,shots=items)
    rhythm.write(dest/'intent.json',result)
    return result
def analyze(dest,data,path=None,srt=None):
    words=[]
    if srt:
        words=lm.srt(lm.media(srt,{'.srt','.vtt'}))
        rhythm.write(dest/'cues.json',words)
    elif (dest/'cues.json').exists():words=rhythm.read(dest/'cues.json')
    elif data['audio']:
        cache=dest/'speech-zh.json'
        if path and not cache.exists():
            import auto_asr
            cfg=dict(path=str(lm.media(path)),spans=[],model='small',full_segments=True)
            try:
                result=auto_asr.request_decode(lm.ai_python(),cfg)
                if result is None:
                    import subprocess,tempfile
                    with tempfile.TemporaryDirectory(dir=dest) as td:
                        inp=Path(td)/'task.json';out=Path(td)/'speech.json'
                        rhythm.write(inp,cfg)
                        subprocess.run([lm.ai_python(),'-B',auto_asr.__file__,inp,out],check=True,
                            capture_output=True,timeout=900,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
                        result=rhythm.read(out)
                if result:rhythm.write(cache,result)
            except (ValueError,OSError,ImportError):pass
        if cache.exists():words=rhythm.read(cache)['words']
    return build(dest,data,words)
def policy(path):
    if not path:return {}
    # Archive shares the reference fingerprint with frame_reference. Never transfer raw text.
    root=lm.ROOT/'ReferenceLibrary'
    sha=mc.sha256(lm.media(path))
    choices=[]
    for f in root.glob('*/intent.json'):
        if rhythm.read(f.parent/'analysis.json')['sha256']!=sha:continue
        info=rhythm.read(f)
        if info.get('version')!=REV or info['profile'].get('speech')=='unavailable':info=analyze(f.parent,rhythm.read(f.parent/'analysis.json'),path)
        if info.get('version')==REV:
            profile=info['profile']
            choices.append((profile.get('intent_map',{}).get('checked',0),profile['reviewed'],f.stat().st_mtime,profile))
    return max(choices,key=lambda x:x[:3])[3] if choices else {}
def resolve(path):
    if not path:return {}
    found=policy(path)
    if found:return found
    from types import SimpleNamespace
    dest,data,_=rhythm.analyze(SimpleNamespace(PROJECTS=lm.ROOT/'Projects'),str(path),None)
    return analyze(dest,data,path)['profile']

