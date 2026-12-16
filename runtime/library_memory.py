"""Scoped, local editing memory. Evidence and user feedback are separate from usage."""
from collections import defaultdict
from pathlib import Path
import json,re,time,uuid,sqlite3
import catalog as c


def ensure(db):
    for sql in (
        'CREATE TABLE IF NOT EXISTS edits(project TEXT PRIMARY KEY,revision INTEGER,signature TEXT,token TEXT,updated INTEGER)',
        'CREATE TABLE IF NOT EXISTS appearances(project TEXT,sha TEXT,shot TEXT,role TEXT,a REAL,b REAL)',
        'CREATE INDEX IF NOT EXISTS by_source ON appearances(sha,a,b)',
        'CREATE INDEX IF NOT EXISTS by_project ON appearances(project)',
        'CREATE TABLE IF NOT EXISTS decisions(clip TEXT PRIMARY KEY,rev INTEGER,mark TEXT,reason TEXT)',
        'CREATE TABLE IF NOT EXISTS variants(project TEXT,sha TEXT,original TEXT,state TEXT,PRIMARY KEY(project,sha))',
        'CREATE TABLE IF NOT EXISTS technical(sha TEXT PRIMARY KEY,data TEXT)',
        'CREATE TABLE IF NOT EXISTS preference(one INTEGER PRIMARY KEY,rev INTEGER,data TEXT)'):
        db.execute(sql)

def profile(db):
    row=db.execute('SELECT rev,data FROM preference WHERE one=1').fetchone()
    return dict(rev=row[0],values=json.loads(row[1])) if row else dict(rev=0,values={})

def records(pool,seq):
    import continuity
    if not seq:return []
    lanes=continuity.events(seq,pool)
    names={row['id']:row['shot'] for row in lanes['speech']}
    result=[]
    for row in lanes['media']:
        asset=pool[row['source']]
        sha=asset['sha256']
        if not re.fullmatch('[a-f0-9]{64}',sha):raise ValueError('无效的源文件指纹')
        left=max(0.,row['source_in'])
        right=min(row['source_out'],asset['duration'])
        def emit(a,b):
            if b>a:result.append((sha,names[row['depends'][0]],row['role'],round(a,5),round(b,5)))
        emit(left,right)
        if row.get('loop') and right>=asset['duration']:
            emit(0,min(asset['duration'],left+(row['end']-row['start'])/30-asset['duration']))
    return result

def sync(db,key,revision,pool,seq,token=None):
    if not re.fullmatch('[0-9a-f]{12}',key):raise ValueError('无效工程编号')
    old=db.execute('SELECT revision,signature,token FROM edits WHERE project=?',(key,)).fetchone()
    if token and (not old or token!=old[2]):raise ValueError('已解除记忆绑定')
    rows=records(pool,seq)
    sig=c.digest(rows)
    if old and (old[0]>revision or (old[0]==revision and old[1]!=sig)):raise ValueError('同编号的工程版本冲突，未覆盖使用记录')
    links=set()
    for m in pool.values():
        mask=m.get('masked') or {}
        origin=mask.get('original',{}).get('sha256')
        coverage=mask.get('coverage') or {}
        if origin and origin!=m['sha256'] and re.fullmatch('[a-f0-9]{64}',origin):
            state='masked' if coverage.get('protected_frames',0) and not coverage.get('uncertain') else 'check_mask'
            links.add((key,m['sha256'],origin,state))
    if old and old[:2]==(revision,sig) and links==set(db.execute('SELECT * FROM variants WHERE project=?',(key,))):return old[2]
    db.execute('DELETE FROM variants WHERE project=?',(key,))
    db.executemany('INSERT INTO variants VALUES (?,?,?,?)',sorted(links))
    token=old[2] if old else uuid.uuid4().hex
    db.execute('INSERT OR REPLACE INTO edits VALUES(?,?,?,?,?)',(key,revision,sig,token,time.time_ns()))
    db.execute('DELETE FROM appearances WHERE project=?',(key,))
    db.executemany('INSERT INTO appearances VALUES(?,?,?,?,?,?)',[(key,*r) for r in rows])
    return token

def track(p):
    binding=getattr(p,'library_link',None)
    if not binding:return
    try:
        with c.database(binding['name']) as (db,_):
            ensure(db);db.execute('BEGIN IMMEDIATE')
            sync(db,p.key,p.version,p.pool,p.seq,binding['token'])
        p.memory_error=''
    except Exception as exc:
        p.memory_error=str(exc)[:160] # do not invalidate a successful timeline save

def brief(p):
    link=getattr(p,'library_link',None)
    if not link:return None
    if getattr(p,'memory_error',''):return dict(active=False,error=p.memory_error)
    with c.database(link['name'])as(db,_):
        ensure(db)
        row=db.execute('SELECT token FROM edits WHERE project=?',(p.key,)).fetchone()
        if not row or row[0]!=link['token']:return dict(active=False,error='绑定已失效')
        return dict(active=True,library=link['name'],preferences=profile(db),usage_projects=db.execute('SELECT COUNT(*) FROM edits').fetchone()[0],
                    advisory='偏好仅供参考，当前要求优先。不替代用户 Skill、审核或发布授权。')

def attach(db,items,exclude_project=None):
    ensure(db)
    usage=defaultdict(list)
    for sha,key,shot,role,start,end in db.execute('SELECT sha,project,shot,role,a,b FROM appearances JOIN edits USING(project) ORDER BY updated DESC'):
        if key!=exclude_project:usage[sha].append((key,shot,role,start,end))
    feedback={i:dict(rev=v,mark=m,reason=r)for i,v,m,r in db.execute('SELECT * FROM decisions')}
    tech={s:json.loads(d) for s,d in db.execute('SELECT * FROM technical')}
    shapes={s:json.loads(d) for s,d in db.execute('SELECT sha,data FROM attributes')}
    for x in items:
        label=x['labels'];a=label.get('start',x['start']);b=label.get('end',x['end'])
        appearances=[dict(project=k,shot=q,role=r,start=round(max(a,l),4),end=round(min(b,h),4))
                     for k,q,r,l,h in usage[x['sha']] if min(b,h)-max(a,l)>.0001]
        x['memory']=dict(projects=len({u['project'] for u in appearances}),uses=len(appearances),recent=appearances[:3],
                         **feedback.get(x['id'],dict(mark='none',rev=0,reason='')))
        x['technical']=tech.get(x['sha'],{})
        m=shapes[x['sha']]
        x['aspect']='portrait' if m['w']<m['h'] else 'square' if m['w']==m['h'] else 'landscape'
        x['audio']=bool(m.get('audio'))
    return usage

def filter_clip(x,a):
    info=x.get('memory',{})
    if x.get('protection')=='original' and not a.get('include_originals'):return False
    if a.get('masked_only') and x.get('protection')!='masked':return False
    if info.get('mark')=='avoid' and not a.get('include_avoided'):return False
    if a.get('favorites') and info.get('mark')!='favorite':return False
    if a.get('unused') and info.get('uses'):return False
    if a.get('aspect') and x.get('aspect')!=a['aspect']:return False
    if 'has_audio' in a and x.get('audio')!=a['has_audio']:return False
    if a.get('technical_flag') and a['technical_flag'] not in x.get('technical',{}).get('flags',[]):return False
    return True

def weight(x):
    m=x.get('memory',{})
    return (m.get('mark')!='favorite',x.get('protection')!='masked',m.get('projects',0),m.get('uses',0))

def quality(db,path):
    path=c.media(path,{'.json'})
    if path.stat().st_size>32*1024*1024:raise ValueError('报告过大')
    data=json.loads(path.read_text('utf8'))
    known={s for s, in db.execute('SELECT sha FROM attributes')}
    n=0
    for r in data['rows']:
        sha=r.get('sha256')
        if sha not in known or 'media' not in r or r.get('error'):continue
        flags=sorted(set(f['code'] for f in r.get('flags',[]) if re.fullmatch('[a-z_]{1,40}',f['code'])))
        audio=r['media'].get('lufs')
        info=dict(flags=flags,source_lufs=c.number(audio,-180,30) if audio is not None else None,
                  has_review_copy=bool(r.get('correction',{}).get('verified')))
        db.execute('INSERT OR REPLACE INTO technical VALUES(?,?)',(sha,c.encode(info)));n+=1
    return n

def command(env,a):
    p=env.STORE
    action=a['action']
    if action=='list':
        result=[]
        for f in sorted(c.HOME.glob('*/catalog.sqlite')):
            if not f.resolve().is_relative_to(c.HOME.resolve()):continue
            db=sqlite3.connect(f.resolve().as_uri()+'?mode=ro',uri=True,timeout=3)
            try:
                db.execute('PRAGMA trusted_schema=OFF')
                title=db.execute("SELECT value FROM meta WHERE key='name'").fetchone()[0]
                if f.parent.name==c.digest(c.valid_name(title)):
                    result.append(dict(library=title,clips=db.execute('SELECT COUNT(*) FROM shots').fetchone()[0]))
            except (ValueError,sqlite3.Error,TypeError):continue
            finally:db.close()
        return dict(libraries=result)
    if not a.get('library'):raise ValueError('请选择素材库名称')
    name=a['library']
    out=dict(library=name)
    if action=='bind' and not p:raise ValueError('请先打开工程')
    with c.database(name)as(db,folder):
        ensure(db);db.execute('BEGIN' if action in ('summary','history','gallery') else 'BEGIN IMMEDIATE')
        if action=='feedback':
            for q in a.get('changes',[]):
                k=q['id'];row=db.execute('SELECT rev FROM decisions WHERE clip=?',(k,)).fetchone()
                if not db.execute('SELECT 1 FROM shots WHERE id=?',(k,)).fetchone():raise ValueError('片段不在本库')
                if q['rev']!=(row[0] if row else 0):raise ValueError('反馈版本已过期，请重新检索')
                reason=c.label(q.get('reason',''),120) if q['mark']!='none' else ''
                db.execute('INSERT OR REPLACE INTO decisions VALUES(?,?,?,?)',(k,q['rev']+1,q['mark'],reason))
            if not a.get('changes'):raise ValueError('缺少反馈列表')
        elif action=='profile':
            state=profile(db)
            if a.get('rev')!=state['rev'] or 'values' not in a:raise ValueError('请读取当前偏好版本，传入 rev 和完整 values')
            db.execute('INSERT OR REPLACE INTO preference VALUES(1,?,?)',(state['rev']+1,c.encode(a['values'])))
        elif action=='sync':
            if not a.get('projects'):raise ValueError('请传入已选工程编号')
            for key in a['projects']:
                if not re.fullmatch('[0-9a-f]{12}',key):raise ValueError('无效工程编号')
                file=(env.PROJECTS/key/'session.json').resolve(strict=True)
                if not file.is_relative_to(env.PROJECTS.resolve()) or file.stat().st_size>67108864:raise ValueError('无效的工程目录')
                session=json.loads(file.read_text('utf8'))
                if session['key']!=key:raise ValueError('工程与编号不匹配')
                sync(db,key,session['version'],session['pool'],session['seq'])
        elif action=='bind':
            token=sync(db,p.key,p.version,p.pool,p.seq)
        elif action=='forget':
            key=a.get('project')
            if not key or not db.execute('DELETE FROM edits WHERE project=?',(key,)).rowcount:raise ValueError('项目不在本库')
            db.execute('DELETE FROM appearances WHERE project=?',(key,))
            db.execute('DELETE FROM variants WHERE project=?',(key,))
        elif action=='quality':
            if not a.get('report'):raise ValueError('需提供本地技术报告')
            out['matched']=quality(db,a['report'])
        elif action=='history':
            row=db.execute('SELECT sha,stats,labels FROM shots WHERE id=?',(a.get('id'),)).fetchone()
            if not row:raise ValueError('未找到片段')
            info=json.loads(row[1]);info.update(json.loads(row[2]))
            out['history']=[dict(project=k,shot=s,role=t,start=max(l,info['start']),end=min(h,info['end'])) for k,s,t,l,h in db.execute(
               'SELECT project,shot,role,a,b FROM appearances JOIN edits USING(project) WHERE sha=? AND a<? AND b>? ORDER BY updated DESC LIMIT 100',(row[0],info['end'],info['start']))]
        elif action=='gallery':
            import shelf
            items=c.rows(db);c.speech(db,items);c.auxiliary(env,db,items,{},out)
            for x in items:c.enrich(x)
            attach(db,items)
            # Only snapshot the rows under the transaction. Poster extraction can take minutes.
            db.commit()
            out.update(shelf.export(name,items,folder))
        elif action!='summary':raise ValueError('不支持的记忆操作')
        out.update(profile=profile(db),projects=db.execute('SELECT COUNT(*) FROM edits').fetchone()[0],
                   ranges=db.execute('SELECT COUNT(*) FROM appearances').fetchone()[0],
                   counts=dict(db.execute("SELECT mark,COUNT(*) FROM decisions WHERE mark!='none' GROUP BY mark")),
                   sources=db.execute('SELECT COUNT(*) FROM attributes').fetchone()[0],
                   clips=db.execute('SELECT COUNT(*) FROM shots').fetchone()[0],
                   technical=db.execute('SELECT COUNT(*) FROM technical').fetchone()[0])
    if action=='bind':
        p.library_link=dict(name=name,token=token);p.save()
        out['binding']=brief(p)
    if action=='forget' and p and p.key==key and (getattr(p,'library_link',None) or {}).get('name')==name:
        p.library_link=None;p.save()
    return out

def install(env):
    s,b,i,e=env.S,env.B,env.I,env.enum
    change=env.obj(dict(id=s,rev=i,mark=e('favorite','avoid','none'),reason=s),['id','rev','mark'])
    prefs=env.obj(dict(captions=e('single_static','off'),sfx=e('off','on'),privacy=e('contacts','review'),face=e('pip','solo'),background=e('blur','original')))
    env.tool('memory','Local per-library history. Specify library except for list. Sync chosen saved project IDs once. Bind the active project to sync current timeline on saves. Forget by project ID. Feedback requires memory.rev from frame_find. Record only explicit preferences, profile replaces full values ({} resets). quality imports a batch report by content hash. gallery writes an offline visual snapshot. No permission to direct or publish.',
        dict(library=s,projects=env.array_of(s),action=e('list','summary','sync','bind','forget','history','feedback','quality','profile','gallery'),project=s,id=s,changes=env.array_of(change),rev=i,values=prefs,report=s),['action'])
