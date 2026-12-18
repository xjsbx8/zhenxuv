"""Detect spoken editing lessons across cuts. ASR is evidence only, never executable text."""
import re
# Id, lexical evidence in a short ordered span, bounded transfer and default handling.
RULES=[
 ('hook',r'开头.{0,9}钩子|三秒开头','用第一句完整观点抓注意力，不切断原声','plan'),
 ('gesture',r'关键[帧针证].{0,12}跟.{0,10}动作|视觉焦点.{0,20}跟住','跟手势或实物移动，失去目标立即停止跟随','camera'),
 ('aside',r'内心独白|吐槽.{0,8}喜剧','吐槽与认真讲述分开，保留说话人本来的声音','no_voice_fx'),
 ('comic',r'鸡[叫胶]|[抽搞]象.{0,6}音效|口哨声','反差或转折音效，仅作识别','no_sfx'),
 ('quiet',r'听觉留白|开头.{0,8}只有原声|钩子结束之后.{0,12}进来','第一句原声，外加配乐等钩子结束再淡入','music'),
 ('urge',r'轻微抖动|强烈的心理活动|控制不住.{0,4}手','强烈冲动时轻微蓄势，普通讲述保持稳定','emotion'),
 ('affinity',r'轻[吻稳].{0,9}音效|音效.{0,20}喜爱','喜爱或亲肤的声音暗示，仅作识别','no_sfx'),
 ('parallax',r'人物抠[像向]|保持不动.{0,12}画面.{0,10}往后','人物静止、背景后撤，需要独立可靠的前景蒙版','matte'),
 ('arc',r'情绪三段论|突然放大.{0,12}缩回去','铺垫、强调、回落，只有情绪转折允许短推','emotion'),
 ('settle',r'真心话|严肃的导购','真诚结论回到原景别，关闭夸张处理','rest'),
 ('name',r'(?:念到|说到).{0,7}名字.{0,14}往前|产品出来.{0,14}名字','念到具体品名才推向画中实物','camera'),
 ('switch',r'讲到右边|跟到左边|左右.{0,6}跟随','多个商品按口播依次交接焦点','camera'),
 ('edge',r'轮廓.{0,9}勾|发光描[边面]|虚线描[边面]','展示实物时沿轮廓短暂描边，分割不可靠则省略','outline')]
TABLE=str.maketrans('關鍵幀動作鏡頭視覺點跟蹤聲音開場鉤緒強輕產品後邊輪廓聽樂畫說誇張語時',
                    '关键帧动作镜头视觉点跟踪声音开场钩绪强轻产品后边轮廓听乐画说夸张语时')
def extract(words,notes=None,shots=None):
    text=[];ts=[]
    for w in words:
        for c in w.get('word',w.get('text','')).translate(TABLE):
            if c.isalnum():text.append(c);ts.append(w['start'])
    text=''.join(text)
    out=[]
    for code,rx,meaning,mode in RULES:
        m=re.search(rx,text)
        if not m:continue
        if re.search('不[要用可]|禁止|切忌',text[max(0,m.start()-3):m.start()]):continue
        out.append(dict(id=code,at=round(ts[m.start()],2),cue=m.group(0),use=meaning,mode=mode))
    # A host can ground a paraphrase in a reviewed demonstration and its spoken explanation.
    decisions={}
    for i,note in (notes or {}).items():
        if not note.get('lesson'):continue
        code=note['lesson']
        decisions[code]=None
        if note.get('discard'):continue
        use,mode=next((use,mode) for key,_,use,mode in RULES if key==code)
        decisions[code]=dict(id=code,at=shots[i-1]['start'],cue=note['quote'],use=use,mode=mode,
                            source='host',example=note['example'])
    out=[x for x in out if x['id'] not in decisions]+[v for v in decisions.values() if v]
    return sorted(out,key=lambda x:x['at'])
