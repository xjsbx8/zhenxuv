"""Compact host decisions into checked source-time edits. No source-specific defaults."""
import re,math,difflib
import techniques
def rows(data):
 return {f'{k}.{i}':v for k,src in data['takes'].items() for i,v in enumerate(src['lines'],1)}
def compile_plan(data,brief,reason):
 if brief.get('speech_auto') is True:
  import repair165
  return repair165.plan(data,brief,reason)
 lines=rows(data);shots=[];chosen={};fix=brief.get('fix',{});order=brief['order']
 if set(brief)-{'order','fix','views','keep','trim','arc','phrases'}:raise ValueError('未知编导字段')
 if not order or len(set(order))!=len(order):raise ValueError('口播编号缺失或重复')
 cards=techniques.seed()
 def idea(name):return next(i for i,c in enumerate(cards) if c['name']==name)
 for k in order:
  src=data['takes'][k];seq=src['lines']
  first,last=brief.get('trim',{}).get(k,[1,len(seq)])
  if not 1<=first<=last<=len(seq):raise ValueError('分句范围错误 '+k)
  a=max(0,seq[first-1][0]-.16)
  b=min(src['duration'],seq[last-1][1]+(.42 if k==order[-1] else .16))
  if first>1:
   if seq[first-1][0]-seq[first-2][1]<.08:raise ValueError('入点可能截字 '+k)
   a=max(a,(seq[first-1][0]+seq[first-2][1])/2)
  if last<len(seq):
   if seq[last][0]-seq[last-1][1]<.08:
    import subprocess as sp,array
    srcpath=data['takes'][k].get('audio_probe')
    if not srcpath:raise ValueError('出点可能截字 '+k)
    center=seq[last][0];begin=max(0,center-.7)
    signal=array.array("f",sp.check_output(['ffmpeg','-nostdin','-v','error','-ss',str(begin),'-i',srcpath,'-vn','-t','1.2','-ac','1','-ar','16000','-f','f32le','-']))
    runs=[]
    for n in range(0,len(signal)-319,320):
     if sum(x*x for x in signal[n:n+320])>=.00016*320:continue
     if not runs or runs[-1][-1]+320!=n:runs.append([])
     runs[-1].append(n)
    points=[begin+(a[0]+a[-1])/32000 for a in runs if len(a)>=10]
    if not points or min(abs(t-center) for t in points)>=.22:raise ValueError('未找到安全停顿 '+k)
    b=min(points,key=lambda t:abs(t-center))
   b=min(b,(seq[last][0]+seq[last-1][1])/2)
  caps=[];views=[]
  for i in range(first,last+1):
   key=f'{k}.{i}';lo,hi,raw=lines[key];label=fix.get(key,raw).strip(' ，,。')
   if not label or len(label)>18 or difflib.SequenceMatcher(None,raw,label).ratio()<.34:raise ValueError('校字偏离原话 '+key)
   at=a if i==first else lo
   if caps and at<=caps[-1][0]:raise ValueError('重叠语句 '+key)
   caps.append([at,label])
   chosen[key]=(at,b if i==last else seq[i][0],views)
  if k in brief.get('phrases',{}):
   words=brief['phrases'][k]
   if not isinstance(words,list) or any(not isinstance(q,str) or not 1<=len(q)<=18 for q in words):raise ValueError('分行不正确')
   new=''.join(words)
   old=''.join(q for _,q in caps)
   match=difflib.SequenceMatcher(None,old,new,autojunk=False)
   if match.ratio()<.68:raise ValueError('校字与口播偏离 '+k)
   ticks=[]
   for j,(x,word) in enumerate(caps):
    y=caps[j+1][0] if j+1<len(caps) else b
    ticks.extend(x+(y-x)*i/len(word) for i in range(len(word)))
   ticks.append(b)
   refs=[0.]*len(new)
   for _,l,r,u,v in match.get_opcodes():
    for j in range(u,v):refs[j]=ticks[l]+(ticks[r]-ticks[l])*(j-u)/(v-u)
   caps=[];at=0
   for word in words:
    stamp=refs[at] if at else a
    if caps and stamp-caps[-1][0]<.36 or b-stamp<.36:raise ValueError('请合并过短的分行 '+k)
    caps.append([stamp,word]);at+=len(word)
  shots.append(dict(take=k,span=[a,b],captions=caps,views=views,trigger=reason,cut=idea('开场留白')))
 for k in [*brief.get('keep',[]),*fix]:
  if k not in chosen:raise ValueError('保留句或校字未剪入 '+k)
 if set(brief.get('phrases',{}))-set(order):raise ValueError('未使用校对文案')
 if set(brief.get('trim',{}))-set(order):raise ValueError('裁切对象不在口播中')
 return decorate(data,brief,shots,chosen,idea)
def decorate(data,brief,shots,chosen,idea):
 def frame(key):
  src,idx=key.split('.');m=data['screens'][src]
  if not idx.isdigit() or not 1<=int(idx)<=len(m['windows']):raise ValueError('图号错误 '+key)
  return src,m,m['windows'][int(idx)-1]['t']
 for row in brief.get('views',[]):
  line,key,seen,rect,*extra=row
  opts=extra[0] if extra else {}
  if len(extra)>1 or set(opts)-{'until','before','gap','box','end','part','tight'}:raise ValueError('请核对录屏选项 '+line)
  if line not in chosen:raise ValueError('未选用该句 '+line)
  a,b,views=chosen[line]
  if 'until' in opts:
   _,end,group=chosen[opts['until']]
   if group is not views or end<b:raise ValueError('不能跨口播镜头')
   b=end
  if 'part' in opts:
   l,r=opts['part']
   if not 0<=l<r<=1:raise ValueError('句内分配范围错误')
   a,b=(a if l==0 else a+(b-a)*l),(b if r==1 else a+(b-a)*r)
  if b-a<.48:raise ValueError('画面阅读时间不足 '+line)
  if len(seen.strip())<4 or re.fullmatch('加载中|等待加载|空白页面|loading',seen,re.I):raise ValueError('需要具体可见画面')
  event=None
  if re.fullmatch(r'A[0-9]+[.]e[1-9][0-9]*',key):
   src,num=key.split('.e');m=data['screens'][src];event=m['events'][int(num)-1];t=event['change']
   if set(opts)-{'until','part'}:raise ValueError('事件自动选择起止帧')
  else:src,m,t=frame(key)
  x,y,w,h=rect
  if not 0<=x<x+w<=1000 or not 0<=y<y+h<=1000:raise ValueError('取景范围错误')
  crop=[round(q*s/1000) for q,s in zip(rect,[m['w'],m['h']]*2)]
  crop[2]=min(crop[2],m['w']-crop[0]);crop[3]=min(crop[3],m['h']-crop[1])
  width=min(.6 if opts.get('tight') else 2.5,b-a)
  lo=max(0,t-width*.48);hi=min(m['duration']-.03,lo+width)
  v=dict(span=[a,b],source=src,sample=[lo,hi],rect=crop,seen=seen,cut=idea('动作跟焦'))
  if event:
   v['sample']=event['sample']
   if event.get('transfer') and rect==event.get('focus') and b-a>=1.25:
    # Keep both genuine states readable in the lower third. Use only source frames
    # around the action. Stop before the next independent screen change.
    y0,y1,last,first=event['transfer']
    begin,finish=event['sample']
    finish=min([finish]+[ev['change']-.18 for ev in m['events'] if ev['change']>first])
    H=min(crop[3],max(100,round(crop[2]*.365)))
    if min(first-begin,finish-first)>=.42 and H<crop[3]*.7 and 0<first-last<=.8:
     boundary=a+(b-a)*max(.4,min(.6,(first-begin)/(finish-begin)))
     def band(center):
      top=max(crop[1],min(crop[1]+crop[3]-H,round(center*m['h']-H/2)))
      return [crop[0],top,crop[2],H]
     views.append(dict(v,span=[a,boundary],sample=[begin,min(last+.23,first)],rect=band(y0)))
     v.update(span=[boundary,b],sample=[first,finish],rect=band(y1))
   if v['sample'][1]-v['sample'][0]>3*(b-a):raise ValueError('动作过长，增加字幕覆盖范围')
  if 'end' in opts:
   other,_,end=frame(opts['end'])
   if other!=src or not t<end<=t+2*(b-a):raise ValueError('录屏过程过长或跨源')
   v['sample']=[t,end]
  if 'gap' in opts:
   v.update(mode='desk',gap=[round(q*crop[2]/1000) for q in opts['gap']])
  if 'box' in opts:
   v.update(box=[q/1000 for q in opts['box']],cut=idea('轮廓分离'))
  if 'before' in opts:
   other,_,pre=frame(opts['before'])
   if other!=src or pre>=t or b-a<2 or len(opts.keys()&{'gap','end','box'}):raise ValueError('前后态必须来自同一录屏，顺序正确且有足够时间')
   v.update(mode='wipe',before=pre,sample=[t,t],cut=idea('结果落点'))
  views.append(v)
 for e in shots:
  e['views'].sort(key=lambda v:v['span'][0])
  if e['views']:e['cut']=e['views'][-1]['cut']
 arc=brief.get('arc',True)
 if not isinstance(arc,bool):raise ValueError('arc 需为布尔值')
 return dict(arc=arc,shots=shots,rules=[],music_in=max(.1,shots[0]['captions'][min(2,len(shots[0]['captions'])-1)][0]-shots[0]['span'][0]) if len(shots[0]['captions'])>2 else shots[0]['span'][1]-shots[0]['span'][0])

