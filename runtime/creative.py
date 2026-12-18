"""Story reasoning on the edited 30 fps clock. Semantic inputs never carry drawing commands."""
import re,math,statistics
from difflib import SequenceMatcher
REV='story-1.4.1'
def protect(plan,words,duration,recheck):
    gaps=[(round(a,3),round(b,3)) for a,b in zip([0]+[w['end'] for w in words],[w['start'] for w in words]+[duration]) if b-a>.92]
    guarded=bool(any((a>0 and b<duration-.04) or b-a>2.5 for a,b in gaps) or recheck or plan['stats']['retained']<duration*.75)
    if guarded:
        plan.update(keep=[(0,duration)],dropped=[])
        plan['stats'].update(retained=round(duration,3),removed=0,cuts=1,filler=0,repeat=0,slip=0)
    plan['stats'].update(protected=guarded,gaps=gaps,recheck=recheck)
def cues(shot,frames,words):
    import spoken
    offset=round(shot['src_start']*30)
    ws=[w for w in words if offset<=round(w['start']*30)<offset+frames]
    text=shot['caption'].strip()
    if not text or not ws:return []
    raw='';timing=[]
    for w in ws:
        token=w['word']
        raw+=token;timing.extend([(round(w['start']*30)-offset,round(w['end']*30)-offset)]*len(token))
    mapping={a+i:timing[b+i] for a,b,n in SequenceMatcher(None,text,raw,autojunk=False).get_matching_blocks()for i in range(n)}
    if len(mapping)<len(text)*.5:raise ValueError('字幕原文改动过大，请保留转写时间锚点')
    # Spread substitutions over the replaced sound, not a repeated left anchor.
    # This prevents a run of corrected characters from introducing a fake pause.
    for tag,i,j,a,b in SequenceMatcher(None,text,raw,autojunk=False).get_opcodes():
        if tag=='replace':
            start,stop=timing[a][0],timing[b-1][1]
            for k in range(i,j):
                mapping[k]=(start+round((stop-start)*(k-i)/(j-i)),start+round((stop-start)*(k+1-i)/(j-i)))
        elif tag=='delete':
            anchor=timing[a-1][1] if a else timing[0][0]
            for k in range(i,j):mapping[k]=(anchor,anchor)
    bounds=[0]
    for j in range(1,len(text)):
        pause=mapping[j][0]-mapping[j-1][1]
        if pause>20 or (text[j-1] in '到看问说' and re.match('[他她你我它](?:在|是|有|会|能|要)',text[j:]) and j-bounds[-1]>=5 and len(text)-j>=6) or ((text[j-1] in '，,。！？!?；; ' or re.match('但是|不过|然后|这个东西|你看|所以|喜欢|后跟(?=踩|垫|厚|薄|高|有)|鞋底|上脚|你看的|走路|当时你|结果|比如说|我没有|那这个',text[j:])) and j-bounds[-1]>=3 and len(text)-j>=3):
            bounds.append(j)
    rows=[]
    for i,j in zip(bounds,bounds[1:]+[len(text)]):
        for u,v in spoken.breaks(text[i:j]):
            part=text[i+u:i+v].strip(' ，,。；;')
            if not part:continue
            a,b=mapping[i+u][0],mapping[i+v-1][1]
            if rows and (a-rows[-1][0]<8 or len(part)<2) and a-rows[-1][1]<18 and len(rows[-1][2]+part)<=15:
                rows[-1][1:]=[b,rows[-1][2]+part]
            else:rows.append([max(0,a),min(b,frames),part])
    for i,row in enumerate(rows):
        nxt=rows[i+1][0] if i+1<len(rows) else frames
        row[1]=min(nxt,max(row[0]+6,row[1]+(5 if nxt-row[1]>18 else 18)))
    return [tuple(x)for x in rows if x[1]>x[0]]
def cleaned(txt):return re.sub(r'[^\w]','',txt)
def find(pattern,text):
    v=re.search(pattern,text)
    return v[0] if v else ''
def direct(base,data,shots,pages,auth,hints,words=(),actor_mode='auto'):
    import colorsys
    s=data['source'];ref=data['model'];frames=base['frames']
    rows=[dict(i=i,start=round(a*30),end=round(b*30),text=text)for i,(a,b,text) in enumerate(pages)]
    body=''.join(cleaned(x['text'])for x in rows)
    if not body:raise ValueError('缺少可用口播')
    marks={}
    for hint in hints:
        if set(hint)-{'quote','intent','speaker'}:raise ValueError('语义补充只能包含原文、意图和原文中的角色')
        quote=cleaned(hint['quote']);who=hint.get('speaker','')
        if not quote or body.count(quote)!=1 or (who and (who not in body or len(who)>8)):raise ValueError('语义引文必须在口播中唯一出现，角色必须来自原文')
        hits=[x['i'] for x in rows if quote in cleaned(x['text'])]
        if len(hits)!=1 or hits[0] in marks:raise ValueError('请提供同一字幕句内不重复的引文')
        marks[hits[0]]=hint
    product=find(r'[\u4e00-\u9fff]{0,3}(?:耳机|拖鞋|键盘|洗面奶|面霜|水杯|奶瓶|纸巾|口红|洗发水|相机|背包|充电宝)',re.sub('^(这款|这双|这个|推荐)','',body))
    benefit=r'回弹|舒服|柔软|轻盈|轻松|省心|亲肤|耐磨|防滑|降噪|保湿|续航|不粘|透气|耐用|吸水|省时|便携|保暖|毛绒'
    retrieval=bool(re.search('搜|查到|找到|回看|回溯|检索',body))
    cast={};current=None;pending=False;feedback=[];used=set()
    def person(name):
        if name not in cast:cast[name]=dict(id='C'+str(len(cast)+1),name=name,appearances=[])
        return cast[name]
    mode='demo' if retrieval else 'product' if product or len(re.findall(benefit,body))>=3 else 'dialogue' if re.search('怎么了|你不是|你不说|你真行|我还|你说|他[说问]|她[说问]',body) else 'talk'
    hue=ref.get('highlight_hue')
    if hue==None:hue=ref.get('accent_hue') or 0
    def ink(deg,sat,val):return '#'+''.join('%02x'%round(c*255)for c in colorsys.hsv_to_rgb((deg%360)/360,sat,val))
    accent=ink(hue,.65,1);ground=ink(hue+170,.63,.55);paper=ink(hue,.09,1)
    def current_name(cast,cid):
        return next(c['name']for c in cast.values()if c['id']==cid)
    for i,row in enumerate(rows):
        text=cleaned(row['text']);hint=marks.get(i,{})
        role=hint.get('speaker') or find('同事|老板|领导|客户|朋友|闺蜜|同学|店员|妈妈|爸爸|同桌|室友|老师|主管|甲方|客服|队友',text)
        if role:
            if current and current['name']!=role:pending=False
            current=person(role)
        negative=find('没(?:有)?(?:发过|说过|保存|收到|看过|见过|做过)|不可能|不承认|忘(?:记|了)|不见了|找不到|没有|不能|无法|丢了|失败|不对|从来没',text)
        report=find('事后说|又说|却说|时候说|跟.{0,2}说|告诉|问我|对.{0,2}说|他[说问]|她[说问]|回复|回答|表示|声称|反驳|否认',text)
        proof=find('找到|查到|打开|点击|结果|回看|搜到|查找|回放|回溯|显示|检索|搜[索一下]|看这里',text)
        why=find('为什么|在哪里|怎么做|多少钱|多久|怎么办|几点|什么时候|怎么了',text)
        selling=find(benefit,text)
        if negative:intent='conflict'
        elif proof:intent='result'
        elif report:intent='bridge'
        elif current and (role or re.search('发[来过]|发给|答应|说好',text)):intent='setup'
        elif selling:intent='benefit'
        elif why:intent='question'
        elif i==0:intent='hook'
        else:intent='speech'
        intent=hint.get('intent',intent)
        linked=bool(current and (intent in ('setup','bridge') or (intent in ('conflict','reply') and (pending or role or report))))
        if not linked and intent=='setup':intent='speech'
        if intent=='result' and negative:intent='conflict'
        if linked:current['appearances'].append(i)
        row.update(intent=intent,character=current['id'] if linked else None,emphasis=selling or negative or why or proof,host=bool(hint))
        pending=bool(current and (report or intent=='bridge')) or (pending and intent=='speech' and len(text)<6)
        if intent=='result':current=None
    # Only evidence from the user-provided candidate pool can occupy a proof layer.
    evidence=None;winner=0
    for f,x in data['screens'].items():
        if not x:continue
        match=bool(x['term'] and x['term'] in body and not re.search('微信|wechat|weixin|@|号[:：]|[0-9]{6,}',x['term'],re.I))
        contextual=x['chat'] and re.search('消息|微信|聊天',body) and re.search('时间|什么时候|几点',body)
        score=2 if match else 1 if contextual else 0
        if retrieval and score>winner:
            evidence=dict(x,file=f,match='query' if match else 'window_only')
            winner=score
    if retrieval and not evidence:feedback.append('未验证相符录屏，保留人物，不合成搜索结果')
    if evidence and winner==1:feedback.append('仅验证应用窗口记录，不代表某条消息的发送时间')
    profile=auth['profile']['profile']
    if frames/30>profile.get('max_seconds',14400)+.04:raise ValueError('超过编导 Skill 时长上限，请先缩短素材')
    accent_enabled=actor_mode!='off' and profile.get('brand_pack',{}).get('mascot')!='off'
    allow_actor=accent_enabled and actor_mode=='story'
    layers=[];active=set();last=-frames-300
    def put(kind,a,b,**kw):
        a,b=max(0,a),min(frames,b)
        if b>a:layers.append(dict(kind=kind,start=a,end=b,**kw))
    put('source',0,frames)
    trigger=next((x for x in rows if x['intent']=='result'),None)
    proof_start=proof_end=frames
    if trigger and evidence:
        proof_start=max(trigger['start'],min(trigger['start']+10,frames-42),frames-min(107,round(evidence['seconds']*30)+13))
        if trigger['end']+20<proof_start:
            # Evidence may conclude before the speaker finishes explaining. Return to the speaker afterwards.
            proof_start=max(trigger['start'],trigger['end']-24)
            proof_end=min(frames,proof_start+round(evidence['seconds']*30))
        if proof_end-proof_start<25:proof_start=proof_end=frames
    if proof_start<frames:
        put('screen',proof_start,proof_end,asset=evidence,layout='dual')
        put('presenter',proof_start,proof_end,cutout=True)
    elif evidence:feedback.append('结果语句过短或未落在结尾，保留原画')
    # Map speaking roles to persistent IDs. Preserve an already acted conversation.
    for row in rows:
        i,a,b,txt=row['i'],row['start'],min(row['end'],proof_start),cleaned(row['text'])
        why='延续原镜头，保留动作和语气';intent=row['intent'];cid=row['character']
        if a>=proof_end:why='结果展示完毕，回到主讲'
        elif a>=proof_start:why='实际检索界面与口播上下文相符'
        elif b-a>=12:
            if allow_actor and cid and intent in ('conflict','reply') and (cid in active or row['host']):
                put('actor',a,b,id=cid,pose='shrug',full=True)
                say=row['emphasis'] if len(row['emphasis'])>=3 else txt if len(txt)<=7 else ''
                if say:put('title',a,b,text=say,slot='top')
                why='承接同一说话人的前言，切换到角色反应';active.add(cid)
            elif allow_actor and cid and intent=='setup' and cid not in active:
                end=min(proof_start,rows[i+1]['end'] if i+1<len(rows) and rows[i+1]['character']==cid and rows[i+1]['intent']=='setup' else b)
                put('actor',a,end,id=cid,role=current_name(cast,cid),pose='send' if re.search('消息|聊天|手机|回复|发过',body)else 'reply',full=False)
                active.add(cid);why='先建立叙述中的角色，保留真人主讲'
            elif mode=='product' and a-last>max(75,round(108-26*ref.get('gesture_ratio',0))):
                key=product if product and product in txt else row['emphasis'] if intent=='benefit' else ''
                # Subjective claims without visual support do not need a second line of emphasis.
                if key in ('舒服','省心','轻松','耐用','省时','便携'):key=''
                if key and not find('并非|一点也不|不够|不太|没有|不是|不能|不再|不'+re.escape(key),txt):
                    put('title',a,b,text=key,slot='margin');last=a;why='留出商品展示区，只强调原话里的品类或感受'
            elif mode=='demo' and intent in ('hook','conflict','question') and a-last>41:
                from portrait_direct import title_for
                key=title_for(txt) if intent=='hook' else row['emphasis']
                if key in ('没有','没','无法'):key=''
                if intent=='conflict' and '忘' in key and '在哪里' in txt:key='在哪里？'
                if intent=='hook' and not re.search('神器|技巧|新功能|教程|妙招',txt):key=''
                if key:
                    if allow_actor and any(r['character'] for r in rows[i+1:i+3]):
                        row['reason']='保留主讲开场，为随后的角色动作留白'
                        continue
                    hero=intent=='hook' and len(key)<=5 and b-a>=28 and base.get('face_hits',0)>1
                    if hero:put('presenter',a,b,cutout=True,layout='opening')
                    put('title',a,b,text=key+('？' if intent=='question' and not key.endswith('？') else ''),slot='hero' if hero else 'side')
                    if '甩锅' in key:put('prop',a,b,asset='pan')
                    last=a;why='用原话中的难题引出后面的检索演示'
            elif mode=='dialogue' and a-last>55:
                cue=re.search(r'(?:换了?|备了|带了|拿出|买了|想要|你不说要|不是说要|原来是)([\u4e00-\u9fff]{2,5})(?:吗|呢|吧|了)?$',txt)
                key=cue[1].removesuffix('吗') if cue else (txt if 2<=len(txt)<=4 and re.search('[!?！？]',row['text']) else '')
                if key and key not in used:
                    put('title',a,b,text=key,slot='margin');last=a;used.add(key);why='保留真人对戏，强调引起冲突的原话'
            elif mode=='talk' and intent in ('question','conflict','benefit') and a-last>57:
                key=row['emphasis']
                if len(key)>=2:put('title',a,b,text=key,slot='side');last=a;why='保留讲述者的表情并突出语义重音'
        if a<proof_start<row['end']:why+='，随后让位给核实过的录屏'
        if a<proof_end<row['end']:why+='，随后回到主讲'
        row['reason']=why
    if active and proof_start<proof_end-29:
        who=next((x['character'] for x in reversed(rows)if x['character'] in active),None)
        put('actor',max(proof_start+17,proof_end-39),proof_end,id=who,pose='reply',full=False,callback=True)
    for m in base['moves']:
        if m['end']>=proof_start or mode in ('product','dialogue') or any((x['kind']=='presenter' or (x['kind']=='actor' and x.get('full'))) and m['begin']<x['end'] and m['end']>x['start'] for x in layers):continue
        put('camera',m['begin'],m['end'],peak=m['peak'],gain=m['gain'],x=m['x'],y=m['y'],source=m['focus_source'])
    import acting,directing_policy as policy
    phonetic_clock=acting.stage(rows,layers,cast,shots,words,True,mode,proof_start) if allow_actor else list(acting.syllables(shots,words))
    opening=dict(mode='human',reason='缺少与开头相符的实证')
    if evidence and proof_start<60:opening=dict(mode='matched',reason='同步演示已在开头')
    if not allow_actor and evidence and 60<=proof_start<frames:
        seen=('聊天窗口记录' if evidence['match']=='window_only' else evidence['term']+'检索结果列表')
        profile=ref.get('intent_profile',{})
        pick=policy.pick([r['text'] for r in rows],[dict(line=1,seen=seen,frames=[0,round(evidence['seconds']*30)])],profile)
        if pick:
            stop=min(55,profile.get('hold_frames',45),pick['frames'][1],proof_start)
            layers[:]=[l for l in layers if l['kind']=='source' or l['start']>=stop]
            put('screen',0,stop,asset=evidence,layout='dual')
            put('presenter',0,stop,cutout=True)
            opening=dict(mode='teaser',frames=stop,reason=seen)
            for r in rows:
                if r['start']<stop:r['reason']='提前展示'+seen+'，保留口播顺序'
    ip=policy.accent(rows,[(l['start'],l['end']) for l in layers if l['kind'] in ('screen','presenter')],
                     accent_enabled and not allow_actor and mode not in ('product','dialogue'))
    if ip:
        layers[:]=[l for l in layers if l['kind']=='source' or l['start']>=ip['end'] or l['end']<=ip['start']]
        layers.append(dict(ip,kind='actor',id='accent',prop=None))
        r=next(r for r in rows if r['start']<=ip['start']<r['end'])
        r.update(reason=ip['reason'],character='accent')
        cast['accent']=dict(id='accent',name='小熊 · 无声反应',appearances=[r['i']])
    for row in rows:put('caption',row['start'],row['end'],text=re.sub('微信|wechat|weixin','＊＊',row['text'],flags=re.I))
    for layer in layers:
        if layer['kind']=='title':layer['text']=re.sub('微信|wechat|weixin','＊＊',layer['text'],flags=re.I)
    priority=['source','camera','screen','presenter','actor','prop','title','caption']
    layers.sort(key=lambda x:(priority.index(x['kind']),x['start']))
    return dict(revision=REV,decisions=dict(opening=opening,ip=ip,primary='story' if allow_actor else 'human'),speech_clock=phonetic_clock,performance='creative',frames=frames,genre=mode,script=rows,cast=list(cast.values()),layers=layers,
                reference=ref,tracking=s['tracking'],review=feedback,palette=dict(accent=accent,ground=ground,paper=paper),
                skill=auth['sha'],opening=auth['choice']['opening'],source_frames=len(s['frames']))
