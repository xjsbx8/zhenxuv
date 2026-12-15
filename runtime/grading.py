"""P2 M03.4: deterministic shot grades in the Rec.709 display space, before compositing."""
import base64, copy, hashlib, json, math, os, re, shutil, tempfile, uuid
from pathlib import Path
from statistics import median, mean
from itertools import product
import media_color

REV='natural-3'
GUIDE="""For color correction, analyze with frame_grade, compare actual frames and apply with the returned token and revision. Aim for natural Rec.709. Avoid changing UI and intentional lighting. Use only user-specified local LUT or brand presets. Do not promise to restore clipped detail. For new director plans or frame_finish set auto_grade=true when natural matching is requested."""
LIMITS={'strength':(0,1),'exposure_ev':(-1.5,1.5),'warmth':(-1,1),'tint':(-1,1),
        'saturation':(.5,1.5),'shadows':(-1,1),'highlights':(-1,1),'lut_mix':(0,1)}
W,H=72,48

def clamp(x,a=0.,b=1.):return min(b,max(a,x))
def smooth(x):
    u=clamp(x)
    return u*u*(3-2*u)
def luma(c):return .2126*c[0]+.7152*c[1]+.0722*c[2]
def sha(data):return hashlib.sha256(data).hexdigest()
def quant(xs,f):return xs[round((len(xs)-1)*f)]
def skin(rgb):
    # Smooth warm-chroma mask; used for correction strength only, never beauty filtering.
    r,g,b=rgb
    return smooth((r-b-.018)/.10)*smooth((r-g+.014)/.065)*smooth((g-b+.035)/.055)*smooth((.57-r+b)/.18)*smooth((luma(rgb)-.07)/.13)
def stats(raw,face=None):
    pix=[(r/255,g/255,b/255) for r,g,b in zip(raw[0::3],raw[1::3],raw[2::3])]
    ys=[luma(c) for c in pix];ordered=sorted(ys)
    neutral=[];faces=[];skin_n=0;tiles=[[] for _ in range(12)]
    for i,(c,y) in enumerate(zip(pix,ys)):
        x,v=(i%W+.5)/W,(i//W+.5)/H
        inside=face and face['x']<=x<face['x']+face['w'] and face['y']<=v<face['y']+face['h']
        if inside:faces.append(y)
        warm=skin(c)>.36
        if warm:skin_n+=1
        if not inside and not warm and .18<y<.89 and max(c)-min(c)<.135:
            neutral.append([a/y for a in c])
        tiles[int(v*3)*4+int(x*4)].append((y,c[0]-c[1],c[2]-c[1]))
    neutral_ok=len(neutral)>=len(pix)*.045
    white=[median(ch) for ch in zip(*neutral)] if neutral_ok else [1.]*3
    mid=median(ys)
    return dict(mean=mean(ys),mid=mid,low=quant(ordered,.08),high=quant(ordered,.96),
                clipped=sum(y>=.985 and min(c)>=.97 for c,y in zip(pix,ys))/len(pix),channel_clip=sum(max(c)>=.99 for c in pix)/len(pix),
                crushed=sum(y<.015 for y in ys)/len(ys),skin=skin_n/len(pix),face=median(faces) if faces else None,
                white=white,neutral=len(neutral)/len(pix),signature=[mean(col)-(mid if j==0 else 0)
                   for t in tiles for j,col in enumerate(zip(*t))])

def source_range(c,role,pool):
    ref=c['source'] if role=='main' else c['overlay']
    if not ref or not pool[ref]['w']:return None
    m=pool[ref];a=c['start'] if role=='main' else c['overlay_start']
    return ref,a,min(m['duration'],a+c['end']-c['start'])

def sample(p,c,role,applied=False):
    import live_media as lm
    ref,a,b=source_range(c,role,p.pool);m=p.pool[ref]
    if m['color']['state'] in ('pending','blocked'):raise ValueError(ref+' 请先使用 frame_color 核对素材色彩')
    path=media_color.preview_file(m,p.folder)
    face=c.get('attention',{}).get('face') if role=='main' else None
    active=c.get('grade',{}).get(role) if applied else None
    chain=filters(cube_file(p.folder,active).name)+',' if active else ''
    ident=lm.digest([REV,m['media_key'],a,b,face,active and active['hash']])
    cache=p.folder/'Grades'/('stats-'+ident+'.json')
    if cache.exists():return json.loads(cache.read_text('utf8'))
    # Sparse seeks cap analysis cost for long takes.
    count=min(5,max(1,round((b-a)*12)))
    times=sorted({max(0,min(round((a+(j+.5)*(b-a)/count)*30),math.ceil(b*30)-1,m["proxy"]["frames"]-1))/30 for j in range(count)})
    rows=[]
    for t in times:
        raw=lm.ff(*lm.RESTRICT,'-threads',1,'-ss',round(t,6),'-i',path,'-frames:v',1,
                  '-vf',chain+f'scale={W}:{H}:flags=area:in_range=limited:in_color_matrix=bt709:out_range=full',
                  '-pix_fmt','rgb24','-f','rawvideo','pipe:1',cwd=p.folder/'Grades' if active else None)
        if len(raw)!=W*H*3:raise ValueError(c['id']+' 调色取帧失败，检查片段范围')
        rows.append(stats(raw,face))
    data={}
    for k,v in rows[0].items():
        vals=[x[k] for x in rows]
        if v is None:data[k]=None
        elif isinstance(v,list):data[k]=[round(median(a),5) for a in zip(*vals)]
        else:data[k]=round(median(vals),5)
    data.update(times=times,first=round(rows[0]['mean'],5),last=round(rows[-1]['mean'],5),
                swing=round(max(x['mean'] for x in rows)-min(x['mean'] for x in rows),5),
                peak_clip=round(max(x['channel_clip'] for x in rows),5))
    cache.parent.mkdir(exist_ok=True);media_color.write(cache,data)
    return data

def parse_cube(path):
    if path.stat().st_size>24*1024**2:raise ValueError('LUT 超过 24 MB')
    data=path.read_bytes();size=0;values=[]
    for line in data.decode('utf-8-sig').splitlines():
        fields=line.partition('#')[0].split()
        if not fields or fields[0]=='TITLE':continue
        if fields[0]=='LUT_3D_SIZE' and len(fields)==2 and not size:
            size=int(fields[1])
            if not 2<=size<=65:raise ValueError('仅支持 2–65 阶 3D CUBE')
        elif fields[0] in ('DOMAIN_MIN','DOMAIN_MAX'):
            if list(map(float,fields[1:]))!=[float(fields[0]=='DOMAIN_MAX')]*3:raise ValueError('仅支持标准 0..1 LUT 输入域')
        else:
            if not size or len(fields)!=3 or len(values)>=size**3:raise ValueError('LUT 数据格式错误')
            v=tuple(map(float,fields))
            if not all(math.isfinite(x) and -4<=x<=4 for x in v):raise ValueError('LUT 数值无效')
            values.append(v)
    if not size or len(values)!=size**3:raise ValueError('LUT 网格不完整')
    def transform(rgb):
        coords=[clamp(x)*(size-1) for x in rgb]
        lo=[min(size-2,int(x)) for x in coords];w=[x-i for x,i in zip(coords,lo)]
        result=[0.,0.,0.]
        for r,g,b in product((0,1),repeat=3):
            row=values[(lo[0]+r)+size*((lo[1]+g)+size*(lo[2]+b))]
            k=(w[0] if r else 1-w[0])*(w[1] if g else 1-w[1])*(w[2] if b else 1-w[2])
            for j in range(3):result[j]+=k*row[j]
        return result
    return sha(data),transform

def options(a):
    import live_media as lm
    cfg=dict(strength=.85,exposure_ev=0,warmth=0,tint=0,saturation=1,shadows=0,highlights=0,lut_mix=.35)
    label='natural'
    if a.get('preset'):
        path=lm.media(a['preset'],{'.json'})
        if path.stat().st_size>16384:raise ValueError('调色预设超过 16KB')
        obj=json.loads(path.read_text('utf-8-sig'))
        if not isinstance(obj,dict) or set(obj)-{'name',*LIMITS}:raise ValueError('调色预设字段无效')
        label=str(obj.pop('name',path.stem))[:60];cfg.update(obj)
    for key,(low,high) in LIMITS.items():
        x=a.get(key,cfg[key])
        if type(x) not in (int,float) or not low<=x<=high:raise ValueError('调色数值超限 '+key)
        cfg[key]=x
    key,lut=parse_cube(lm.media(a['lut'],{'.cube'})) if a.get('lut') else ('',None)
    return dict(cfg,preset=label,lut_sha256=key),lut

def solve(s,ref,opts,match,lock):
    warnings=[]
    if s['peak_clip']>.01:warnings.append('部分通道接近饱和；已剪白的细节无法恢复')
    if s['crushed']>.1:warnings.append('暗部可能缺少细节，提亮会增加噪点')
    wb_ok=s['neutral']>=.045 and (not match or ref['neutral']>=.045)
    if not wb_ok:warnings.append('当前或参考镜头中性区域不足，跳过自动白平衡')
    if s['swing']>.20:warnings.append('镜内明暗变化大，降低自动校正强度')
    reliable=s['high']-s['low']>.075 and .045<s['mean']<.95
    if not reliable:warnings.append('低信息量镜头，保留原始光线')
    scale=(.35 if s['swing']>.2 else 1.) if reliable and not lock else 0.
    y=s['face'] if s['face'] is not None else s['mean']
    target=clamp(y,.40,.62) if s['face'] is not None else clamp(y,.35,.62)
    if match:
        base=ref['face'] if s['face'] is not None and ref['face'] is not None else ref['mean']
        if s['face'] is None or ref['face'] is None:y=s['mean']
        target=base
    # Bounded display-referred exposure. Preserve black and white points.
    ev=clamp(math.log2(max(.05,target)/max(.05,y))*2.15,-.82,.82)*scale
    # Neutral patches only. Avoid carrying color casts between unrelated scenes.
    desired=ref['white'] if match and ref['neutral']>=.045 else (1.,1.,1.)
    wb=[1+clamp(t/max(.5,x)-1,-.11,.11)*scale*.85 if wb_ok else 1.
        for t,x in zip(desired,s['white'])]
    if max(abs(x-1) for x in wb)<.015:wb=[1.]*3
    shadow=clamp((.14-s['low'])*2.5,0,.32)*scale
    highlight=clamp((s['high']-.82)*2.6,0,.46)*scale
    if lock:warnings.append('指定参考镜头保持原色')
    return dict(ev=round(ev,5),wb=[round(x,5) for x in wb],lift=round(shadow,5),rolloff=round(highlight,5),
                match=match,lock=lock,**opts),warnings

def transform(rgb,q,lut):
    if q['lock']:return rgb
    y=luma(rgb);mask=skin(rgb)
    exp=2**((q['ev']+q['exposure_ev'])/2.2)
    mid=y*exp
    # RGB gain with a soft shoulder, and restrained adjustment of dark details.
    if exp<1:
        mid+=(1-exp)*smooth((y-.64)/.36)
    elif mid>.60 and exp>1:
        mid=.60+(mid-.60)/(1+(mid-.60)*(exp-1)/(.4*(exp-.60)))
    # Keep the tone curve monotone even at the extreme preset settings.
    if mid<.48:
        mid*=1+clamp(q['lift']+q['shadows'],-.85,.85)*(1-mid/.48)**2
    elif mid>.60:
        mid-=clamp(q['rolloff']+q['highlights'],-.85,.85)*(mid-.60)*(1-mid)/.40
    gain=clamp(mid/max(.001,y),.48,1.85)
    warm=q['warmth']*.16;tint=q['tint']*.12
    offsets=(warm+tint*.4,-tint,-warm+tint*.4)
    adj=[x*gain*(1+(a-1+b)*(1-.67*mask)) for x,a,b in zip(rgb,q['wb'],offsets)]
    light=luma(adj)
    adj=[clamp(light+(x-light)*(1+(q['saturation']-1)*(1-.8*mask))) for x in adj]
    if lut:
        mix=q['lut_mix']*(1-.8*mask)
        adj=[x+(v-x)*mix for x,v in zip(adj,lut(adj))]
    return [clamp(x+(v-x)*q['strength']) for x,v in zip(rgb,adj)]

def store_cube(folder,q,lut):
    size=17
    lines=['LUT_3D_SIZE '+str(size)]
    for b,g,r in product(range(size),repeat=3):
        v=transform((r/16,g/16,b/16),q,lut)
        lines.append('%.7f %.7f %.7f'%tuple(v))
    data=('\n'.join(lines)+'\n').encode('ascii');key=sha(data)
    path=folder/'Grades'/(key+'.cube')
    if not path.exists() or sha(path.read_bytes())!=key:
        tmp=path.with_name(uuid.uuid4().hex+'.tmp');tmp.write_bytes(data);os.replace(tmp,path)
    return key


def valid_grade(c,pool):
    kept={}
    for role,g in c.get('grade',{}).items():
        if role not in ('main','overlay'):continue
        src=source_range(c,role,pool)
        if not src:continue
        ref,start,end=src
        if (ref==g['source'] and g['media_key']==pool[ref]['media_key'] and
            start>=g['start']-.0001 and end<=g['end']+.0001):
            kept[role]=g
    return kept

def cube_file(folder,g):
    key=g['hash']
    if not re.fullmatch('[0-9a-f]{64}',key):raise ValueError('无效调色指纹')
    path=folder/'Grades'/(key+'.cube')
    if not path.is_file() or sha(path.read_bytes())!=key:raise ValueError('调色缓存缺失或变化，请重新 frame_grade 或 reset')
    return path

def verify(seq,pool,folder):
    seen=set()
    for c in seq:
        if c.get('grade') and c['grade']!=valid_grade(c,pool):
            raise ValueError('素材解释或入出点已变化，请重新 frame_grade 或 reset')
        for g in c.get('grade',{}).values():
            if g['hash'] not in seen:cube_file(folder,g);seen.add(g['hash'])

def view(m,c,role,td,folder=None):
    if not m or not c:return m
    g=c.get('grade',{}).get(role)
    if not g:return m
    if g['media_key']!=m['media_key']:raise ValueError('调色与素材不匹配')
    src=cube_file(folder or td.parent.parent,g)
    dest=td/src.name
    if not dest.exists():shutil.copyfile(src,dest)
    return dict(m,_look=src.name,_grade_cwd=td)

def filters(name):
    if not re.fullmatch(r'[a-f0-9]{64}\.cube',name):raise ValueError('无效的调色资源名')
    return ('scale=in_range=limited:in_color_matrix=bt709:out_range=full,format=gbrp16le,'
            'lut3d=file='+name+':interp=tetrahedral,'
            'scale=in_range=full:out_color_matrix=bt709:out_range=limited,format=yuv420p,'
            'limiter=min=16:max=235:planes=1,limiter=min=16:max=240:planes=6,'+media_color.STAMP)

def report(seq):
    return [dict(shot=c['id'],layers=c['grade']) for c in seq if c.get('grade')]

def choose(seq,a):
    ids=a.get('shots')
    if ids is not None and (not ids or len(set(ids))!=len(ids) or not set(ids)<={c['id'] for c in seq}):
        raise ValueError('镜头编号为空、重复或不存在')
    return [c for c in seq if ids is None or c['id'] in ids]

def plan(p,seq,a):
    import live_media as lm
    opts,lut=options(a)
    new=copy.deepcopy(seq);selected=choose(new,a)
    role=a.get('layer','main')
    ref_id=a.get('reference')
    reference=None
    if ref_id:
        c=next((x for x in new if x['id']==ref_id),None)
        if not c or not source_range(c,role,p.pool):raise ValueError('参考镜头没有指定视频层')
        reference=sample(p,c,role,applied=True)
    rows=[];memo={};anchor=None;prev=None
    for c in selected:
        sid=c['id'];src=source_range(c,role,p.pool)
        if not src:
            rows.append(dict(shot=sid,skip='该层无视频'));anchor=prev=None;continue
        ref,start,end=src
        if role=='main' and (c['layout'] in ('cover','product','floating') or (c.get('motion') or {}).get('hide_host')) and not a.get('shots'):
            rows.append(dict(shot=sid,skip='隐藏主画面'));anchor=prev=None;continue
        s=reference if sid==ref_id else sample(p,c,role)
        if not reference and (not anchor or int(sid[1:])!=int(prev[0][1:])+1 or
            mean(abs(x-y) for x,y in zip(anchor[1]['signature'],s['signature']))>.105 or
            (s['face'] is None)!=(anchor[1]['face'] is None) or s['swing']>.20):
            anchor=(sid,s)
        target=reference or anchor[1]
        locked=ref_id==sid
        match=not locked and a.get('match',True) and (reference is not None or sid!=anchor[0])
        if not reference and match:
            # Aim at the first shot after its natural correction, not its uncorrected exposure.
            target=dict(target,mean=clamp(target['mean'],.35,.62),white=[1.+(x-1.)*.15 for x in target['white']],
                        face=clamp(target['face'],.40,.62) if target['face'] is not None else None)
        q,warnings=solve(s,target,opts,match,locked)
        if prev and int(sid[1:])==int(prev[0][1:])+1:
            delta=round(s['first']-prev[1]['last'],5)
            if abs(delta)>.13:warnings.append('相邻镜头亮度差较大，检查是否为有意切换')
        else:delta=None
        assessment=('clipped' if s['clipped']>.01 else 'at_risk' if s['peak_clip']>.01 else
                    'compressible' if s['high']>.82 else 'headroom')
        entry=dict(shot=sid,layer=role,highlight_assessment=assessment,source=ref,start=start,end=end,media_key=p.pool[ref]['media_key'],
                   measurements={k:v for k,v in s.items() if k!='signature'},delta_previous=delta,
                   reference=(ref_id or anchor[0]) if match else None,settings=q,warnings=warnings)
        prev=(sid,s)
        if locked:
            entry['bypass']=True
            entry['preserved']=role in c.get('grade',{})
        elif not opts['strength'] or (not lut and not any([q['ev'],q['lift'],q['rolloff'],q['warmth'],
             q['tint'],q['exposure_ev'],q['shadows'],q['highlights'],q['saturation']!=1,any(v!=1 for v in q['wb'])])):
            c.get('grade',{}).pop(role,None)
            if not c.get('grade'):c.pop('grade',None)
            entry['bypass']=True
        else:
            tag=lm.digest(q)
            if tag not in memo:memo[tag]=store_cube(p.folder,q,lut)
            entry['hash']=memo[tag]
            c.setdefault('grade',{})[role]={k:v for k,v in entry.items() if k not in ('shot','layer','measurements','delta_previous','warnings')}
        rows.append(entry)
    return new,rows

def compare(p,seq,ids,role):
    import live_media as lm
    if not 1<=len(ids)<=4:raise ValueError('一次对照 1–4 镜')
    images=[];metrics=[]
    with tempfile.TemporaryDirectory(dir=p.folder) as tmp:
        for c in choose(seq,dict(shots=ids)):
            src=source_range(c,role,p.pool)
            if not src:raise ValueError('该镜头没有指定视频层')
            ref,start,end=src;m=p.pool[ref]
            path=media_color.preview_file(m,p.folder)
            v=view(m,c,role,Path(tmp),p.folder)
            t=max(0,min(round((start+end)*15),math.ceil(end*30)-1,m['proxy']['frames']-1))/30
            data=dict(shot=c['id'],time=t,source=ref)
            for phase in ('before','after'):
                chain=filters(v['_look'])+',' if phase=='after' and v.get('_look') else ''
                args=[*lm.RESTRICT,'-threads',1,'-ss',t,'-i',path,'-frames:v',1]
                jpg=lm.ff(*args,'-vf',chain+'scale=640:640:force_original_aspect_ratio=decrease',
                          '-q:v',2,'-c:v','mjpeg','-f','image2pipe','pipe:1',cwd=tmp)
                if not jpg:raise ValueError('对照帧读取失败')
                images.append(dict(type='image',mimeType='image/jpeg',data=base64.b64encode(jpg).decode()))
                raw=lm.ff(*args,'-vf',chain+f'scale={W}:{H}:flags=area:in_range=limited:in_color_matrix=bt709:out_range=full',
                          '-pix_fmt','rgb24','-f','rawvideo','pipe:1',cwd=tmp)
                vals=stats(raw,c.get('attention',{}).get('face') if role=='main' else None)
                data[phase]={k:round(vals[k],5) if vals[k] is not None else None for k in ('mean','face','low','high','channel_clip')}
            metrics.append(data)
    for i in range(1,len(metrics)):
        for phase in ('before','after'):
            metrics[i][phase]['delta_previous']=round(metrics[i][phase]['mean']-metrics[i-1][phase]['mean'],5)
    return dict(content=[dict(type='text',text=json.dumps(dict(order='before, after per shot; isolated layer, proxy',frames=metrics),ensure_ascii=False)),*images])

def command(env,p,a):
    if not p.seq:raise ValueError('请先建立时间轴')
    op=a.get('action','analyze')
    if op=='status':return dict(**p.get(),grades=report(p.seq))
    if op in ('apply','reset') and a.get('revision')!=p.version:raise ValueError('工程版本变化，请重新分析')
    if op=='compare' and not a.get('token'):
        return compare(p,p.seq,a.get('shots',[p.seq[0]['id']]),a.get('layer','main'))
    if op=='analyze':
        seq,rows=plan(p,p.seq,a)
        data=dict(project=p.key,revision=p.version,base=env.digest(p.seq),layer=a.get('layer','main'),
                  rows=rows,grades=report(seq),schema=REV)
        token=env.digest(data)
        folder=p.folder/'Grades';folder.mkdir(exist_ok=True)
        path=folder/('proposal-'+token+'.json');media_color.write(path,data)
        return dict(revision=p.version,token=token,committed=False,report=str(path),count=len(rows),rows=rows[:24],
                    next='compare with token and shots, then apply with token and revision. Check highlights and skin.')
    seq=copy.deepcopy(p.seq)
    if op=='reset':
        for c in choose(seq,a):
            if 'layer' in a:c.get('grade',{}).pop(a['layer'],None)
            if 'layer' not in a or not c.get('grade'):c.pop('grade',None)
    else:
        token=a.get('token','')
        if not re.fullmatch('[a-f0-9]{20}',token):raise ValueError('请先分析并提供 token')
        path=p.folder/'Grades'/('proposal-'+token+'.json')
        if not path.exists():raise ValueError('找不到本工程调色方案')
        data=json.loads(path.read_text('utf8'))
        if (env.digest(data)!=token or data['project']!=p.key or data['revision']!=p.version or
            data['base']!=env.digest(p.seq) or data['schema']!=REV):raise ValueError('方案或版本已变化，请重新分析')
        by={v['shot']:v['layers'] for v in data['grades']}
        for c in seq:
            if c['id'] in by:c['grade']=by[c['id']]
            else:c.pop('grade',None)
        verify(seq,p.pool,p.folder)
        if op=='compare':
            ids=[r['shot'] for r in data['rows'] if 'skip' not in r][:4]
            return compare(p,seq,a.get('shots',ids),data['layer'])
    changed=seq!=p.seq
    if changed:
        board=env.director.current(p)
        if board and (board.get('review') or {}).get('state')=='pending':
            raise ValueError('编导母版待审，请用 frame_apply auto_grade=true 重新提交，或在 preview 阶段调色')
        if board:
            board=copy.deepcopy(board);board.pop('review',None);board['grading']=report(seq)
            p.boards[env.digest(seq)]=board
        p.commit(seq,'应用自然调色' if op=='apply' else '恢复原色')
    out=p.preview() if a.get('preview') else p.get()
    return dict(out,committed=changed,grades=report(p.seq))

def install(env):
    S,B,N,I=env.S,env.B,env.N,env.I
    env.tool('grade',GUIDE+' analyze: shots, layer=main (overlay only by explicit request), reference=shot ID left unchanged, match, strength, exposure_ev, warmth, tint, shadows, highlights, saturation, optional absolute preset JSON or lut .cube and lut_mix. compare: token for proposed or omit for applied, shots up to four. apply: token + revision. reset: revision, optional shots and layer. status reads active settings.',
        dict(action=env.enum('analyze','compare','apply','reset','status'),shots=env.array_of(S),reference=S,
             layer=env.enum('main','overlay'),match=B,token=S,revision=I,preview=B,preset=S,lut=S,**dict.fromkeys(LIMITS,N)))

