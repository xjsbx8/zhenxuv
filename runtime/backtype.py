"""M10.4. Word-anchored back titles under a continuous foreground matte."""
from pathlib import Path
import json, math, os, re, subprocess, sys

import motifs
REV='visual-104.1'
PALETTES={
    'ink': ('#10192d','#21437d','#f9f8f0','#ffda57'),
    'amber': ('#ffdf75','#ffb331','#201b20','#ad281d'),
    'blue': ('#122991','#0979de','#ffffff','#ffdf62'),
    'paper': ('#fffdf4','#dddacc','#131b2a','#0044bd'),
}
FPS=30

def normalized(v):
    return ''.join(x for x in v.casefold() if x.isalnum())

def resolve(spec,pages):
    """Use the spoken page, not a potentially stale uncut timestamp."""
    if len(spec)>12:raise ValueError('短口播最多支持 12 处背后标题')
    rows=[]
    for d in spec:
        anchor=normalized(d['anchor'])
        title=d['text'].strip()
        emphasis=d.get('accent','').strip()
        if not anchor or not normalized(title) or len(title)>8 or any(not x.isprintable() for x in title):
            raise ValueError('请提供字幕中的锚点，以及不超过 8 字的单行标题')
        if emphasis and emphasis not in title:raise ValueError('强调词必须出现在标题中')
        hits=[i for i,(_,_,t) in enumerate(pages) if anchor in normalized(t)]
        if not hits:raise ValueError('精剪后找不到标题对应的单页字幕：'+anchor)
        if len(hits)>1 and 'occurrence' not in d:raise ValueError('锚点重复，请指定 occurrence，从 1 开始：'+anchor)
        occurrence=d.get('occurrence',1)
        if not 1<=occurrence<=len(hits):raise ValueError('锚点序号无效')
        idx=hits[occurrence-1]
        span=d.get('span',1)
        if not 1<=span<=3 or idx+span>len(pages):raise ValueError('标题需覆盖有效的 1–3 页字幕')
        a,b=round(pages[idx][0]*FPS),round(pages[idx+span-1][1]*FPS)
        if b-a<15:raise ValueError('标题少于半秒，请合并相邻页或换一个锚点')
        if d.get('style','ink') not in PALETTES:raise ValueError('标题配色无效')
        rows.append(dict(start_frame=a,end_frame=b,page=idx+1,anchor=d['anchor'],text=title,
                         kind=d.get('kind','headline'),asset=d.get('asset'),colors=d.get('colors'),accent=emphasis,style=d.get('style','ink'),
                         graphic=motifs.choose(d.get('graphic','auto'),title+' '+pages[idx][2])))
    rows.sort(key=lambda x:x['start_frame'])
    if any(x['end_frame']>y['start_frame'] for x,y in zip(rows,rows[1:])):
        raise ValueError('标题相互覆盖，请检查 span 或精简标题')
    return rows

def locate(rows,intervals,alpha,W,H,caption_y):
    # Map samples from the original matte clock to the edited clock.
    data=subprocess.check_output(['ffmpeg','-nostdin','-v','error','-i',str(alpha),
        '-vf',f'alphaextract,scale={W}:{H}:force_original_aspect_ratio=increase:force_divisible_by=2:flags=lanczos,crop={W}:{H},scale=48:84:flags=area,format=gray',
        '-f','rawvideo','-'],stdin=subprocess.DEVNULL)
    size=48*84
    if len(data)<max(b for _,b in intervals)*size:raise ValueError('透明层不足以覆盖原片时间轴')
    original=[k for a,b in intervals for k in range(a,b)]
    for row in rows:
        first,last=row['start_frame'],row['end_frame']
        tops=[]
        for i in original[first:last:3]:
            frame=data[i*size:(i+1)*size]
            top=next((k for k in range(84) if sum(v>135 for v in frame[k*48+6:k*48+42])>=5),None)
            if top is not None:tops.append(top/84)
        if not tops:raise ValueError('透明层未找到人物，请复核抠像')
        tops.sort()
        top=tops[len(tops)//6]
        units=sum(.58 if x.isascii() else 1 for x in row['text'])
        with_art=row['graphic']!='none'
        height=min(.133 if with_art else .156,(.70 if with_art else .88)*W/H/max(units,1))
        # Use naturally available headroom first. One fixed offset per cue avoids jitter.
        cap=.09 if top<.015 else 0
        pos=(.119-height*.5) if with_art else .056
        shift=min(max(0,caption_y-.525),max(0,pos+height*.83-top-(.010 if cap else 0)))
        if top+shift<.033+height*.63:raise ValueError('字幕位置过高，无法给人物和标题留白')
        row.update(motif=row['graphic'],top=round(top,4),shift=2*round(shift*H/2),title_height=round(height*H),
                   edge_height=2*round(cap*H/2))

def paint(job):
    """Generate static art plates only. Original person and sound never enter this worker."""
    from PIL import Image,ImageDraw,ImageFont
    import numpy as np
    W,H=job['width'],job['height']
    dest=Path(job['dest'])
    # Tint the actual blurred source, with restrained texture at the margins.
    yy,xx=np.ogrid[:H,:W]
    x,y=xx/W,yy/H
    for i,layer in enumerate(job['rows']):
        style=layer['style']
        first,last,normal,accent=layer.get('colors') or PALETTES[style]
        def rgb(c):return np.array(list(bytes.fromhex(c[1:])),dtype=np.float32)
        f=np.clip(1.08-1.15*np.sqrt(((x-.54)*.8)**2+((y-.36)*1.45)**2),0,1).astype('f')
        color=rgb(first)+(rgb(last)-rgb(first))*f[:,:,None]
        # Spill from a broad side light to lift the silhouette.
        glow=np.exp(-(((x-.23)/.58)**2+((y-.45)/.23)**2)*1.4).astype('f')
        color+=glow[:,:,None]*np.array([20,46,61] if style in ('blue','ink') else [5,19,32],dtype='f')
        noise=np.random.default_rng(93).normal(0,1.25,(H,W)).astype('f')
        color+=noise[:,:,None]
        plate=Image.fromarray(np.clip(color,0,255).astype('uint8')).convert('RGBA')
        plate.putalpha(239 if style in ('ink','blue') else 247)
        detail=Image.new('RGBA',(W,H))
        pen=ImageDraw.Draw(detail)
        if style in ('blue','ink'):
            step=max(6,round(W/51))
            rad=max(1,round(W/740))
            for v in range(step//2,int(H*.7),step):
                opacity=round(45*min(1,max(0,(v/H-.16)*9)))
                if opacity:
                    for u in range(step//2,W,step):
                        pen.ellipse((u-rad,v-rad,u+rad,v+rad),fill=(204,235,255,opacity))
        else:
            for j in range(3):
                b=round(H*(.53+j*.024))
                pen.line((0,b,W,b-round(.28*H)),fill=(255,255,243,90),width=max(2,round(W*.009)))
        plate=Image.alpha_composite(plate,detail)
        plate.save(dest/('back%d.png'%i),compress_level=2)
        art=motifs.scene(layer,W,H)
        art.save(dest/('graphic%d.png'%i),compress_level=2)
        # Oversample the text, measure the actual glyph ink and center that ink.
        phrase=layer['text']
        emph=layer['accent']
        pos=phrase.find(emph)
        font=ImageFont.truetype(job['font'],540)
        mark=Image.new('RGBA',(math.ceil(font.getlength(phrase))+120,870))
        draw=ImageDraw.Draw(mark)
        x0=55
        for j,c in enumerate(phrase):
            face=accent if pos<=j<pos+len(emph) else normal
            draw.text((x0,0),c,font=font,fill=face,stroke_width=8,stroke_fill=face)
            x0+=font.getlength(c)
        box=mark.getbbox()
        if not box:raise ValueError('字体中没有可渲染的标题')
        mark=mark.crop(box)
        has_art=layer['graphic']!='none'
        factor=min(W*(.675 if has_art else .91)/mark.width,layer['title_height']/mark.height)
        tw,th=round(factor*mark.width),round(factor*mark.height)
        title=Image.new('RGBA',(W,H))
        title.alpha_composite(mark.resize((tw,th),Image.Resampling.LANCZOS),(round(W*(.610 if has_art else .5)-tw/2),round(H*.119-th/2) if has_art else round(H*.056)))
        if layer.get('asset'):
            # Cutaway cards retain a live presenter under a real illustrative asset.
            overlay=ImageDraw.Draw(title)
            face=ImageFont.truetype(job['font'],round(W*.038))
            label='录屏示例' if layer['kind']=='screen' else '实物展示'
            overlay.text((W*.50,H*.190),label,font=face,fill=normal,anchor='mm')
            if layer['kind']=='photo':
                from PIL import ImageOps
                with Image.open(layer['asset']['file']) as photo:
                    photo=ImageOps.exif_transpose(photo).convert('RGBA')
                    photo.thumbnail((round(W*.90),round(H*.27)),Image.Resampling.LANCZOS)
                    art.alpha_composite(photo,((W-photo.width)//2,round(H*.36-photo.height/2)))
                art.save(dest/('graphic%d.png'%i),compress_level=2)
            radius=round(W*.165)
            cx,cy=round(W*.50),round(H*.603)
            overlay.ellipse((cx-radius,cy-radius,cx+radius,cy+radius),fill=last,outline=normal,width=max(2,round(W*.005)))
        title.save(dest/('type%d.png'%i),compress_level=2)

        stack=Image.alpha_composite(Image.alpha_composite(plate,art),title)
        stack.save(dest/('scene%d.png'%i),compress_level=1)

def composite(parts,td,rows,W,H,source,intervals,caption_y):
    import live_media as lm
    if W>=H:raise ValueError('人物背后排版目前用于竖屏，横屏请省略 headlines')
    locate(rows,intervals,source,W,H,caption_y)
    job=dict(width=W,height=H,dest=str(td),rows=rows,font=str(lm.font_info()['path']))
    cfg=Path(td)/'layers.json'
    cfg.write_text(json.dumps(job,ensure_ascii=False),'utf8')
    ai=lm.ai_python()
    cp=subprocess.run([str(ai) if ai.is_file() else sys.executable,'-B',str(Path(__file__).resolve()),str(cfg)],
                      stdin=subprocess.DEVNULL,capture_output=True,timeout=150)
    if cp.returncode:raise ValueError('请检查 Pillow、NumPy 和中文字体。'+cp.stderr.decode('utf8','replace')[-320:])
    args=[];prev='bg'
    total=sum(b-a for a,b in intervals)
    # Timeline at 30 fps. Keep the first and last frame stable if the cue touches the cut.
    # Convolve step changes with a raised cosine; adjacent cues share the same path.
    travel={}
    cards=[(i,l) for i,l in enumerate(rows) if l.get('asset')]
    for i,row in enumerate(rows):
        a,b=row['start_frame'],row['end_frame']
        if row.get('asset'):
            # Use the inset presentation for the duration of an evidence cutaway.
            row['shift']=0
            row['fade_in_frames']=min(6,(b-a)//3) if a else 0
            row['fade_out_frames']=min(6,(b-a)//3) if b<total else 0
            continue
        for k,v in ((a,row['shift']),(b,-row['shift'])):
            travel[k]=travel.get(k,0)+v
        fade=min(6,(b-a)//3)
        entry=fade if a else 0
        leave=fade if b<total else 0
        row.update(fade_in_frames=entry,fade_out_frames=leave)
        slot=args.count('-i')+2
        args+=['-framerate','30','-i',str(Path(td)/f'scene{i}.png')]
        filters=['format=yuva420p',f'loop=loop={b-a-1}:size=1:start=0','settb=1/30','setpts=N']
        if entry:filters.append(f'fade=t=in:s=0:n={entry}:alpha=1')
        if leave:filters.append(f'fade=t=out:s={b-a-1-leave}:n={leave}:alpha=1')
        filters.append(f'setpts=PTS+{a}')
        parts.append(f"[{slot}:v]"+','.join(filters)+f'[cue{i}]')
        parts.append(f"[{prev}][cue{i}]overlay=eof_action=pass:repeatlast=0:format=yuv420[deck{i}]")
        prev=f'deck{i}'
    # Match FFmpeg yuv420 overlays to even pixel positions on both axes.
    formula=[str(travel.get(0,0))]
    for k,v in sorted(travel.items()):
        if 0<k<total and v:
            half=min(7,k,total-k)
            formula.append(f'({v})*0.5*(1-cos(PI*clip((t*30-{k-half})/{2*half},0,1)))')
    offset='2*round(('+('+'.join(formula))+')/2)'
    extent=max(l['edge_height'] for l in rows)
    if extent:
        # Compute the curved upper crop only once at low resolution. Modulate its strength
        # using the same per-frame position as the composite, including the 7 frame handles.
        mw,mh=144,32
        lut=bytes(round(255*min(1,max(0,((y+.5)/mh-.025-.76*((x+.5)/mw*2-1)**2)*5)))
                  for y in range(mh) for x in range(mw))
        masks={}
        mp=Path(td)/'top.gray'
        with mp.open('wb') as stream:
            for frame in range(total):
                dy=travel.get(0,0)
                for k,v in travel.items():
                    if 0<k<total and v:
                        half=min(7,k,total-k)
                        t=min(1,max(0,(frame-k+half)/(2*half)))
                        dy+=v*.5*(1-math.cos(math.pi*t))
                strength=min(64,max(0,round(64*dy/max(extent*.36,1))))
                if strength not in masks:
                    masks[strength]=bytes(255-round((255-a)*strength/64) for a in lut)
                stream.write(masks[strength])
        args+=['-f','rawvideo','-pixel_format','gray','-video_size',f'{mw}x{mh}','-framerate','30','-i',str(mp)]
        parts.append('[soft]format=gray,split[body][edge]')
        parts.append(f"[{args.count('-i')+1}:v]scale={W}:{extent}:flags=bilinear,format=gray[cap]")
        parts.append(f"[edge]crop=iw:{extent}:0:0[upper]")
        parts.append("[upper][cap]blend=all_mode=multiply[rim]")
        parts.append(f"[body]crop=iw:ih-{extent}:0:{extent}[rest]")
        parts.append('[rim][rest]vstack=inputs=2[trimmed]')
    else:parts.append('[soft]null[trimmed]')
    # Suppress light spill on partial alpha, retaining opaque skin and hair.
    # Sample the actual destination for a soft reflection on the inside of the contour.
    w=2*round(W/8);h=2*round(H/8)
    parts.append(f'[{prev}]split[canvas][ambient]')
    parts.append(f"[trimmed]format=gray,lut=y='255*pow(val/255,1.52)',split[clear][mask]")
    parts.append(f"[mask]scale={w}:{h}:flags=area,gblur=sigma={max(1,w*.009):.3f},split[sh][wrap]")
    parts.append(f"[sh]gblur=sigma={w*.026:.3f},lut=y='val*.24',scale={W}:{H}:flags=bilinear,format=gray[shade]")
    parts.append(f"color=c=0x070e24:s={W}x{H}:r=30:d={total/30+0.1:.4f},format=yuv420p[dark]")
    parts.append("[dark][shade]alphamerge=shortest=1[shadow]")
    parts.append(f"[canvas][shadow]overlay=y='{offset}+{2*round(H*.004)}':shortest=1[lit]")
    parts.append(f"[ambient]scale={w}:{h}:flags=area,gblur=sigma={w*.084:.2f}[softlight]")
    parts.append("[wrap]lut=y='clip((242-val)*.34,0,54)'[weight]")
    parts.append(f"[softlight][weight]alphamerge,scale={W}:{H}:flags=bilinear[reflection]")
    parts.append(f"[base][reflection]overlay=shortest=1[tinted]")
    parts.append("[tinted][clear]alphamerge[actor]")
    if cards:
        parts.append('[actor]split='+str(len(cards)+1)+'[mainactor]'+''.join(f'[host{i}]'for i,l in cards))
    else:parts.append('[actor]null[mainactor]')
    parts.append(f"[lit][mainactor]overlay=y='{offset}':shortest=1:format=yuv420[program]")
    prev='program'
    for i,l in cards:
        a,b=l['start_frame'],l['end_frame']
        slot=args.count('-i')+2
        args+=['-framerate','30','-i',str(Path(td)/f'scene{i}.png')]
        parts.append(f'[{slot}:v]format=yuv420p,loop=loop={b-a-1}:size=1:start=0,settb=1/30,setpts=N[card{i}]')
        item=l['asset'];background=f'card{i}'
        if l['kind']=='screen':
            x,y,cw,ch=item['crop']
            sw=2*round(min(W*.46,H*.138*cw/ch));sh=2*round(sw*ch/cw/2)
            if sh>H*.28:raise ValueError('录屏局部比例超限')
            args+=['-ss',str(item['start']),'-t',str(item['seconds']),'-i',item['file']]
            bw=2*round(item['thumb_end']*cw/2)
            parts.append(f"[{slot+1}:v]fps=30,crop={cw}:{ch}:{x}:{y},split[panel{i}][mini{i}]")
            parts.append(f"[mini{i}]crop={bw}:{ch//2*2-ch//2//2*2}:0:ih-oh,gblur=sigma=16[blur{i}]")
            parts.append(f"[panel{i}][blur{i}]overlay=y=H-h,scale={sw}:{sh}:flags=lanczos,setsar=1[clip{i}]")
            parts.append(f"[card{i}][clip{i}]overlay=x=(W-w)/2:y={round(H*.222)}[placed{i}]")
            background=f'placed{i}'
        pw=2*round(W*.159)
        diameter=2*round(pw*.5)
        y0=2*round((H*.603-diameter/2)/2)
        parts.append(f"[host{i}]trim=start_frame={a}:end_frame={b},setpts=PTS-STARTPTS,scale={pw}:-2,crop={diameter}:{diameter}:0:(ih-oh)*0.26,format=yuva420p,geq=lum='lum(X,Y)':cb='cb(X,Y)':cr='cr(X,Y)':a='alpha(X,Y)*clip(W/2-hypot(X-W/2,Y-H/2),0,1)',setsar=1[small{i}]")
        filters=['format=yuva420p']
        if l['fade_in_frames']:filters.append(f"fade=t=in:s=0:n={l['fade_in_frames']}:alpha=1")
        if l['fade_out_frames']:filters.append(f"fade=t=out:s={b-a-1-l['fade_out_frames']}:n={l['fade_out_frames']}:alpha=1")
        parts.append(f"[{background}][small{i}]overlay=x=(W-w)/2:y={y0}:shortest=1,"+','.join(filters)+f",settb=1/30,setpts=N+{a}[insert{i}]")
        parts.append(f"[{prev}][insert{i}]overlay=repeatlast=0:eof_action=pass[out{i}]")
        prev=f'out{i}'
    parts.append(f'[{prev}]null[vg]')
    return args

if __name__=='__main__':
    paint(json.loads(Path(sys.argv[1]).read_text('utf8')))
