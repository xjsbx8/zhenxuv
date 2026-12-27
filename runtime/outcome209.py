"""Vet each clause before the beam. Raw source evidence only, no reference edit IDs."""
import re
from statistics import mean
from intent209 import norm

def usable(words):
    p=[w[3] for w in words if w[2].strip()]
    if not p:return False
    return mean(p)>=.53 and (len(p)<4 or sum(x<.25 for x in p)/len(p)<.36)

def hanging(t):
    return bool(re.search(r'(分别|依次|包括|例如|分别是|要么|以及|先将|接着把|一个是|然后再|分别为|其中一个|另一种是|再把|分为|首先是|类似于)$',norm(t)))

def verdict(t):
    t=norm(t)
    if re.search('不再存在|不复存在|不存在了|没有了|不在了',t):return 'resolved'
    negative=re.search(r'没(?:什么|有|有明显)?(?:变|变化|用|改善|效果)|不明显的改善|没有明显改善|没能解决|没成功|没完成|没有完成|(?:还是|依然|仍然|照样|依旧|还)(?:会|能|是|都|看得见|可以)?(?:存在|在|不行|不动|没用|不掉|不住|看得见|一样|原样)|失败|无效|不成功|没有成功|不理想',t)
    if negative:return 'unresolved'
    if re.search('不(?:太|那么|再|怎么)?明显|变淡|淡了|少了|改善|减轻|清楚多|好多了|小了|降低|变小|变短|减少',t):return 'reduced'
    if re.search('更明显|变深|增加|变多|升高|加重|变大|更高',t):return 'increased'
    if re.search('成功|完成了|搞定|不见了|消失|好了|解决了|清晰了|没有了|看不见了|打开了',t):return 'resolved'
    return ''

def qualified(t):
    t=norm(t)
    if hanging(t):return False
    if verdict(t):return True
    # A promise to show something, or an invitation to look, makes no claim.
    t=re.sub('(?:可以|大家|你们|我们|看一下|看看|看下|看到|发现|你看|对比一下|看起来|这个|这样|最后|的|结果|效果|成品|成片|就是|了)','',t)
    return bool(re.search(r'至少|只有|明显|区别|变化|差别|对比|[0-9]+(?:倍|分|秒|元|次|个|页)|左边.+右边|一边.+另一边|变得|出来了|对照|保留了|依旧|看得到|看得出',t))

def duplicate(seq,b):
    if not b.get('verdict') or b['change']:return False
    for a in reversed(seq):
        if a['change'] or not a['res']:break
        if a.get('verdict')!=b['verdict']:continue
        # Opposite sides, different measured values, explicit comparisons can add information.
        split=r'左边|右边|左侧|右侧|第一组|第二组|[0-9]+(?:倍|分|秒|元|次|个|页)'
        if re.findall(split,norm(a['t']))==re.findall(split,norm(b['t'])):return True
    return False

