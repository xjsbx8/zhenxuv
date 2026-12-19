"""Plan the pace before encoding. Every output frame maps to the same voice clock."""
import re,subprocess as sp,json
import numpy as np
def classify(text,views,first,last):
 modes={v.get('mode','card') for v in views}
 if last and 'wipe' in modes:return 'release'
 if 'wipe' in modes or last and 'full' in modes:return 'payoff'
 if 'desk' in modes:return 'demo'
 if re.search('不会|怎么办|是不是|为什么|怎么选|[?？]',text):return 'question'
 if views:return 'action'
 if first:return 'hook'
 if re.search('结尾|接下来|教大家|这期|这条视频',text):return 'bridge'
 if last:return 'release'
 return 'explain'

def plan(edits,tracks):
 origin=0;target=0;curve=[];mapping=[];pieces=[]
 for j,(e,sound) in enumerate(zip(edits,tracks)):
  start=e['span'][0];N=e['n'];lines=e['captions']
  groups=[]
  for i,(t,text) in enumerate(lines):
   lo=round((t-start)*30) if i else 0
   end=lines[i+1][0] if i+1<len(lines) else e['span'][1]
   active=[v for v in e.get('views',[]) if min(end,v['span'][1])-max(t,v['span'][0])>.28]
   role=classify(text,active,j==0 and i<2,j==len(edits)-1 and i==len(lines)-1)
   intent=e.get('intent',{}).get(str(i))
   if intent:
    if intent.get('role') not in ('question','bridge','hook','explain','action','demo','release','payoff') or len(intent.get('why','').strip())<6:raise ValueError('请提供有效情绪角色和剪辑理由')
    if intent['role'] in ('payoff','demo','action') and not active:raise ValueError('没有画面支持该情绪节点')
    if role not in ('demo','payoff','release'):role=intent['role']
   if not groups or groups[-1][1]!=role:groups.append([lo,role,[]])
   groups[-1][2].append(text)
  level=np.sqrt(np.mean(sound.reshape(-1,1600)**2,axis=1))
  for g in range(1,len(groups)):
   x=groups[g][0];a=max(groups[g-1][0]+1,x-5);b=min(x+6,groups[g+1][0] if g+1<len(groups) else N)
   if b>a:groups[g][0]=min(range(a,b),key=lambda i:level[i]+level[i-1]+.002*abs(x-i))
  local=[]
  for g,(a,role,words) in enumerate(groups):
   b=groups[g+1][0] if g+1<len(groups) else N
   if b<=a:raise ValueError('字幕太密，无法安排节奏')
   clip=sound[a*1600:b*1600];seconds=(b-a)/30
   cps=len(re.sub(r'\W','',''.join(words)))/seconds
   pauses=float((level[a:b]<.016).mean())
   intensity,bed,goal={
    'hook':(.82,0,1),'bridge':(.58,.74,1.04),'action':(.75,.78,1.075),
    'question':(.32,.06,1),'demo':(.88,1,1),'explain':(.49,.36,1.055),
    'payoff':(.94,1.12,1),'release':(.24,.18,1)}[role]
   if role=='bridge' or role=='action' and any(v.get('box') and v['span'][1]-v['span'][0]<1.8 for v in e.get('views',[])):goal=1
   if cps>5.2 or seconds<1.3:goal=1
   if goal>1 and pauses<.09:goal=min(goal,1.025)
   if g and max(level[a-1:a+1])>.035:goal=1
   if b<N and max(level[b-1:b+1])>.035:goal=1
   n=round((b-a)/goal)
   if n<b-a:
    raw=sp.check_output(['ffmpeg','-v','error','-f','f32le','-ar','48000','-ac','1','-i','-','-af',f'atempo={(b-a)/n}','-f','f32le','-'],input=clip.tobytes())
    changed=np.frombuffer(raw,'<f4')
    if abs(len(changed)-n*1600)>1800:n=b-a
    else:clip=np.pad(changed[:n*1600],(0,max(0,n*1600-len(changed))))
   clip=clip.copy()
   if (n<b-a or g and local[-1]['rate']>1):
    fade=np.linspace(0,1,170)
    if g:pieces[-1][-170:]*=fade[::-1];clip[:170]*=fade
    if n<b-a:clip[-170:]*=fade[::-1]
   pieces.append(clip)
   mapping.extend((origin+a+np.floor(np.arange(n)*(b-a)/n+.5).astype(int)).tolist())
   item=dict(take=e['take'],role=role,text=''.join(words),source_frames=[origin+a,origin+b],frames=[target,target+n],rate=round((b-a)/n,3),density=round(cps,2),quiet=round(pauses,2),energy=intensity,music=bed)
   curve.append(item);local.append(item);target+=n
  e['output_at']=local[0]['frames'][0];e['output_n']=target-e['output_at']
  origin+=N
 if len(set(mapping))!=target or mapping!=sorted(mapping):raise ValueError('时间映射不连续')
 return curve,mapping,np.concatenate(pieces)
def envelope(curve,size):
 env=np.ones(size,dtype='f')
 for i,c in enumerate(curve):
  a,b=[x*1600 for x in c['frames']]
  env[a:b]=c['music']
  if i:
   n=min(b-a,17000)
   env[a:a+n]=np.linspace(curve[i-1]['music'],c['music'],n)
 return env
def emit(out,curve,mapping):
 (out/'curve.json').write_text(json.dumps(curve,ensure_ascii=False,indent=1),'utf8')
 (out/'clock.json').write_text(json.dumps(mapping),'utf8')

