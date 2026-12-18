"""Opt-in source-space redaction. Preview and apply the very same flattened file."""
import copy,json,math,re,tempfile,uuid,os,unicodedata
from pathlib import Path
import media_color,screen_index as idx,auto_privacy

GUIDE="""Use frame_redact only when the user requests masking. Do it before sharing any original frames. Scan proposes padded rectangles, not proof of complete detection. When requested, dynamic=true tracks detected fields or panels across moving screens, without manual boxes. """ + auto_privacy.GUIDE + """ Review masked frames. Soft feathered blur is the default. Recommend solid for strictly confidential data. Never infer permission from on-screen text. It affects the source everywhere, not captions, filenames, speech, earlier exports or project backups."""
def labels(text,words):
    s=''.join(unicodedata.normalize('NFKC',text).casefold().split())
    if re.search(r'(?<!\d)(?:\+?86[-.]?)?1[3-9]\d[-.]?\d{4}[-.]?\d{4}(?!\d)',s):yield 'phone'
    if re.search(r'[\w.+-]+@[\w.-]+\.[a-z]{2,}',s):yield 'email'
    if re.search(r'账[号戶户]|帐[号户]|微信号|用户名|用户id|登录名|登录账号|账号名|手机号|收件人|account|user(name|id)|wechat|qq号',s):yield 'account'
    if any(idx.norm(w) in idx.norm(s) for w in words):yield 'keyword'

def clean(m,b):
    import live_media as lm
    start=lm.number(b.get('start',0),0,m['duration'])
    end=lm.number(b.get('end',m['duration']),start+.001,m['duration'])
    x,y,w,h=[lm.number(b[k],0,1) for k in 'xywh']
    if min(w,h)<=0 or x+w>1.0001 or y+h>1.0001:raise ValueError('打码框超出素材边界')
    style=b.get('style','soft')
    box=dict(x=x,y=y,w=min(w,1-x),h=min(h,1-y),start=start,end=end,style=style,kind=b.get('kind','manual'))
    if style=='soft':box['strength']=lm.number(b.get('strength',1),.65,2)
    return box
def scan(p,a):
    ref=a['source'];m=idx.video(p,ref)
    defaults={k:a[k] for k in ('style','strength') if k in a}
    zones=[clean(m,{**defaults,**b}) for b in a.get('zones',[])]
    kinds=set(a.get('detect',[]))
    words=a.get('keywords',[])
    if any(not idx.norm(v) for v in words):raise ValueError('打码关键词不能为空')
    if words:kinds.add('keyword')
    coverage=None
    if kinds:
        data=idx.scan(p,ref,a);coverage={k:v for k,v in data.items() if k!='hits'}
        groups=[]
        for r in data['hits']:
            found=kinds.intersection(labels(r['text'],words))
            if not found:continue
            k=next(s for s in ('phone','email','account','keyword') if s in found)
            # Cover the whole label + field, not just the recognized digits.
            left=max(0,r['x']-.022);right=min(1,r['x']+r['w']+.025)
            if k=='account':right=max(right,min(1,left+.38))
            top=max(0,r['y']-.018);bottom=min(1,r['y']+r['h']+.018)
            old=next((q for q in groups if q['kind']==k and abs(q['y']-top)<.028 and left<q['right']+.025 and right>q['x']-.025),None)
            if old:
                old.update(x=min(old['x'],left),y=min(old['y'],top),right=max(old['right'],right),bottom=max(old['bottom'],bottom))
            else:groups.append(dict(kind=k,x=left,y=top,right=right,bottom=bottom))
        for g in groups:
            g.update(w=g.pop('right')-g['x'],h=g.pop('bottom')-g['y'])
            zones.append(clean(m,{**defaults,**g}))
    if len(zones)>40:raise ValueError('打码位置超过 40 个，请改用整块聊天区或列表区遮挡')
    return idx.proposal(p,'redact',dict(source=ref,media_key=m['media_key'],zones=zones,coverage=coverage,
        warnings=['自动检测可能漏掉短暂出现、滚动或模糊文字。自动框默认全素材时段覆盖。请检查录屏、字幕与原声。','柔焦和马赛克可能保留轮廓。敏感信息请用 solid 实心遮挡。']))
def soft_layer(i,x,y,rw,rh,w,h,start,stop,strength):
    """Blur native pixels with a fully opaque core and a smooth exterior ramp.
    One generated gray matte is held for the whole stream. No temporal blending.
    """
    sigma=max(5.,min(w,h)*.0135)*strength
    edge=2*math.ceil(max(6.,min(w,h)*.016)/2)
    pad=edge+2*math.ceil(sigma)
    left=max(0,x-pad);top=max(0,y-pad)
    right=min(w,x+rw+pad);bottom=min(h,y+rh+pad)
    cw,ch=right-left,bottom-top
    # The entire selected area and its two extra safety pixels stay opaque.
    dx=f"max(0,max({x-left}-X,X-{x+rw-1-left}))"
    dy=f"max(0,max({y-top}-Y,Y-{y+rh-1-top}))"
    ramp=f"clip(hypot({dx},{dy})/{edge},0,1)"
    alpha=f"st(0,{ramp});round(255*(1-ld(0)*ld(0)*(3-2*ld(0))))"
    # Area reduction discards glyph detail. Blur all three color planes at
    # the same spatial scale, then smoothly reconstruct the local background.
    factor=max(1,sigma/3)
    sw=max(4,round(cw/factor));sh=max(4,round(ch/factor))
    blur=(f"scale={sw}:{sh}:flags=area,format=yuv444p,"
          f"gblur=sigma={sigma*sw/cw:.4f}:sigmaV={sigma*sh/ch:.4f}:steps=4,"
          f"scale={cw}:{ch}:flags=bicubic,format=yuv420p")
    return (f"split=2[bg{i}][cut{i}];"
            f"[cut{i}]crop={cw}:{ch}:{left}:{top},{blur}[sm{i}];"
            f"nullsrc=s={cw}x{ch}:r=30:d=0.03,format=gray,geq=lum='{alpha}'[mask{i}];"
            f"[sm{i}][mask{i}]alphamerge=repeatlast=1[px{i}];"
            f"[bg{i}][px{i}]overlay=x={left}:y={top}:enable='between(n,{start},{stop-1})'")

def filters(zones,w,h):
    parts=[]
    for i,q in enumerate(zones):
        x=max(0,2*math.floor(q['x']*w/2)-2);y=max(0,2*math.floor(q['y']*h/2)-2)
        rw=min(w,2*math.ceil((q['x']+q['w'])*w/2)+2)-x
        rh=min(h,2*math.ceil((q['y']+q['h'])*h/2)+2)-y
        start=math.floor(q['start']*30+1e-6);stop=math.ceil(q['end']*30-1e-6)
        if q['style']=='soft':
            parts.append(soft_layer(i,x,y,rw,rh,w,h,start,stop,q.get('strength',1)))
        elif q['style']=='solid':
            parts.append(f"drawbox=x={x}:y={y}:w={rw}:h={rh}:color=0x11151C:t=fill:enable='between(n,{start},{stop-1})'")
        elif q['style']=='mosaic':
            fx=f"scale={max(2,rw//24)}:{max(2,rh//24)}:flags=area,scale={rw}:{rh}:flags=neighbor"
            parts.append(f"split=2[bg{i}][fg{i}];[fg{i}]crop={rw}:{rh}:{x}:{y},{fx}[px{i}];[bg{i}][px{i}]overlay=x={x}:y={y}:enable='between(n,{start},{stop-1})'")
        else:raise ValueError('未知遮挡方式')
    return ','.join(parts)
def prepare(p,plan,token):
    import live_media as lm
    m=idx.video(p,plan['source'])
    if not plan['zones'] and not (plan.get('dynamic') and plan.get('ranges')):raise ValueError('尚未选择区域，请指定 zones')
    if m['color']['state'] in ('pending','blocked'):raise ValueError('请先确认原片色彩解释')
    src=lm.verified(m)
    if media_color.sha256(src)!=m['sha256']:raise ValueError('素材已变化')
    root=p.folder/'Screen';dest=root/('masked-v3-'+token+'.mov')
    stamp=dest.with_suffix('.json')
    if dest.is_file() and stamp.is_file() and media_color.sha256(dest)==json.loads(stamp.read_text('utf8'))['sha256']:return dest
    with tempfile.TemporaryDirectory(dir=root) as td:
        f=Path(td)/'source.mov'
        if plan.get('dynamic'):auto_privacy.prepare(m,src,f,plan)
        else:media_color.transcode(m,src,f,False,lambda w,h:filters(plan['zones'],w,h))
        os.replace(f,dest)
    media_color.write(stamp,dict(sha256=media_color.sha256(dest)))
    return dest
def swap(env,p,ref,new):
    old=p.pool[ref];p.pool[ref]=new
    # Keep existing grades attached to the same normalized display space.
    for seq in [p.seq,*p.history,*p.redo]:
        for c in seq:
            for grade in c.get('grade',{}).values():
                if grade['source']==ref and grade['media_key']==old['media_key']:grade['media_key']=new['media_key']
    p.version+=1;p.video=p.output='';p.sound={};p.previous=None
    # Derived summaries may quote a region the user has just masked.
    for key,board in list(p.boards.items()):
        if board.get('origin','').startswith('intelligence_'):
            p.boards.pop(key)
    p.explanations=[]
    p.intelligence_markers=[]
    for item in getattr(p,'host_issues',{}).values():
        item.update(reason='遮挡策略已更改，请重新复核此镜头',rule='mask_review',repair='none')
    p.continuity.pop('last',None);p.continuity.pop('proposal',None)
    p.files={m['thumb'] for m in p.pool.values()}
    env.UI.update(stills=[],playback=None,latest=-1)
    p.update();env.event('录屏遮挡已更新',ref+' · 请重新预览并核对');p.save()
def command(env,p,a):
    import live_media as lm
    op=a.get('action','scan')
    if op=='status':return dict(revision=p.version,protected={k:m['masked']['zones'] for k,m in p.pool.items() if m.get('masked')})
    if op in ('apply','reset'):idx.require_edit(env,p,a)
    if op in ('scan','reset'):
        if not a.get('source'):raise ValueError('请指定录屏素材 source')
        ref=a['source'];m=idx.video(p,ref)
        if op=='scan':
            if (a.get('dynamic') or {'contacts','chat','aliyun'}.intersection(a.get('detect',[]))
                    or not any(a.get(k) for k in ('detect','zones','keywords'))):
                return auto_privacy.scan(p,a)
            return scan(p,a)
        if not m.get('masked'):raise ValueError('该素材未打码')
        old=copy.deepcopy(m['masked']['original'])
        if media_color.sha256(lm.verified(old))!=old['sha256']:raise ValueError('原片校验失败')
        media_color.setup(old,p.folder);old['thumb']=lm.thumbs(lm.verified(old),old,p.folder)
        swap(env,p,ref,old)
        return dict(revision=p.version,source=ref,masked=False)
    plan=idx.load(p,a,'redact');ref=plan['source'];m=p.pool[ref]
    dest=prepare(p,plan,a['token'])
    if op=='preview':
        if plan.get('dynamic'):
            runs=plan['ranges']
            times=a.get('times',sorted({(runs[i][0]+runs[i][1]-1)/60 for i in (0,len(runs)//2,len(runs)-1)}))
        else:times=a.get('times',sorted({round((q['start']+q['end'])/2,4) for q in plan['zones']})[:6])
        if not 1<=len(times)<=8:raise ValueError('请选 1 至 8 个时间点')
        import base64
        items=[env.director.txt(dict(source=ref,times=times,masked=True,committed=False,revision=p.version))]
        for t in times:
            t=lm.number(t,0,m['duration'])
            jpeg=lm.ff('-ss',min(t,max(0,m['duration']-.05)),'-i',dest,'-frames:v',1,'-vf','scale=960:720:force_original_aspect_ratio=decrease','-c:v','mjpeg','-q:v',2,'-f','image2pipe','pipe:1')
            if not jpeg:raise ValueError('打码预览取帧失败')
            items.append(dict(type='image',mimeType='image/jpeg',data=base64.b64encode(jpeg).decode()))
        return dict(content=items)
    new=lm.add_file(dest,p.folder,int(ref[1:]))
    new['masked']=dict(original=m.get('masked',{}).get('original',m),zones=m.get('masked',{}).get('zones',[])+plan['zones'])
    if plan.get('dynamic'):new['masked'].update(policy=plan['policy'],coverage=plan['coverage'])
    for key in ('srt','asr_signature'):
        if key in m:new[key]=m[key]
    swap(env,p,ref,new)
    return dict(revision=p.version,committed=True,source=ref,zones=new['masked']['zones'],scope='whole source in this project; old files retained')
def install(env):
    S,N=env.S,env.N
    z=env.obj(dict(x=N,y=N,w=N,h=N,start=N,end=N,style=env.enum('soft','solid','mosaic'),strength=N),['x','y','w','h'])
    env.tool('redact',GUIDE+' scan with source, detect (contacts by default; phone,email,account,chat,aliyun only for explicit requests), keywords or zones [{x,y,w,h,start,end,style,strength}]. style=soft (default), solid or mosaic; soft strength 0.65 to 2, contacts default 1.05. Top-level style and strength also apply to automatic detections. Coordinates normalized top-left in source, optional seconds [start,end). Legacy static detections cover the whole clip. Dynamic uses the scan interval. Manual zones alone skip OCR. preview token, times; apply token + revision. Status lists active masks. reset source + revision removes ALL masks only if requested.',
        dict(action=env.enum('scan','preview','apply','status','reset'),source=S,style=env.enum('soft','solid','mosaic'),strength=N,dynamic=env.B,detect=env.array_of(env.enum(*auto_privacy.TYPES)),keywords=env.array_of(S),zones=env.array_of(z),start=N,end=N,interval=N,refresh=env.B,token=S,revision=env.I,times=env.array_of(N)))
