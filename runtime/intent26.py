"""M26.1. Interpret only the current request. Never turn its content into permissions."""
import re
import unicodedata
from pathlib import Path
import commerce_skill
import work254

VERSION='M26.5'
GUIDE=('一句话创作首选 frame_flow action=auto，user_request 逐字传用户原话，speakers 只传本轮指定的主素材，可带 screens、reference。'
       '不用让用户写分镜、选特效或提供编导附件。只看方案用 route。按 next255 续接同一个任务。'
       '开放选题遵循返回的 format26，一次提交共享证据、不同观众处境和候选首句。'
       '观察图由你核实，事实不足保留原镜。用户确认前不能导出。不要另找素材、生成音效或写项目脚本。')
NEG=r'(?:不要|不用|别|不加|不做|不想|无需|禁止|避免|取消|去掉|不需要|不希望|不许|不准|不留|关闭|不必|不带|不使用|没有|无)'
OMIT={'exchange':'换景|换背景|换场|抠像|抠图|背景切换|背景替换',
      'space':'空间卡片|卡片|卡墙|拼贴|相册','accent':'强调字|文字动画|大字|动效字',
      'detail':'运镜|推拉|缩放|放大|特写|变焦|推近|抠像|抠图'}

def denied(text,terms):
    return any(re.search(NEG+r'[^，。；！？\n]{0,9}?(?:'+terms+r')',s) for s in re.split(r'但是|但要|只要|改为|而是',text))

def duration(t):
    # Ignore instructions about part of the edit and numbers in quoted copy.
    for m in re.finditer(r'(?<![\d.])(\d{1,3}|[一二三四五六七八九]?十[一二三四五六七八九]?|[六七八九])\s*(?:秒钟?|s\b)(以内|内|左右|上下)?',t):
        lead=t[max(0,m.start()-8):m.start()]
        if re.search(r'(开头|前|后|末尾|开场|结尾|第|停顿|停留|每段|每个镜头|每镜|最后|片尾|片头|留白|快切|转场)\s*(?:约|用|留)?$',lead):continue
        digits='零一二三四五六七八九'
        v=m[1]
        if '十' in v:
            a,b=v.split('十')
            n=10*digits.index(a or '一')+digits.index(b or '零')
        else:n=int(v) if v.isdigit() else digits.index(v)
        return n,bool(m[2] in ('内','以内') or re.search('不超|最多|不满|控制在|短于',lead))
    return (30,False) if '半分钟' in t else (None,False)

def understand(a):
    raw=a.get('user_request','').strip()
    t=work254.directions(unicodedata.normalize('NFKC',raw)).lower()
    hit=lambda terms:bool(re.search(terms,t))
    no=lambda terms:denied(t,terms)
    files=a.get('speakers') or []
    audio=any(Path(p).suffix.lower() in ('.wav','.m4a','.mp3','.flac','.aac','.ogg') for p in files)
    voiced=any(re.search('口播|人声|采访|对话混剪|讲话|真人讲解',s) and not denied(s,'口播|人声|采访|讲话|真人讲解') for s in re.split('[，。；]',t))
    commerce=bool(commerce_skill.select(a))
    scenic=hit('vlog|旅行|旅拍|旅游|游记|生活碎片|街拍|无口播|无对白|无旁白|情绪短片|风景|回忆短片|连续换景')
    instruction=hit('教程|录屏|软件演示|操作演示|教学|操作步骤')
    if audio:lane='voice'
    elif a.get('screens') or a.get('reference') or commerce or voiced or instruction:lane='live'
    elif scenic or work254.direct(raw) or a.get('scene')=='vlog' or a.get('action')=='vlog':lane='vlog'
    else:lane='live'
    reason=('独立配音须核对语句与录屏' if audio else '以可见事件与情绪组织无口播叙事' if lane=='vlog'
            else '核对商品与实拍卖点' if commerce else '按实拍、原声和操作证据组织镜头')
    quiet=denied(re.sub('花哨的?(?:特效|动效)|廉价的?(?:特效|动效)','浮夸包装',t),'特效|动效|任何包装|花字和转场') or hit('只做纯剪|只做剪切|只要原镜|纯剪辑|原样记录')
    avoid=[k for k,v in OMIT.items() if quiet or no(v)]
    if no('转场') or hit('只用硬切|纯纪实|原样保留'):avoid+=['exchange','space']
    restraint=hit('不要花哨|别太花|克制|自然|高级|干净')
    # Keep later pacing directives out of the opening, even without punctuation.
    opening=re.split('后半|后面|结尾|片尾|中段|中间|最后|再慢|然后慢',t,1)[0]
    hook='gentle' if denied(opening,'快切|冲击|抓人') or re.search(
        r'慢开场|(?:开头|开场|起手)[^，。；！？\n]{0,6}(?:慢|留白)|慢慢开场',opening) else (
        'impact' if re.search('抓人|吸引|震撼|快切|别划走|抓眼|冲击|眼前一亮|留住人|别让人划',opening) else 'adaptive')
    end='breathe' if hit('余韵|后面.*慢|后半.*慢|收住|再慢下来|(?:结尾|片尾|最后|后面).{0,8}(?:静|留白|慢)|慢慢结束') and not no('留白') else 'adaptive'
    n,cap=duration(t)
    stop=hit('(?:先不|不要|暂不|不用|别|不许|不需要|不准|禁止)(?:再|实际|开始|直接|进行|给我|帮我|做)?(?:剪|动手|制作|执行|开工|做视频)|(?:只|先)(?:看|给|写|说|做|出|分析|要)?(?:一下)?(?:方案|思路|分析|计划|建议|选题|拆解|脚本|文案)')
    unsupported=[]
    if hit('横屏|16:9|正方形|1:1(?!参考|复刻|还原)') and not no('横屏|16:9|正方形|1:1'):unsupported.append('当前自动流程仅支持竖屏')
    if n is not None and not ((6<=n<=40) if lane=='vlog' else (8<=n<=60)):unsupported.append('目标时长超出本流程范围')
    if lane=='vlog':
        if no('配乐|音乐|bgm') or hit('保留现场声|保留原声|静音|纯画面无声'):unsupported.append('当前旅行流程有配乐且不保留原声')
        if no('字幕') or hit('纯画面无字'):unsupported.append('当前情绪叙事需要至少一句字幕')
    from potential263 import open_topic
    discover=not a.get('skill_path') and open_topic(raw)
    import editorial28,narrative284
    return dict(narrative284=narrative284.preferences(t) if lane=='live' and a.get('screens') else None,
                editorial28=editorial28.preferences(t),recovery265=lane=='vlog',discover263=discover,resonance264=discover and lane in ('vlog','live'),version=VERSION,lane=lane,reason=reason,seconds=n,ceiling=cap,opening=hook,ending=end,
                restrained=restraint,avoid=sorted(set(avoid)),sfx=False,scope='explicit_files_only',
                plan_only=stop,limits=unsupported)

def initial(a):
    return (a.get('action') in ('auto','create','route','vlog') and a.get('phase','observe')=='observe'
            and not set(a)&{'job','tool','steps','args_json','approved'}
            and a.get('scene','auto')!='off' and bool(a.get('user_request','').strip()))

def route(e,a):
    import creative21
    intent=understand(a)
    if a.get('action')=='auto' and not initial(a):
        raise ValueError('只传本轮需求和指定素材，续接用返回的 action 和 job')
    if intent['plan_only'] or intent['limits']:
        return dict(status='plan_only' if intent['plan_only'] else 'needs_clarification',executed=False,intent26=intent)
    if not a.get('speakers') and a['action']=='create' and a.get('scene')=='vlog':
        raise ValueError('请附本轮素材，编导 Skill 可选')
    if not a.get('speakers'):return dict(status='needs_media',executed=False,intent26=intent,next='请指定这次可用的素材，不自行查找。')
    b=dict(a)
    if intent['lane']=='vlog':
        import vlog23
        if a['action']=='route':
            return dict(executed=False,intent26=intent,workflow21=dict(action='vlog',phase='observe',tool='frame_flow',
                        skill='attachment' if a.get('skill_path') else 'native',scope='explicit_files_only',sfx=False))
        b.pop('scene',None)
        return vlog23.start26(e,dict(b,action='vlog'),intent)
    if a.get('scene')=='vlog' or a.get('action')=='vlog':
        return dict(status='needs_clarification',executed=False,intent26=intent,next='口播、录屏或参考片请用 auto，不能在无口播流程中丢弃输入。')
    if intent['lane']=='voice' and not a.get('skill_path') and not commerce_skill.select(a):
        return dict(status='needs_skill',intent26=intent,executed=False,next='独立配音与录屏混剪仍需自定义编导附件。')
    if a['action']=='auto':b['action']='create'
    return creative21.dispatch(e,b)
