"""zhenxuv Motion • local shot tracks, source-space camera and spatial continuity."""
import handoff,spoken
import ctypes as ct, contextlib, math, subprocess, shutil, os, json, tempfile
from pathlib import Path
from functools import lru_cache
ROOT=Path(__file__).resolve().parent
from composition import LAYOUTS,OVER
MODES=tuple(LAYOUTS)
# Room gradient, glass top/bottom, ink, accent in sRGB
THEMES={
 'pearl_light':('b6c7e8','fcfaff','c1b7fa','fafcff','eef4fd','0f172a','2563eb'),
 'swiss_paper':('d2beb0','fffdf7','f7c291','fefdfa','f4f1eb','141413','1d4ed8'),
 'obsidian_gold':('100f16','483f37','643e2f','161618','0e0e10','f6f5f2','eabc68'),
 'graphite_ice':('101625','1a516e','48367a','161920','0d0f14','f4f6fb','7dd3fc'),
 'cinema_slate':('191717','39484b','55322c','1c1a19','11100f','f5f2eb','eabc68')
}
LIMITS=dict(screen_lead=(0,.6),screen_tail=(0,.6),transition=(0,2),hold=(.1,8),scale=(1,3),delay=(0,2),stage_delay=(0,8),
 push=(.08,3),release=(.08,3),damping=(.65,1),lead=(0,.8),host_x=(0,1),host_y=(0,1),
 host_zoom=(1,2.5),pip_scale=(.6,1.4),radius=(0,90),shadow=(0,2),glass=(.3,.95),
 blur=(6,100),ambient=(0,.65),oral_dx=(-440,440),oral_dy=(-850,850),
 stage_dy=(-850,850),strip_dx=(-440,440),strip_dy=(-850,850))
GUIDE="""All 12 layouts accept motion. Enable on adjacent shots for spatial continuity. Use live blurred footage behind fitted shots. Keep titles sparse, unboxed, never repeat captions. For portrait solo to landscape pip/focus/cover/floating use motion on both sides. screen_lead on the demonstration starts the first selected frame under the previous voice, screen_tail on the returning solo holds the last selected frame under the new voice (seconds 0–0.6, bounded by available frames). Avoid starting on a click. host_x/host_y are normalized manual focus anchors. Inspect handoffs in frame_motion. Set transition=0 for intentional cuts. stage_delay reveals the recording after a presenter intro. Set push, hold, release and lead in seconds. With visible overlays use auto=true, activity=true for fallback; visual clicks are estimates. Exact events take priority: points=[{t,x,y,zoom,click}] with shot-relative seconds, normalized recording coordinates. Use frame_motion with merge=true to revise only named fields. Use frame_track for diagnostics. Avoid inventing clicks."""
def num(x,a,b):
    if type(x) not in (int,float) or not math.isfinite(x) or not a<=x<=b:raise ValueError(f'运镜数值要求 {a}–{b}')
    return x
@lru_cache(maxsize=3)
def reaction_clip(action,n):
    import live_media as lm
    if action not in ('deny','lose','react') or not 1<=n<=45:raise ValueError('IP 动作或时长无效')
    r=subprocess.run([lm.ai_python(),'-B',ROOT/'accent_render.py',action,str(n)],
        stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=45,
        creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if r.returncode or len(r.stdout)!=n*208*208*3:raise ValueError('生成点缀动作失败，请检查 AI 环境')
    return r.stdout
def normalized(c,mode,duration):
    spec=c.get('motion')
    if not spec or spec.get('enabled') is False:return {}
    if mode not in MODES:raise ValueError('空间运镜仅支持 '+', '.join(MODES))
    if spec.get('curve','smooth') not in ('spring','smooth'):raise ValueError('未知运镜曲线')
    a=spec.copy()
    if 'speaker_top' in a and not isinstance(a['speaker_top'],bool):raise ValueError('speaker_top 须为布尔值')
    if 'hide_host' in a and not isinstance(a['hide_host'],bool):raise ValueError('hide_host 须为布尔值')
    if '_contrast_boost' in a and not isinstance(a['_contrast_boost'],bool):raise ValueError('_contrast_boost 须为布尔值')
    if 'pack' in a:
        import visual
        visual.clean(a['pack'],c,duration)
    for name in ('kicker','headline'):
        if name in a and (not isinstance(a[name],str) or len(a[name])>42 or any(ord(x)<32 for x in a[name])):raise ValueError('镜头标题须为 42 字内单行')
    if 'accent' in a:
        import re
        if not re.fullmatch('#[a-fA-F0-9]{6}',a['accent']):raise ValueError('强调色请使用 #RRGGBB')
    if 'columns' in a:
        cols=a['columns']
        if not isinstance(cols,list) or not 1<=len(cols)<=3 or not all(isinstance(q,dict) and 0<len(q.get('main',''))<=16 and len(q.get('sub',''))<=24 for q in cols):raise ValueError('信息条需一至三栏，主文案 1–16 字，注释最多 24 字')
    if a.get('theme','pearl_light') not in THEMES:raise ValueError('未知材质')
    for k,(lo,hi) in LIMITS.items():
        if k in a:num(a[k],lo,hi)
    if a.get('stage_delay') and mode not in OVER:raise ValueError('延迟入场需要录屏')
    pts=a.get('points',[])
    if pts and not a.get('origin'):a['origin']='manual'
    if len(pts)>500:raise ValueError('每镜最多 500 个关键点')
    last=-1
    for ev in pts:
        t=num(ev['t'],0,duration+1e-6)
        if t<=last:raise ValueError('关键点应按时间递增')
        last=t
        num(ev['x'],0,1);num(ev['y'],0,1);num(ev.get('zoom',1.7),1,3)
    if mode not in OVER and (pts or a.get('auto')):raise ValueError('跟随指针需要录屏画面')
    return dict(motion=a)

@lru_cache(None)
def native():
    try:d=ct.CDLL(str(ROOT/'optics.dll'))
    except OSError as ex:raise ValueError('缺少 Windows x64 运镜库，请重新完整解压发布包') from ex
    P,I=ct.c_void_p,ct.c_int
    d.panel.argtypes=[P,I,I,P,I,I,P]
    d.backdrop.argtypes=d.ink.argtypes=[P,I,I,P,I,I,P]
    d.depth.argtypes=d.frost.argtypes=[P,I,I,P]
    d.glyph.argtypes=[P,I,I,ct.c_wchar_p,I,I,I]
    d.fontFamily.argtypes=[I,ct.c_wchar_p,I]
    d.fontFamily.restype=I
    for func in (d.shape,d.focusMask,d.mascot,d.arrow):
        func.argtypes=[P,I,I,P];func.restype=None
    d.packRgba.argtypes=[P,P,P,I,I];d.packRgba.restype=None
    d.locate.argtypes=[P,P,I,I,P]
    for f in (d.panel,d.depth,d.frost,d.backdrop,d.ink,d.locate):f.restype=None
    return d

def active_fonts():
    d=native();buf=ct.create_unicode_buffer(64);out={}
    for idx,name in ((0,'sans'),(1,'serif'),(2,'mono')):
        out[name]=buf.value if d.fontFamily(idx,buf,64) else ''
    return out

def render_fonts():
    import font_audit
    names=active_fonts()
    checks=font_audit.roles(names)
    fallback=[r for r in ('serif','mono') if not all(x['commercial_safe'] for x in checks[r])]
    return {r:names['sans'] if r in fallback else n for r,n in names.items()},fallback


def spring(t,curve='spring',damping=.82):
    u=max(0,min(t,1))
    if curve=='smooth':return u**3*(10+u*(6*u-15))
    # Unit step of a second-order camera. Ease residual displacement to zero.
    a=8.8*damping;b=8.8*math.sqrt(1-damping*damping)
    tail=math.exp(-a*u)*(math.cos(b*u)+a*(math.sin(b*u)/b if b else u))
    return 1-tail*(1-spring((u-.7)/.3,'smooth'))
def ease(s,t):return spring(t,s.get('curve','smooth'),s.get('damping',.92))
def mix(a,b,u):return tuple(x+(y-x)*u for x,y in zip(a,b))
def sat(v):return min(1.,max(0.,v))
def layout(c,W,H,aspect,flip=0):
    mode=c['layout'];k=min(W,H)/1080;s=c['motion']
    R=8*k;wide=W>H;tall=H/W>1.55 and 1.68<aspect<1.88
    def rect(x,y,w,h,r=8,a=1):return (x*k,y*k,w*k,h*k,r*k,a)
    full=(0,0,W,H,0,1)
    def fit(x,y,w,h,asp):
        a=min(w,h*asp);b=a/asp
        return x+(w-a)*.5,y+(h-b)*.5,a,b,R,1
    ha=c.get('_host_aspect',9/16) or 9/16
    host=full
    screen=fit(.045*W,.096*H,.91*W,.72*H,aspect)
    empty=(W*(.755 if flip>.5 else .045),H*.88,W*.18,W*.20,R,0)
    if mode in ('solo','clean','kinetic','cards'):
        if ha>0 and c.get('fit')!='fill' and (c.get('fit')=='blur' or abs(math.log(ha*H/W))>.28):
            host=(*fit(0,0,W,H,ha)[:4],0,1)
        if mode=='cards':host=empty
        screen=rect(48,840,984,554,8,0) if tall else (*screen[:5],0)
    elif mode in ('cover','product','floating'):
        host=empty
        if (mode=='cover' and abs(W/H-aspect)<.035) or (mode=='product' and c.get('fit')!='blur') or c.get('fit')=='fill':screen=full
        elif mode=='cover':screen=(*fit(0,0,W,H,aspect)[:4],0,1)
        elif mode=='floating':screen=fit(.069*W,.092*H,.862*W,.73*H,aspect)
    elif mode=='split':
        if tall:host,screen=rect(48,96,984,624,8),rect(48,744,984,554,8)
        else:
            ph=min(.37*H,.68*W);pw=min(W*.92,ph*min(2.15,max(1.26,ha*1.36)))
            sw=min(.92*W,H*.41*aspect);sh=sw/aspect
            y=(H*.89-ph-sh-.024*H)/2
            host=((W-pw)/2,y,pw,ph,R,1)
            screen=((W-sw)/2,y+ph+H*.024,sw,sh,R,1)
    elif mode in ('dual','compare'):
        if mode=='dual' and not wide:
            host=fit(.046*W,.088*H,.82*W,.342*H,max(1.08,ha))
            screen=fit(.134*W,.478*H,.82*W,.33*H,aspect)
        else:
            gap=.026*W;w=(.91*W-gap)/2
            height=min(.68*H,w*(1.55 if mode=='compare' else .95))
            host=(.045*W,.46*H-height/2,w,height,R,1)
            screen=(.045*W+w+gap,.46*H-height/2,w,height,R,1)
            if mode=='dual' or c.get('fit')=='blur':screen=fit(*screen[:4],aspect)
            if mode=='dual' and ha<.92 and wide:host=fit(*host[:4],max(1.,ha))
            if mode=='dual':host=(*host[:1],host[1]-.064*H,*host[2:]);screen=(screen[0],screen[1]+.064*H,*screen[2:])
    else:
        if tall:
            screen=rect(36,566,1008,567,8)
            w,h=(228,294) if mode=='focus' else (214,188)
            f=min(s.get('pip_scale',1),1.1 if mode=='focus' else 1.4)
            w*=f;h*=f
            y=526-h if mode=='focus' or c.get('corner','bl')[0]=='t' else 1150+(188-h)*.5
            host=empty if s.get('hide_host') else rect(36+(1008-w)*flip,y,w,h,8)
        else:
            w=min(W*.23,H*.213)*s.get('pip_scale',1);h=w*1.14
            y=H*.793-h if c.get('corner','bl')[0]=='b' else H*.11
            if H>=W and screen[1]+screen[3]+h<H*.81:y=screen[1]+screen[3]+.018*H
            host=empty if s.get('hide_host') else (W*.054+(W*.892-w)*flip,y,w,h,R,1)
    if mode=='pip' and s.get('speaker_top') and H/W>1.55 and (aspect>=1.45 or s.get('_tutorial_ui')):
        # Keep the entire horizontal interface visible, with the speaker outside it.
        screen=fit(.022*W,.344*H,.956*W,.33*H,aspect)
        wh=.248*H;ww=min(.409*W,wh*max(.74,min(1.45,ha)))
        host=empty if s.get('hide_host') else ((W-ww)*.5,.072*H,ww,wh,22*k,1)
    if mode=='cover' and s.get('_side_canvas') and H>W:
        screen=fit(.02*W,.085*H,.96*W,.61*H,aspect*.44)
    if mode=='pip' and s.get('_quick_search') and H>W:
        screen=fit(.03*W,.193*H,.94*W,.514*H,aspect)
        host=(.387*W,.022*H,.226*W,.155*H,18*k,1)
    if mode in ('focus','pip') and c.get('fit')!='fill' and abs(math.log((screen[2]/screen[3])/aspect))>.28:
        screen=fit(*screen[:4],aspect)
    if mode in ('cover','pip') and s.get('_phone_width') and H>W:
        phone=aspect*min(.7,max(.16,s['_phone_width']))
        if mode=='cover':
            screen=fit(.02*W,.049*H,.96*W,.65*H,phone)
        else:
            screen=fit(.24*W,.054*H,.74*W,.64*H,phone)
            host=(.024*W,.114*H,.222*W,.166*H,18*k,1)
    def place(b,dx,dy):
        x,y,w,h,r,a=b
        if w<W-.1 or h<H-.1:
            x=min(W-w,max(0,x+dx*k));y=min(H-h,max(0,y+dy*k));r=s.get('radius',r/k)*k
        return x,y,w,h,r,a
    if s.get('pack',{}).get('stage') and mode in ('cover','floating'):
        import visual
        screen=visual.stage(s['pack'],W,H,aspect)
    return place(host,s.get('oral_dx',0),s.get('oral_dy',0)),place(screen,0,s.get('stage_dy',0))
def cam(c,t,d):
    s=c['motion'];pts=s.get('points',[])
    z=s.get('scale',c['zoom'] if c['zoom']>1 else (1.78 if c['layout']=='focus' or pts else 1))
    side=float(c.get('corner','bl').endswith('r'))
    x,y=c['x'],c['y']
    path=s.get('_window_path')
    if path:
        at,x=path[0]
        for next_at,next_x in path[1:]:
            if t<next_at:
                x+=(next_x-x)*spring((t-at)/max(.001,next_at-at),'smooth')
                break
            at,x=next_at,next_x
    if s.get('_receipt') and t+1e-6>=s['_receipt'][0]:
        x,y=s['_receipt'][1:]
    base=(x,y,1.,side)
    delay=max(s.get('delay',0),min(s.get('stage_delay',0),d*.72))
    if t<delay:return base
    push=s.get('push',.4 if pts else .65);release=s.get('release',.56)
    pull=s.get('pullback',True);hold=s.get('hold',1.2)
    if pts:
        # Resolve settled events first, then pan. Raw observations remain available to the monitor.
        lead=s.get('lead',.26 if s.get('origin') in ('vision','events') else 0)
        locks=[p for p in pts if p.get('click')]
        if s.get('origin')=='vision' and locks:pts=locks
        at=delay;current=goal=base
        def value(now):
            x0,y0,z0,q=mix(current,goal,ease(s,(now-at)/push))
            if pull:z0=1+(z0-1)*(1-spring((now-at-push-hold)/release,'smooth'))
            return x0,y0,z0,q
        for e in pts:
            begin=max(delay,e['t']-lead)
            if begin>t:break
            if s.get('dodge',True) and ((e['y']>.42) if c.get('corner','bl')[0]=='b' else (e['y']<.58)):
                if e['x']<.37:side=1.
                if e['x']>.63:side=0.
            current=value(begin)
            goal=(e['x'],e['y'],e.get('zoom',z),side);at=begin
        x,y,z,side=value(t)
    else:
        span=min(push,max(.04,(d-delay)*.42))
        z=1+(z-1)*ease(s,(t-delay)/span)
        if pull and 'hold' in s:z=1+(z-1)*(1-spring((t-delay-span-hold)/release,'smooth'))
    if pull:z=1+(z-1)*spring((d-t)/min(release,max(.04,(d-delay)*.32)),'smooth')
    return sat(x),sat(y),max(1,min(3,z)),sat(side)
def pose(c,t,d,W,H,aspect):
    s=c['motion'];x,y,z,side=cam(c,t,d)
    host,screen=layout(c,W,H,aspect,side)
    solo=c['layout'] not in OVER
    hx=s.get('host_x',x if solo else .5)
    hy=s.get('host_y',y if solo and y!=.5 else .35)
    return host+(s.get('host_zoom',1)*(z if solo else 1),hx,hy),screen+((1.,.5,.5) if solo else (z,x,y))
def strip(c,t,d,W,H,aspect):
    s=c['motion'];k=min(W,H)/1080;mode=c['layout']
    show=float(bool(s.get('columns') or c.get('caption') or c.get('title') and mode not in ('cards','kinetic')) and mode!='clean' and s.get('strip',True))
    if H/W>1.55 and not s.get('columns'):
        # One visual baseline, independent of the background, PiP corner and shot boundary.
        return (max(0,min(.1*W,.05*W+s.get('strip_dx',0)*k)),(spoken.baseline(c,W,H)-spoken.HEIGHT/2)*H,.90*W,spoken.HEIGHT*H,0,show)
    if H/W>1.55 and 1.68<aspect<1.88:
        box=dict(solo=(54,1502,972,192,8),clean=(54,1460,972,192,8),split=(48,1322,984,188,8),focus=(36,1188,1008,188,8)).get(mode,(48,1480,984,184,8))
        if mode=='pip':box=(36,1188,1008,188,8)
        if mode=='pip' and c.get('corner','bl')[0]=='b':
            q=cam(c,t,d)[3]
            w=214*s.get('pip_scale',1)
            box=(36+(w+18)*(1-q),1188,990-w,188,8)
        x,y,w,h,r=[n*k for n in box]
    else:
        h=min(H*.137,k*182);w=min(W*.86,k*1140)
        x=(W-w)*.5;y=H*(.832 if mode=='solo' and not s.get('columns') else .897)-h*.5;r=8*k
    return max(0,min(W-w,x+k*s.get('strip_dx',0))),max(0,min(H-h,y+k*s.get('strip_dy',0))),w,h,r,show
def phase_time(c,t,d):
    clock=c.get('_phase')
    if not clock:return c,t,d
    spec={**c['motion'],**clock['config'],'points':clock['points']}
    return dict(c,motion=spec),t+clock['offset']/30,max(1,clock['frames']-1)/30
def blend(c,prev,t,d,W,H,aspect,fn):
    c,t,d=phase_time(c,t,d)
    s=c['motion'];delay=min(s.get('stage_delay',0),d*.72)
    dur=s.get('transition',.58)
    start=0
    if delay:
        intro=dict(c,layout='solo',zoom=1,motion={**s,'points':[],'scale':1,'stage_delay':0})
        if t<delay:c=intro;d=delay
        else:prev=intro;start=delay
    dest=fn(c,t,d,W,H,aspect)
    span=min((d-start)*.82,dur)
    if not prev or not span or t>=start+span:return dest
    length=prev['end']-prev['start']
    prev,pt,pd=phase_time(prev,length,length)
    source=fn(prev,pt,pd,W,H,prev.get('_aspect',aspect))
    u=ease(s,(t-start)/span)
    if fn is strip:return mix(source,dest,sat(u))
    return tuple(mix(a,b,u) for a,b in zip(source,dest))
def transition(c,prev,t,d,W,H,aspect):
    window=c.get('screen_window')
    if window:
        if not window[0]<=round(t*30)<window[1]:
            intro=dict(c,layout='solo',zoom=1,motion=dict(enabled=True,scale=1,transition=0))
            return pose(intro,t,d,W,H,aspect)
        return pose(c,t,d,W,H,aspect)
    value=handoff.geometry(c,prev,t,d,W,H,aspect)
    if value:return value
    if c.get('_enter') or c.get('_return'):return pose(c,t,d,W,H,aspect)
    return blend(c,prev,t,d,W,H,aspect,pose)
@contextlib.contextmanager
def pipe(argv,write=False,cwd=None):
    with tempfile.TemporaryFile() as err:
        proc=subprocess.Popen([str(v) for v in [shutil.which('ffmpeg') or 'ffmpeg','-v','error','-nostdin','-y',*argv]],
            stdin=subprocess.PIPE if write else subprocess.DEVNULL,stdout=subprocess.DEVNULL if write else subprocess.PIPE,
            cwd=cwd,stderr=err,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        p=proc.stdin if write else proc.stdout
        try:
            yield p
            p.close()
            if write and proc.wait(120):err.seek(0);raise ValueError(err.read().decode('utf8','replace')[-700:])
        except BrokenPipeError:
            err.seek(0);raise ValueError(err.read().decode('utf8','replace')[-700:] or '媒体进程意外终止')
        finally:
            if proc.poll() is None:proc.kill()
            proc.wait();p.close()
def reader(st,m,t,limit,loop=False,runs=None,intro=0,frame_limit=None):
    from live_media import RESTRICT,verified,media_color as colors
    f=min(1.,limit/max(m['w'],m['h']))
    w,h=[max(2,2*round(m[k]*f/2)) for k in ['w','h']]
    select=''
    if runs:
        base=runs[0][0]
        expr='+'.join(f'between(n,{a-base},{b-base-1})' for a,b in runs)
        select=f"trim=end_frame={runs[-1][1]-base},select='{expr}',setpts=N/(30*TB),"
    if intro:select+=f'tpad=start_mode=clone:start={intro},'
    raw=st.enter_context(pipe([*RESTRICT,'-threads',2,*(('-stream_loop','-1') if loop else ()),
        '-ss',round(t,6),'-i',verified(m),'-map','0:'+colors.stream_id(m),'-an','-vf',
        f'{colors.CFR},{select}{colors.video_chain(m)},scale={w}:{h}:flags=bicubic:in_range=limited:in_color_matrix=bt709:out_range=full,tpad=stop_mode=clone:stop=-1',
        *(['-frames:v',frame_limit] if frame_limit else []),'-threads',1,'-pix_fmt','rgb24','-f','rawvideo','pipe:1'],cwd=m.get('_grade_cwd')))
    import accelerate
    if not accelerate.enabled():
        return raw,w,h
    import queue,threading
    nbytes=w*h*3
    q=queue.Queue(maxsize=2)
    stop_ev=threading.Event()
    def push(chunk):
        while not stop_ev.is_set():
            try:q.put(chunk,timeout=.05);return
            except queue.Full:pass
    def _pump():
        try:
            while not stop_ev.is_set():
                chunk=raw.read(nbytes)
                if not chunk:break
                push(chunk)
        finally:push(b'')
    th=threading.Thread(target=_pump,daemon=True)
    th.start()
    def _close_pump():
        stop_ev.set()
        try:
            while not q.empty():q.get_nowait()
        except Exception:pass
        th.join(timeout=1.0)
    st.callback(_close_pump)
    return q,w,h
def read(src):
    p,w,h=src;need=w*h*3
    data=p.get() if hasattr(p,'get') else p.read(need)
    if len(data)!=need:raise ValueError('媒体帧不足，请核对起止时间')
    return data
def params(*values):return (ct.c_double*len(values))(*values)
def palette(c):
    s=c['motion'];theme=s.get('theme','pearl_light')
    if s.get('pack',{}).get('stage'):
        import visual
        pal=visual.brand(s['pack'])
        return sum((pal[i] for i in (0,1,2,5,5,3,4)),())+(int(s['pack'].get('template')=='paper'),s.get('ambient',.20),s.get('blur',48),s.get('shadow',.52),s.get('glass',.78))
    return tuple(n for color in (*THEMES[theme][:-1],s.get('accent','#'+THEMES[theme][-1])[1:]) for n in bytes.fromhex(color))+(int(theme in ('pearl_light','swiss_paper')),s.get('ambient',.20),s.get('blur',48),s.get('shadow',.52),s.get('glass',.78))

def stream(pool,c,prev,frames,W,H,args,td,dual=False,layers=None):
    from live_media import cues,wrap
    d=max(.001,(frames-1)/30);k=min(W,H)/1080
    from grading import view
    m=view(pool[c['source']],c,'main',td);s=c['motion'];mode=c['layout']
    c=dict(c,_host_aspect=m['w']/max(1,m['h']))
    if prev:
        prior=view(pool[prev['source']],prev,'main',td);last=view(pool.get(prev['overlay']),prev,'overlay',td)
        prev=dict(prev,fit=prev.get('fit','auto'),_host_aspect=prior['w']/max(1,prior['h']),
            _aspect=last['w']/last['h'] if last else 16/9)
    edge=c.get('_early') or c.get('_return')
    ref=c['overlay'] or (edge or {}).get('screen') or (prev or {}).get('overlay')
    owner=c if c['overlay'] else c.get('_early',{}).get('target') or prev
    o=view(pool[ref],owner,'overlay',td) if ref else None
    aspect=o['w']/o['h'] if o else 16/9
    engine=native();buf=ct.create_string_buffer(W*H*3)
    _,font_fallback=render_fonts()
    palette1=palette(c);palette0=palette(prev) if prev else palette1
    caption=list(cues(c,frames))
    def depth(box,strength=1):
        engine.depth(buf,W,H,params(*box[:6],shadow*strength,light))
    def glass(box):
        if box[5]<=.001:return
        depth(box,.66)
        engine.frost(buf,W,H,params(*box[:6],*colors[9:15],alpha,light,blur*.58))
    @lru_cache(512)
    def raster(txt,w,h,px,weight,flags):
        mask=ct.create_string_buffer(w*h)
        if not engine.glyph(mask,w,h,txt,px,weight,flags):raise ValueError('无法绘制文字')
        return mask
    def label(txt,x,y,w,h,px,color,op=1,left=False,weight=700,subtitle=False,role=0):
        if not txt or op<=.001:return
        w=max(4,round(w));h=max(4,round(h))
        if role in (1,2) and ('sans','serif','mono')[role] in font_fallback:role=0
        flags=int(bool(left))|((int(role)&3)<<1)
        mask=raster(txt,w,h,max(6,round(px*k)),weight,flags)
        xx=x if left else x-w/2;yy=y-h/2
        if subtitle:
            # Only follow the glyph contour. Boost stroke on bright backgrounds without adding any box or frost.
            hi=s.get('_contrast_boost') or (c.get('attention') or {}).get('contrast',{}).get('bottom_luma',0)>.72
            edge=max(1,round((2.25 if hi else 1.55)*k))
            stroke_op=(.84 if hi else .60)*op
            shadow_op=(.48 if hi else .32)*op
            for dx,dy in ((0,-1),(1,0),(0,1),(-1,0)):
                engine.ink(buf,W,H,mask,w,h,params(xx+dx*edge,yy+dy*edge,stroke_op,10,11,15))
            engine.ink(buf,W,H,mask,w,h,params(xx,yy+max(1,round(edge*1.75)),shadow_op,0,0,0))
        engine.ink(buf,W,H,mask,w,h,params(xx,yy,op,*color))
    def editorial(box,txt,title,op,style):
        x,y,w,h,r,a=box
        if a<.001:return
        if style.get('columns'):
            if 'glass' in style:glass(box)
            else:
                depth(box,.45)
                engine.shape(buf,W,H,params(x+w*.5,y+h*.5,w,h,min(r,8*k),.86*sat(a)*op,0,16,22,32,0))
            cols=style['columns'];step=.9*w/len(cols)
            col_ink=ink if 'glass' in style else (246,248,252)
            if title:label(title,x+w*.058,y+.204*h,w*.885,.31*h,31,col_ink,op,True)
            for j,col in enumerate(cols):
                xx=x+w*.057+j*step
                label(col['main'],xx,y+h*(.53 if title else .36),step*.90,h*.334,38,accent if not j else col_ink,op,True)
                label(col.get('sub',''),xx,y+h*(.797 if title else .698),step*.90,h*.267,26,col_ink,op*.78,True,400)
            return
        # A spoken subtitle never inherits the lower-third panel or eyebrow.
        if txt or title:
            label(txt or title,x+w*.5,y+h*.5,w*.98,h*.98,56,(255,255,255),op*sat(a),subtitle=True)
    fx=None
    if 'pack' in s:
        import visual
        fx=visual.Draw(c,W,H,buf,engine,label,d)
    with contextlib.ExitStack() as st:
        host=reader(st,m,c['start'],max(W,H),frame_limit=frames) if m['w'] else None
        rec=None
        if o:
            from continuity import advance
            ts=edge['source_time'] if edge else c['overlay_start'] if c['overlay'] else advance(prev,prev['end']-prev['start']+c.get('_phase',{}).get('offset',0)/30,pool)
            runs=s.get('_screen_runs') if c['overlay'] and not edge else None
            if not edge and not c['overlay'] and prev.get('motion',{}).get('_screen_runs'):
                ts=(prev['motion']['_screen_runs'][-1][1]-1)/30
                runs=[[round(ts*30),round(ts*30)+1]]
            rec=reader(st,o,ts,min(2560,max(W,H)*1.65),False if edge else (c if c['overlay'] else prev).get('loop',False),runs,(c['screen_window'][0] if c.get('screen_window') else s.get('_screen_intro',0)) if c['overlay'] and not edge else 0,frame_limit=1 if edge else frames)
        old_rec=None
        if prev and prev['overlay'] and c['overlay'] and prev['overlay']!=c['overlay']:
            prior_runs=prev.get('motion',{}).get('_screen_runs')
            if prior_runs:
                end=prior_runs[-1][1]
                old_rec=reader(st,last,(end-1)/30,min(2560,max(W,H)*1.65),runs=[[end-1,end]])
            else:old_rec=reader(st,last,advance(prev,prev['end']-prev['start']+c.get('_phase',{}).get('offset',0)/30,pool),min(2560,max(W,H)*1.65),prev.get('loop',False))
        boundary=c.get('_enter') or c.get('_return')
        prior_frame=None
        if boundary and boundary['cut'] and (c['layout']=='pip' or prev['layout']=='pip' or c['layout']=='focus' or prev['layout']=='focus'):
            ts=max(prev['start'],prev['end']-1/30)
            prior_host=reader(st,prior,ts,max(W,H),frame_limit=1)
            prior_frame=read(prior_host)
        out=st.enter_context(pipe(args,True,td))
        if layers is not None:layers.open(st,td)
        # One composite, two identical encoder settings. A title equal to the
        # caption can reappear when stripping text, so use the regular bake then.
        if c['caption'] and c['caption'] in (s.get('headline'),c['title']):dual=False
        clean=st.enter_context(pipe(args[:-1]+['clean.mov'],True,td)) if dual else None
        def layer(src,data,box,clicks=(),face=False):
            if box[5]<=.001:return
            target=.5
            if face:target=.42+(box[8]-.42)*sat((box[3]/H-.76)/.24)
            depth(box)
            p=params(*box,.5,target,len(clicks),*(a for hit in clicks for a in hit))
            engine.panel(buf,W,H,data,src[1],src[2],p)
        def backdrop(src,pixels,box,opacity=1):
            engine.backdrop(buf,W,H,pixels,*src[1:],params(blur,ambient,opacity,*box[6:9]))
        hits=[e for e in s.get('points',[]) if e.get('click') and s.get('feedback',True)]
        held=None
        # Skip work only where the rectangular screen panel overwrites every pixel.
        def covers(box):
            return (box[5]>=1 and box[4]<=0 and box[0]<=0 and box[1]<=0
                    and box[0]+box[2]>=W and box[1]+box[3]>=H)
        host_frames=frames
        if host and o and not edge and c['overlay'] and not prior_frame and mode in ('cover','product'):
            while host_frames:
                ha,hb=transition(c,prev,(host_frames-1)/30,d,W,H,aspect)
                if ha[5]>.001 or not covers(hb):break
                host_frames-=1
        for i in range(frames):
            # Normally a full-frame presenter obscures every previous pixel.
            # A separated underlay must never retain a previous frame instead.
            if layers is not None:ct.memset(buf,22,W*H*3)
            t=i/30
            a,b=transition(c,prev,t,d,W,H,aspect)
            anchor,clock,full=phase_time(c,t,d)
            span=min(full*.82,anchor['motion'].get('transition',.58))
            u=spring(clock/span,'smooth') if prev and span else 1
            colors=mix(palette0,palette1,u)
            light,ambient,blur,shadow,alpha=colors[21:]
            ink=colors[15:18];accent=colors[18:21]
            raw=read(host) if host and i<host_frames else None
            if edge and b[5]>.001:
                if held is None:held=read(rec)
                data=held
            else:data=read(rec) if o and (c['overlay'] or b[5]>.001) else None
            previous_data=read(old_rec) if old_rec and u<1 else None
            if not (data and previous_data is None and covers(b)) and not (host and a[5]>=1 and a[0]<=0 and a[1]<=0 and a[2]>=W and a[3]>=H and a[4]<=0):
                # Crossfade the same sources as the visible panels, never the theme.
                strength=sat(b[5]) if raw else 1.
                if raw and (strength<1 or not data):backdrop(host,raw,a)
                if data:
                    if previous_data:
                        backdrop(old_rec,previous_data,b,strength)
                        backdrop(rec,data,b,u*strength)
                    else:backdrop(rec,data,b,strength)
                elif not raw:ct.memset(buf,22,W*H*3)
            if data:
                if previous_data:
                    layer(old_rec,previous_data,b)
                    b=(*b[:5],b[5]*u,*b[6:])
                layer(rec,data,b,[(e['x'],e['y'],(t-e['t'])/.43) for e in hits if 0<=t-e['t']<.43])
            if fx:fx.spotlight(t,b,rec,'overlay')
            if layers is not None:
                # Only enabled for simple motion without canvas decorations.
                # The independent presenter has its own alpha channel.
                out.write(buf)
                layers.presenter(i,host,raw,a,b,shadow,light)
                continue
            if raw:
                if prior_frame is not None and i<4:
                    # A cut in the voice should not blink the inset out and back in.
                    layer(prior_host,prior_frame,a,face=True)
                    amount=handoff.smooth((i+1)/5)
                    engine.panel(buf,W,H,raw,*host[1:],params(*a[:5],amount*a[5],*a[6:],.5,.42+(a[8]-.42)*sat((a[3]/H-.76)/.24),0))
                else:layer(host,raw,a,face=True)
            entrance=spring(clock/min(.42,full*.43),'smooth')
            op=spring(clock/min(.25,full*.22),'smooth') if prev else 1.
            heading=s.get('headline') or (c['title'] if mode not in ('cards','kinetic','clean') and not s.get('columns') else '')
            if not fx and heading and heading!=c['caption'] and H/W>1.55 and mode in ('pip','focus','floating','cover') and b[1]>H*.215:
                # Reserve the top of the stage for a short editorial headline.
                left=W*.055;right=W*.944
                if a[1]<b[1] and a[5]>.1:
                    if a[0]+a[2]*.5<W*.5:left=max(left,a[0]+a[2]+W*.04)
                    else:right=min(right,a[0]-W*.04)
                yy=b[1]-H*(.076-.02*(1-entrance))
                if right-left>W*.36 and yy>H*.075:
                    label(heading,(left+right)/2,yy,right-left,H*.085,66,(255,255,255),op*sat(u),subtitle=True)
            elif not fx and heading and heading!=c['caption'] and mode!='clean':
                label(heading,.5*W,.117*H,.86*W,.105*H,64,(255,255,255),op*sat(u),subtitle=True)
            if mode in ('dual','compare'):
                for box,txt in zip((a,b),c.get('labels',['A','B'])):
                    x,y,w,h=box[:4];ww=min(w*.88,max(k*96,(len(txt)+1.8)*k*32))
                    yy=max(42*k,y-50*k)
                    g=op*sat(u*1.4)
                    label(txt,x+w*.5,yy,ww*.83,k*60,33,(255,255,255),g,subtitle=True)
            if mode=='cards':
                label(c['title'] or '要点回顾',.097*W,.145*H,.81*W,.114*H,68,(255,255,255),op,True,subtitle=True)
                for j,item in enumerate(c['items']):
                    e=spring((clock-(j+1)*min(.16,full*.13))/min(.42,full*.32),'smooth')
                    mid=(.315+.18*j+.032*(1-e))*H
                    cw,ch=W*.836,H*.146
                    engine.shape(buf,W,H,params(W*.5,mid,cw,ch,k*8,.84*e,0,16,23,34,0))
                    engine.shape(buf,W,H,params(W*.082+k*3,mid,k*6,ch,k*3,e,0,*accent,0))
                    label('0'+str(j+1),.161*W,mid,.1*W,.11*H,47,accent,e)
                    label('\n'.join(wrap(item,14)),.237*W,mid,.632*W,.124*H,48,(246,248,252),e,True)
            if mode=='kinetic':
                yy=H*(.573+.018*(1-entrance))
                label('\n'.join(wrap(c['title'],10)),.5*W,yy,.826*W,.18*H,88*(.96+.04*entrance),(255,228,146) if c['style']=='accent' else (255,255,255),entrance,subtitle=True)
            ip=s.get('_accent')
            if ip and not c.get('overlay') and ip['start']<=i<ip['end']:
                age=i-ip['start'];length=ip['end']-ip['start'];stride=208*208*3
                icon=reaction_clip(ip['action'],length)[age*stride:(age+1)*stride]
                side=W*.186
                alpha=sat(min(age+1,length-age)/5)
                engine.panel(buf,W,H,icon,208,208,params(.052*W,.57*H,side,side,side/2,alpha,1.,.5,.5,.5,.5,0))
            if fx:
                fx.finish(t,b,rec,hide_spoken=c.get('_draft_clean',False))
                out.write(buf)
                continue
            if clean:clean.write(buf)
            box=blend(c,prev,t,d,W,H,aspect,strip)
            text='' if c.get('_draft_clean') else next((line for start,end,line in caption if start<=i<end),'')
            title=c['title'] if s.get('columns') else ''
            if not s.get('columns') and (not prev or not prev['motion'].get('columns')):
                editorial(strip(c,t,d,W,H,aspect),text,title,1,s)
            elif prev and u<.38:
                old=prev.get('caption','');head=prev.get('title','') if prev['motion'].get('columns') else ''
                old=old[spoken.breaks(old)[-1][0]:] if old else ''
                editorial(box,old,head,sat(1-u/.38),prev['motion'])
            else:editorial(box,text,title,sat((u-.38)/.5),s)
            out.write(buf)
def detect(m,at,duration,cache,loop=False):
    """12 Hz luminance tracking. A stopped arrow plus a local UI change is an estimate."""
    from live_media import RESTRICT,verified,digest
    import media_color
    path=media_color.preview_file(m,cache.parent)
    if not m['w']:raise ValueError('需要可见的录屏视频')
    num(duration,.08,120)
    token=digest(['cursor34.2',loop,m.get('media_key'),m['path'],m['mtime'],m['size'],at,duration])
    cache.mkdir(exist_ok=True);fn=cache/('track-'+token+'.json')
    if fn.is_file():return json.loads(fn.read_text('utf8'))
    factor=min(1,1600/max(m['w'],m['h']))
    w,h=[max(2,2*round(m[k]*factor/2)) for k in ['w','h']]
    samples=[];last=None;engine=native()
    with pipe([*RESTRICT,'-threads',2,*(['-stream_loop','-1'] if loop else []),'-ss',at,'-t',duration,'-i',path,'-an','-vf',f'fps=12,scale={w}:{h}','-threads',1,'-pix_fmt','gray','-f','rawvideo','pipe:1']) as stream:
        while len(samples)<math.ceil(duration*12):
            raw=stream.read(w*h)
            if len(raw)<w*h:break
            r=(ct.c_double*7)();engine.locate(raw,last or raw,w,h,r)
            x,y,sc,s,ax,ay,mass=r
            changed=0
            if last and sc>=109:
                for j in range(max(0,int(y-44)),min(h,int(y+44)),3):
                    for i in range(max(0,int(x-66)),min(w,int(x+66)),3):
                        if -4<=i-x<=s+6 and -4<=j-y<=s+10:continue
                        if abs(raw[j*w+i]-last[j*w+i])>12:changed+=1
            samples.append((x/w,y/h,sc,changed,ax/w,ay/h,mass))
            last=raw
    if not samples:raise ValueError('无法读取录屏')
    pts=[];events=[];regions=[];start=0
    def delta(a,b):return math.hypot(a[0]-b[0],a[1]-b[1])
    for j,p in enumerate(samples):
        x,y,sc,ch,ax,ay,mass=p;t=round(j/12,4)
        if .001<mass<.18 and j%5==0:regions.append(dict(t=t,x=round(ax,4),y=round(ay,4)))
        if sc<138 or not any(q[2]>=138 and delta(p,q)<.17 for i,q in enumerate(samples[max(0,j-1):j+2],max(0,j-1)) if i!=j):continue
        if j and delta(p,samples[j-1])>.012:start=j
        # Require a real approach and settling before/after the change. Ignore global scene cuts.
        local=(ch>=30 and mass<.20 and j and delta(p,samples[j-1])<.018 and j+1<len(samples) and delta(p,samples[j+1])<.008)
        near=any(delta(p,q)>.025 and q[2]>=138 for q in samples[max(0,j-14):j])
        click=bool(local and near and j-start<10 and (not events or t-events[-1]['t']>.50))
        ev=dict(t=t,x=round(x,5),y=round(y,5))
        if click:
            ev['click']=True;events.append(dict(**ev,confidence='estimated'))
        if click or not pts or delta(p,(pts[-1]['x'],pts[-1]['y']))>.012 and t-pts[-1]['t']>=.08 or t-pts[-1]['t']>=.6:
            pts.append(ev)
    # Do not invent camera moves for an unchanging cursor.
    # Reject static UI glyphs and isolated scene cuts. Require a sustained approach.
    def approach(j):
        for i in range(max(0,j-19),j-2):
            a,b,c,d=samples[i:i+4]
            if min(a[2],b[2],c[2],d[2])<138:continue
            path=delta(a,b)+delta(b,c)+delta(c,d)
            if .021<path<.34 and delta(a,d)>.80*path and sum(delta(u,v)>.003 for u,v in ((a,b),(b,c),(c,d)))>=2:return True
        return False
    moving=any(approach(j) for j in range(3,len(samples),3))
    events=[q for q in events if approach(round(q['t']*12))]
    times={q['t'] for q in events}
    for q in pts:
        if q['t'] not in times:q.pop('click',None)
    def reduce(items):
        if len(items)<=490:return items
        keys=[e for e in items if e.get('click')]
        step=math.ceil(len(items)/max(1,490-len(keys)))
        return [e for i,e in enumerate(items) if e.get('click') or i%step==0][:500]
    result=dict(method='arrow' if moving else 'activity' if regions else 'none',
                points=reduce(pts) if moving else [],clicks=events if moving else [],
                regions=regions,frames=len(samples),matched=sum(q[2]>=138 for q in samples))
    with tempfile.NamedTemporaryFile(mode='w',dir=cache,delete=False) as f:
        json.dump(result,f);tmp=Path(f.name)
    os.replace(tmp,fn)
    return result

def resolve(seq,pool,cache):
    for c in seq:
        s=c.get('motion')
        if not s or not s.get('auto') or 'points' in s:continue
        info=detect(pool[c['overlay']],c['overlay_start'],c['end']-c['start'],cache,c.get('loop',False))
        s['points']=info['points'] or (info['regions'] if s.get('activity') else [])
        s['origin']='vision' if info['points'] else 'activity' if s['points'] else 'none'
    import continuity
    return continuity.bind(seq)
def adjacent(seq,i):
    i-=seq[i].get('_phase',{}).get('head',0)
    if i and (seq[i].get('screen_window') or seq[i-1].get('screen_window')):return None
    if i and seq[i].get('motion') and seq[i-1].get('motion') and seq[i]['motion'].get('transition',.58)>0:
        return {k:v for k,v in seq[i-1].items() if k in ('layout','source','fit','start','end','overlay','overlay_start','corner','motion','attention','grade','x','y','zoom','caption','title','loop','_phase','_frames')}
def split(c,right,t):
    s=c.get('motion')
    if not s:return
    right['motion']=dict(s,transition=0)
    if 'pack' in s:
        import visual
        visual.trim(right['motion'],t,c['end']-c['start'])
        visual.trim(s,0,t)
    for name in ('stage_delay','delay'):
        if name in s:right['motion'][name]=max(0,s[name]-t)
    if 'points' in s:
        right['motion']['points']=[dict(q,t=round(q['t']-t,6)) for q in s['points'] if q['t']>=t]
        s['points']=[q for q in s['points'] if q['t']<t]

def demo(project,theme='pearl_light'):
    info=detect(project.pool['A02'],0,9,project.folder/'cache')
    plan=[]
    for mode,length,at,title in [('solo',1.4,0,'一镜掌握导出'),('split',1.4,0,''),('pip',2.2,1.4,''),
        ('focus',2.9,3.6,''),('pip',1.5,6.5,''),('solo',1.6,0,'')]:
        track=dict(enabled=True,transition=.64,theme=theme,damping=.84,push=.48,release=.62,
                   kicker=['zhenxuv   /   QUICK GUIDE','01    /    EXPORT','02    /    CAPTIONS','03    /    FORMAT','04    /    SAVED','zhenxuv   /   DONE'][len(plan)])
        if mode=='solo':track.update(host_zoom=1.025,scale=1.035,pullback=False)
        if mode=='pip':track.update(headline='带上字幕' if at<3 else '导出完成',lead=.41)
        if mode=='focus':track.update(headline='确认格式',lead=.46)
        start=round(sum(q['end']-q['start'] for q in plan),4)
        clip=dict(source='A01',start=start,end=round(start+length,4),layout=mode,motion=track,title=title)
        if mode!='solo':
            clip.update(overlay='A02',overlay_start=at,corner='bl')
            pts=[dict(q,t=round(q['t']-at,5)) for q in info['points'] if at<=q['t']<at+length]
            track.update(points=pts,origin='vision',scale=dict(split=1,pip=1.52,focus=1.78)[mode] if at<6.5 else 1)
        if mode=='split':clip.update(caption='打开导出面板')
        if mode=='pip' and at<3:clip.update(caption='先把字幕一起带上')
        if mode=='pip' and at>6:clip.update(caption='视频已保存')
        if mode=='focus':clip.update(caption='确认格式，导出视频')
        if mode=='solo' and plan:clip.update(caption='完成，回到工作台')
        plan.append(clip)
    return plan

@lru_cache(700)
def _profile(blob):
    c,prev,W,H,asp=json.loads(blob)
    d=max(1,round((c['end']-c['start'])*30)-1)/30
    samples=min(90,max(4,round(d*20)))
    line=[]
    for i in range(samples+1):
        t=d*i/samples
        a,b=transition(c,prev,t,d,W,H,asp)
        line.append([round(max(a[6],b[6]),3),round(a[2]/W,3)])
    return line
def charts(seq,ratio='9:16',pool=None):
    from composition import RATIOS
    def data(c):
        if not c:return None
        host=(pool or {}).get(c['source'])
        rec=(pool or {}).get(c['overlay'])
        return dict(c,_host_aspect=host['w']/max(1,host['h']) if host else 9/16,_aspect=rec['w']/rec['h'] if rec else 16/9)
    rows=[]
    if pool:seq=handoff.prepare(seq,pool,ratio)
    for i,c in enumerate(seq):
        current=data(c)
        if c.get('_early') or c.get('_return'):
            o=pool[(c.get('_early') or c['_return'])['screen']]
            current['_aspect']=o['w']/o['h']
        rows.append(_profile(json.dumps([current,data(adjacent(seq,i)),*RATIOS[ratio],current['_aspect']],sort_keys=True)) if c.get('motion') else [])
    return rows
