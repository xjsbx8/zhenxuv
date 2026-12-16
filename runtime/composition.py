"""Resolution-independent shot layout and FFmpeg filter graph compiler."""
import math,unicodedata
RATIOS={'9:16':(1080,1920),'16:9':(1920,1080),'1:1':(1080,1080),'3:4':(1080,1440)}
LAYOUTS=dict(solo='全屏人物',clean='纯净人物',split='上下分屏',pip='录屏＋人物小窗',focus='录屏局部推镜',
             floating='录屏虚化底＋悬浮录屏',cover='全屏录屏',compare='左右对比',dual='双窗口悬浮',
             kinetic='人物＋动态大字',product='产品特写＋画外音',cards='三段式信息卡片')
OVER=('split','pip','focus','floating','cover','compare','dual','product')
CORNERS=('bl','br','tl','tr')
GUIDE="""Layouts without overlay: solo full presenter; clean unadorned footage (no burned text, optional sidecar captions); kinetic animated headline requires title; cards three numbered panels requires items (exactly three 1-24 char strings), optional title. Layouts requiring overlay and at: split top/bottom; pip full recording + presenter (corner bl/br/tl/tr); focus zoom in, hold and return around source x,y; floating same-frame blurred recording behind recording; cover full recording; compare left/right and dual floating windows (both accept labels, exactly two short strings); product product close-up over primary narration. Audio-only main: use cover, product, focus or cards. fit=blur keeps borders visible at zoom=1. For focus use normalized source coordinates, zoom 1.1-3. For product put product video in overlay. Supply original audio on source. Never invent an asset."""
def size(ratio,short):
    w,h=RATIOS[ratio]
    return round(w*short/2160)*2,round(h*short/2160)*2
def even(v):
    return int(round(v/2))*2
def geometry(mode,W,H,corner='bl'):
    full=(0,0,W,H)
    def box(x,y,w,h):return (even(x*W),even(y*H),even(w*W),even(h*H))
    if mode in ('solo','clean','kinetic','cards'):return full,None
    if mode in ('cover','focus','product'):return None,full
    if mode=='split':
        k=even(.49*H);gap=max(2,even(min(W,H)*.006))
        return (0,0,W,k),(0,k+gap,W,H-k-gap)
    if mode=='compare':
        k=even(.497*W)
        return (0,0,k,H),(W-k,0,k,H)
    if mode=='pip':
        w=even(min(W*.26,H*.257));h=even(w*1.23)
        return (even(.04*W if corner[1]=='l' else .96*W-w),even(.055*H if corner[0]=='t' else .78*H-h),w,h),full
    if mode=='floating':
        w=even(min(.91*W,1.12*H));h=even(w*9/16)
        return full,(even((W-w)/2),even((H-h)/2),w,h)
    if mode=='dual':
        if W>H:return box(.037,.21,.45,.46),box(.513,.33,.45,.46)
        return box(.045,.158,.826,.284),box(.129,.546,.826,.284)
    raise ValueError('未知构图')
def extra(c,mode,label):
    out={}
    if mode=='pip':
        out['corner']=c.get('corner','bl')
        if out['corner'] not in CORNERS:raise ValueError('小窗位置错误')
    if mode=='kinetic' and not c.get('title','').strip():raise ValueError('动态大字需要 title')
    for name,count,limit in [('items',3,24),('labels',2,10)]:
        if name=='items' and mode!='cards':continue
        if name=='labels' and (mode not in ('compare','dual') or name not in c):continue
        a=c.get(name)
        if not isinstance(a,list) or len(a)!=count or any(not isinstance(t,str) or not t.strip() for t in a):
            raise ValueError(f'{name} 需要 {count} 个非空文本')
        out[name]=[label(t,limit) for t in a]
    return out
def mask(path,w,h,r):
    r=min(r,w//2,h//2)
    with path.open('wb') as f:
        f.write(f'P5\n{w} {h}\n255\n'.encode())
        for y in range(h):
            dy=max(0,r-min(y+.5,h-y-.5))
            if not dy:f.write(b'\xff'*w);continue
            edge=bytes(round(255*max(0,min(1,r+.5-math.hypot(r-j-.5,dy)))) for j in range(r))
            f.write(edge+b'\xff'*(w-2*r)+edge[::-1])

def compose(c,m,o,W,H,frames,args,td,font,wrap,cues,isolated=None):
    import media_color as colors
    mode=c['layout'];unit=min(W,H)/1080
    parts=[f'color=c=0x10151e:s={W}x{H}:r=30:d={frames/30+.12}[base]']
    # The editable exporter consumes just the rendered panel, at its own
    # resolution. No source handles, screen audio or captions reach this graph.
    if isolated is not None:
        if c.get('motion') or mode not in ('solo','clean','split','pip','cover','focus','product'):
            raise ValueError('此构图不能直接拆分画面')
        parts=[]
    prev='base';extra_input=2 if o else 1
    def apply(expr):
        nonlocal prev
        tag='step'+str(len(parts));parts.append(f'[{prev}]{expr}[{tag}]');prev=tag
    def rect(x,y,w,h,color,gate=''):
        apply(f'drawbox=x={round(x)}:y={round(y)}:w={round(w)}:h={round(h)}:color={color}:t=fill'+gate)
    def text(t,x,y,px,limit,color='white',start=0,end=None,anim=False,left=False,boxed=False,maxh=.14,bold=False):
        if not t:return
        lines=t.split('\n')
        length=max(sum(1 if unicodedata.east_asian_width(k) in ('F','W') else .66 for k in line) for line in lines)
        px=max(7,math.floor(min(px*unit,W*limit/max(1,length),H*maxh/(len(lines)*1.24))))
        name=f't{len(parts)}.txt';(td/name).write_text(t,encoding='utf8')
        prefix="fontfile='"+font+"':" if font else ''
        xx=f'{round(x*W)}'+('' if left else '-tw/2')
        yy=f'{round(y*H)}-th/2'
        if anim:
            span=max(1,min(round(.34*30),round(frames*.32)))
            u=f'min(1,max(0,(n-{start}+1)/{span}))'
            yy+=f'+{round(.046*H)}*pow(1-{u},3)'
            if bold:
                pulse=f'(1-0.08*pow(1-{u},3))'
                px=f"'{px}*{pulse}'"
        hi_luma=(c.get('attention') or {}).get('contrast',{}).get('bottom_luma',0)>.72
        bw=max(2,round(3*unit)) if hi_luma else max(1,round(2*unit))
        ba='0.84' if hi_luma else '0.60'
        deco=f'box=1:boxcolor=black@0.62:boxborderw={max(1,round(13*unit))}' if boxed else f'borderw={bw}:bordercolor=black@{ba}'
        last=frames-1 if end is None else end-1
        apply(f"drawtext={prefix}textfile={name}:expansion=none:fontcolor={color}:fontsize={px}:line_spacing={round(7*unit)}:x='{xx}':y='{yy}':shadowcolor=black@0.55:shadowx=1:shadowy=2:{deco}:enable='between(n,{start},{last})'")
    boxes=geometry(mode,W,H,c.get('corner','bl'))
    if c.get('motion'):
        return ['[0:v:0]scale=in_range=full:out_range=limited:out_color_matrix=bt709,format=yuv420p,'+colors.STAMP+',setsar=1[base]'],'base'
    recording_bg=mode in ('dual','floating')
    if recording_bg:
        # Convert once, split the same frame before either foreground or background is scaled.
        sw,sh=max(4,even(W/4)),max(4,even(H/4))
        parts[0]=f'[1:{colors.stream_id(o)}]{colors.CFR},{colors.video_chain(o)},tpad=stop_mode=clone:stop_duration={frames/30+.1},split=2[recording][back]'
        parts.append(f'[back]scale={sw}:{sh}:force_original_aspect_ratio=increase,crop={sw}:{sh},gblur=sigma={max(2,12*unit)},eq=contrast=0.74:brightness=-0.13:saturation=0.82,scale={W}:{H},setsar=1[base]')
    for idx in ([1] if mode=='floating' else [1,0] if mode=='pip' else [0,1]):
        if isolated is not None and isolated!=idx:continue
        src=o if idx else m
        if not boxes[idx] or not src or not src['w']:continue
        X,Y,w,h=boxes[idx]
        floating=(mode=='dual' or (mode=='pip' and not idx) or (mode=='floating' and idx))
        base_blur=(mode=='floating' and idx==0) or mode=='cards'
        fit=c['fit']
        if mode=='pip' and idx==0:fit='fill'
        if mode=='product' and fit=='auto':fit='fill'
        ratio=src['w']/src['h']/(w/h)
        pad=fit=='blur' or (fit=='auto' and (abs(math.log(ratio))>.28 or mode in ('focus','compare','dual','split','floating','cover','pip')))
        filt=f'[{idx}:{colors.stream_id(src)}]{colors.CFR},{colors.video_chain(src)},tpad=stop_mode=clone:stop_duration={frames/30+.1},'
        if idx and recording_bg:filt='[recording]'
        sw,sh=max(4,even(w/4)),max(4,even(h/4))
        soft=f'scale={sw}:{sh}:force_original_aspect_ratio=increase,crop={sw}:{sh},gblur=sigma={max(2,12*unit)},eq=contrast=0.74:brightness=-0.13:saturation=0.82,scale={w}:{h},setsar=1'
        z=c['zoom'] if (idx==1 or not o) else 1
        x,y=c['x'],c['y']
        if mode=='focus':z=z if z>1 else 1.75
        if mode=='product':z=z if z>1 else 1.14
        if base_blur:
            filt+=soft;z=1
        elif pad:
            parts.extend([filt+f'split=2[bg{idx}][fg{idx}]',f'[bg{idx}]'+soft+f'[soft{idx}]',
                f'[fg{idx}]scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2,setsar=1[sharp{idx}]'])
            filt=f'[soft{idx}][sharp{idx}]overlay=(W-w)/2:(H-h)/2:shortest=1'
            x=.5+(x-.5)*min(1,ratio);y=.5+(y-.5)*min(1,1/ratio)
        else:
            mot=c.get('motion') or {}
            fx,fy=(x,y) if mode in ('focus','product') else (mot.get('host_x',x if mode=='solo' else .5),mot.get('host_y',y if mode=='solo' else .5)) if idx==0 else (.5,.5)
            filt+=f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}:x='clip(iw*{fx}-ow/2,0,iw-ow)':y='clip(ih*{fy}-oh/2,0,ih-oh)',setsar=1"
            x=min(1,max(0,.5+(x-.5)*max(1,ratio))) if fx==.5 else min(1,max(0,x*ratio-(max(0,min(ratio-1,x*ratio-.5))))) if ratio>1 else x
            y=min(1,max(0,.5+(y-.5)*max(1,1/ratio))) if fy==.5 else min(1,max(0,y/ratio-max(0,min(1/ratio-1,y/ratio-.5)))) if ratio<1 else y
        if z>1:
            phase=c.get('_phase',{})
            end=max(1,phase.get('frames',frames)-1)
            if mode=='focus':
                t=f'min(1,min(on,{end}-on)/{max(1,min(18,end*.30))})'
                ramp=f'(0.5-0.5*cos(PI*{t}))'
            elif mode=='product':ramp=f'(.5-.5*cos(PI*on/{end}))'
            else:ramp=f'(1-pow(1-min(1,on/{min(end,27)}),3))'
            if phase:ramp=ramp.replace('on','(on+'+str(phase['offset'])+')')
            filt+=f",scale=iw*2:ih*2,zoompan=z='1+{z-1}*{ramp}':x='clip(iw*{x}-iw/zoom/2,0,iw-iw/zoom)':y='clip(ih*{y}-ih/zoom/2,0,ih-ih/zoom)':d=1:s={w}x{h}:fps=30"
        if floating:
            file=f'mask{idx}.pgm';mask(td/file,w,h,max(4,round(8*unit)))
            args.extend(['-i',file])
            parts.append(filt+f',format=yuv420p[b{idx}]')
            filt=f'[b{idx}][{extra_input}:v]alphamerge'
            extra_input+=1
            if isolated is not None:
                parts.append(filt+f'[v{idx}]')
                return parts,f'v{idx}'
            for j in (13,7,2):
                q=round(j*unit)
                rect(X-q,Y+q,w+2*q,h+q,'black@0.14')
        parts.append(filt+f'[v{idx}]')
        if isolated is not None:return parts,f'v{idx}'
        out=f'layer{idx}';parts.append(f'[{prev}][v{idx}]overlay={X}:{Y}:eof_action=repeat[{out}]');prev=out
    if isolated is not None:raise ValueError('找不到要拆分的画面素材')
    if mode=='clean':return parts,prev
    if mode in ('compare','dual'):
        for i,(X,Y,w,h) in enumerate(boxes):
            t=c.get('labels',['A','B'])[i]
            text(t,(X+w*.5)/W,.14 if mode=='compare' else (Y-(.025 if c['title'] and not i and W<=H else .045)*H)/H,36,w/W*.86,'white',maxh=.052)
    if mode=='cards':
        rect(0,0,W,H,'0x071321@0.4')
        text(c['title'] or '要点回顾',.095,.155,68,.81,left=True,maxh=.10)
        for i,t in enumerate(c['items']):
            mid=.325+.183*i
            delay=min(10,frames//6)*(i+1)
            gate=f":enable='gte(n,{delay})'"
            rect(.085*W,(mid-.074)*H,.83*W,.148*H,'0x101b29@0.85',gate)
            rect(.085*W,(mid-.074)*H,.006*W,.148*H,'0x82F6D5',gate)
            text(f'0{i+1}',.162,mid,46,.09,'0x82F6D5',start=delay,anim=True,maxh=.08)
            text('\n'.join(wrap(t,14)),.237,mid,48,.64,start=delay,left=True,anim=True,maxh=.108)
    elif mode=='kinetic':
        text('\n'.join(wrap(c['title'],10)),.5,.573,88,.865,'0xFFE68D' if c['style']=='accent' else 'white',anim=True,bold=True,maxh=.195)
    elif c['title']!=c['caption']:
        text('\n'.join(wrap(c['title'],13)),.5,.046 if mode=='dual' and W<=H else .068 if mode in ('compare','dual','floating','pip') else .15,68,.85,maxh=.075 if mode in ('compare','dual','floating','pip') else .15)
    sdy=(c.get('motion') or {}).get('strip_dy',0)*unit/H
    for first,last,t in (() if c.get('_draft_clean') else cues(c,frames)):
        strip=c.get('motion') and mode in ('pip','split','focus') and H/W>1.55 and o and 1.68<o['w']/o['h']<1.88
        yy=((dict(pip=1510,split=1416,focus=1282)[mode]*unit/H) if strip else (.896 if mode!='solo' else .832))+sdy
        yy=min(.93,max(.08,yy))
        if H/W>1.55 or c.get("story_line"):
            import spoken
            yy=spoken.baseline(c,W,H)
        text(t,.5,yy,50 if strip else 56,.80 if strip else .865,'0xFFE482' if c['style']=='accent' else 'white',first,last,anim=bool(strip and H/W<=1.55),maxh=.070 if strip else .112)
    return parts,prev

def exhibit(duration=1.7):
    timeline=[]
    for i,mode in enumerate(LAYOUTS):
        start=.1
        c=dict(source='A01',layout=mode,start=start,end=start+duration)
        if mode in OVER:c.update(overlay='A02',overlay_start=(i%4)*5+.1)
        if mode=='solo':c.update(title='镜头笔记',caption='从画面开始')
        if mode=='clean':c.update(caption='只看这一刻')
        if mode=='focus':c.update(overlay_start=5.2,x=.36,y=.405,zoom=1.5)
        if mode=='pip':c.update(corner='br')
        if mode=='compare':c.update(source='A04',overlay='A04',overlay_start=6.4,labels=['暖调','冷调'])
        if mode=='dual':c.update(labels=['主讲人','导出设置'])
        if mode=='kinetic':c.update(title='定格这一秒',style='accent')
        if mode=='product':c.update(overlay='A03',overlay_start=.1,x=.52,y=.5,zoom=1.27,fit='blur',caption='微距，看清镜头细节')
        if mode=='cards':c.update(title='完成你的短片',items=['选择主画面','定位关键细节','预览并导出'])
        timeline.append(c)
    return timeline

