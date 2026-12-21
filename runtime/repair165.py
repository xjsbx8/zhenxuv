"""Conservative take repair. All positions are derived from scan evidence."""
import difflib,re,copy
from speech165 import norm
def ratio(a,b):
 return difflib.SequenceMatcher(None,norm(a),norm(b),autojunk=False).ratio()
def midpoint(gaps,t,minimum=.12,margin=.48):
 found=[((a+b)/2,a,b) for a,b in gaps if b-a>=minimum and abs((a+b)/2-t)<=margin]
 return min(found,key=lambda x:abs(x[0]-t),default=None)
def problems(src):
 ev=src['speech'];out=[]
 for a,b,ab,rep in ev['restarts']:
  if len(rep)<3 or len(ab)-len(rep)>3:continue
  hits=[(l,r,c) for l,r,c in ev['echoes'] if abs(l-a)<.46 and abs(r-b)<.46]
  if not hits:continue
  l,r,c=max(hits,key=lambda t:t[2])
  left=midpoint(ev['gaps'],l,.18,.04);right=midpoint(ev['gaps'],r,.18,.04)
  if not left or not right or r-l<.4:continue
  trail=[c]
  for i,j,sim in ev['echoes']:
   if abs(i-r)>.02 or not .18<j-i<.85:continue
   g=midpoint(ev['gaps'],j,.08,.02)
   if g and .15<g[1]-right[2]<.45:
    r=j;trail.append(sim);right=g
  first=min(range(len(src['lines'])),key=lambda i:abs(src['lines'][i][0]-a))
  resume=min(range(len(src['lines'])),key=lambda i:abs(src['lines'][i][0]-b))
  if not first or resume<=first or abs(src['lines'][resume][0]-b)>.32 or abs(src['lines'][first][0]-a)>.32:continue
  if not norm(src['lines'][resume][2]).startswith(rep[-min(len(rep),2):]) and ratio(src['lines'][resume][2][:len(rep)],rep)<.65:continue
  if right[0]+.4>=src['lines'][resume][1]:continue
  out.append(dict(first=first,resume=resume,stop=l,start=r,heard=ab,repeat=rep,similarities=trail))
 return out

def plan(data,brief,reason):
 import fast_plan,techniques
 if set(brief)-{'speech_auto','order','fix','arc','views'}:raise ValueError('口播自动拼接请单独提交，不覆盖受保护的画面和保留句')
 ids=brief['order'];takes=data['takes']
 if not 1<=len(ids)<=2 or len(set(ids))!=len(ids):raise ValueError('请提交一到两条同稿口播')
 if any(not takes[k].get('speech') for k in ids):raise ValueError('请重新扫描获取口播证据')
 issues={k:problems(takes[k]) for k in ids}
 def full(k):return ''.join(x[2] for x in takes[k]['lines'])
 if len(ids)>1 and ratio(*map(full,ids))<.44:raise ValueError('两条口播差异较大，请分别编导')
 spans=[];notes=[]
 def chunk(k,i,j,lo=None,hi=None):
  v=takes[k];lines=v['lines']
  if i>=j:raise ValueError('未找到足够的连续口播')
  if lo is None:
   g=midpoint(v['speech']['gaps'],0,.25,.7)
   lo=max(0,g[2]-.16) if g and g[1]==0 else 0
  if hi is None:hi=min(v['duration'],lines[j-1][1]+.42)
  spans.append((k,i,j,lo,hi))
 targets=[k for k in ids if issues[k]]
 if targets:
  k=targets[0];src=takes[k];i=0;lo=None
  for x in issues[k]:
   if x['first']<i:continue
   before=None
   if not i and len(ids)==2:
    other=next(t for t in ids if t!=k)
    u=takes[other];words=src['lines'][x['first']-1][2]
    scores=[]
    for n,row in enumerate(u['lines'][:-1]):
     gap=midpoint(u['speech']['gaps'],row[1],.18,.36)
     if gap and gap[1]>=row[1]-.09 and gap[0]<u['lines'][n+1][0]+.15 and not any(z['first']<=n for z in issues[other]):
      scores.append((ratio(row[2],words),n,gap))
    if scores:
     score,n,gap=max(scores)
     if score>=.48 and ratio(''.join(a[2] for a in u['lines'][:n+1]),''.join(a[2] for a in src['lines'][:x['first']]))>=.48:
      before=(other,0,n+1,None,gap[0])
   chunk(*(before or (k,i,x['first'],lo,x['stop'])))
   i=x['resume'];lo=x['start']
  chunk(k,i,len(src['lines']),lo)
 else:
  k=max(ids,key=lambda k:len(norm(full(k))))
  chunk(k,0,len(takes[k]['lines']))
  notes.append('无强重复证据，保留完整拍次')
 shots=[];chosen={}
 for k,i,j,lo,hi in spans:
  u=takes[k];seq=u['lines'][i:j]
  fix={};gaps=u['speech']['gaps']
  for n,row in enumerate(seq):
   key=f'{k}.{n+i+1}'
   raw=row[2];s=brief.get('fix',{}).get(key,raw)
   if len(norm(raw))>=6 and len(norm(s))<len(norm(raw))*.67:raise ValueError('校对疑似漏字 '+key)
   if re.findall('[0-9]+',raw)!=re.findall('[0-9]+',s):raise ValueError('核对数字 '+key)
   if raw==s:
    s=fill(raw,u['speech']['words'],row[0],row[1],notes,[full(t) for t in ids if t!=k])
   fix[f'{k}.{n+1}']=s
  sub=copy.deepcopy(u);sub['lines']=copy.deepcopy(seq)
  sub['lines'][0][0]=lo
  for a,b in zip(sub['lines'],sub['lines'][1:]):
   gap=midpoint(gaps,b[0],.22,.38)
   if gap and a[0]+.4<gap[0]<b[1]-.24:
    a[1]=b[0]=gap[0]
  shot=fast_plan.compile_plan(dict(takes={k:sub}),dict(order=[k],fix=fix),reason)['shots'][0]
  shot['span']=[lo,hi];shot['captions'][0][0]=lo
  # Keep the breath with the phrase, avoid orphaned short tails.
  for m,(t,s) in enumerate(shot['captions']):
   chosen[f'{k}.{i+m+1}']=(t,shot['captions'][m+1][0] if m+1<j-i else hi,shot['views'])
  caps=[]
  for t,s in shot['captions']:
   if caps and len(s)<=4 and len(caps[-1][1])+len(s)>16:
    old,part=caps[-1]
    match=re.search('可以|能够|需要|包括|支持|然后',part[len(part)//2:])
    if match:
     pivot=len(part)//2+match.start()
     caps[-1][1]=part[:pivot];s=part[pivot:]+s;t=old+(t-old)*pivot/len(part)
   if caps and len(caps[-1][1])+len(s)<=16 and (len(s)<=4 or t-caps[-1][0]<.42):
    caps[-1][1]+=s
   else:caps.append([t,s])
  shot['captions']=caps;shots.append(shot)
 cards=techniques.seed()
 result=fast_plan.decorate(data,brief,shots,chosen,lambda name:next(i for i,c in enumerate(cards) if c['name']==name))
 result['speech_review']=dict(issues=issues,spans=spans,notes=notes)
 return result

def fill(raw,words,a,b,notes,peers=()):
 out=raw
 for i,(t,end,token,prob) in enumerate(words):
  if not a<=t<b or token not in ('的','了','地','得','着','过') or prob<.4:continue
  pre=''.join(w[2] for w in words[:i])[-2:];post=''.join(w[2] for w in words[i+1:])[:2]
  if prob<.65 and not any((pre+token+post[:1] in other or pre[-1:]+token+post in other) for other in peers):continue
  if len(pre)==len(post)==2 and out.count(pre+post)==1 and len(out)<18:
   out=out.replace(pre+post,pre+token+post)
   notes.append(dict(at=t,restored=token,confidence=prob))
 return out

