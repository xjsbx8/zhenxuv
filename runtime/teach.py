from pathlib import Path
import time,json,subprocess as sp,sys
import numpy as np,cv2 as cv
def listen(path,out):
    from auto_asr import _get_model
    segs,_=_get_model('small').transcribe(str(path),language='zh',beam_size=2,word_timestamps=True,condition_on_previous_text=False)
    units=[]
    for seg in segs:
        units.append([round(seg.start,2),round(seg.end,2),seg.text.strip()])
    (out/'speech.json').write_text(json.dumps(units,ensure_ascii=False),'utf8')
    return units
def board(path,out,key,step=.5):
    cap=cv.VideoCapture(str(path))
    fps=cap.get(5);dur=cap.get(7)/fps;cap.release()
    if not 0<dur<=900:raise ValueError('需提供15分钟以内的视频')
    cmd=['ffmpeg','-v','error','-nostdin','-i',str(path),'-vf',f'fps=1/{step},scale=108:176:force_original_aspect_ratio=decrease,pad=108:176:(ow-iw)/2:(oh-ih)/2','-pix_fmt','bgr24','-f','rawvideo','-']
    with sp.Popen(cmd,stdout=sp.PIPE) as p:
        frames=np.frombuffer(p.stdout.read(),np.uint8).reshape(-1,176,108,3).copy()
        if p.wait() or not len(frames):raise ValueError('视频解码失败')
    rows=[]
    for i,f in enumerate(frames):
        diff=0 if not i else int(cv.absdiff(f,frames[i-1]).mean())
        rows.append([round((i+.5)*step,3),diff])
    for j in range(0,len(frames),100):
        group=frames[j:j+100]
        plate=np.zeros(((len(group)+9)//10*176,1080,3),np.uint8)
        for k,f in enumerate(group):
            cv.rectangle(f,(0,0),(34,14),(0,0,0),-1)
            cv.putText(f,str(j+k),(1,12),0,.4,(100,250,255),1,cv.LINE_AA)
            x=k%10*108;y=k//10*176;plate[y:y+176,x:x+108]=f
        (out/f'{key}{j//100}.jpg').write_bytes(cv.imencode('.jpg',plate)[1])
    return dict(duration=dur,frames=rows,step=step)
def examples(lines,meta):
    import re
    evidence=[]
    for i,(a,b,text) in enumerate(lines):
        if not re.search('这里|这里是|這裡|注意|看这|看最|为什么|他的作用|主要目的|技法|用.*去|效果|听到|通過|画面开始|記住|关键|保持不动|講到|讲到|本质|开头|第三秒',text):continue
        left=i-1
        while left>=0 and lines[left][0]>a-10 and re.search('这个|讲|用|为什么|作用|注意|效果|这里|画面|技法|时候|然后|看|出来|講',lines[left][2]):left-=1
        if left<0:continue
        t=lines[left][1]
        ids=[j for j,(at,_) in enumerate(meta['frames']) if t-3.7<=at<=t+.25]
        if len(ids)<3:continue
        if any(abs(x['end']-t)<1.0 for x in evidence):continue
        evidence.append(dict(id=len(evidence),explain=i,end=t,frames=ids))
    return evidence

def strips(out,meta,lines):
    examples_list=examples(lines,meta)
    imgs={}
    def tile(i):
        if i//100 not in imgs:imgs[i//100]=cv.imdecode(np.frombuffer((out/f'ref{i//100}.jpg').read_bytes(),np.uint8),1)
        x=i%10*108;y=i%100//10*176
        return imgs[i//100][y:y+176,x:x+108]
    rows=[]
    for e in examples_list:
        samples=e['frames']
        row=np.hstack([tile(samples[i]) for i in np.linspace(0,len(samples)-1,5).astype(int)])
        row=cv.resize(row,(350,114));cv.putText(row,str(e['id']),(0,99),0,.65,(0,255,255),2)
        rows.append(row)
    if not rows:raise ValueError('讲解与示范无法对齐')
    while len(rows)%3:rows.append(rows[0]*0)
    for k in range(0,len(rows),30):
        plate=np.vstack([np.hstack(rows[i:i+3]) for i in range(k,min(k+30,len(rows)),3)])
        (out/f'lessons{k//30}.jpg').write_bytes(cv.imencode('.jpg',plate)[1])
    (out/'examples.json').write_text(json.dumps(examples_list))
    return examples_list

def read(p):return json.loads(p.read_text('utf8'))
def save(p,x):p.write_text(json.dumps(x,ensure_ascii=False,indent=1),'utf8')
def prepare(ref,target,out):
    out.mkdir(exist_ok=True,parents=True)
    def scan(path,name,dt):
        d=out/name;d.mkdir(exist_ok=True)
        lines=listen(path,d)
        meta=board(path,d,'ref',dt)
        if not lines:raise ValueError('未检测到可用语音')
        return dict(lines=lines,meta=meta)
    a=scan(ref,'teacher',.6)
    a['examples']=strips(out/'teacher',a['meta'],a['lines'])
    return dict(teacher=a,target=scan(target,'target',.4))

def simplified(t):
    import ctypes,os
    if os.name!='nt':return t
    buf=ctypes.create_unicode_buffer(len(t)+1)
    return buf.value if ctypes.windll.kernel32.LCMapStringW(0x0804,0x02000000,t,len(t),buf,len(t)+1) else t

def build(data,choices):
    import difflib
    ref=data['teacher'];src=data['target'];lines=src['lines']
    if not choices:raise ValueError('没有基于证据的迁移')
    used=set();events=[]
    for x in choices:
        i=x['sentence'];k=x['demo'];j=x['reason']
        if not 0<=k<len(ref['examples']) or not 0<=j<len(ref['lines']) or not 0<=i<len(lines) or i in used:raise ValueError('无效或重复证据')
        if events and i<=events[-1]['sentence']:raise ValueError('保留口播顺序')
        demo=ref['examples'][k];frames=demo['frames']
        if min(frames)<0 or max(frames)>=len(ref['meta']['frames']):raise ValueError('画面不完整')
        a,b,raw=lines[i];label=x['caption'].strip()
        if not 1<=len(label)<=18 or '\n' in label or difflib.SequenceMatcher(None,simplified(label),simplified(raw)).ratio()<.36:raise ValueError('字幕需与语音匹配')
        if len(x['why'].strip())<10 or len(x['seen'].strip())<5:raise ValueError('需说明示范、意图和新片适用性')
        if x['move'] not in ['still','lead','follow','release']:raise ValueError('未知镜头指令')
        if x['move']=='lead' and used:raise ValueError('留白只适用于片头')
        events.append(dict(x,start=a,end=b,raw=raw,teacher=ref['lines'][j],sample=[ref['meta']['frames'][q][0] for q in [min(frames),max(frames)]]))
        used.add(i)
    return events

def compose(source,music,font,events,out):
    from PIL import Image,ImageFont,ImageDraw
    import subprocess as sp
    def pcm(path):
        return np.frombuffer(sp.check_output(['ffmpeg','-v','error','-nostdin','-i',str(path),'-vn','-ac','2','-ar','48000','-f','f32le','-']),np.float32).reshape(-1,2)
    info=json.loads(sp.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(source)]))
    stream=next(s for s in info['streams'] if s['codec_type']=='video')
    if any(stream.get(k)!=v for k,v in dict(color_space='bt709',color_transfer='bt709',color_primaries='bt709',color_range='tv').items()):raise ValueError('该模式需 SDR BT.709 有限范围')
    cap=cv.VideoCapture(str(source));fps=round(cap.get(5))
    if fps not in [24,25,30,50,60] or abs(cap.get(5)-fps)>.001 or cap.get(3)*16!=cap.get(4)*9:raise ValueError('仅支持标准帧率9:16素材')
    unit=48000//fps;audio=pcm(source);n=min(int(cap.get(7)),len(audio)//unit)
    energy=np.mean(abs(audio[:n*unit].reshape(n,-1)),axis=1)
    def edge(t):
        j=round(t*fps)
        return min(range(max(0,j-round(.10*fps)),min(n,j+round(.12*fps)+1)),key=lambda a:energy[a]+.001*abs(a-j))
    groups=[]
    for i,e in enumerate(events):
        if i and e['sentence']==events[i-1]['sentence']+1 and e['start']-events[i-1]['end']<2.5:groups[-1].append(e)
        else:groups.append([e])
    cuts=[];segments=[];total=0
    for g in groups:
        a=edge(max(0,g[0]['start']-.16));b=edge(g[-1]['end']+(.18 if g is groups[-1] else .02))
        if a>=b:raise ValueError('口播时间无效')
        for e in g:
            e['in']=total+round(e['start']*fps)-a;e['out']=total+round(e['end']*fps)-a
        cuts.append([a,b]);total+=b-a
        w=audio[a*unit:b*unit].copy()
        w[:480]*=np.linspace(0,1,480)[:,None];w[-600:]*=np.linspace(1,0,600)[:,None];segments.append(w)
    sound=np.concatenate(segments)
    delay=cuts[0][1]-cuts[0][0] if events[0]['move']=='lead' else 0
    if music and delay<total:
        bg=pcm(music)[:(total-delay)*unit];u=np.arange(len(bg))/48000
        gain=np.minimum(1,np.minimum(u/.14,(len(bg)/48000-u)/.55))
        for l,r in zip(events,events[1:]):
            if r['in']-l['out']>.8*fps:
                gain*=np.clip(np.maximum((l['out']-delay)/fps-u,u-(r['in']-delay)/fps)*5,.14,1)
        sound[delay*unit:delay*unit+len(bg)]+=bg*gain[:,None]*.115
    sound*=.91/max(.3,abs(sound).max())
    wav=out/'mix.raw';sound.astype('<f4').tofile(wav)
    dest=out/'review.mp4'
    cmd=['ffmpeg','-v','error','-nostdin','-y','-f','rawvideo','-pix_fmt','bgr24','-s','1080x1920','-r',str(fps),'-i','pipe:0','-f','f32le','-ar','48000','-ac','2','-i',str(wav),'-c:v','libx264','-preset','veryfast','-crf','16','-vf','scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,setsar=1','-colorspace','bt709','-color_trc','bt709','-color_primaries','bt709','-color_range','tv','-c:a','aac','-b:a','192k','-movflags','+faststart']
    for k,v in json.loads(sp.check_output(['ffprobe','-v','error','-show_format','-of','json',str(source)]))['format'].get('tags',{}).items():
        if k.lower()=='aigc':cmd+=['-metadata',k+'='+v,'-movflags','+use_metadata_tags']
    cmd.append(str(dest))
    def caption(text):
        size=min(63,round(913/len(text)))
        img=Image.new('RGBA',(1080,125))
        draw=ImageDraw.Draw(img)
        f=ImageFont.truetype(font,size)
        for dy,c,stroke in [(4,'#00000088',5),(0,'#fffdf6',3)]:
            draw.text((540,60+dy),text,font=f,fill=c,anchor='mm',stroke_width=stroke,stroke_fill='#130d09bb')
        return cv.cvtColor(np.array(img),cv.COLOR_RGBA2BGRA)
    labels=[caption(e['caption']) for e in events]
    def smooth(t):
        t=max(0,min(1,t));return t*t*(3-2*t)
    idx=0;tracked=0
    with sp.Popen(cmd,stdin=sp.PIPE) as p:
        for a,b in cuts:
            cap.set(1,a);prev=None;cx=cy=.5
            for j in range(a,b):
                ok,im=cap.read()
                if not ok:raise ValueError('视频解码中断')
                im=cv.resize(im,(1080,1920))
                small=cv.cvtColor(cv.resize(im,(180,320)),cv.COLOR_BGR2GRAY)
                active=next((k for k,e in enumerate(events) if e['in']<=idx<e['out']),None)
                if active is not None:
                    e=events[active]
                    if e['move']=='follow':
                        if prev is not None:
                            diff=cv.absdiff(small,prev)
                            if 1<diff.mean()<19:
                                y,x=np.where(diff[65:235,22:158]>25)
                                if len(x)>75:
                                    cx=.91*cx+.09*(x.mean()+22)/180;cy=.91*cy+.09*(y.mean()+65)/320;tracked+=1
                        z=1+.127*smooth((idx-e['in'])/(fps*.52))*smooth((e['out']-1-idx)/(fps*.40))
                        im=cv.warpAffine(im,cv.getRotationMatrix2D((cx*1080,cy*1920),0,z),(1080,1920))
                    patch=labels[active];alpha=patch[:,:,3:].astype('f')/255
                    dst=im[1350:1475];dst[:]=dst*(1-alpha)+patch[:,:,:3]*alpha
                prev=small;idx+=1;p.stdin.write(im.tobytes())
        p.stdin.close()
        if p.wait():raise ValueError('编码失败')
    cap.release();wav.unlink()
    cap=cv.VideoCapture(str(dest));tiles=[];count=0
    while True:
        ok,im=cap.read()
        if not ok:break
        if count%max(1,fps//2)==0:tiles.append(cv.resize(im,(152,270)))
        count+=1
    cap.release()
    if count!=total or abs(len(pcm(dest))/48000-total/fps)>.05:raise ValueError('音画长度异常')
    while len(tiles)%6:tiles.append(tiles[0]*0)
    (out/'review.jpg').write_bytes(cv.imencode('.jpg',np.vstack([np.hstack(tiles[i:i+6]) for i in range(0,len(tiles),6)]))[1])
    return dict(cuts=cuts,frames=total,fps=fps,music_start=delay/fps if music else None,tracked=tracked,events=events,file=str(dest))
if __name__=='__main__':
    cfg=read(Path(sys.argv[1]));out=Path(cfg['out'])
    if cfg['op'] in ('survey','journey'):
        import journey
        if cfg['op']=='survey':save(out/'index.json',journey.survey(cfg))
        else:save(out/'report.json',journey.render(cfg))
    elif cfg['op']=='production':
        import transfer_edit
        save(out/'report.json',transfer_edit.render(cfg,out))
    elif cfg['op']=='reverse':
        import reverse_cut
        save(out/'index.json',reverse_cut.inspect(cfg,out))
    elif cfg['op']=='migrate':
        import transfer_edit
        save(out/'report.json',transfer_edit.render(cfg,out))
    elif cfg['op']=='observe':
        import studio
        save(out/'index.json',studio.observe(cfg,out))
    elif cfg['op']=='perform':
        import studio
        save(out/'report.json',studio.perform(cfg,out))
    elif cfg['op']=='scan':
        save(out/'index.json',prepare(cfg['reference'],cfg['target'],out))
    else:
        ev=build(read(out/'index.json'),cfg['choices'])
        save(out/'report.json',compose(cfg['target'],cfg.get('music'),cfg['font'],ev,out))
