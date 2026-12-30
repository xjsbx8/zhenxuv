"""Frame Vlog extension, invoked in the zhenxuv runtime environment."""
import json,subprocess as sp,sys,time
from pathlib import Path
import cv2 as cv,numpy as np
from PIL import ImageFont,Image,ImageDraw,ImageFilter
import steady223,visual218,render_book,journey,media_color as mc
ROOT=Path(journey.__file__).resolve().parents[1]
W,H=1080,1920
def scope(provided):
    from vlog23 import sources
    return sources(provided)

def validate(job):
    names=scope(job['provided'])
    seq=job['shots']
    if seq[0]['at']!=0:raise ValueError('时间线起点')
    for s,end in zip(seq,[v['at'] for v in seq[1:]]+[job['frames']]):
        if type(s['take']) is not int or not 0<=s['take']<len(names):raise ValueError('素材越界')
        s['n']=end-s['at']
        if s['n']<12 or s['start']<0 or not .5<=s['speed']<=1:raise ValueError('镜头范围')
    return names

def read(src,s,proxy=False):
    w,h=(270,480) if proxy else (W,H)
    import intake254
    crop=intake254.filter_for(s.get('crop'))
    rate=30/s['speed']
    cmd=['ffmpeg','-v','error','-nostdin','-ss',str(s['start']),'-threads','4','-protocol_whitelist','file','-format_whitelist','mov','-i',src,'-map','0:v:0','-an',
        '-filter_threads','3','-vf',f'fps={rate},{crop}scale={w}:{h}:flags=lanczos','-pix_fmt','bgr24','-frames:v',str(s['n']),'-f','rawvideo','-']
    with sp.Popen(cmd,stdout=sp.PIPE) as p:
        for i in range(s['n']):
            b=p.stdout.read(w*h*3)
            if len(b)!=w*h*3:raise ValueError('素材不足')
            yield np.frombuffer(b,'uint8').reshape(h,w,3)
        if p.wait():raise RuntimeError('视频解码失败')

def label(cap):
    start,end,cy,size,lines=cap
    ft=ImageFont.truetype(str(ROOT/'fonts/NotoSerifSC-VF.ttf'),size*2)
    ft.set_variation_by_axes([580])
    height=round(len(lines)*size*1.52+100)
    a=Image.new('L',(W*2,height*2))
    d=ImageDraw.Draw(a)
    for j,line in enumerate(lines):
        if d.textlength(line,font=ft)>W*1.77:raise ValueError('字幕过宽 '+line)
        d.text((W,height+(j-(len(lines)-1)/2)*size*3.04),line,anchor='mm',font=ft,fill=255)
    a=a.resize((W,height),Image.Resampling.LANCZOS)
    shadow=np.array(a.filter(ImageFilter.GaussianBlur(5)))
    return start,end,round(H*cy-height/2),np.asarray(a),np.roll(shadow,3,axis=0)

def stamp(im,labels,i,accents=None,styles=None):
    for a,b,y,alpha,shadow in labels:
        if not a<=i<b:continue
        t=min(1,(i-a+1)/7,(b-i)/7)
        roi=im[y:y+len(alpha)]
        k=cv.cvtColor(np.uint8(alpha*t),cv.COLOR_GRAY2BGR)
        if styles and str(a) in styles:
            import design25
            design25.draw(roi,k,styles[str(a)],alpha,shadow,t,(accents or {}).get(a),i)
            continue
        mask=cv.cvtColor(np.uint8(255-np.minimum(255.,alpha*t+shadow*t*1.45)),cv.COLOR_GRAY2BGR)
        cv.multiply(roi,mask,dst=roi,scale=1/255)
        cv.add(roi,cv.multiply(k,(.90,.96,1,1)),dst=roi)
        if accents and a in accents:
            import vlog245_paint
            vlog245_paint.tint(roi,k[:,:,0],i,accents[a])
    return im

def tone(im):
    return cv.LUT(im,LUT)
LUT=np.uint8(np.stack([np.interp(np.arange(256),[0,20,62,130,204,255],p) for p in
    ([12,26,59,115,184,244],[9,20,56,125,197,249],[7,17,54,129,207,254])],axis=1)).reshape(256,1,3)
def run(job,out,preview=False,proxy_read=None):
    start=time.perf_counter()
    cv.setNumThreads(3)
    names=validate(job);labels=list(map(label,job['captions']))
    out.mkdir(exist_ok=True)
    import vlog23_motion as dynamic, vlog245_paint as paint
    gallery=paint.collect(job)
    accents=paint.accent_table(job,ROOT/'fonts/NotoSerifSC-VF.ttf')
    def finish(im,i):
        return stamp(tone(im),labels,i,accents,job.get('design25'))

    takes={v['take'] for v in job['shots']}
    takes.update(layer['take'] for v in job['shots'] for layer in v.get('motion',{}).get('layers',[]))
    takes.update(s['tail258']['take'] for s in job['shots'] if s.get('tail258'))
    for k in takes:
        meta=mc.probe(Path(names[k]))
        import intake254
        expected=intake254.framing(meta['w'],meta['h'])
        layers=[z for shot in job['shots'] for z in shot.get('motion',{}).get('layers',[])]
        layers.extend(s['tail258'] for s in job['shots'] if s.get('tail258'))
        if any(s.get('crop')!=expected for s in job['shots']+layers if s['take']==k):
            raise ValueError('取景与原片尺寸不一致，请重做观察')
        if mc.determine(meta['stream'])['route']!='passthrough':raise ValueError('本模式仅支持已确认 SDR 素材')
    import audit27
    read27=audit27.oriented(read,job.get('inverted27',[]))
    if preview:
        sheets=[]; checks=[]; visuals=[]
        for s in job['shots']:
            samples=[f.copy() for f in (proxy_read or read27)(names[s['take']],s,True)]
            paint.apply(samples,s,out,gallery)
            dynamic.apply(samples,s,names,out,proxy_read or read27,True)
            if 'audit27' in job:audit27.scan(s,samples,out,job['audit27'])
            if job.get('layout_engine') in ('M25.2','M25.3','M25.4','M25.6','M25.8'):
                import design25
                design25.vlog(job,s,samples)
                for ix,cap in enumerate(job['captions']):
                    if s['at']<=cap[0]<s['at']+s['n']:
                        labels[ix]=label(cap)
            if s.get('visual'):
                row=[]
                for j in sorted(paint.samples(s)):
                    image=finish(cv.resize(samples[j],(W,H)),s['at']+j)
                    tile=cv.resize(image,(198,352),interpolation=3)
                    cv.putText(tile,s['id']+' '+str(j),(4,18),0,.45,(70,220,255),1,cv.LINE_AA)
                    row.append(tile)
                visuals.append(np.hstack(row))
            if s.get('motion'):
                m=s['motion']
                # Every plate boundary plus entry and exit. Include both sides of each cut.
                cuts=[p['offset'] for p in m['layers']]+[m['last']]
                if s.get('tail258'):cuts.append(s['n']-s['tail258']['n'])
                cuts.append(s['evidence_frame'])
                if 'fade' in m:cuts.append(m['layers'][-1]['offset']+m['fade']//2)
                ids=sorted({i for j in cuts for i in (j-1,j) if 0<=i<len(samples)})
                if job.get('layout_engine')=='M25.8':
                    alpha=dynamic.load_masks(out,m)
                    focus=[]
                    for j in sorted(set([m['first'],s['evidence_frame'],m['last']-1]+
                                        [p['offset'] for p in m['layers']]))[:12]:
                        mask=alpha[j-m['first']]
                        if mask.max()<128:continue
                        x,y,w,h=cv.boundingRect(np.uint8(mask>96))
                        side=max(w,h)+22
                        x0=max(0,x-(side-w)//2);y0=max(0,y-(side-h)//2)
                        tile=samples[j][y0:y0+side,x0:x0+side]
                        square=np.zeros((side,side,3),np.uint8)
                        square[:len(tile),:tile.shape[1]]=tile
                        zoom=cv.resize(square,(240,240))
                        cv.putText(zoom,s['id']+' ROI '+str(j),(3,17),0,.43,(70,220,255),1,cv.LINE_AA)
                        focus.append(cv.copyMakeBorder(zoom,0,0,6,6,cv.BORDER_CONSTANT))
                    for i in range(0,len(focus),4):
                        row=focus[i:i+4]
                        checks.append(np.hstack(row+[np.zeros_like(row[0])]*(4-len(row))))
                for a in range(0,len(ids),8):
                    row=[]
                    for j in ids[a:a+8]:
                        image=finish(cv.resize(samples[j],(W,H)),s['at']+j)
                        tile=cv.resize(image,(126,224),interpolation=3)
                        cv.putText(tile,s['id']+' '+str(j),(3,15),0,.41,(70,220,255),1,cv.LINE_AA)
                        row.append(tile)
                    row.extend([np.zeros_like(row[0])]*(8-len(row)))
                    checks.append(np.hstack(row))
            strips=[]
            indices=(6,s['n']//2,s['n']-8)
            if s.get('beat'):
                anchor=s.get('evidence_frame',s['n']//2)
                indices=(min(6,anchor-1) if anchor>0 else 0,anchor,max(anchor+1,s['n']-8))
                indices=tuple(min(s['n']-1,i) for i in indices)
            if s.get('continuous_from'):indices=(0,*indices[1:])
            for j in indices:
                im=finish(cv.resize(samples[j],(W,H)),s['at']+j)
                strips.append(cv.resize(im,(144,256),interpolation=3))
            sheets.append(np.hstack(strips))
        if visuals:
            (out/'visual.jpg').write_bytes(cv.imencode('.jpg',np.vstack(visuals),[1,94])[1].tobytes())
        if checks:
            (out/'motion.jpg').write_bytes(cv.imencode('.jpg',np.vstack(checks),[1,92])[1].tobytes())
        if len(sheets)%2:sheets.append(np.zeros_like(sheets[0]))
        (out/'proof.jpg').write_bytes(cv.imencode('.jpg',np.vstack([np.hstack(sheets[j:j+2])for j in range(0,len(sheets),2)]))[1].tobytes())
        return
    journey.soundtrack(dict(guide=job['shots'],bpm=job['bpm']),out)
    review=visual218.Encoded(job['shots'])
    path=out/'vlog.mp4'
    proc=['ffmpeg','-v','error','-nostdin','-n','-f','rawvideo','-pix_fmt','bgr24','-s','1080x1920','-r','30','-i','-',
        '-f','f32le','-ar','48000','-ac','2','-i',out/'mix.f32','-vf','scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,setsar=1',
        '-c:v','libx264','-threads','6','-crf','16','-preset','veryfast','-colorspace','bt709','-color_trc','bt709','-color_primaries','bt709',
        '-color_range','tv','-c:a','aac','-b:a','224k','-movflags','+faststart',path]
    with sp.Popen(proc,stdin=sp.PIPE) as enc:
        for s in job['shots']:
            frames=list(read27(names[s['take']],s))
            paint.apply(frames,s,out,gallery)
            dynamic.apply(frames,s,names,out,read27,False)
            # Preserve the composition approved in proof. Background changes must not
            # produce false camera movement or crop tracked subjects.
            if 'motion' in s or 'continuous_from' in s or s.get('visual',{}).get('method') in ('space','push','isolate'):
                motion=dict(mode='hold',reason='approved_dynamic_composite')
            else:
                motion=steady223.plan(np.stack([cv.cvtColor(cv.resize(im,(270,480),interpolation=3),cv.COLOR_BGR2GRAY)for im in frames]))
            s['stabilization']={k:v for k,v in motion.items() if k!='shifts'}
            print(s['at'],s['stabilization'],flush=True)
            for j,im in enumerate(frames):
                i=s['at']+j
                frame=finish(steady223.warp(im,motion,j),i)
                if i>=job['frames']-9:frame=cv.convertScaleAbs(frame,alpha=(job['frames']-1-i)/9)
                review.expect(frame)
                enc.stdin.write(memoryview(frame))
            del frames
        enc.stdin.close()
        if enc.wait():raise ValueError('编码失败')
    mid={s['at']+s['n']//2 for s in job['shots']}
    cap=cv.VideoCapture(str(path));shots=[];i=0
    while True:
        ok,im=cap.read()
        if not ok:break
        review.add(i,im)
        if i in mid:shots.append(cv.resize(im,(216,384),interpolation=3))
        i+=1
    cap.release()
    qa=review.finish();qa.pop('compared',None)
    if not shots:raise ValueError('未能读取成片')
    while len(shots)%3:shots.append(np.zeros_like(shots[0]))
    (out/'overview.jpg').write_bytes(cv.imencode('.jpg',np.vstack([np.hstack(shots[j:j+3])for j in range(0,len(shots),3)]))[1].tobytes())
    render_book.seal(path)
    render_book.store(out/'review.json',dict(qa=qa,visual258=job.get('motion_review',[]),shots=job['shots'],seconds=time.perf_counter()-start,sfx=False,source_count=len(names)))
    print(qa,flush=True)
