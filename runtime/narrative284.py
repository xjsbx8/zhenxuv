"""M28.4. Evidence-led sequencing for a short speech spine and independent visual beats.

All input ranges are half-open 30 fps source intervals. No path, frame, script
or cut instruction can enter via the optional host observation channel.
"""
import re
import math
from collections import Counter
import editorial28 as ed

VERSION='M28.4'
GUIDE=('短口播可由独立展示镜头延展。按原 job 自动预审，省略 shots。'
       '看过证据图后仅对不明确的画面在同次 brief_json 补 observations284 数组，'
       '每项 id、seen（可见事实）、kind（case/context/step/detail）、privacy（clear）。'
       '隐私或无关用 id、skip=true。可用 group 短标识关联同一作品的来源与片段。'
       '不要写镜号、时间、文案或成功结论。看 review284 缺项和切点，返修留在原观察任务。')

def preferences(t):
    from intent26 import denied
    method='教程|教学|教我|操作步骤|安装过程|怎么用|使用方法'
    example='案例|成片展示|展示成片|样片|效果展示|实例'
    off=bool(re.search('只(?:要|用|保留|剪|做|看)(?:原声|口播|人声|真人)|不(?:要|用|加|需|做|许).{0,3}(?:延展|穿插|录屏|插入|扩写|补画面)|原片不动',t))
    omit=bool(re.search('只(?:要|用|保留|剪|做|看)(?:原声|口播|人声|真人)|不(?:要|用|加|需|做|许).{0,3}(?:录屏|补画面)',t))
    return dict(off=off,omit_screen=omit,avoid=[k for k,p in [('step',method),('case',example)] if denied(t,p)],
                require=[k for k,p in [('step',method),('case',example)] if re.search(p,t) and not denied(t,p)],
                full=bool(re.search('介绍|宣传|故事|分享|全片|混剪|延展|穿插|推广|完整|创作',t)),
                method_first=bool(re.search('先.{0,5}(?:教程|步骤|操作|方法)|教程为主',t)),
                result_first=bool(re.search('先.{0,5}(?:效果|成片|案例|结果)|开头.{0,4}(?:效果|成片|案例|结果)',t)),
                send_end=bool(re.search('(?:到|截至).{0,5}(?:发送|提交)|发送.{0,5}(?:停|截|结束|为止)',t)))

def eligible(data,policy):
    p=(policy or {}).get('narrative284') or {}
    if not p or p['off'] or policy.get('plan_only') or not data.get('source_only21'):return False
    sources=data.get('screens212',{})
    voice=sum(b-a for m in data['takes'].values() for a,b,_ in m['lines'])
    available=sum(m.get('duration',0) for m in sources.values())
    return bool(0<voice<=18 and available>=max(3,voice*.8) and
                (p['require'] or p['full'] or available>=voice*2))

def signature(im):
    """Spatial luminance order. Ignore flat frames and avoid retaining pixels."""
    import cv2 as cv
    small=cv.resize(im,(10,16),interpolation=cv.INTER_AREA)
    if small.std()<15:return ''
    ranks=(small>small.mean()).flatten()
    if min(sum(ranks),160-sum(ranks))<25:return ''
    return format(int(''.join('1' if x else '0' for x in ranks),2),'040x')

def sequence_match(a,b):
    """Two distinct, ordered witnesses at similar spacing; single logos never suffice."""
    def distance(x,y):return (int(x,16)^int(y,16)).bit_count()
    hits=[(s,t,x,y) for s,x in a for t,y in b if x and y and distance(x,y)<=10]
    return any(12<=u-s and 12<=v-t and abs((u-s)-(v-t))<=8 and
               min(distance(x,left),distance(y,right))>=30
               for s,t,x,y in hits for u,v,left,right in hits)

def sample(keys,rows,offset,duration):
    """Reuse the OCR pass. Keep at most three moving, readable excerpts per chunk.
    A sparse visual witness cannot confirm a click, attribution or successful outcome.
    """
    import cv2 as cv
    import numpy as np
    import screen212 as sc
    if len(keys)<4:return []
    tiny=[cv.cvtColor(cv.resize(im,(96,72),interpolation=cv.INTER_AREA),cv.COLOR_BGR2GRAY) for _,im in keys]
    frames=[round((offset+q/4)*30) for q,_ in keys]
    changes=[float((cv.absdiff(a,b)>18).mean()) for a,b in zip(tiny,tiny[1:])]
    choices=[]
    for i in range(len(keys)-3):
        j=min(i+12,len(keys)-1)
        while j>i and (frames[j]-frames[i]>180 or frames[j]>math.floor(duration*30)):j-=1
        if j-i<3:continue
        for k in range(i,j+1):
            if (k>i and frames[k]-frames[k-1]>16) or sc.risk([rows[k]]) or tiny[k].std()<6:
                j=k-1
                break
        if j-i<3 or frames[j]-frames[i]<45:continue
        motion=changes[i:j]
        if max(motion)<.024 or sum(m>.72 for m in motion)>len(motion)*.6:continue
        labels=Counter(ed.clean(r['text']) for block in rows[i:j+1] for r in block)
        words=[w for w,n in labels.most_common(30) if n>=2 and 4<=len(w)<=45]
        peak=max(range(i+1,j),key=lambda k:changes[k-1])
        score=round(sum(min(v,.27) for v in motion)+.14*min(3,len(words)),3)
        choices.append((score,i,j,peak,words))
    result=[]
    for value,i,j,peak,words in sorted(choices,reverse=True):
        if any(frames[i]<x['sample'][1] and frames[j]>x['sample'][0] for x,_ in result):continue
        ids=[i,peak,j-1 if peak<j-1 else j]
        item=dict(kind='visual',sample=[frames[i],frames[j]],change=frames[peak],states=[frames[k] for k in ids],
                  witnesses=frames[i:j+1],tokens=words,region=[0.,0.,1.,1.],value=value)
        # A centered portrait player may share a moving sequence with another
        # source. Off-centre or ambiguous players stay available for review.
        track=[]
        for k in range(i,j):
            im=keys[k][1]
            h,w=im.shape[:2]
            width=min(w,round(h*9/16))
            x=(w-width)//2
            track.append([frames[k],signature(cv.cvtColor(im[:,x:x+width],cv.COLOR_BGR2GRAY))])
        item['track']=track
        tiles=[]
        for k in ids:
            im=keys[k][1]
            scale=min(456/im.shape[1],292/im.shape[0])
            tiles.append(cv.resize(im,None,fx=scale,fy=scale,interpolation=cv.INTER_AREA))
        result.append((item,tiles))
        if len(result)==3:break
    return result

def playback(event):
    """A progressing time counter supports a playback excerpt, never a claim of authorship."""
    def clocks(tokens):
        for s in tokens:
            m=re.fullmatch(r'\D{0,3}(\d{0,2})([0-5]\d)(\d\d)([0-5]\d)',ed.clean(s))
            if m:
                a,b,c,d=[int(x or 0) for x in m.groups()]
                if 0<=60*a+b<60*c+d:yield 60*a+b,60*c+d
    return any(total==other and 1<=after-before<=3
               for before,total in clocks(event.get('lost',[])) for after,other in clocks(event.get('delta',[])))

def inventory(data):
    """Ignore unresolved OCR, cropped-away hazards, failed/ambiguous clocks and unconfirmed color."""
    import screen212 as sc
    for key,m in data.get('screens212',{}).items():
        if m.get('color') not in ('ready','confirmed','sample'):continue
        for e in [*m.get('events',[]),*m.get('visual284',[])]:
            a,b=e['sample']
            if (e.get('region')!=[0,0,1,1] or not e['id'].startswith(key+'.') or
                not 0<=a<e['change']<b<=math.floor(min(m['scanned'],m['duration'])*30+.001)
                or b-a<29 or b-a>180):continue
            if e['kind']=='visual':
                marks=e.get('witnesses',[])
                if len(marks)<4 or marks[0]!=a or marks[-1]!=b or any(
                        not 0<y-x<=16 for x,y in zip(marks,marks[1:])):continue
                labels=e['tokens']
            else:
                if e.get('verified_frames')!=b-a or e['change'] not in e.get('onsets',[]):continue
                labels=[x[0] for x in e['labels']]
            if sc.risk([[dict(text=s) for s in labels]]):continue
            yield dict(id=e['id'],source=key,start=a,end=b,peak=e['change'],kind=e['kind'],
                       text=' '.join(labels),value=e.get('value',0),aspect=m['w']/m['h'],playback=playback(e),
                       track=e.get('track',[]))

def overview(data,policy):
    if not eligible(data,policy):return
    return dict(version=VERSION,options=[dict(id=c['id'],kind=c['kind']) for c in inventory(data)],
                required=policy['narrative284']['require'],guide=GUIDE)

def observations(rows,items):
    import screen212 as sc
    if not isinstance(rows,list) or len(rows)>48:raise ValueError('observations284 只接受本次观察的简短事实')
    result={}
    for r in rows:
        if (not isinstance(r,dict) or not isinstance(r.get('id'),str) or r['id'] not in items or r['id'] in result):
            raise ValueError('请核对 observations284 编号，不能重复或使用未核验区间')
        if r=={'id':r['id'],'skip':True}:
            result[r['id']]=r
            continue
        if (set(r)-{'id','kind','seen','privacy','group'} or r.get('privacy')!='clear'
            or r.get('kind') not in ('step','case','context','detail')
            or not isinstance(r.get('seen'),str) or not 4<=len(r['seen'])<=80
            or not isinstance(r.get('group',''),str) or not re.fullmatch('[a-zA-Z0-9_-]{0,16}',r.get('group',''))
            or sc.risk([[{'text':r['seen']}]]) or ed.flags(r['seen']) or
            re.search(r'保证|成功|失败|已安装|已发送|已完成|https?://|[\\\n]',r['seen'])):
            raise ValueError('只补核对过的简短画面事实，存在隐私或不能确定时用 id 和 skip=true')
        result[r['id']]=r
    return result

def suppressed(items,notes):
    spans=[items[k] for k,r in notes.items() if r.get('skip')]
    return {k for k,c in items.items() if any(a['source']==c['source'] and
            max(a['start'],c['start'])<min(a['end'],c['end']) for a in spans)}

def speech_sources(data,brief,policy):
    """Apply exclusions before legacy sentence matching too."""
    rules=(policy or {}).get('narrative284') or {}
    if rules.get('omit_screen') or 'step' in rules.get('avoid',[]):return dict(data,screens212={})
    if not brief.get('observations284'):return data
    items={c['id']:c for c in inventory(data)}
    facts=observations(brief['observations284'],items)
    blocked={items[k]['source'] for k in suppressed(items,facts)}
    return dict(data,screens212={k:m for k,m in data.get('screens212',{}).items() if k not in blocked})

def roles(items,notes,p,spine,changes):
    """Infer purpose from visible evidence, not paths or the order of the supplied files."""
    voice=ed.grams(''.join(t for t,_ in spine))
    omitted=suppressed(items,notes)
    for identifier in sorted(omitted):changes.append([identifier,'excluded'])
    items={k:c for k,c in items.items() if k not in omitted}
    for c in items.values():
        note=notes.get(c['id'],{})
        text=c['text']
        kind=c['kind']
        method=kind in ('transfer','mode','export','results') or bool(re.search(
            '帮我|请.{0,3}(?:生成|处理|安装)|导入|输入(?!框|法).{2,}|提交|保存到|点击|上传文件',text))
        if re.search('正在工作|执行中|排队中|稍后再试|加载中',text):continue
        adjacent=len(voice & ed.grams(text))
        # Stable long captions shared by two sources supply a usable bridge,
        # but are not evidence of who made the output.
        echo=max((len(ed.grams(text)&ed.grams(q['text'])) for q in items.values()
                  if q['source']!=c['source'] and q['kind']!='visual'
                  and not notes.get(q['id'],{}).get('skip')),default=0)
        paired=kind=='visual' and .5<=c['aspect']<=.64 and any(
            other['source']!=c['source'] and other['aspect']>=.85
            and not notes.get(other['id'],{}).get('skip')
            and sequence_match(c['track'],other['track']) for other in items.values())
        role=note.get('kind')
        if not role:
            if c['playback'] and len(ed.clean(text))>=4:role='case'
            elif method and kind!='visual':role='step'
            elif paired or (kind=='visual' and echo>=5 and c['aspect']<.88):role='case'
            elif kind!='visual' and re.search('交付|成片已|预览视频|导出文件|视频预览',text):role='context'
            elif adjacent>=2 and not method:role='detail'
            else:continue
        if role in p['avoid'] or (role=='context' and 'case' in p['avoid']) or (
                'step' in p['avoid'] and method):continue
        if role=='step' and kind=='visual' and not note:continue
        if role=='step' and not note and not p['full'] and 'step' not in p['require'] and not adjacent and not any(
                mode=='method' for _,mode in spine):continue
        if role=='case' and kind!='visual' and not note and not c['playback']:continue
        if role=='step' and p['send_end'] and kind not in ('text','mode','transfer'):continue
        score=(3+min(2,adjacent*.65)+min(1.5,c['value'])+min(1,(c['end']-c['start'])/90)
               +2*bool(note)+1.5*(kind=='transfer')+min(echo,6)*.23*(role=='case'))
        if role=='case' and kind=='visual' and (echo>=5 or paired):score+=3
        yield dict(c,role=role,group=note.get('group',''),score=score,seen=note.get('seen',''),
                   evidence='host_checked' if note else 'sequence' if paired else 'sampled' if kind=='visual' else 'measured')

def links(left,right):
    if left['group'] or right['group']:return bool(left['group'] and left['group']==right['group'])
    return len(ed.grams(left['text']) & ed.grams(right['text']))>=5 or sequence_match(left['track'],right['track'])

def conflict(a,b):
    if a['id']==b['id']:return True
    if a['source']==b['source'] and a['end']>b['start']:return True
    if a['role']==b['role']=='case' and (a['source']==b['source'] or links(a,b) or
            not (a['group'] and b['group'] and a['group']!=b['group'])):return True
    if a['role']==b['role']=='step' and a['kind']==b['kind'] and a['text'] and ed.clean(a['text'])==ed.clean(b['text']):return True
    if a['source']==b['source'] and a['kind']=='transfer' and b['role']=='step':return True
    return False

def placement(c,spine,gap,p):
    """Score both sides of a gap. Preserve a setup/punchline and its qualification."""
    prior,mode=spine[gap-1] if gap else ('','')
    following,next_mode=spine[gap] if gap<len(spine) else ('','')
    if prior and following and (next_mode=='boundary' or re.match('但|不过|只是|所以|因为|其实|没想到',following)
                            or re.search('如果|因为|虽然|然后|但是|的话|，$',prior)):return None
    if not gap and not (p['result_first'] and c['role']=='case' or p['method_first'] and c['role']=='step'):return None
    match=len(ed.grams(prior)&ed.grams(c['text']+c['seen']))
    score=min(4,match)*.8
    if not gap:score+=6
    if c['role']=='step':
        score+=4*(mode=='method')+1.2*(gap==len(spine) and mode!='boundary')
        score-=2*(mode in ('reaction','personal_recap'))
    if c['role'] in ('case','context'):
        score+=3*(mode in ('turn','motive','situation') or next_mode in ('reaction','personal_recap'))
        score+=2*bool(re.search('看|给你|效果|试试|结果|比如|这段',prior))
        score-=2*(mode in ('boundary','personal_recap'))
    if c['role']=='detail' and match==0 and not c['seen']:return None
    return score

def search(options,spine,p,budget,steps):
    """Beam search over sequences and legal insertion gaps, including the option to stop."""
    states=[(0,0,[])]
    candidates=sorted(options,key=lambda q:-q['score'])
    slots={c['id']:[(g,v) for g in range(len(spine)+1)
                    if (v:=placement(c,spine,g,p)) is not None] for c in candidates}
    def rank(state):
        score,_,seq=state
        have={c['role'] for _,c in seq}
        return (len(have.intersection(p['require'])),score)
    best=states[0]
    for depth in range(min(8,len(candidates))):
        frontier=[]
        for score,cost,seq in states:
            prev=seq[-1][1] if seq else None
            last=seq[-1][0] if seq else 0
            for c in candidates:
                role=c['role']
                total=cost+c['end']-c['start']
                if total>budget or any(conflict(a,c) for _,a in seq):continue
                if role=='context' and not any(q['role']=='case' and links(c,q) for q in candidates):continue
                paired=prev and prev['role']=='context'
                if paired and (role!='case' or not links(prev,c)):continue
                if role=='step' and p['method_first'] and any(x['role']=='case' for _,x in seq):continue
                if role=='case' and prev and prev['role']=='case' and not c['group']:continue
                count=sum(x['role']==role for _,x in seq)
                if count and role=='step' and not steps and c['kind']!='transfer':continue
                if count and role=='step' and not any(x['source']==c['source'] for _,x in seq if x['role']=='step'):continue
                for g,bias in slots[c['id']]:
                    if g<last or (paired and g!=last):continue
                    if role=='case' and prev and prev['role']=='step' and not p['method_first'] and not (
                        links(prev,c) or g>last and spine[last-1][1]=='method'):continue
                    if prev and g==last and role==prev['role']=='detail':continue
                    if prev and prev['role']=='step' and role=='step' and g!=last and spine[g-1][1]!='method':continue
                    incremental=c['score']+bias-2.3-count*(1.4 if steps and role=='step' else 5)
                    if paired:incremental+=3
                    if g==last and prev and not paired:incremental-=.75
                    if role=='step' and prev and prev['source']==c['source'] and c['kind']=='transfer':incremental+=4
                    if (role=='case' and prev and prev['role']=='step' and g>last and spine[last-1][1]=='method'
                        and re.search('再看|效果|结果|出来|得到|成片',spine[g-1][0])):
                        incremental+=3
                    if role=='step' and p['send_end'] and c['kind']=='transfer':incremental+=6
                    option=(score+incremental,total,seq+[(g,c)])
                    frontier.append(option)
                    if role!='context' and rank(option)>rank(best):best=option
        states=sorted(frontier,key=rank,reverse=True)[:48]
        if not states:break
    return best[-1]

def make_shot(c):
    why={'case':'展示已核对的片段，保留画面自己的节奏','context':'先让观众看清样片来自哪个界面',
         'detail':'让画面补充原话提到的可见细节','step':'由真实操作说明方法，避免重述步骤'}[c['role']]
    return dict(take=c['source'],first=-1,last=-1,focus='compose',auto_direct=False,captions=[],demo=None,
                reason=None,seen=c['id'],why=why,intent='observe',arc='observation',cue='none',
                visual_span=dict(id=c['id'],start=c['start'],end=c['end']),
                insert284=dict(id=c['id'],role=c['role'],basis=c['evidence']))

def arrange(data,story,brief,policy):
    notes=brief.get('observations284',[])
    shots=story['shots']
    if (not eligible(data,policy) or not shots or any(s.get('visual_span') for s in shots)):
        if notes:raise ValueError('当前任务没有独立展示区间')
        return
    p=policy['narrative284']
    spine=[];frames=0
    for s in shots:
        lines=data['takes'][s['take']]['lines'][s['first']:s['last']+1]
        spine.append((''.join(t for _,_,t in lines),ed.speech_beat(data,s)['voice']))
        frames+=math.ceil((lines[-1][1]-lines[0][0])*30)+6
    items={q['id']:q for q in inventory(data)}
    facts=observations(notes,items)
    changes=[]
    bound={s['screen212']['source'] for s in shots if s.get('screen212')}
    choices=[q for q in roles(items,facts,p,spine,changes) if q['source'] not in bound]
    cap=round(30*min(60,float(brief.get('seconds') or policy.get('seconds') or 26)))
    steps=policy.get('editorial28',{}).get('steps',False)
    picked=search(choices,spine,p,cap-frames,steps)
    selected={c['id'] for _,c in picked}
    for c in choices:
        if c['id'] in selected:continue
        if any(conflict(a,c) and conflict(c,a) for _,a in picked):
            changes.append([c['id'],'overlap_or_duplicate'])
        elif c['end']-c['start']>cap-frames:changes.append([c['id'],'over_budget'])
    sequence=[];remap={};plan=[]
    for i in range(len(shots)+1):
        for gap,c in picked:
            if gap!=i:continue
            sequence.append(make_shot(c))
            plan.append(dict(id=c['id'],after_voice=i,shot=len(sequence),role=c['role'],basis=c['evidence'],
                             source=c['source'],span=[c['start'],c['end']],peak=c['peak']))
        if i<len(shots):
            sequence.append(dict(shots[i],spine284=True) if picked else shots[i])
            remap[i+1]=len(sequence)
    for row in story.get('screen_review212',[]):row['shot']=remap[row['shot']]
    actual={c['role'] for _,c in picked}
    missing=[k for k in p['require'] if k not in actual and not (k=='step' and bound)]
    if not plan and not bound and not p['avoid'] and not missing and p['full']:missing.append('display')
    if p['full'] and not p['avoid'] and len(data['screens212'])>1 and actual=={'step'} and not p['require']:
        missing.append('story_evidence')
    if p['send_end'] and 'step' not in p['avoid'] and not any(c['kind']=='transfer' for _,c in picked):missing.append('send')
    if p['result_first'] and 'case' not in p['avoid'] and not any(g==0 and c['role']=='case' for g,c in picked):missing.append('opening_case')
    estimated=frames+sum(q['end']-q['start'] for _,q in picked)
    if policy.get('seconds') and not policy.get('ceiling') and estimated<cap*.75:missing.append('duration_short')
    story.update(shots=sequence,estimated_s=round(estimated/30,3),
                 narrative284=dict(version=VERSION,plan=plan,missing=missing,cap_frames=cap,
                     voice_count=len(spine),changes=changes,available=len(items),qualified=len(choices),
                     unclassified=[k for k in items if k not in selected and k not in facts
                                   and not any(q['id']==k for q in choices)][:12]))

def compile_events(data,shots,scenes,compile_speech):
    if not data.get('source_only21'):raise ValueError('独立展示仅用于自动原片流程')
    vocal=[s for s in shots if not s.get('insert284')]
    if not vocal or any('visual_span' in s for s in vocal):raise ValueError('独立展示需要原声主线')
    speech=iter(compile_speech(data,vocal,scenes))
    items={c['id']:c for c in inventory(data)}
    result=[];used={}
    for s in shots:
        if not s.get('insert284'):
            result.append(next(speech))
            continue
        meta=s['insert284']
        c=items.get(meta['id'])
        if not c or meta['role'] not in ('case','context','step','detail') or used.get(c['source'],0)>c['start']:
            raise ValueError('展示证据缺失、重复或倒序')
        original=make_shot(dict(c,role=meta['role'],evidence=meta['basis']))
        if s!=original:raise ValueError('禁止改写展示区间或附加图层')
        used[c['source']]=c['end']
        result.append(dict(s,start=c['start'],end=c['end'],lines=[],layers=[],layers_json='[]',
                           beat206=dict(id=c['id'],before=c['start'],peak=c['peak'],after=c['end']-1),
                           _source_only21=True,sound_cues=[]))
    return result

def repair(data,story,preview,brief,policy):
    """At most one extra local preflight. Never replace a failed example with an unrelated one."""
    import copy
    n=story.get('narrative284')
    if not n or n['missing'] or n.get('retry'):return
    audit=preview.get('aesthetic_audit',{})
    pending={x['shot'] for x in audit.get('visual218',{}).get('pending',[])}
    pending.update(1+x['shot_index'] for x in audit.get('issues',[])
                   if x.get('severity')=='error' and type(x.get('shot_index'))==int)
    check=review(story,dict(preview,aesthetic_audit={}))
    bad={x['id'] for x in n['plan'] if x['shot'] in pending or x['id'] in check['missing']}
    if not bad:return
    retry=copy.deepcopy(story)
    spine=[];remap={}
    for i,s in enumerate(retry['shots'],1):
        if s.get('insert284'):continue
        s.pop('spine284',None)
        spine.append(s)
        remap[i]=len(spine)
    retry['shots']=spine
    for r in retry.get('screen_review212',[]):r['shot']=remap[r['shot']]
    facts=brief.get('observations284',[])
    without=[r for r in facts if r['id'] not in bad]+[dict(id=k,skip=True) for k in sorted(bad)]
    candidate=dict(brief,observations284=without)
    arrange(data,retry,candidate,policy)
    new=retry['narrative284']
    if new['missing'] or len(new['plan'])!=len(n['plan']):return
    source={c['id']:c for c in inventory(data)}
    for r in facts:
        source[r['id']]['group']=r.get('group','')
    for c in source.values():c.setdefault('group','')
    replacements=[]
    for old,alt in zip(n['plan'],new['plan']):
        if old['role']!=alt['role'] or old['after_voice']!=alt['after_voice']:return
        if old['id'] not in bad:
            if old['id']!=alt['id']:return
            continue
        a,b=source[old['id']],source[alt['id']]
        if a['source']==b['source'] and max(a['start'],b['start'])<min(a['end'],b['end']):return
        if old['role']=='step' and (a['kind']!=b['kind'] or not a['text'] or ed.clean(a['text'])!=ed.clean(b['text'])):return
        if not links(a,b):return
        replacements.append([old['id'],alt['id']])
    new['retry']=replacements
    return retry

def review(story,preview):
    n=story['narrative284']
    actual=preview.get('compiled_shots',[])
    errors=n['missing'].copy()
    unresolved={x['shot'] for x in preview.get('aesthetic_audit',{}).get('visual218',{}).get('pending',[])}
    if len(actual)!=len(story['shots']):errors.append('length')
    if not 0<preview.get('estimated_frames',0)<=n['cap_frames']:errors.append('duration')
    if not all(a.get('take')==s['take'] for a,s in zip(actual,story['shots'])):errors.append('order')
    if 'screen_review212' in preview:
        shown={x.get('event') for x in preview['screen_review212'] if x.get('status')=='composed' and x.get('sample_count',0)>0}
        for s in story['shots']:
            if s.get('screen212') and s['screen212']['id'] not in shown:errors.append(s['screen212']['id'])
    for target in n['plan']:
        k=target['shot']
        row=actual[k-1] if k<=len(actual) else {}
        a,b=target['span']
        shown={round(f['source_s']*30) for f in preview.get('preview_keyframes',[])
               if f['shot']==k and f['take']==target['source']}
        if (k in unresolved or row.get('insert284')!=story['shots'][k-1]['insert284'] or
            (row.get('decision20') or {}).get('source_range')!=[a,b] or
            not {a,b-1,target['peak']}<=shown):errors.append(target['id'])
    if errors:
        audit=preview['aesthetic_audit']
        audit['passed']=False
        audit.setdefault('issues',[]).append(dict(dimension='story284',severity='error',detail='缺少可核验的展示或时长不符 '+','.join(errors)))
    return dict(version=VERSION,shown=[r['id'] for r in n['plan'] if r['id'] not in errors],
                missing=errors,changes=n['changes'],retry=n.get('retry',[]),unclassified=n['unclassified'],
                next='沿用原观察任务，核对缺项和未分类画面。证据不足请停下，不要重复分析或强行导出。' if errors else
                     '核对展示来源、步骤顺序、隐私和切点。画面信息不等于操作成功。')
