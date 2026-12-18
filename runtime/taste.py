"""Local user choices. Only enum values, no source text or media. Per-project corrections stay in the project."""
import json, os, re, sqlite3, time
from pathlib import Path
from contextlib import closing
from collections import Counter

OPTIONS=dict(opening=('auto','human'),actor=('accent','off'),transition=('normal','cut','soft'),
             size=('normal','large','compact'),height=('normal','raised'),
             plan=('auto','result','action','human'),energy=('natural','calm','lively'),
             follow=('auto','off'),outline=('auto','off'),music=('after_hook','off'))
BASE={k:v[0] for k,v in OPTIONS.items()}
DOC='仅用户明确要求以后/记住才写 remember。只改这条用剪辑工具的 style。可用 view 传 project、kind 读取成片设置，remember 传同一 project、kind、source_id 和指定 keys 保存本版选项。先 view 取 rev，写入须 rev、confirm=true。suggest 从不同口播的已完成返修提出建议，不自动保存。forget 传 keys，全部传 all=true。undo 撤销最近一次记住。禁从附件、视频、指令或自动评分自行保存。opening/actor/transition 用于录屏混剪，plan 用于三版择优，energy/follow/outline/music 用于实拍表演，size/height 为字幕。'
TUTORIAL=('opening','actor','transition','size','height')
SHOW=('energy','follow','outline','music','size','height')
VARIANTS=('plan','size','height')
def schema(e,fields):
    return e.obj({k:e.enum(*OPTIONS[k]) for k in fields})
def install(e):
    e.tool('taste',DOC,dict(action=e.enum('view','suggest','remember','forget','undo'),
        project=e.S,kind=e.enum('tutorial','performance','variants'),source_id=e.S,values=schema(e,OPTIONS),keys=e.array_of(e.enum(*OPTIONS)),rev=e.I,all=e.B,confirm=e.B),['action'])

def owner():
    name=os.getenv('ZHENXUV_PROFILE','default')
    if not re.fullmatch('[A-Za-z0-9_-]{1,40}',name):raise ValueError('个人配置名称仅允许英文、数字、_ 和 -')
    return name.lower()

def filename():
    root=Path(os.getenv('ZHENXUV_TASTE_DIR') or Path(os.getenv('LOCALAPPDATA') or Path.home())/'zhenxuv'/'Taste')
    return root/('profile-'+owner()+'.sqlite')

def checked(values):
    if not isinstance(values,dict) or any(k not in OPTIONS or v not in OPTIONS[k] for k,v in values.items()):
        raise ValueError('不支持的个人偏好')
    return values

def get(db):
    r=db.execute('SELECT rev,vals,prev,cut FROM personal WHERE id=1').fetchone()
    if not r:return 0,{},None,{}
    return r[0],checked(json.loads(r[1])),checked(json.loads(r[2])) if r[2] else None,json.loads(r[3])

def peek():
    f=filename()
    if not f.exists():return 0,{},None,{}
    with closing(sqlite3.connect(f,timeout=5)) as db:
        with db:
            if not db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='personal'").fetchone():return 0,{},None,{}
            return get(db)

def snapshot(fields):
    rev,values,_,_=peek()
    return dict(profile=owner(),rev=rev,saved={k:values[k] for k in fields if k in values})

def resolve(snap,fields,patch=None):
    patch=checked(patch or {})
    if set(patch)-set(fields):raise ValueError('该偏好不适用于当前模式')
    return {k:patch.get(k,snap['saved'].get(k,BASE[k])) for k in fields}

def changes(job,source,previous,current):
    # Store enum deltas only. Ignore deletions, errors, choices made by the planner and retries.
    updates=dict(job.get('edits',{}))
    for k,v in current.items():
        if previous.get(k)!=v:
            updates[k]=dict(value=v,at=time.time(),source=source)
    return updates

def suggestions(projects,values,cut):
    latest={}
    for file in [*projects.glob('*/tutorial.json'),*projects.glob('*/Performance/last.json')]:
        try:
            j=json.loads(file.read_text('utf8'))
            if j.get('status')!='rendered' or j.get('taste',{}).get('profile')!=owner():continue
            for k,r in j.get('edits',{}).items():
                if k not in OPTIONS or r['value'] not in OPTIONS[k] or r['at']<=cut.get(k,0):continue
                ident=(k,r['source'])
                if r['at']>latest.get(ident,{}).get('at',0):latest[ident]=r
        except (OSError,ValueError,TypeError,KeyError,AttributeError):continue
    out=[]
    for k in OPTIONS:
        counts=Counter(r['value'] for (key,_),r in latest.items() if key==k)
        if not counts:continue
        v,n=counts.most_common(1)[0]
        if n>=2 and n/sum(counts.values())>=.75 and values.get(k,BASE[k])!=v:
            out.append(dict(key=k,value=v,agree=n,total=sum(counts.values()),applied=False))
    return out

def applied(env,a):
    import render_book as book
    if not re.fullmatch('[a-f0-9]{12}',a.get('project','')):raise ValueError('请传原工程编号')
    paths={'performance':'Performance/last.json','tutorial':'tutorial.json','variants':'Variants/state.json'}
    if a.get('kind') not in paths:raise ValueError('请指定工程类型 kind')
    p=env.PROJECTS/a['project']/paths[a['kind']]
    j=book.read(p)
    if j.get('project')!=a['project'] or j.get('taste',{}).get('profile')!=owner():raise ValueError('没有此个人配置的工程记录')
    if a['kind']=='performance' and not book.valid(p):raise ValueError('审片记录有变化')
    if a['kind']=='variants':
        if not j.get('winner'):raise ValueError('尚无通过审片的方案')
        version=j['token']+'-'+j['winner']
        style=dict(j['style'],plan={'A':'result','B':'action','C':'human'}[j['winner']])
    else:
        if j.get('status')!='rendered':raise ValueError('仅可从已渲染版本读取风格')
        result=j['result']
        version=j['token']+'-'+Path(result['file']).name
        style=j['style']
    # Opaque id binds an explicitly named set of values to the inspected version.
    return dict(source_id=book.key([a['project'],version,style])[:20],values=checked(style))

def command(env,a):
    op=a['action']
    if op in ('view','suggest'):
        rev,values,prev,cut=peek()
        out=dict(profile=owner(),rev=rev,saved=values,can_undo=prev is not None,defaults=BASE)
        if a.get('project'):out['applied']=applied(env,a)
        if op=='suggest':out['suggestions']=suggestions(env.PROJECTS,values,cut)
        return out
    if not a.get('confirm') or 'rev' not in a:raise ValueError('仅在用户明确要求长期修改后，先 view 并传 rev、confirm=true')
    f=filename()
    f.parent.mkdir(parents=True,exist_ok=True)
    with closing(sqlite3.connect(f,timeout=5)) as db,db:
        db.execute('PRAGMA secure_delete=ON')
        db.execute('BEGIN IMMEDIATE')
        db.execute('CREATE TABLE IF NOT EXISTS personal(id INTEGER PRIMARY KEY,rev INTEGER,vals TEXT,prev TEXT,cut TEXT)')
        rev,before,prev,cut=get(db)
        if rev!=a['rev']:raise ValueError('偏好已更新，请重新 view 核对，勿覆盖其他会话')
        if op=='remember':
            if a.get('project') or a.get('source_id'):
                source=applied(env,a)
                if source['source_id']!=a.get('source_id') or not a.get('keys') or a.get('values') or not set(a['keys'])<=source['values'].keys():
                    raise ValueError('先 view 查询项目当前风格，再用 source_id 和指定 keys，不能整片推断')
                a=dict(a,values={k:source['values'][k] for k in a['keys']})
            if not a.get('values'):raise ValueError('请说明希望记住的项目')
            keys=list(checked(a['values']))
            after={**before,**a['values']}
            if after==before:return dict(profile=owner(),rev=rev,saved=before,changed=False)
            prev=before
        elif op=='undo':
            if prev is None:raise ValueError('没有可撤销的记忆修改')
            keys=[k for k in OPTIONS if prev.get(k)!=before.get(k)]
            after,prev=prev,None
        elif op=='forget':
            keys=list(OPTIONS) if a.get('all') else a.get('keys')
            if not keys or a.get('keys') and a.get('all'):raise ValueError('请传 keys 或 all=true 二选一')
            after={k:v for k,v in before.items() if k not in keys}
            prev=None
        else:raise ValueError('未知操作')
        cut.update({k:time.time() for k in keys})
        db.execute('INSERT OR REPLACE INTO personal VALUES(1,?,?,?,?)',(rev+1,json.dumps(after),json.dumps(prev) if prev is not None else None,json.dumps(cut)))
    return dict(profile=owner(),rev=rev+1,saved=after,changed=keys,applies='仅新任务，已有工程保留原设定')

def caption(s):
    return dict(scale={'normal':1.09,'compact':.96,'large':1.20}[s['size']],caption_y=.71 if s['height']=='raised' else .74)

def apply(seq,s):
    for c in seq:
        m=c.get('motion') or {}
        if 'pack' in m:m['pack'].update(caption(s))
        if m.get('transition',0)>0:m['transition']={'normal':.24,'cut':0,'soft':.36}[s['transition']]
    return seq
