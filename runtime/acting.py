"""Build a short, motivated performance on the actual edited speech clock."""
import re

def syllables(shots,words):
    offset=0
    for shot in shots:
        start,end=[round(30*shot[k]) for k in ('src_start','src_end')]
        for w in words:
            a,b=round(30*w['start']),round(30*w['end'])
            if not start<=a<end:continue
            chars=re.findall(r'[\w]',w.get('word',w.get('text','')))
            for j,ch in enumerate(chars):
                lo=a+round(j*(b-a)/len(chars))
                hi=a+round((j+1)*(b-a)/len(chars))
                if lo>=end:break
                yield [offset+lo-start,offset+min(end,max(lo+1,hi))-start,ch]
        offset+=end-start

def suggest(rows):
    """Embody a narrated task only if its object/action is present in the speech."""
    object_seen=False
    for row in rows:
        text=row['text']
        digital=re.search('刷视频|刷素材|刷到|翻看|滑动|发消息|私信|手机|截图|聊天|微信|文档|文件|收藏|存过|保存',text)
        object_seen=object_seen or bool(digital)
        if not object_seen:continue
        if re.search('没(?:有)?保存|没存|忘了|忘记|丢了|误删|找不到|没找到|没收藏|不见了',text):
            yield row,'lose','吃惊','错过或丢失，视线和手追着道具走'
        elif re.search('不一定|不保证|不代表|能不能|无法|不能|别|没有找到',text):continue
        elif re.search('找到|搜到|找回|查到|找出来|找回来',text):
            yield row,'find','释然','用放大镜找回同一物件，不伪造检索记录'
        elif re.search('刷|翻看|滑动|发消息|打开手机|发给|回复|打字',text):
            yield row,'scroll','专注','先看手机，划动后视线跟随弹出的内容'
        elif re.search('查找|搜一下|搜索|查一下|检索',text):
            yield row,'seek','好奇','拿起放大镜查看，不提前暗示结果'

def stage(rows,layers,cast,shots,words,enabled,mode,limit):
    marks=list(syllables(shots,words))
    if not enabled:return []
    existing=[l for l in layers if l['kind']=='actor']
    # A message followed by a denial is a single dramatic exchange.
    # Keep the original narrator between the two beats, and use the same phone on return.
    for actor in existing:
        if not actor['full'] or actor['pose']!='shrug':continue
        prior=next((l for l in existing if l['id']==actor['id'] and l['pose']=='send' and l['end']<=actor['start']),None)
        if prior and actor['start']-prior['end']<90:
            prior.update(full=True,dialogue=True)
            actor.update(dialogue=True)
            layers[:]=[l for l in layers if l['kind'] not in ('title','camera') or
                       not (l['start']<actor['end'] and l['end']>prior['start'])]
            for row in rows:
                if row['start']==prior['start']:row['reason']='先演示发送动作，延续同一角色与手机'
                if row['start']==actor['start']:row['reason']='回到原角色，迟疑后摊手否认'
    for l in existing:
        l['action']='scroll' if l['pose']=='send' else 'deny' if l['pose']=='shrug' else 'listen'
        l['emotion']={'scroll':'专注','deny':'疑惑','listen':'好奇'}[l['action']]
        if l.get('dialogue'):
            l['action']='send' if l['pose']=='send' else 'deny'
            l['pose']='story'
            l['emotion']='心虚' if l['action']=='deny' else '专注'
        l['speaks']=bool(l['full'])
    # Preserve an established cast or real performances. No duplicate actor over screen proof.
    if not existing and mode not in ('dialogue','product'):
        selected=[];previous=-100;length=0
        for row,action,mood,reason in suggest(rows):
            start,end=row['start'],min(row['end'],limit)
            continuation=selected and action=='find' and selected[-1]['action']=='lose' and start>=previous
            if end-start<28 or (start-previous<14 and not continuation) or len(selected)>=3:continue
            if any(l['action']==action for l in selected):continue
            if action=='find' and not selected:continue
            if any(l['kind'] in ('screen','presenter') and l['start']<end and start<l['end'] for l in layers):continue
            target={'scroll':'刷|翻看|滑动|打开|发|打字','lose':'没|忘|丢|删|不见','find':'找|搜|查','seek':'搜|检索|查'}[action]
            beat=next((a for a,b,c in marks if start<=a<end and re.search(target,c)),(start+end)//2)
            start=max(start,beat-42)
            end=min(end,start+88)
            if end-start<28 or length+end-start>max(60,(limit*.51)):continue
            selected.append(dict(kind='actor',id='IP1',full=True,pose='story',action=action,emotion=mood,
                                 start=start,end=end,speaks=True,beat=beat,reason=reason))
            if continuation and start==previous:
                selected[-1]['pickup']=True
                selected[-2]['handover']=True
            row.update(character='IP1',reason=reason)
            previous=end;length+=end-start
        if selected:
            cast['IP1']=dict(id='IP1',name='小熊 · 情景演示',appearances=[r['i']for r in rows if r['character']=='IP1'])
            layers[:]=[l for l in layers if l['kind'] not in ('title','camera','prop') or
                       not any(l['start']<a['end'] and a['start']<l['end'] for a in selected)]
            layers.extend(selected)
    for actor in (l for l in layers if l['kind']=='actor'):
        actor['prop']='phone' if actor.get('dialogue') else {'scroll':'phone','lose':'bookmark','find':'lens','seek':'lens'}.get(actor['action'])
        actor['beat']=actor.get('beat',(actor['start']+actor['end'])//2)
    return marks

