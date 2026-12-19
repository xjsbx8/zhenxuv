"""Shared 30fps editorial policy. Never touch audio or infer an unobserved result."""
import re
def tags(text):
    return {i for i,rx in enumerate(('消息|聊天|对话|聊天框|发给|同事|微信|甩锅|聊天记录','文档|文件|表格|合同|报告','视频|抖音|短片|播放','配置|安装|部署|插件','效果|对比|变化|改善','商品|实物|产品|质地','代码|编程|终端','照片|相册|图片')) if re.search(rx,text)}
def grams(text):
    s=re.sub(r'\s|可以|这个|那个|然后|东西|比如|之前|帮你|一个|我们|什么|找到|结果|成功|完成|看到|展示|非常|打开|出现|真的|神器|直接|现在|一下','',text.lower())
    return {s[i:i+2] for i in range(len(s)-1)}
def pick(captions,proof,profile):
    opening=''.join(captions[:3])
    candidates=[]
    focus=tags(captions[0]) or tags(opening)
    for r in proof:
        fact=r['seen']
        if r.get('purpose') in ('context','action') or r.get('uncertain') or re.search('未显示|失败|报错|无结果|加载|等待|空白|未找到|黑屏|无法确认|不清|不确定|没有结果|示意|猜测',fact):continue
        same=focus & tags(fact)
        common=grams(opening)&grams(fact)
        if not (same or common):continue
        if focus and tags(fact) and not same:continue
        result=bool(re.search('记录|时间|已生成|已完成|成功|对比|命中|条结果|找回|预览|成品|导出|列表|回放|对话|聊天|变化|效果|特写|实物|成片|完成后',fact))
        if not result and r.get('purpose') not in ('detail','result'):continue
        relevance=4*bool(same)+min(4,len(common))+2*bool(tags(captions[0])&tags(fact))
        bonus=(r.get('purpose')=='detail' or bool(re.search('实物|特写|细节',fact)))==(profile.get('preference')=='detail')
        duration=r['frames'][1]-r['frames'][0]
        if duration>=24:candidates.append((relevance+int(bonus),min(55,duration),-r['line'],r))
    return max(candidates,key=lambda x:x[:3])[3] if candidates else None

def accent(rows,blocked,enabled=True):
    if not enabled:return
    options=[]
    for row in rows:
        a,b=row['start'],row['end']
        if a<60 or b-a<24 or any(a<y and b>x for x,y in blocked):continue
        t=row['text']
        if re.search('点击|输入|打开|设置|搜索|按下|配置|教程|付款|隐私|事故|生病|受伤|去世',t):continue
        for score,pattern,action,why in [(3,'我没[有发说做]|我可没|我才没|我哪有|又不是我|谁说的|不承认','deny','转述否认时用一次无声反应'),(2,'找不到|忘了|忘记|丢了|不见了|哪儿去了','lose','在困惑处短暂呼应'),(1,'竟然|没想到|太惊喜|居然','react','呼应意外反应')]:
            m=re.search(pattern,t)
            if not m:continue
            n=min(b-a,42)
            start=min(b-n,a+int((b-a)*m.start()/len(t)))
            options.append((score,-start,dict(start=start,end=start+n,beat=start+round(n*.36),action=action,
                    pose='shrug',speaks=False,full=False,accent_only=True,reason=why)))
            break
    if options:return max(options,key=lambda z:z[:2])[2]

def tutorial(seq,proof,job,bounds,preserve,enabled):
    import autocut
    profile=job.get('profile',{})
    opening=dict(mode='human',reason='没有相关且可核对的结果，保留人物')
    import editorial_arc as arc
    audio=not job.get('has_speaker',True)
    if audio:opening.update(mode='screen',reason='配音以对应画面开场')
    elif preserve:opening.update(mode='preserve',reason='按用户要求保留开头')
    elif proof and proof[0]['start']<60:opening.update(mode='matched',reason='前两秒已有同步演示')
    elif not seq[0].get('overlay'):
        # A relevant, unused lead-in from the same verified row. Never duplicate the payoff.
        windows={r['id']:r for r in job['rows']}
        intro=''.join(c['caption'] for c in seq[:2])
        options=[]
        for r in proof:
            if r['purpose']!='action' or r.get('phase')=='attach' or arc.UNSAFE.search(r['seen']):continue
            label=r['seen']+seq[r['line']-1]['caption']
            score=len(grams(intro)&grams(label))+3*len(tags(intro)&tags(label))
            if not score:continue
            row=windows[r['window']]
            stop=r['frames'][0]
            import cut_reason
            preview=cut_reason.rule(profile,'preview')
            goal=max(24,round(30*preview['seconds'])) if preview else profile.get('hold_frames',45)
            hold=min(60,goal,bounds[0][1],stop-row['first'])
            if hold<24:continue
            # Only use a sampled change, never arbitrary dead air before a click.
            if not stop-hold+5<=(row.get('change') or -1)<=stop-7:continue
            if any(z['source']==r['source'] and z['frames'][0]<stop and z['frames'][1]>stop-hold for z in proof):continue
            options.append((score,-r['line'],hold,r))
        if options:
            _,_,hold,best=max(options,key=lambda x:x[:2])
            stop=best['frames'][0]
            hit=dict(source=best['source'],frames=[stop-hold,stop])
            autocut.panel(seq[0],hit,hold,False)
            seq[0].update(screen_window=[0,hold],manual_motion=True)
            seq[0]['motion'].update(_tutorial_ui=True,transition=0,pullback=False,stage_delay=0,_screen_intro=0)
            opening=dict(mode='process',from_line=best['line'],window=best['window'],frames=hold,reason='独立操作片段，保留后文结果')
            proof.insert(0,dict(hit,line=1,seen='核对操作前段与开场的关联',window=best['window'],start=0,end=hold,teaser=True))
    rows=[dict(start=a,end=b,text=c['caption']) for c,(a,b) in zip(seq,bounds)]
    actor=accent(rows,[(a,b) for c,(a,b) in zip(seq,bounds) if c.get('overlay')],enabled)
    if actor:
        for c,(a,b) in zip(seq,bounds):
            if a<=actor['start']<b:
                c['motion']['_accent']=dict(actor,**{k:actor[k]-a for k in ('start','end','beat')})
    return dict(opening=opening,ip=actor,primary='human',reference=profile,privacy=job.get('privacy',{}))

