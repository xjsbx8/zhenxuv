"""Project-local revision log and validated, restartable artifact receipts."""
import contextlib, hashlib, json, re, time
from pathlib import Path
from functools import lru_cache
import media_color as mc

def key(data):
    return hashlib.sha256(json.dumps(data,sort_keys=True,ensure_ascii=False,allow_nan=False,separators=(',',':')).encode()).hexdigest()

def read(path):
    try:
        data=json.loads(path.read_text('utf8'))
        if isinstance(data,dict):return data
    except (OSError,ValueError):pass
    return {}

def seal(path):
    mc.write(path.with_name(path.name+'.receipt'),dict(sha=mc.sha256(path),size=path.stat().st_size))

def valid(path):
    try:
        r=read(path.with_name(path.name+'.receipt'))
        return path.stat().st_size>0 and path.stat().st_size==r.get('size') and mc.sha256(path)==r.get('sha')
    except OSError:return False

def store(path,data):
    mc.write(path,data)
    seal(path)

@lru_cache(None)
def code_id():
    base=Path(__file__).parent
    return key([(f.name,mc.sha256(f)) for f in sorted(base.glob('*.py')) if f.stem not in ('variants','variant_pixels','variant_media','workflow_clock','tutorial','render_book')]+[('optics',mc.sha256(base/'optics.dll'))])

@contextlib.contextmanager
def lease(root):
    import msvcrt
    root.mkdir(exist_ok=True)
    with (root/'render.lock').open('a+b') as f:
        try:msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:raise ValueError('同一工程仍在渲染，请先查进度') from None
        try:yield
        finally:
            f.seek(0)
            msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)

def book(folder):
    return Path(folder)/'RenderBook'

class Run:
    def __init__(self,folder,plan,opts):
        self.root=book(folder)
        self.path=self.root/'latest.json'
        ident=key([plan,opts])
        snap=self.root/(ident+'.json')
        if not valid(snap):store(snap,dict(plan=plan,options=opts))
        previous=read(self.path)
        old=previous.get('id')
        parent=previous.get('parent') if ident==old else old
        self.data=dict(id=ident,parent=parent,state='rendering',options=opts,total=len(plan),
                       resumed=old==ident and previous.get('state') in ('rendering','interrupted'),
                       started=time.time(),shots={},stage='prepare')
        self.save()

    def save(self,**kw):
        self.data.update(kw,updated=time.time())
        mc.write(self.path,self.data)

    def record(self,i,path,hit):
        self.data['shots'][str(i+1)]=dict(file=path.name,reused=bool(hit))
        self.save(stage='shots')

    def finish(self,name,info):
        self.save(state='completed',stage='verified',output=name,speed=info['speed'])
        mc.write(self.root/(self.data['id']+'.result.json'),self.data)
        info['speed']['revision_id']=self.data['id']
        info['speed']['resumed']=self.data['resumed']

def status(folder):
    root=book(folder)
    j=read(root/'latest.json')
    if not j:return dict(state='empty')
    if j.get('state')=='rendering':
        try:
            with lease(root):
                j=read(root/'latest.json')
                if j.get('state')=='rendering':j['state']='interrupted'
        except ValueError:pass
    j['completed_shots']=j['total'] if j['state']=='completed' else len(j['shots'])
    j.pop('shots',None)
    return j

def snapshot(folder,ident):
    if not re.fullmatch('[a-f0-9]{64}',ident):raise ValueError('需要有效的渲染版本号')
    path=book(folder)/(ident+'.json')
    if not valid(path):raise ValueError('版本缺失或损坏，请重新渲染当前时间轴')
    return read(path)

def command(env,a):
    project=a['project']
    if not re.fullmatch('[a-f0-9]{12}',project):raise ValueError('工程编号错误')
    folder=env.PROJECTS/project
    j=status(folder)
    if a['action']=='status' or not j.get('id'):return dict(project=project,revision=read(folder/'session.json').get('version'),**j)
    now=snapshot(folder,j['id'])
    if a['action']=='compare':
        old=snapshot(folder,a.get('base') or j.get('parent') or '')
        left={x['uid']:x for x in old['plan']}
        right={x['uid']:x for x in now['plan']}
        return dict(before=len(left),after=len(right),removed=sorted(left.keys()-right.keys()),
                    added=sorted(right.keys()-left.keys()),
                    modified=sorted(i for i in left.keys()&right.keys() if left[i]!=right[i]),
                    order_changed=[k for k in left if k in right]!=[k for k in right if k in left],
                    settings_changed=old['options']!=now['options'])
    if a['action']!='resume' or a.get('id')!=j['id']:raise ValueError('先查 status，携带当前 id 恢复')
    if j['state']=='rendering':return dict(status='busy')
    if (folder/'tutorial.json').exists():raise ValueError('口播工程须用 frame_tutorial.finish 恢复并附原 Skill')
    p=env.bind_project(project)
    if p.version!=a.get('revision') or plan_for(p.pool,p.seq)!=now['plan']:raise ValueError('版本或素材已变化，不能继续旧任务')
    opts=now['options']
    if opts.get('quick_copy'):raise ValueError('快剪请在原入口恢复')
    return env.execute('frame_render',dict(quality='final' if opts['width']==1080 else 'preview',
        ratio=opts['ratio'],prepare_draft=opts['prepare_draft'],hw_encode=opts['hw_encode'],
        normalize=opts['target'] is not None,lufs=opts['target'] or -16))

def plan_for(pool,seq):
    count={};plan=[]
    for c in seq:
        source=pool[c['source']]
        k=key([source['sha256'],c['start'],c['end']])[:24]
        count[k]=count.get(k,0)+1
        refs={i:pool[i]['media_key'] for i in [c['source'],c.get('overlay')] if i}
        plan.append(dict(uid=k+'-'+str(count[k]),deps=refs,clip={k:v for k,v in c.items() if k!='id'}))
    return plan
