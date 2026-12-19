"""Evidence-linked, project independent editing patterns. Standard library only."""
import hashlib,json,sqlite3,re
from pathlib import Path

def seed():
 return json.loads(Path(__file__).with_name('patterns.json').read_text('utf8'))

def connect(root):
 db=sqlite3.connect(Path(root)/'techniques.sqlite3',timeout=8)
 db.execute('create table if not exists cards(id text primary key, body text not null)')
 return db

def card(data,r,reference):
 e=data['events'][r['cut']]
 repeats=[v['t'] for v in data['events'] if v.get('replay_candidate')==e['id']]
 line=data['teacher'][r['reason']]
 # Replays are hints. Never collapse two examples based on visual similarity alone.
 t=r['technique']
 fields=('name','when','method','requires','avoid','why','without')
 for k in fields:
  if not isinstance(t.get(k),str) or not 2<=len(t[k].strip())<=160:raise ValueError('请填写技法字段 '+k)
 if t['requires'] not in ('voice','action','pair','result','subject'):raise ValueError('未知证据类型')
 if abs(line[0]-e['t'])>45:raise ValueError('需复核讲解位置')
 key=hashlib.sha256(json.dumps([reference,e['t'],t['name']],ensure_ascii=False).encode()).hexdigest()[:18]
 return dict(id=key,**{k:t[k] for k in fields},proof=dict(ref=reference,at=e['t'],explain=line[:2],repeat=repeats,kind=e['kind'],motion=[e['before_motion'],e['after_motion']],gap=e['gap']))

def save(root,data,plan,reference):
 cards=[card(data,r,reference) for r in plan['rules'] if 'technique' in r]
 if cards:
  db=connect(root)
  try:
   with db:db.executemany('insert or replace into cards values(?,?)',[(c['id'],json.dumps(c,ensure_ascii=False)) for c in cards])
  finally:db.close()
 return [c['id'] for c in cards]

def find(root,query='',needs=None,limit=12):
 def tokens(x):
  s=re.sub(r'\W+','',x.lower())
  return {s[i:i+2] for i in range(len(s)-1)}
 db=connect(root)
 try:cards=[json.loads(r[0]) for r in db.execute('select body from cards order by id')]
 finally:db.close()
 cards=list({c['id']:c for c in seed()+cards}.values())
 q=tokens(query)
 def score(c):return sum(w*len(q&tokens(c[k])) for k,w in [('name',3),('when',2),('method',1)])
 rows=[c for c in cards if (not needs or c['requires'] in needs) and (not query or query in c['name'] or score(c))]
 return sorted(rows,key=score,reverse=True)[:limit]

def bind(root,plan):
 # Cached cards are design guidance only. Require a fresh trigger and independent target proof.
 for shot in plan['shots']:
  if 'card_id' not in shot:continue
  db=connect(root)
  try:row=db.execute('select body from cards where id=?',(shot['card_id'],)).fetchone()
  finally:db.close()
  c=json.loads(row[0]) if row else next((v for v in seed() if v['id']==shot['card_id']),None)
  if not c:raise ValueError('未找到技法')
  views=shot.get('views',[])
  if len(shot.get('fit','').strip())<6:raise ValueError('请说明新镜头为什么适用以及如何排除禁用条件')
  kind=c['requires']
  if kind!='voice' and not views:raise ValueError('没有当前画面证据')
  if kind=='action' and not any(v['sample'][1]>v['sample'][0] for v in views):raise ValueError('静帧不能证明操作')
  if kind=='pair' and not any(v.get('mode')=='wipe' or v.get('pair_seen') is True for v in views):raise ValueError('缺少双主体核对')
  if kind=='result' and not any(v.get('mode') in ('wipe','full') for v in views):raise ValueError('缺少结果画面')
  shot['borrowed']=c
 return plan

def protect(data,plan,required):
 for take,i in required:
  a,b,_=data['takes'][take]['lines'][i]
  if not any(s['take']==take and s['span'][0]<=a+.4 and s['span'][1]>=b-.12 for s in plan['shots']):raise ValueError(f'遗漏保留句 {take}.{i}')
 for s in plan['shots']:
  for v in s.get('views',[]):
   if v.get('mode')=='desk' and v['sample'][1]-v['sample'][0]<.5:raise ValueError('过程示例需要连续画面')
 return plan

