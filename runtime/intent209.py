"""Text-only host pass. No decoder dependencies, prior shot list or authored copy."""
import re,collections,sys,unicodedata
from difflib import SequenceMatcher

# Terms are activated only by multiple independent cues within the current project.
DOMAINS=[
 ('皮肤|遮瑕|高光|眼影|底妆|睫毛|粉底|腮红|口红|化妆', '黑眼圈 泪沟 眼袋 遮瑕膏 遮瑕盘 眼影盘 粉底液 眉粉 眼线笔 修容棒 高光棒 美妆蛋 卸妆水 隔离霜 双眼皮'),
 ('手机|拍照|拍摄|镜头|对焦|相机|曝光', '摄像头 焦距 镜头盖 广角镜 夜景模式 稳定器 三脚架 白平衡 快门线'),
 ('加热|下锅|切片|倒入|食材|锅里|调味', '西红柿 土豆丝 蛋白质 牛里脊 生抽 酱油 胡椒粉 番茄酱 橄榄油'),
 ('电脑|打开|鼠标|点击|文件|软件|输入|搜索', '工作台 文件夹 输入框 浏览器 状态栏 快捷键 菜单栏 对话框 截图键 压缩包'),
 ('衣服|面料|穿搭|穿上|版型|袖口|裤子', '牛仔裤 羽绒服 牛仔衣 连衣裙 西装裤 风衣外套 羊毛衫')]
SAME_SOUND=('叠碟蝶','遮折','戴带','涂图','按暗','刷唰','剪减','勾钩','装妆','抹磨','调条','夹加','敷肤')
TW=str.maketrans('這個還會覺實際顯種開點裡樣後變麼體對動發現說臉氣問題為從來讓輕塗顏邊顧應頭雖確試買','这个还会觉实际显种开点里样后变么体对动发现说脸气问题为从来让轻涂颜边顾应头虽确试买')
def simple(t):
    if sys.platform=='win32' and t:
        import ctypes
        buf=ctypes.create_unicode_buffer(3*len(t)+4)
        if ctypes.windll.kernel32.LCMapStringW(0x804,0x02000000,str(t),-1,buf,len(buf)):return buf.value
    return t.translate(TW)
def norm(t):return ''.join(c for c in simple(t) if c.isalnum())
def vocab(data):
    rows=[norm(r[2]) for take in data['takes'].values() for r in take['lines']]
    corpus=' '.join(rows)
    active=[]
    for cue,nouns in DOMAINS:
        if len(set(re.findall(cue,corpus)))>=2:active.extend(nouns.split())
    changes={}
    for noun in active:
        if len(noun)<3:continue
        for mid in range(1,len(noun)-1):
            pattern=noun[:mid]+r'[\u4e00-\u9fff]'+noun[mid+1:]
            variants=re.findall(pattern,corpus)
            if len(set(variants))>=2 and len(variants)>=3:
                for v in variants:
                    if v!=noun and v not in active and variants.count(v)<.7*len(variants):changes[v]=noun
    return corpus,active,changes
def clean(text,corpus,active,changes):
    s=norm(text)
    for old,new in changes.items():s=s.replace(old,new)
    for family in SAME_SOUND:
        for m in re.finditer('['+family+'](?=了?一[下点遍次])',s):
            freq={v:len(re.findall(v+'了?一[下点遍次]',corpus)) for v in family}
            best=max(freq,key=freq.get)
            if freq[best]>=max(2,freq[m[0]]+1) and best!=m[0] and not any(m[0] in n and n in s for n in active):
                s=s[:m.start()]+best+s[m.end():]
    # Drop a false start only at discourse markers, never negate or change the verdict.
    s=re.sub(r'^看[你您](?=实际|其实|原来)','看',s)

    return s
def pages(s):
    import story19
    if len(s)<=9:return s
    options=[]
    for at in range(4,len(s)-3):
        if max(at,len(s)-at)>15:continue
        left,right=s[:at],s[at:]
        priority=0
        if re.match('还是|依然|竟然|居然|结果|根本|但是|让它|反而|却|没想到|仍然|再用|而且|其实|看起来|我就',right):priority=7
        elif re.search('大家|这个时候|一下|之后|第一步|第二步',left[-4:]) and re.search('(大家|这个时候|一下|之后|第一步|第二步)$',left):priority=4
        if priority:options.append((priority-.12*abs(len(left)-len(right)),left+'|'+right))
    if options:return max(options)[1]
    return story19.caption(s)
def enrich(data,story):
    import director207
    corpus,active,changes=vocab(data)
    archive=[]; topic='';actions=0
    for s in story['shots']:
        if not s.get('direction208'):continue
        old=s['captions']
        fresh=[]
        for line in old:
            t=clean(line,corpus,active,changes) if not story.get('corrections') else norm(line)
            p=pages(t)
            if p and max(map(len,p.split('|')))<=15 and len(p)<=42 and SequenceMatcher(None,norm(line),t).ratio()>=.8:
                fresh.append(p)
                if norm(line)!=t:archive.append(dict(take=s['take'],original=line,new=p))
            else:fresh.append(line)
        s['captions']=fresh
        txt=norm(''.join(fresh));role=s['direction208']['role']
        declared=next((n for n in active if n in txt),'')
        if declared:topic=declared
        anchor=re.search(r'还是|依然|居然|竟然|没想到|根本没|仍然|结果却|反而|翻车|白忙|照样|然而|并没有',txt)
        resistance=bool(re.search(r'存在|没[有变]|不[行够太]|没用|原样|失败|白费|不成|一样|不理想|还在|不动|不掉|不住|不掉|翻车|不见效',txt))
        if role in ('question','switch'):actions=0
        if role=='action':actions+=1
        irony=bool(actions and anchor and resistance and role=='result' and not re.search('受伤|过敏|疼|医院|疾病|死亡|危险|事故|孩子',corpus))
        lesson=director207.reference(data,'reversal' if irony else 'method' if role=='action' else 'promise' if role=='question' else 'resolve')
        if irony and lesson:
            s.update(lesson)
            actions=0
            s['why']='前一句展示尝试，随后口播自己推翻预期。等否定词出现再给反应，原声不变。'
        s['intent209']=dict(topic=topic,keyword=declared,irony=bool(irony and lesson),turn=anchor[0] if irony else '',
            detail=('eyes' if re.search('眼|睫毛|眉|泪沟',topic+txt) else 'mouth' if re.search('嘴唇|口红|唇膏|唇纹',topic+txt) else ''),
            basis=' '.join((s.get('seen',''),s.get('lesson207',{}).get('phrase',''))))
    story.update(version='20.9',language209=archive)
    return story

