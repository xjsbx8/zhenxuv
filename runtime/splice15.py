"""M15.5. Replace closed H.264 GOPs from source. The picture and audio clocks are immutable."""
from pathlib import Path
import json, math, time, bisect, copy, re, subprocess as sp, hashlib, tempfile
import render_book as book
import media_color as mc

def require(ok, message):
    if not ok:
        raise ValueError(message)

def mapping(report):
    if 'timeline' in report:return report['timeline']
    clock = []
    for g in report.get('arc') or []:
        a,b = g['source_frames']
        u,v = g['frames']
        hold = g.get('hold_frames',0)
        n = v-u-hold
        require(u==len(clock) and 0<n<=b-a, '工程时钟错误')
        clock.extend(a+math.floor(i*(b-a)/n+.5) for i in range(n))
        clock.extend([clock[-1]]*hold)
    if not clock:
        clock = list(range(sum(x['n'] for x in report['cuts'])))
    require(len(clock)==report['frames'] and clock==sorted(clock), '时间轴长度异常')
    return clock

def ranges(cuts,clock):
    captions=[]; views=[]
    for e in cuts:
        at=e['at']; base=e['span'][0]
        def output(i):
            return bisect.bisect_left(clock,at+i)
        stops=[round((t-base)*30) for t,_ in e['captions']]+[e['n']]
        for j,line in enumerate(e['captions']):
            captions.append((output(stops[j]),output(stops[j+1]),line))
        # Same half-open test as compose(), including non-integral starts and tail holds.
        times=[base+i/30 for i in range(e['n'])]
        for v in e.get('views',[]):
            lo,hi=v['span']
            views.append((output(bisect.bisect_left(times,lo)),output(bisect.bisect_left(times,hi)),v))
    return [c for c in captions if c[0]<c[1]],[v for v in views if v[0]<v[1]]

def idrs(cuts,clock):
    # Reserve clean access points on first export, avoiding one/two-frame islands.
    points={k for rows in ranges(cuts,clock) for a,b,_ in rows for k in (a,b)}
    result=[0]
    for k in sorted(points):
        if k-result[-1]>=3 and len(clock)-k>=3:
            result.append(k)
    return result

def flags(boundaries):
    return ['-force_key_frames',','.join('%.7f'%(x/30) for x in boundaries),'-forced-idr','1'] if boundaries else []

def apply(report,clock,index,patch):
    require(isinstance(patch,dict) and patch and set(patch)<={'captions','views'}, '仅支持 captions、views')
    rows=ranges(report['cuts'],clock)
    changed=[]
    for kind,entries in zip(('captions','views'),rows):
        items=patch.get(kind,{})
        require(isinstance(items,dict),'修改需使用编号对象')
        for key,value in items.items():
            require(isinstance(key,str) and re.fullmatch('[1-9][0-9]{0,5}',key) and int(key)<=len(entries),'修改编号无效 '+str(key))
            lo,hi,obj=entries[int(key)-1]
            require(hi>lo,'不可见的修改')
            old=copy.deepcopy(obj)
            if kind=='captions':
                require(type(value)==str and value.strip() and len(value)<=18 and value.isprintable(),'单行字幕限 1–18 字')
                obj[1]=value.strip()
            else:
                require(isinstance(value,dict) and value and set(value)<={'source','sample','rect','box','gap','before','seen'},'不能改录屏版式或时间轴')
                if 'source' in value or 'sample' in value or 'before' in value:
                    require(isinstance(value.get('seen'),str) and 4<=len(value['seen'].strip())<=240,'更换录屏须提供可见内容 seen')
                if 'source' in value:
                    require('rect' in value and 'sample' in value and (obj.get('mode')!='wipe' or 'before' in value),'换源须同时给出取景框和时间')
                if 'rect' in value and obj.get('box'):
                    require('box' in value,'换框时重新指定标注，或传 box=null 取消')
                obj.update(value)
                if obj.get('box') is None:obj.pop('box',None)
                require(obj['source'] in index['screens'],'需要原扫描内录屏')
                meta=index['screens'][obj['source']]
                x,y,w,h=obj['rect']
                require(all(type(v)==int for v in obj['rect']) and 0<=x<x+w<=meta['w'] and 0<=y<y+h<=meta['h'] and min(w,h)>=60,'录屏像素框越界')
                a,b=obj['sample']
                number=lambda v:type(v) in (float,int) and math.isfinite(v)
                require(number(a) and number(b) and 0<=a<=b<=meta['duration'] and b-a<=(hi-lo)/30*2.3,'录屏时段无效')
                if 'before' in obj:
                    require(obj.get('mode')=='wipe' and number(obj['before']) and 0<=obj['before']<a==b,'对比图顺序错误')
                if 'box' in obj:
                    l,t,r,d=obj['box']
                    require(all(map(number,obj['box'])) and 0<=l<l+r<=1 and 0<=t<t+d<=1 and obj.get('mode','card')=='card','标注应为框内比例')
                if 'gap' in obj:
                    l,r=obj['gap']
                    require(obj.get('mode')=='desk' and type(l)==type(r)==int and 60<=l<r<=w-60,'中间留白范围错误')
                old.pop('seen',None)
                require(old!={k:v for k,v in obj.items() if k!='seen'},'没有修改录屏内容')
            require(obj!=old,'未发生变化')
            changed.append([lo,hi])
    require(changed,'无可见修改')
    return changed

def groups(keys,changes):
    selected=[]
    for a,b in zip(keys,keys[1:]):
        if any(l<b and r>a for l,r in changes):
            selected.append([a,b])
    require(selected,'无对应关键帧')
    return selected

def nal_idr(packet):
    data=memoryview(packet)
    i=0
    while i+4<len(data):
        n=int.from_bytes(data[i:i+4],'big')
        if n<1 or i+4+n>len(data):return False
        if data[i+4]&31==5:return True
        i+=4+n
    return False

def inspect(path,n):
    import av
    keys=[]; pts=[]; digests=[]; sound=[]
    with av.open(str(path)) as f:
        require(len(f.streams)==2 and len(f.streams.audio)==1 and len(f.streams.video)==1,'需一条视频和一条音轨')
        v=f.streams.video[0]; audio=f.streams.audio[0]
        require(v.codec_context.name=='h264' and audio.codec_context.name=='aac' and (v.width,v.height)==(1080,1920) and v.average_rate==30,'仅支持 1080×1920 H.264 30fps 主片')
        extra=v.codec_context.extradata
        for pkt in f.demux():
            if not pkt.size:continue
            record=(pkt.pts,pkt.dts,pkt.duration,hashlib.sha256(pkt).digest())
            if pkt.stream.index==audio.index:
                # The demuxer can expose padded AAC packets. Compare their audible lengths.
                sound.append((pkt.pts,pkt.dts,min(pkt.duration,audio.duration-pkt.pts),record[-1]))
                continue
            i=len(pts)
            require(pkt.dts*v.time_base*30==i-2 and (pkt.pts*v.time_base*30).denominator==1,'不支持的解码时钟')
            if pkt.is_keyframe:
                require(pkt.pts*v.time_base*30==i and nal_idr(pkt),'关键帧不是闭合 IDR')
                keys.append(i)
            pts.append(int(pkt.pts*v.time_base*30))
            digests.append(record)
        require(keys and keys[0]==0 and len(pts)==n and sound,'帧数或音轨异常')
        keys.append(n)
        for a,b in zip(keys,keys[1:]):
            require(sorted(pts[a:b])==list(range(a,b)),'存在跨段预测依赖')
        return keys,extra,digests,(audio.time_base,audio.codec_context.extradata,sound,audio.duration,audio.start_time)


def pictures(report,cfg,clock,first,last):
    import transfer_edit
    # Read from the original source clock. Decoder trim precedes scaling and HDR tone mapping.
    for e in report['cuts']:
        at=e['at']
        l=max(first,bisect.bisect_left(clock,at))
        r=min(last,bisect.bisect_left(clock,at+e['n']))
        if l>=r:continue
        begin,end=clock[l]-at,clock[r-1]-at+1
        current=l
        kept=sorted(set(v-at for v in clock[l:r]))
        for i,im in zip(kept,transfer_edit.compose(e,cfg,window=(begin,end,kept))):
            while current<r and clock[current]==i+at:
                yield im
                current+=1
        require(current==r,'源素材帧数不足')

def encode(path,report,cfg,clock,a,b):
    import transfer_edit
    cmd=['ffmpeg','-nostdin','-v','error','-y','-f','rawvideo','-pix_fmt','bgr24','-s','1080x1920','-r','30','-i','-',*transfer_edit.MASTER,'-an',str(path)]
    p=sp.Popen(cmd,stdin=sp.PIPE)
    count=0
    try:
        for frame in pictures(report,cfg,clock,a,b):
            p.stdin.write(frame)
            count+=1
    finally:
        p.stdin.close()
        p.wait()
    require(not p.returncode and count==b-a,'局部编码失败')

def replacement(path,a,b,extra):
    import av
    with av.open(str(path)) as f:
        v=f.streams.video[0]
        require(v.codec_context.extradata==extra,'编码器参数与母版不匹配，请用相同 FFmpeg 环境')
        seen=[]
        for p in f.demux(video=0):
            if not p.size:continue
            require(p.dts*v.time_base*30==len(seen)-2 and (seen or nal_idr(p)),'新片段不能独立解码')
            seen.append(p.pts*v.time_base*30)
            offset=a/(30*v.time_base)
            require(offset.denominator==1,'时间刻度不兼容')
            p.pts+=int(offset);p.dts+=int(offset)
            yield p
        require(sorted(seen)==list(range(b-a)),'替换区间时钟漂移')

def remux(src,dest,spans,parts,extra):
    import av
    changes={a:replacement(part,a,b,extra) for (a,b),part in zip(spans,parts)}
    stops={b for a,b in spans}
    it=None; i=0
    with av.open(str(src)) as f,av.open(str(dest),'w',options={'movflags':'+faststart','movie_timescale':'48000'}) as out:
        tracks={s.index:out.add_stream_from_template(s) for s in f.streams}
        for p in f.demux():
            if not p.size:continue
            outstream=tracks[p.stream.index]
            if p.stream.type=='video':
                if i in stops:
                    require(next(it,None) is None,'多余的替换帧')
                    it=None
                if i in changes:it=changes[i]
                if it is not None:
                    p=next(it,None)
                    require(p is not None,'替换帧缺失')
                i+=1
            else:
                # MP4 stores end padding in the track timeline. Preserve exact tail duration.
                p.duration=min(p.duration,p.stream.duration-p.pts)
                require(p.duration>0,'音频尾包时钟异常')
            p.stream=outstream
            out.mux(p)
        if it is not None:require(next(it,None) is None,'尾帧异常')

def review(path,spans,changed,folder):
    import av,cv2 as cv,numpy as np
    # Decode every new GOP, plus the first picture after each join.
    sheet=[]
    with av.open(str(path)) as f:
        v=f.streams.video[0]
        for a,b in spans:
            f.seek(int(a/(30*v.time_base)),stream=v)
            selected={a,b-1,*[(max(a,x)+min(b,y))//2 for x,y in changed if x<b and y>a]}
            i=a
            for frame in f.decode(video=0):
                require(frame.pts*v.time_base*30==i and not frame.is_corrupt,'接缝时间或解码失败')
                if i==b:break
                if i in selected and len(sheet)<24:
                    sheet.append(frame.reformat(width=216,height=384,format='bgr24').to_ndarray())
                i+=1
            require(i==b,'替换区间缺帧')
    while len(sheet)%3:sheet.append(np.zeros_like(sheet[0]))
    im=np.vstack([np.hstack(sheet[i:i+3]) for i in range(0,len(sheet),3)])
    (folder/'check.jpg').write_bytes(cv.imencode('.jpg',im,[1,93])[1])

def run(root):
    start=time.monotonic()
    cfg=book.read(root/'repair.json')
    parent=root.parent/cfg['parent']
    src=parent/'口播精剪.mp4';dest=root/src.name
    report=book.read(parent/'report.json')
    n=report['frames']
    index=book.read(parent/'index.json')
    clock=mapping(report)
    import ripple
    if set(cfg['patch']) & ripple.OPTIONS:
        return ripple.run(root,parent,report,clock,index,cfg,start)
    changed=apply(report,clock,index,cfg['patch'])
    cfg['_arc']=report.get('arc')
    keys,extra,video,sound=inspect(src,n)
    spans=groups(keys,changed)
    # Only touched sources must be online. Hash them before rendering.
    needs=set()
    _,views=ranges(report['cuts'],clock)
    for a,b in spans:
        for e in report['cuts']:
            if clock[a]<e['at']+e['n'] and clock[b-1]>=e['at']:
                needs.add(('takes',e['take']))
        for l,r,v in views:
            if l<b and r>a:needs.add(('screens',v['source']))
    for kind,key in needs:
        require(mc.sha256(cfg[kind][key])==index[kind][key]['digest'],'素材已变化 '+key)
    ready=time.monotonic()
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        parts=[]
        for a,b in spans:
            part=Path(tmp)/f'{a}.mp4'
            encode(part,report,cfg,clock,a,b)
            parts.append(part)
        rendered=time.monotonic()
        trial=Path(tmp)/'join.mp4'
        remux(src,trial,spans,parts,extra)
        joined=time.monotonic()
        newkeys,hdr,packets,audio=inspect(trial,n)
        require(hdr==extra and set(keys)<=set(newkeys) and audio==sound,'轨道或关键帧校验失败')
        unchanged=set(range(n))
        for a,b in spans:unchanged.difference_update(range(a,b))
        require(all(video[i]==packets[i] for i in unchanged),'未修改段码流不一致')
        review(trial,spans,changed,root)
        trial.replace(dest)
    now=time.monotonic()
    stats=dict(changes=changed,encoded_ranges=spans,encoded=n-len(unchanged),copied=len(unchanged),
               audio_packets=len(sound[2]),timing=dict(prepare=ready-start,encode=rendered-ready,remux=joined-rendered,verify=now-joined))
    report.update(file=str(dest),incremental=stats,render_check=now-start)
    ripple.srt(root,report,clock)
    book.store(root/'report.json',report)
    book.store(root/'index.json',index)
    mc.write(root/'clock.json',clock)

if __name__=='__main__':
    import sys
    run(Path(sys.argv[1]))


