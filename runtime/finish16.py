"""Opt-in postprocessing for a finished SDR master. Never edits project state."""
import hashlib,json,math,random,re,subprocess as sp,tempfile
from fractions import Fraction
from pathlib import Path

def consent(a):
    q=re.sub(r'\s+','',a.get('user_request','')).replace('不影响观感','').replace('不要影响画质','')
    negative=r'不|别|勿|测试|假设|示例|介绍|解释|方案|关闭|拒绝|禁止|暂缓|撤销|取消|跳过|避免|没|无须|无需|素材库|重复素材|文件去重|停用|未要求|以后|默认|明确|只有|如果|能否|怎么|如何|吗|[?？]|何时|开关|支持|功能|规则|时再|才启用|之前|上次|下次|是否|不要|算了'
    if (a.get('enabled') is not True or re.search(negative,q)
        or not re.search(r'(?:^|请|给|帮|帮我|给我|抽帧|轻微|做|需要|启用|开启|加|进行|要|把|对|视频|成片|全片|图片|画面|画中画|覆盖|图层|轻度|的|点|用|，|。|、|%)去重(?:$|一下|处理|吧|[，。！、!]|版|并|后|再)',q)):
        raise ValueError('未明确要求本次去重，未执行。请仅引用本次用户肯定指令，不接受偏好、示例和条件句。')
    if '画中画' in q and 'pip' not in a:raise ValueError('请提供画中画范围，避免误处理全片')
    opacity=a.get('opacity',.01)
    if not 0<opacity<=.03:raise ValueError('opacity 必须在 (0,0.03]')
    if 'pip' in a:
        b=a['pip']
        if not (0<=b['start']<b['end'] and 0<=b['x']<b['x']+b['w']<=1 and 0<=b['y']<b['y']+b['h']<=1):
            raise ValueError('画中画坐标或时间越界')
    if 'image' in a:local(a['image'],('.png','.jpg','.jpeg','.webp'))
    elif not a.get('sample',True):raise ValueError('请提供叠图或明确指定 sample=true')
    if 'source' in a:local(a['source'],('.mp4',))

def local(name,ext):
    p=Path(name)
    if not p.is_absolute() or p.anchor.startswith('\\\\') or p.suffix.lower() not in ext or not p.is_file():
        raise ValueError('需要本机绝对路径 '+str(ext))
    return p.resolve()

ff=['ffmpeg','-nostdin','-v','error','-xerror']
def probe(p):
    return json.loads(sp.check_output(['ffprobe','-v','error','-show_streams','-of','json',p]))['streams']

def audit(p):
    # Compare presentation times and compressed audio, including the AAC priming packet.
    streams=probe(p)
    v=next(s for s in streams if s['codec_type']=='video')
    times=sp.check_output(['ffprobe','-v','error','-select_streams','v:0','-show_entries','packet=pts','-of','csv=p=0',p])
    clock=sorted(int(x.split(b',')[0]) for x in times.splitlines() if x)
    fps=Fraction(v['avg_frame_rate'])
    if not 1<=fps<=120 or not clock or clock[0]!=0 or any(abs(t*Fraction(v['time_base'])*fps-i)>.001 for i,t in enumerate(clock)):
        raise ValueError('需要从零开始的恒帧率母版')
    sound=sp.check_output(['ffprobe','-v','error','-select_streams','a','-show_packets','-show_data_hash','sha256','-show_entries','packet=pts_time,duration_time,data_hash','-of','compact',p])
    return len(clock),fps,v['width'],v['height'],hashlib.sha256(sound).hexdigest()

def proxy(p,n):
    import numpy as np
    buf=sp.check_output(ff+['-i',p,'-vf','scale=108:192:flags=area','-an','-pix_fmt','gray','-f','rawvideo','-'])
    return np.frombuffer(buf,'u1').reshape(n,192,108)

def choose(data,fps,lo,hi,seed):
    import numpy as np
    score=[]
    for i in range(0,len(data)-1,100):
        d=np.abs(np.diff(data[i:i+101].astype('f'),axis=0))
        score.extend(d.mean((1,2))+.18*d.reshape(len(d),16,12,9,12).mean((2,4)).max((1,2)))
    candidates=[i for i in range(lo+8,hi-8) if max(score[i-3:i+3])<11 and max(score[i-1:i+1])<6]
    random.Random(seed).shuffle(candidates)
    picks=[]
    for i in candidates:
        if all(abs(i-j)>2.67*fps for j in picks):picks.append(i)
        if len(picks)>=max(1,round((hi-lo)/fps/5)):break
    return sorted(picks)

def export(a,folder):
    import numpy as np
    consent(a)
    src=local(a['source'],('.mp4',))
    streams=probe(src)
    v=next(s for s in streams if s['codec_type']=='video')
    if (v.get('color_space')!='bt709' or v.get('color_range')!='tv' or v.get('color_transfer')!='bt709'
        or v.get('color_primaries')!='bt709' or v.get('pix_fmt')!='yuv420p' or v.get('sample_aspect_ratio','1:1')!='1:1'
        or any(s.get('rotation') for s in v.get('side_data_list',[])) or sum(s['codec_type']=='video' for s in streams)!=1):
        raise ValueError('仅支持标准 SDR BT.709 有限范围、方形像素、无旋转的单视频轨 yuv420p MP4')
    before=audit(src)
    n,rate,W,H,_=before
    if n>18000:raise ValueError('单次最多18000帧')
    fps=float(rate)
    x=y=lo=0
    w,h,hi=W,H,n
    if 'pip' in a:
        b=a['pip']
        x,y,w,h=[2*round(b[k]*s/2) for k,s in zip(('x','y','w','h'),(W,H,W,H))]
        lo,hi=math.ceil(b['start']*fps-1e-6),math.ceil(b['end']*fps-1e-6)
        if min(w,h)<8 or x+w>W or y+h>H or hi>n or lo>=hi:raise ValueError('画中画超出成片范围')
    data=proxy(src,n)
    seed=a.get('seed',random.SystemRandom().getrandbits(32))
    picks=choose(data,fps,lo,hi,seed) if a.get('sample','image' not in a) else []
    if not picks and 'image' not in a:raise ValueError('没有安全抽帧点，保留原片')
    args=ff+['-i',src]
    graph='[0:v]setpts=PTS-STARTPTS[base];'
    if 'pip' in a:graph+=f'[base]split[full][c];[c]crop={w}:{h}:{x}:{y}[region];'
    else:graph+='[base]null[region];'
    if picks:
        sel='+'.join(f'eq(n,{i})' for i in picks)
        graph+="[region]split[orig][tmp];[tmp]tmix=frames=3:weights='1 0 1',trim=start_frame=1,setpts=PTS-STARTPTS[interp];[orig][interp]blend=all_mode=normal:all_opacity=0:enable='"+sel+"'[mix];"
    else:graph+='[region]null[mix];'
    if 'image' in a:
        args+=['-i',local(a['image'],('.png','.jpg','.jpeg','.webp'))]
        graph+=f"[1:v]trim=end_frame=1,scale={w}:{h}:force_original_aspect_ratio=increase:out_color_matrix=bt709:out_range=tv,crop={w}:{h},setsar=1,format=yuv420p[pic];[mix][pic]blend=all_mode=normal:all_opacity={1-a.get('opacity',.01)}[layer];"
    else:graph+='[mix]null[layer];'
    graph+=f"[full][layer]overlay={x}:{y}:enable='between(n,{lo},{hi-1})'[v]" if 'pip' in a else '[layer]null[v]'
    folder.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        dst=Path(tmp)/'check.mp4'
        sp.run(args+['-filter_complex',graph,'-map','[v]','-map','0:a?','-c:a','copy','-c:v','libx264','-preset','veryfast','-crf','14','-pix_fmt','yuv420p','-color_range','tv','-colorspace','bt709','-color_primaries','bt709','-color_trc','bt709','-movflags','+faststart','-movie_timescale','48000',dst],check=True)
        if audit(dst)!=before:raise ValueError('音轨或视频时序校验失败，保留原片')
        out=proxy(dst,n)
        delta=[float(np.abs(o.astype('f')-i).mean()) for o,i in zip(out,data)]
        if np.mean(delta)>2.5 or max(delta)>7:raise ValueError('缩略帧变化过大，保留原片')
        path=folder/(Path(tmp).name+'-轻处理.mp4')
        dst.rename(path)
    return dict(output=str(path),frames=n,fps=str(rate),audio_verified=True,seed=seed,interpolated=picks,
    opacity=a.get('opacity',.01) if 'image' in a else 0,region=[x,y,w,h],interval=[lo,hi],mean_delta=round(float(np.mean(delta)),3))
