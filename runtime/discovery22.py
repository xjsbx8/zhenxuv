"""Find demonstrable continuous phrases. This layer runs in the lightweight host."""
import re
from collections import Counter

PRODUCT=re.compile(r'这(?:款|个|一款|一盒|一套|一包|一件|一支|一瓶|一袋|一块|一双|种)|手[上里]|给.{0,3}看|[一两三四五六七八九十\d]+(?:个装|件套|袋|包|盒|瓶|罐|支|双|套|克|斤)|[\u4e00-\u9fff]{1,3}(?:套装|礼盒|配件|面料|口味|包装|精华|锅|箱|机|杯|袋|套|盘|包|盒|瓶|板|仪|盏|件|帽|鞋|碗|饼|丸|粉|茶|肉|酱|笔|球|刷|架|耳机|键盘)')
ACT=re.compile(r'拿|举|看[这下看一]|给.{0,3}看|展示|放[在进上入]|一[拉按拧掰捏拆]|打开|拉开|掰开|夹[起住]|撕|按[下压]|握|装[上好]|试[用试吃穿]|上身|切开|倒[进入]|捞|咬|吃|尝|煮|涮|冲泡|摸|贴|涂|对准|伸手|旋转|戴上|扣上')
PAY=re.compile(r'口感|味道|质感|手感|[香鲜嫩脆软弹糯]|好[用看吃]|舒服|方便|效果|喜欢|可以看到|看得见|看起来|感觉|明显|是不是|怎么样|解决|完成|搞定|出来了|成功')
RISK=re.compile(r'扫码|加微|私信|链接|倒计时|身份证|手机号|微信号|二维码|抽奖|地址|关注我|打在公屏|下单|扣[一1]|(?:全网|全国)第一|百分百|包治|绝对|保证有效|重来|重录|改一下|刚才说错')
def windows(candidates):
    """Extra coverage in each part of a long take, including quiet display holds."""
    if len(candidates)<8:return set()
    ranks=[]
    for c in candidates:
        s=c['text']
        if RISK.search(s):continue
        weight=2*bool(PRODUCT.search(s))+2*bool(ACT.search(s))+bool(PAY.search(s))
        if weight:
            ranks.append((weight+min(.5,c['priority_score']*.07)-.6*(c['scan_motion']>38),c['sentence_index']))
    budget=min(16,2+len(candidates)//5)
    result=set()
    for j in range(4):
        subset=[x for x in ranks if x[1]*4//len(candidates)==j]
        result.update(i for _,i in sorted(subset,reverse=True)[:max(1,budget//5)])
    for _,i in sorted(ranks,reverse=True):
        if len(result)>=budget:break
        result.add(i)
    return result

def cue(text,c):
    import sequence215 as seq
    if seq.BLOCK.search(text) or RISK.search(text) or seq.BAD.search(text):return 'connect',''
    product=PRODUCT.search(text)
    act=ACT.search(text)
    if product and (c.get('grip') or c.get('hands') or c.get('outline')):
        label=seq.key(product.group())
        # A quantity or demonstrative is not the name of a product. Use its
        # following noun for timing only when a short, unique phrase exists.
        if re.search('这[个款种]|[一二两三四五六七八九十0-9]',label):
            tail=re.split('也是|就是|然后|还是|给你|给我|已经|非常|可以|真的|特别|还有|这么|的|了|都|要',text[product.end():])[0]
            if 2<=len(tail)<=6 and text.count(tail)==1:label=tail
        return 'show',label
    if act and (c.get('hands') or c.get('tool')):return 'use',act.group()
    if PAY.search(text) or seq.OUT.search(text):return 'response',''
    return 'connect',''

def contiguous(data,pool,seconds,refs):
    """Keep claims and demonstrations together, without matching different presenters."""
    if not refs.get('shape') or data.get('screens212'):return
    best=None
    import sequence215 as seq
    for take,source in data['takes'].items():
        if len(source['lines'])<8:continue
        moments={m['sentence_index']:m for m in source.get('creative_moments',[])}
        candidates=[]
        for x in pool:
            if x['take']!=take:continue
            text=x['t'];m=moments.get(x['j'],{})
            c=m.get('contact214') or {}
            if RISK.search(text) or seq.BAD.search(text) or seq.BLOCK.search(text) or len(text)<2:continue
            role,key=cue(text,c)
            grip=min(1,c.get('grip',0)/3)
            hand=min(1,c.get('hands',0)/4)
            val=grip*3+hand*1.4+min(1,c.get('face',0)/3)+.5*bool(m.get('has_verified_object'))
            val-=.45*min(3,c.get('cuts',0))+.35*max(0,len(text)/max(.4,x['cost'])-7)
            candidates.append(dict(x,role=role,word=key,contact=c,face_event=None,action=hand>0,score=val))
        for j,a in enumerate(candidates):
            if re.match('^(那.{0,4}再|然后|所以|就是|但是|它|而且|也|接着|还有|再|以及|嗯|啊|把它|因为|刚才|第[二三四五六七八九十])',a['t']):continue
            section=[];cost=0.
            for b in candidates[j:j+10]:
                if section and (b['j']!=section[-1]['j']+1 or b['lo']-section[-1]['hi']>1.1):break
                if cost+b['cost']>seconds or any(seq.similar(b['t'],q['t']) and len(b['t'])>=5 for q in section):break
                section.append(b);cost+=b['cost']
                if cost<6 or re.search('([这我你他它和把给就或去很要跟让是的跟在也有来又还都跟]|然后|所以|但是|因为|一个|这个|就是|比如|如果|还有|可以|非常|一种)$',b['t']):continue
                roles=Counter(q['role'] for q in section)
                demos=[i for i,q in enumerate(section) if q['role'] in ('show','use')]
                if not roles['show'] or demos[0]>2 or not any(q['contact'].get('face') for q in section):continue
                if not any(q['role']=='show' and q['contact'].get('hands',0)>=2 for q in section):continue
                if not (roles['response'] or roles['use']):continue
                value=sum(q['score']-.95 for q in section)+min(cost,13)*.33-.36*max(0,cost-18)
                value+=2.1*(b['role']=='response')+1.4*(roles['use']>0)+1.6*(demos[0]==0)
                value+=2*any(q['contact'].get('grip',0)>=2 for q in section if q['role']=='show')
                value-=max(0,roles['show']-3)*1.7+max(0,roles['connect']-2)*1.1
                if value>4 and (not best or value>best[0]):best=value,section.copy(),cost
    return best
