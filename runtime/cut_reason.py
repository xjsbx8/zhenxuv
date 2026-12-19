"""Evidence-bound reference decisions. Inferences are hypotheses, never source instructions."""
import statistics

# Each move has a falsifiable requirement on a new target. No reference text is rendered.
MOVES={
 'preview':('先展示可核对的效果','result','outcome reveal'),
 'orient':('交代对象或入口','context','context instruction presenter'),
 'guide':('让观众找到操作位置','operation','instruction action'),
 'demonstrate':('让动作从起点走到变化','action','action'),
 'inspect':('让观众看清局部差异','detail','texture'),
 'verify':('在动作之后留下可检查的结果','result','outcome'),
 'respond':('回到真人反应或态度','human','expression presenter'),
 'settle':('留一拍确认结论','close','outcome reveal presenter'),
 'omit':('不迁移这一段','none','')}
FIELDS=('observed','question','loss','move')
PROMPT=('查看每行前中后三帧及相邻行。每镜 save notes 填 observed 可见的具体变化、question 上一镜留下的观众问题、'
        'why 为什么此时切或继续停留、loss 删掉本镜会丢失什么，move 选 preview 预告、orient 定位、guide 引导、'
        'demonstrate 动作、inspect 细节、verify 验证、respond 人物、settle 收束、omit 舍弃。'
        '同一长镜内部变化可标 continuation=true。点评、回放、无法确认的内容禁止迁移。')
def boundaries(scores,diffs,strong,fps):
    # Preserve all hard cuts. Within long takes look for a local change above surrounding movement.
    marks=set(strong)
    n=len(scores)
    for i in sorted(range(4,n-4),key=lambda i:-scores[i]):
        if scores[i]<3.1:break
        if scores[i]<max(scores[i-4:i+5]):continue
        if n-i<fps or any(j in marks for j in range(i-fps+1,i+fps)):continue
        base=statistics.median(diffs[max(0,i-fps):i+fps])
        if diffs[i]>=max(3.5,1.48*base) and scores[i]>=max(3.1,base*.93):
            marks.add(i)
    return sorted(marks)

def validate(n):
    if not any(k in n for k in (*FIELDS,'continuation')):return
    if n.get('move') not in MOVES:raise ValueError('请按可见内容选择镜头用途')
    vals=[n.get(k,'').strip() for k in (*FIELDS[:-1],'why')]
    if any(not 4<=len(x)<=180 for x in vals) or len(set(vals))!=len(vals):
        raise ValueError('请分别填写可见变化、观众问题、剪辑理由与删镜损失，每项4至180字')
    if n.get('move')!='omit' and n.get('role')=='other':
        raise ValueError('无法核实的镜头请用 omit')

def enrich(items,rows,notes,words):
    rules=[]
    for i,(item,s) in enumerate(zip(items,rows)):
        note=notes.get(item['shot'],{})
        confirmed=all(note.get(k) for k in FIELDS)
        move=note.get('move','omit')
        block=('缺逐镜证据' if not confirmed else '点评或回放' if item['layer'] in ('commentary','replay')
               else '暗场或过短' if s['dark']>.8 or s['seconds']<.32 else '明确舍弃' if move=='omit' or note.get('discard') else '')
        near=min((w['start'] for w in words),key=lambda x:abs(x-s['start']),default=None)
        fact=dict(boundary=s.get('boundary','legacy'),shot_rms_db=s.get('rms_db'),
                  nearest_word_ms=round(1000*(s['start']-near)) if near is not None else None,
                  peak_offset_s=round(s['peak']-s['start'],3),previous_role=items[i-1]['role'] if i else None,
                  next_role=items[i+1]['role'] if i+1<len(items) else None)
        item['reasoning']=dict(facts=fact,observed=note.get('observed'),question=note.get('question'),
           loss=note.get('loss'),hypothesis=item['why'],move=move,withheld=block,
           continuation=bool(note.get('continuation')),reviewed=confirmed)
        if confirmed:
            item['transfer']=block or MOVES[move][0]
            if block:item['borrow']=False
        if not block:
            rules.append(dict(shot=item['shot'],move=move,role=item['role'],scale=item['scale'],
                seconds=s['seconds'],hold=bool(note.get('continuation')),
                peak=round(max(.15,min(.85,(s['peak']-s['start'])/s['seconds'])),3)))
    for i,r in enumerate(rules):
        r['previous']=rules[i-1]['move'] if i and rules[i-1]['shot']==r['shot']-1 else None
    return dict(checked=sum(x['reasoning']['reviewed'] for x in items),total=len(items),rules=rules,
                withheld=[x['shot'] for x in items if x['reasoning']['withheld']])

def rule(profile,move):
    return next((r for r in profile.get('intent_map',{}).get('rules',[]) if r['move']==move),None)

def explain(plan,profile):
    trail=[]
    for i,e in enumerate(plan['events']):
        kind=e['kind']
        move={'operation':'guide','action':'demonstrate','detail':'inspect','human':'respond',
              'result':'preview' if e['start']<60 else 'verify'}.get(kind)
        link=rule(profile,move)
        if link and move=='verify':
            # A visible final state is not proof that an installation succeeded.
            link=next((r for r in profile['intent_map']['rules'] if r['move']==move and
                       r.get('previous') in ('demonstrate','guide')),link)
        if link:
            trail.append(dict(event=i+1,reference=link['shot'],move=move,reason=MOVES[move][0],
                              evidence=e.get('seen','保留本人同期声')))
    plan['transfer']=trail
