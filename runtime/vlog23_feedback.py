"""Audience learning from explicit, reviewed reports only. No network or media search."""
import re,time,json,sqlite3,secrets
from contextlib import closing
import render_book as book
import taste

GUIDE=('仅用户提供已发布作品的真实观众反馈时，phase=feedback 带完成的 job 和 args_json。'
 '展示汇总及保存范围，另获用户明确同意后再 learn。不得把模拟、创作者偏好、播放量或导出许可当观众共鸣。')
KEYS={'related','unrelated','confused','other'}
METRICS={'starts','held3','completed'}
def path():
    return taste.filename().with_name('vlog-audience-'+taste.owner()+'.sqlite')

def rows():
    p=path()
    if not p.is_file():return []
    with closing(sqlite3.connect(p,timeout=5)) as db:
        return [json.loads(x[0]) for x in db.execute('select report from audience order by work')]

def current(db,work):
    row=db.execute('select report from audience where work=?',(work,)).fetchone()
    return json.loads(row[0]) if row else None

def change(work,item,previous):
    p=path();p.parent.mkdir(parents=True,exist_ok=True)
    with closing(sqlite3.connect(p,timeout=5)) as db:
        with db:
            db.execute('begin immediate')
            db.execute('create table if not exists audience(work text primary key,report text not null)')
            if book.key(current(db,work))!=previous:raise ValueError('反馈已有更新，请重新核对')
            if item is None:db.execute('delete from audience where work=?',(work,))
            else:db.execute('insert or replace into audience values(?,?)',(work,json.dumps(item,sort_keys=True)))

def prior(records,domain,thread):
    """Equal titles, capped evidence per title, neutral prior; never use clicks as empathy."""
    own=[];other=[];kinds=set();unclear=0
    for v in records:
        if v['thread']!=thread:continue
        c=v['counts'];n=c['related']+c['unrelated']
        # Clarity and identification are separate. An unclear setup does not refute a topic.
        if v['domain']==domain and c['confused']>=3 and c['confused']*3>=n+c['confused']:
            unclear+=1
        if n<5:continue
        # Open comments are self-selected, even when the wording is unambiguous.
        trust=.6 if v['source']=='comments' else 1.
        effect=trust*(c['related']-c['unrelated'])/n*min(n,30)/(min(n,30)+10)
        if v['domain']==domain:own.append(effect)
        elif v['domain'] not in ('other','mixed'):
            other.append(effect);kinds.add(v['domain'])
    adjustment=0.;basis='insufficient'
    if len(own)>=2:
        adjustment=.16*sum(own)/(len(own)+1);basis='same_domain'
    elif not own and len(other)>=3 and len(kinds)>=2 and domain not in ('other','mixed'):
        adjustment=.07*sum(other)/(len(other)+2);basis='cross_domain'
    tips=[]
    if unclear>=2:tips.append('多条同类作品收到看不懂的反馈，先用一个可见动作交代处境，避免悬空代词。')
    if adjustment<0:tips.append('相同处境的代入反馈偏弱，优先比较其他有画面支撑的角度。')
    if adjustment>0:tips.append('相同处境曾引发代入，保留处境但用本次素材的具体细节重写。')
    return dict(basis=basis,local_works=len(own),other_works=len(other),other_domains=len(kinds),
                unclear_works=unclear,tips=tips,
                adjustment=round(adjustment,5))

def counts(raw,fields):
    if not isinstance(raw,dict) or set(raw)!=fields or any(type(x)!=int or not 0<=x<=100000000 for x in raw.values()):
        raise ValueError('请使用完整的非负整数汇总')
    return raw.copy()

def summarize(args):
    if set(args)-{'source','counts','comments','metrics'}:raise ValueError('不接收其他字段或身份信息')
    src=args.get('source')
    if src=='survey' and 'comments' not in args:
        c=counts(args.get('counts'),KEYS)
    elif src=='comments' and 'counts' not in args:
        raw=args.get('comments')
        if not isinstance(raw,list) or not 1<=len(raw)<=300:raise ValueError('请提供 1–300 条去标识评论')
        c=dict.fromkeys(KEYS,0);seen=set()
        for val in raw:
            if not isinstance(val,str) or len(val)>300 or re.search(r'@|https?://|[0-9]{7,}',val):raise ValueError('请先移除账号、链接或联系方式')
            t=re.sub(r'[\W_]+','',val)
            if not t or t in seen:continue
            seen.add(t)
            neg=bool(re.search('没共鸣|没有共鸣|不共鸣|无感|无法共情|没感觉|没被戳中|不像我|不是我|没代入感',t))
            unclear=bool(re.search('没看懂|看不懂|想表达什么|什么意思|没明白|不知所云',t))
            pos=bool(re.search('我也是|我也有过|我也经历过|说的就是我|想起了我|让我想起|这就是我|太有共鸣|我也一样|被戳中|和我一样',t))
            label='other'
            if unclear:label='confused'
            elif neg:label='unrelated'
            elif pos and not re.search(r'不|没|并非|但是|然而|反讽|不是|\?|？',val):label='related'
            c[label]+=1
    else:raise ValueError('source 仅支持 survey 汇总或 comments 去标识评论，不能混合')
    if not sum(c.values()):raise ValueError('缺少有效观众反馈')
    out=dict(source=src,counts=c)
    if 'metrics' in args:
        m=counts(args['metrics'],METRICS)
        if not m['starts'] or not m['completed']<=m['held3']<=m['starts']:raise ValueError('曝光口径不一致，请核对播放、三秒、完播人数')
        out['metrics']=m
    return out

def preview(work,domain,thread,args):
    item=dict(summarize(args),domain=domain,thread=thread)
    previous=None;p=path()
    if p.is_file():
        with closing(sqlite3.connect(p,timeout=5)) as db:previous=current(db,work)
    return item,book.key(previous),previous is not None

def insights():
    history=rows()
    groups=sorted({(r['domain'],r['thread']) for r in history})
    result=[]
    for d,t in groups:
        selected=[r for r in history if (r['domain'],r['thread'])==(d,t)]
        result.append(dict(domain=d,thread=t,works=len(selected),
           counts={k:sum(v['counts'][k] for v in selected) for k in sorted(KEYS)},signal=prior(history,d,t)))
    return dict(status='insights',profile=taste.owner(),groups=result,works=len(history),
        note='仅本地已确认的观众汇总。关联强弱不是因果，播放和留存仅用于诊断。')

def dispatch(root,state,req,op,args,reply):
    from vlog23 import checked
    if op=='forget':
        if args or reply!='忘记本条观众反馈':raise ValueError('需用户明确要求忘记本条观众反馈')
        if not (root/'audience-link.json').exists():
            book.store(root/'audience-pending.json',dict(used=True))
            return dict(status='forgotten',next='没有已保存的学习记录，已作废待确认请求。')
        link=checked(root/'audience-link.json')
        if link['profile']!=taste.owner():raise ValueError('请切回原配置')
        work=link['work']
        if path().is_file():
            with closing(sqlite3.connect(path(),timeout=5)) as db:old=current(db,work)
            if old:change(work,None,book.key(old))
        book.store(root/'audience-pending.json',dict(used=True))
        return dict(status='forgotten',next='已从后续选题记忆中移除，既有工程快照不变。')
    if state.get('status')!='done' or not state.get('review',{}).get('qa',{}).get('passed'):
        raise ValueError('仅已导出且回读通过的作品可以学习')
    plan=checked(root/'plan.json')
    context=req.get('dialogue',{});transfer=context.get('angle',{}).get('transfer')
    if transfer and transfer.get('thread')=='original':raise ValueError('新处境无稳定分类，不将不同经历混合学习')
    if not transfer or plan.get('transfer')!=transfer or not book.valid(root/'vlog.mp4'):
        raise ValueError('缺少已验证的作品或切入点，不能绑定观众反馈')
    work=book.read(root/'vlog.mp4.receipt')['sha']
    file=root/'audience-pending.json'
    owner=taste.owner()
    if op=='feedback':
        item,prev,replace=preview(work,transfer['domain'],transfer['thread'],args)
        ticket=secrets.token_hex(16)
        book.store(file,dict(ticket=ticket,profile=owner,work=work,digest=book.key(item),previous=prev,expires=time.time()+900,used=False))
        diagnostics={}
        if 'metrics' in item:
            m=item['metrics']
            diagnostics=dict(held3_rate=round(m['held3']/m['starts'],4),
                             finish_rate=round(m['completed']/m['starts'],4))
        return dict(status='review_feedback',diagnostics=diagnostics,summary=item,ticket=ticket,replace=replace,
          next='请用户核实是否为本片真实观众、分类及计数是否正确。只在本机保存匿名汇总、成片摘要和处境分类，同片替换。评论分类可能出错。仅收到用户单独答复「确认学习真实反馈」后，phase=learn，user_request 传原答复，args_json 只传 ticket、summary。')
    pending=checked(file)
    if (op!='learn' or reply!='确认学习真实反馈' or pending.get('used') or set(args)!={'ticket','summary'}
        or pending['ticket']!=args['ticket'] or pending['digest']!=book.key(args['summary'])
        or pending['profile']!=owner or pending['work']!=work or time.time()>pending['expires']):
        raise ValueError('本轮学习确认无效，未写入')
    book.store(file,dict(used=True))
    change(work,args['summary'],pending['previous'])
    book.store(root/'audience-link.json',dict(work=work,profile=owner))
    return dict(status='learned',works=len(rows()),next='后续新选题生效。撤回时 phase=forget，传原 job 和用户原话「忘记本条观众反馈」。')
