"""zhenxuv / local media operations. No shell evaluation."""
import grading,voice,soundtrack,sound_design
import handoff,accelerate,render_book
import time,motion,transcript,media_color,continuity
from composition import RATIOS,LAYOUTS,OVER,CORNERS,GUIDE as LAYOUT_GUIDE,size,geometry,extra,compose
from concurrent.futures import ThreadPoolExecutor,as_completed
import os,re,json,math,shutil,subprocess,struct,tempfile,uuid,hashlib,sys
from pathlib import Path
from functools import lru_cache
from array import array
ROOT=Path(__file__).resolve().parents[1]
def ai_python():
    import host
    return host.ai_python(ROOT)
if sys.platform=='darwin':
    import host
    host.media_path()
if (ROOT/'bin').is_dir():os.environ['PATH']=str(ROOT/'bin')+os.pathsep+os.getenv('PATH','')
EXT={'.mov','.mp4','.m4v','.webm','.mkv','.avi','.wav','.mp3','.m4a','.aac','.flac','.ogg'}
FORMATS='mov,matroska,webm,avi,flv,mpegts,mpeg,asf,ogg,wav,mp3,aac,flac,aiff'
RESTRICT=['-protocol_whitelist','file','-format_whitelist',FORMATS]
def cmd(args,cwd=None,timeout=1800):
    try:
        cp=subprocess.run([str(x) for x in args],stdout=subprocess.PIPE,stderr=subprocess.PIPE,cwd=cwd,timeout=timeout,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    except FileNotFoundError as e:raise ValueError('缺少程序 '+str(args[0])+'，请检查安装和 PATH') from e
    if cp.returncode:raise ValueError(cp.stderr.decode('utf-8','replace')[-850:] or '媒体处理失败')
    return cp.stdout
def ff(*args,cwd=None):
    return cmd([shutil.which('ffmpeg') or 'ffmpeg','-nostdin','-hide_banner','-v','error','-y',*args],cwd)
def media(path,ext=EXT):
    p=Path(path).expanduser()
    if not p.is_absolute() or str(p).startswith(('\\\\','//')):raise ValueError('仅支持用户指定的本机绝对路径')
    p=p.resolve(strict=True)
    if not p.is_file() or p.suffix.lower() not in ext or str(p).startswith(('\\\\','//')):raise ValueError('不支持的素材类型')
    return p
def probe(p):
    return media_color.probe(p)
def digest(obj):return hashlib.sha256(json.dumps(obj,sort_keys=True,ensure_ascii=False).encode()).hexdigest()[:20]
def number(val,a,b):
    if type(val) not in (float,int) or not math.isfinite(val) or not a<=val<=b:raise ValueError('数字超出范围 %s – %s'%(a,b))
    return round(val,4)
def label(s,n=100):
    if not isinstance(s,str) or len(s)>n:raise ValueError(f'文本上限 {n} 字')
    return ' '.join(s.split())
def srt(p):
    if p.stat().st_size>8000000:raise ValueError('字幕过大')
    raw=p.read_text(encoding='utf-8-sig')
    stamp=r'((?:\d+:)?\d{1,2}:\d{2}[.,]\d{1,3})'
    def sec(s):
        x=0
        for k in s.replace(',','.').split(':'):x=60*x+float(k)
        return round(x,3)
    rows=[]
    for block in re.split(r'\n\s*\n',raw):
        m=re.search(stamp+r'\s*-->\s*'+stamp+r'[^\n]*\n(.+)',block,re.S)
        if m:rows.append(dict(start=sec(m[1]),end=sec(m[2]),text=label(re.sub('<[^>]+>','',m[3]),400)))
    if not rows:raise ValueError('未找到字幕时间码')
    return rows
def audio_scan(p,m,raw=None):
    if not m['audio']:return [],[]
    if raw is None:raw=ff(*RESTRICT,'-i',p,'-vn','-ac','1','-ar','4000','-f','s16le','pipe:1')
    pcm=array('h',raw);levels=[]
    for i in range(0,len(pcm),80):
        buf=pcm[i:i+80];levels.append(math.sqrt(sum(x*x for x in buf)/len(buf))/32768)
    if not levels:return [],[]
    # Compact 100 ms measurements using the PCM already decoded for the waveform.
    m['voice_levels']=[]
    for i in range(0,len(pcm),400):
        buf=pcm[i:i+400]
        energy=sum(v*v for v in buf)/(len(buf)*32768**2)
        peak=100*sum(abs(v)>=32440 for v in buf)/len(buf)
        m['voice_levels'].append([round(10*math.log10(max(1e-10,energy)),1),round(peak,2)])
    ordered=sorted(levels);gate=max(.00145,min(.05,ordered[int(len(levels)*.95)]*.23,ordered[len(levels)//10]*3.2))
    spans=[];a=b=None
    for i,k in enumerate(levels):
        if k>gate:
            if a is None:a=i
            b=i+1
        if a is not None and (i-b>7 or i==len(levels)-1):
            if b-a>=3:spans.append([round(a*.02,3),min(round(b*.02,3),m['duration'])])
            a=None
    step=max(1,math.ceil(len(levels)/1600));mx=max(.001,max(levels))
    return [round(100*math.sqrt(max(levels[i:i+step])/mx)) for i in range(0,len(levels),step)],spans
def groups(m,lines,gap,pad,drop,tail=None,keep='last'):
    tail=pad if tail is None else tail
    d=m['duration'];blocks=m['speech'];rows=[]
    if lines:
        end=0
        for c in lines:
            a,b=c['start'],min(d,c['end'])
            if a<end-.05 or b<=max(a,end) or c['end']>d+.25:raise ValueError('字幕重叠或与原片时长不符')
            if a-end>=gap:
                for x,y in blocks:
                    if x>=a:break
                    if min(y,a)-max(x,end)>=.2:rows.append([max(x,end),min(y,a),''])
            rows.append([max(end,a),b,c['text']]);end=b
        if d-end>=gap:
            for x,y in blocks:
                if y-max(x,end)>=.2:rows.append([max(x,end),y,''])
    else:
        for a,b in blocks:
            if rows and a-rows[-1][1]<gap:rows[-1][1]=b
            else:rows.append([a,b,''])
    if not rows:rows=[[0,d,'']]
    result=[];removed=[];last=''
    for i,(a,b,text) in enumerate(rows):
        left=rows[i-1][1] if i else 0;right=rows[i+1][0] if i+1<len(rows) else d
        start=max(left,a-pad) if a-left>=gap else ((a+left)/2 if i else 0)
        stop=min(right,b+tail) if right-b>=gap else ((right+b)/2 if i+1<len(rows) else d)
        val=''.join(x for x in text.lower() if x.isalnum())
        reason=('独立语气词' if re.fullmatch('嗯+|呃+|额+|唔+',val) and b-a<2 else ('相邻重复句' if len(val)>=4 and val==last else ''))
        if reason and drop:
            if reason=='相邻重复句' and keep=='last':
                prev=result.pop();removed.append({'time':prev['start'],'reason':'保留后一遍','text':prev['caption']})
            else:
                removed.append({'time':a,'reason':reason,'text':text});continue
        last=val
        if stop-start<.08:raise ValueError('请合并过短的字幕区间')
        result.append(dict(source=m['id'],start=round(start,3),end=round(stop,3),caption=text))
    if not result:raise ValueError('没有保留片段，请关闭去重重试')
    return result,removed
def thumbs(p,m,folder):
    k=m['id'];name=k+'-'+m['media_key'][:10]+'.jpg'
    if m['w'] and m['color']['state']!='blocked':
        lazy=m.get('proxy_deferred')
        p=verified(m) if lazy else media_color.preview_file(m,folder)
        f='scale=192:108:force_original_aspect_ratio=increase,crop=192:108'
        if lazy:f=media_color.video_chain(m)+','+f
        ff(*RESTRICT,'-ss',m['duration']*.28,'-i',p,'-map','0:'+media_color.stream_id(m) if lazy else '0:v:0',
           '-frames:v','1','-vf',f,'-q:v','3',folder/name)
    else:
        ff('-f','lavfi','-i','color=0x373357:s=192x108','-frames:v','1',folder/name)
    return name
def add_file(p,folder,n):
    tag='A%02d'%n
    m=dict(id=tag,path=str(p),name=p.name,size=p.stat().st_size,mtime=p.stat().st_mtime_ns)
    media_color.setup(m,folder)
    try:m['thumb']=thumbs(p,m,folder)
    except ValueError:
        if not m.get('proxy_deferred'):raise
        media_color.ensure_proxy(m,folder)
        m['thumb']=thumbs(p,m,folder)
    if m.get('proxy_deferred') and m['audio'] and accelerate.enabled():
        m['wave'],m['speech']=accelerate.scan(p,m,folder)
    elif m.get('proxy_deferred') and m['audio']:
        with tempfile.TemporaryDirectory(dir=folder/'cache') as tmp:
            pcm=Path(tmp)/'audio.mov'
            media_color.transcode(dict(m,w=0),p,pcm)
            m['wave'],m['speech']=audio_scan(pcm,m)
    else:m['wave'],m['speech']=audio_scan(media_color.preview_file(m,folder) if m.get('proxy') else p,m)
    return m
def verified(m):
    p=media(m['path'])
    if (p.stat().st_size,p.stat().st_mtime_ns)!=(m['size'],m['mtime']):raise ValueError('素材已变化，请重新导入 '+m['name'])
    return p
def normalize(seq,pool,ratio='9:16'):
    import attention,timeline
    if not isinstance(seq,list) or not 1<=len(seq)<=500:raise ValueError('时间轴需有 1–500 个片段')
    out=[];pos=0;prev_corner=None
    for i,c in enumerate(seq):
        if set(c)-set('id source start end caption title fit style zoom x y volume overlay overlay_start layout items labels corner motion attention grade voice music sfx lex timing lex_source _line _phase loop caption_window voice_window screen_window manual_motion story_line'.split()):raise ValueError('未知镜头字段')
        c=dict(c)
        att=attention.clean(c['attention']) if c.get('attention') else None
        if att:
            c['attention']=att
            c,_=attention.solve_shot(c,pool,ratio,prev_corner)
        m=pool[c['source']];a=number(c.get('start',0),0,m['duration']);b=number(c.get('end',m['duration']),a,m['duration'])
        if b-a<.0799:raise ValueError('片段短于 0.08 秒')
        o=c.get('overlay','');mode=c.get('layout','cover' if o else 'solo')
        if mode not in LAYOUTS or bool(o)!=(mode in OVER):raise ValueError('录屏与布局不匹配，请同时指定 overlay 和 layout')
        if not m['w'] and mode not in ('solo','cards','focus','cover','product'):raise ValueError('此构图需要主轨视频')
        if o and not pool[o]['w']:raise ValueError('演示素材必须含画面')
        os0=number(c.get('overlay_start',0),0,pool[o]['duration']-.01) if o else 0
        fit=c.get('fit','auto');style=c.get('style','clean')
        if fit not in ('auto','fill','blur') or style not in ('clean','accent','boxed'):raise ValueError('无效构图或字幕样式')
        if len(label(c.get('title',''),64))>44:raise ValueError('标题请控制在 44 字以内')
        zoom=number(c.get('zoom',1),1,3)
        if zoom==1 and mode in ('focus','product'):zoom=1.75 if mode=='focus' else 1.14
        out.append(dict(**transcript.attach(c,m,a,b),**motion.normalized(c,mode,b-a),**extra(c,mode,label),fit=fit,style=style,id='S%03d'%(i+1),source=m['id'],start=a,end=b,caption=label(c.get('caption',''),400),title=label(c.get('title',''),64),zoom=zoom,x=number(c.get('x',.5),0,1),y=number(c.get('y',.5),0,1),volume=number(c.get('volume',1),0,2),overlay=o,overlay_start=os0,layout=mode))
        for key in timeline.KEYS:
            if key in c:out[-1][key]=list(c[key])
        if c.get('story_line') is True:out[-1]['story_line']=True
        if c.get('manual_motion') and c.get('screen_window'):out[-1]['manual_motion']=True
        runs=out[-1].get('motion',{}).get('_screen_runs')
        if runs:
            intro=out[-1]['motion'].get('_screen_intro',0)
            if (type(intro) is not int or not 0<=intro<=225 or not o or c.get('loop') or len(runs)>4 or
                any(len(r)!=2 or not all(type(i) is int for i in r) or not 0<=r[0]<r[1]<=(pool[o].get('proxy') or {}).get('frames',round(pool[o]['duration']*30)) for r in runs)
                or any(x[1]>y[0] for x,y in zip(runs,runs[1:])) or abs(os0*30-runs[0][0])>.02):
                raise ValueError('录屏跳剪范围已失效，请重新匹配步骤')
        if att:out[-1]['attention']=att
        if c.get('music'):
            music=c['music'];track=soundtrack.validate(pool,music['source'])
            if music['media_key']!=track['media_key'] or music['mood'] not in soundtrack.LEVELS:raise ValueError('配乐状态无效，请重新编导')
            out[-1]['music']=dict(music)
        if c.get('voice'):
            out[-1]['voice']=voice.settings(c['voice']['preset'],c['voice'])
        if c.get('sfx'):
            cleaned_sfx=sound_design.clean_sfx(c['sfx'])
            if cleaned_sfx.get('click_sfx','off')!='off' or cleaned_sfx.get('transition_sfx','off')!='off':
                out[-1]['sfx']=cleaned_sfx
        if c.get('grade'):
            kept=grading.valid_grade(dict(out[-1],grade=c['grade']),pool)
            if kept:out[-1]['grade']=kept
        if mode=='pip':prev_corner=out[-1].get('corner',prev_corner)
        if c.get('_line'):out[-1]['_line']=c['_line']
        if o and c.get('loop'):out[-1]['loop']=True
        pos+=b-a
    if pos>14400:raise ValueError('总时长超过 4 小时')
    for c,(start,end) in zip(out,frames_at(out)):
        timeline.validate_ranges(c,end-start,pool)
    return continuity.bind(out)
def total(seq):return round(sum(c['end']-c['start'] for c in seq),4)
def boxes(c,ratio='9:16'):
    return geometry(c['layout'],*RATIOS[ratio],c.get('corner','bl'))
COMMERCIAL_FONT_CANDIDATES = (
    # Local bundled commercial fonts take priority if supplied under ROOT/'fonts'
    ('fonts/SourceHanSansSC-Bold.otf', 'Source Han Sans SC', 'SIL OFL 1.1'),
    ('fonts/NotoSansSC-Bold.otf', 'Noto Sans SC', 'SIL OFL 1.1'),
    ('fonts/NotoSansSC-Medium.otf', 'Noto Sans SC', 'SIL OFL 1.1'),
    ('fonts/NotoSansSC-VF.ttf', 'Noto Sans SC', 'SIL OFL 1.1'),
    # Installed commercial-free CJK & UI fonts (SIL OFL 1.1 / Free Commercial)
    ('{WIN}/Fonts/SourceHanSansSC-Bold.otf', 'Source Han Sans SC', 'SIL OFL 1.1'),
    ('{WIN}/Fonts/SourceHanSansCN-Bold.otf', 'Source Han Sans CN', 'SIL OFL 1.1'),
    ('{WIN}/Fonts/Noto Sans SC Bold (TrueType).otf', 'Noto Sans SC', 'SIL OFL 1.1'),
    ('{WIN}/Fonts/Noto Sans SC Medium (TrueType).otf', 'Noto Sans SC', 'SIL OFL 1.1'),
    ('{WIN}/Fonts/NotoSansSC-VF.ttf', 'Noto Sans SC', 'SIL OFL 1.1'),
    ('{WIN}/Fonts/Noto Sans SC (TrueType).otf', 'Noto Sans SC', 'SIL OFL 1.1'),
    ('{WIN}/Fonts/HarmonyOS_Sans_SC_Bold.ttf', 'HarmonyOS Sans SC', 'HarmonyOS Sans Free Commercial'),
    ('{WIN}/Fonts/HarmonyOS_Sans_SC_Medium.ttf', 'HarmonyOS Sans SC', 'HarmonyOS Sans Free Commercial'),
    ('{WIN}/Fonts/MiSans-Semibold.ttf', 'MiSans', 'MiSans Free Commercial'),
    ('{WIN}/Fonts/MiSans-Bold.ttf', 'MiSans', 'MiSans Free Commercial'),
    ('{WIN}/Fonts/AlibabaPuHuiTi-3-85-Bold.ttf', 'Alibaba PuHuiTi 3.0', 'Alibaba PuHuiTi Free Commercial'),
    ('{WIN}/Fonts/DejaVuSans-Bold.ttf', 'DejaVu Sans', 'Bitstream Vera Free Commercial'),
    ('{WIN}/Fonts/DejaVuSans.ttf', 'DejaVu Sans', 'Bitstream Vera Free Commercial'),
    ('{WIN}/Fonts/LiberationSans-Bold.ttf', 'Liberation Sans', 'SIL OFL 1.1'),
    ('/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc', 'Noto Sans CJK SC', 'SIL OFL 1.1'),
    ('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc', 'Noto Sans CJK SC', 'SIL OFL 1.1'),
    ('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 'DejaVu Sans', 'Bitstream Vera Free Commercial'),
    ('{HOME}/Library/Fonts/NotoSansSC[wght].ttf', 'Noto Sans SC', 'SIL OFL 1.1'),
    ('{HOME}/Library/Fonts/NotoSansSC-VF.ttf', 'Noto Sans SC', 'SIL OFL 1.1'),
    ('/Library/Fonts/NotoSansSC[wght].ttf', 'Noto Sans SC', 'SIL OFL 1.1'),
    ('/Library/Fonts/Noto Sans SC (TrueType).otf', 'Noto Sans SC', 'SIL OFL 1.1'),
)
FORBIDDEN_NONCOMMERCIAL_FONTS = ('microsoft yahei', 'msyh', 'simhei', 'simsun', 'pingfang', 'hiragino', 'dengxian', 'kaiti', 'fangsong')

def font_info():
    import font_audit
    win = os.getenv('WINDIR', 'C:/Windows')
    home = str(Path.home())
    for rel, family, _ in COMMERCIAL_FONT_CANDIDATES:
        raw = rel.replace('{WIN}', win).replace('{HOME}', home)
        path = Path(raw) if raw.startswith('/') or (len(raw)>1 and raw[1]==':') else ROOT / raw
        if not path.is_file():
            continue
        audit = font_audit.probe(path, family)
        if audit.get('commercial_safe'):
            escaped = path.as_posix().replace('\\', '/').replace(':', '\\:').replace('[', '\\[').replace(']', '\\]')
            return dict(audit, path=str(path), ffmpeg_path=escaped)
    return dict(path='',ffmpeg_path='',family='Sans',license='Unverified',status='review',commercial_safe=False)

def fontpath():
    return font_info()['ffmpeg_path']
def scenes(m,threshold=3.0,minimum=.65):
    if not m['w']:raise ValueError('需要有画面的素材')
    # RGB differences on small frames, compared with a local baseline on both sides.
    fps=min(10,30000/m['duration'])
    raw=ff(*RESTRICT,'-i',verified(m),'-map','0:'+media_color.stream_id(m),'-an','-vf',f'fps={fps},{media_color.video_chain(m)},scale=40:24:flags=area','-pix_fmt','rgb24','-f','rawvideo','pipe:1')
    stride=40*24*3
    scores=[0.];prev=raw[:stride]
    for k in range(stride,len(raw),stride):
        frame=raw[k:k+stride]
        scores.append(sum(abs(a-b) for a,b in zip(frame,prev))/stride);prev=frame
    found=[]
    for i,v in enumerate(scores):
        if v<11:continue
        near=scores[max(0,i-4):i]+scores[i+1:i+5]
        ratio=v/max(2,sum(near)/max(1,len(near)))
        if ratio>=threshold and minimum<=i/fps<=m['duration']-minimum:found.append((v,i))
    cuts=[]
    for v,i in sorted(found,reverse=True):
        t=round(i/fps,3)
        if all(abs(t-other)>=minimum for other in cuts):cuts.append(t)
        if len(cuts)>=499:break
    marks=[0]+sorted(cuts)+[m['duration']]
    return dict(sample_fps=round(fps,3),candidates=[dict(source=m['id'],start=a,end=b) for a,b in zip(marks,marks[1:])],limit_reached=len(cuts)==499)

def frames_at(seq):
    at=0;before=0
    for c in seq:
        at+=round(10000*c['end'])-round(10000*c['start'])
        cur=(at*30+5000)//10000
        yield before,cur
        before=cur

def wrap(text,width):
    import unicodedata
    def units(s):return sum(1 if unicodedata.east_asian_width(k) in ('F','W') else .57 for k in s)
    lines=[];buf=''
    for token in re.findall(r"[a-zA-Z0-9']{1,12}|\s+|.",text):
        if buf and units(buf+token)>width and token not in '，。！？、：；,.!?':
            lines.append(buf.strip());buf=''
        buf+=token
    if buf.strip():lines.append(buf.strip())
    return lines

from spoken import cues,baseline,jianying_size

def subtitles(seq):
    def stamp(f):
        seconds,ms=divmod(round(f*1000/30),1000);minutes,sec=divmod(seconds,60);h,mins=divmod(minutes,60)
        return f'{h:02}:{mins:02}:{sec:02},{ms:03}'
    entries=[]
    for c,(a,b) in zip(seq,frames_at(seq)):
        for x,y,txt in cues(c,b-a):
            entries.append(f'{len(entries)+1}\n{stamp(a+x)} --> {stamp(a+y)}\n{txt}\n')
    return '\n'.join(entries)

def audit(seq):
    flags=[]
    for c in seq:
        d=c['end']-c['start']
        if d<.32:flags.append(dict(id=c['id'],reason='镜头短于 0.32 秒'))
        if len(c['caption'])/d>9:flags.append(dict(id=c['id'],reason='字幕超过每秒 9 字'))
        if c['zoom']>1.75:flags.append(dict(id=c['id'],reason='大幅放大，请核对边缘'))
    return flags

def workers(count,heavy=False):
    cpus=os.cpu_count() or 2
    if not accelerate.enabled():
        limit=max(1,min(4,cpus//4 or 1))
        if os.name=='nt':
            try:
                import ctypes
                info=(ctypes.c_ulonglong*8)();info[0]=64
                if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(info)):
                    limit=min(limit,max(1,info[2]//(1024**3)))
            except Exception:pass
        elif sys.platform=='darwin':
            try:
                mem=int(subprocess.check_output(['sysctl','-n','hw.memsize'],text=True).strip())
                limit=min(limit,max(1,mem//(1024**3)))
            except Exception:pass
        setting=os.environ.get('FRAME_WORKERS','')
        if setting in ('1','2','3','4'):limit=min(limit,int(setting))
        return max(1,min(count,limit,2 if heavy else 4))
    tier=('heavy' if heavy else 'medium') if isinstance(heavy,bool) else str(heavy)
    if tier=='light':
        cpu_cap=min(8,max(2,cpus//2))
        mem_per_worker=240*(1024**2)
    elif tier=='heavy':
        cpu_cap=min(3,max(1,cpus//4))
        mem_per_worker=850*(1024**2)
    else:
        cpu_cap=min(6,max(2,(cpus*3)//8))
        mem_per_worker=420*(1024**2)
    limit=cpu_cap
    if os.name=='nt':
        try:
            import ctypes
            info=(ctypes.c_ulonglong*8)();info[0]=64
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(info)):
                avail=max(0,int(info[2])-384*(1024**2))
                # Windows caches file pages in Standby; guarantee at least 2 workers on >=8GB machines unless heavy.
                floor_w=1 if tier=='heavy' or info[1]<6*(1024**3) else 2
                limit=min(limit,max(floor_w,avail//mem_per_worker))
        except Exception:pass
    elif sys.platform=='darwin':
        try:
            mem=int(subprocess.check_output(['sysctl','-n','hw.memsize'],text=True).strip())
            avail=max(0,mem-384*(1024**2))
            floor_w=1 if tier=='heavy' or mem<6*(1024**3) else 2
            limit=min(limit,max(floor_w,avail//mem_per_worker))
        except Exception:pass
    setting=os.environ.get('FRAME_WORKERS','').strip()
    if setting.isdigit() and 1<=int(setting)<=16:
        limit=min(limit,int(setting))
    return max(1,min(max(1,count),limit))

def fingerprint(path):
    t=path.stat()
    return [t.st_size,t.st_mtime_ns]

def reusable(folder,key):
    path=folder/'cache'/('done-'+key+'.json')
    try:
        record=json.loads(path.read_text('utf8'))
        name=record['name']
        if not re.fullmatch(r'(master|preview)-[a-f0-9]{10}\.mp4',name):return
        if (record['stamp']==fingerprint(folder/name) and record['info']['w'] in (540,720,960,1080,1440,1920)
                and record.get('sha256')==media_color.sha256(folder/name)):return name,record['info']
    except (OSError,KeyError,ValueError,TypeError):pass

RENDER_REV='M12.2-'+render_book.code_id()[:20]
@lru_cache(8)
def _font_sha(p,size,mtime):
    return media_color.sha256(p)
def render_identity():
    info=font_info()
    if not info.get('path'):
        raise ValueError('缺少可商用中文字体。请安装 Noto Sans SC 或思源黑体，不要使用苹方。')
    p=Path(info['path'])
    return [RENDER_REV,list(map(list,media_color.binaries())),_font_sha(p,*fingerprint(p))]

def _verified_shot(path):
    """Never promote unchecked cached media into a delivery."""
    try:
        stamp=path.with_suffix('.mov.sha256').read_text('ascii')
        return path.stat().st_size>0 and stamp==media_color.sha256(path)
    except (OSError,ValueError):return False

def stamp_sdr(path):
    """ffmpeg 9 on macOS writes matrix/range but drops primaries and transfer unless the VUI is rewritten."""
    if sys.platform!='darwin':
        return
    path=Path(path)
    tagged=path.with_name(path.stem+'.colr'+path.suffix)
    try:
        ff('-i',path,'-map','0','-c','copy','-bsf:v','h264_metadata=colour_primaries=1:transfer_characteristics=1:matrix_coefficients=1:video_full_range_flag=0','-movflags','+faststart',tagged)
        os.replace(tagged,path)
    finally:
        tagged.unlink(missing_ok=True)

def _store_shot(staged,path):
    stamp_sdr(staged)
    digest_hex=media_color.sha256(staged)
    stamp=staged.with_suffix('.mov.sha256')
    stamp.write_text(digest_hex,'ascii')
    os.replace(staged,path)
    os.replace(stamp,path.with_suffix('.mov.sha256'))
    return digest_hex

def _sparse_hdr(pool,seq,assets):
    """Short selections from long HDR originals benefit from reusing master shots.

    Stay on the full-proxy path for composites, masked footage, unresolved
    colors and motion. Simple static captions and other SDR shots are fine.
    """
    if os.environ.get('FRAME_SHOT_PREVIEW')=='0':return False
    if any(c['layout'] not in ('solo','clean') or c.get('overlay') or c.get('motion')
           or c.get('attention') or c.get('grade')
           or c.get('_early') or c.get('_enter') or c.get('_return') for c in seq):return False
    if any(m.get('masked') or not m.get('w') or not m.get('timing')
           or m.get('color',{}).get('state')!='ready' for m in (pool[k] for k in assets)):return False
    cold={k for k in assets if pool[k].get('proxy_deferred') and not pool[k].get('proxy')
          and pool[k]['color']['route']=='tone_map'}
    if not cold:return False
    selected=total([c for c in seq if c['source'] in cold])
    return selected*3<=sum(pool[k]['duration'] for k in cold)

def _shot_preview(pool,c,cache,width,frames,ratio,previous):
    # Match master seeks, VFR rounding, color transforms, zoom and PCM exactly.
    # Only this derived 540p file has a new key. The ordinary 1080p shot is the
    # same file a cold final render would have generated from the original.
    master,_=shot(pool,c,cache,1080,frames,ratio,previous)
    path=cache/(digest(['shot-preview-1',master.name,width]) + '.mov')
    if _verified_shot(path):return path,True
    W,H=size(ratio,width)
    with tempfile.TemporaryDirectory(dir=cache) as tmp:
        staged=Path(tmp)/'preview.mov'
        ff('-xerror','-threads','2','-i',master,'-map','0:v:0','-map','0:a:0','-filter_threads','2',
           '-vf',f'scale={W}:{H}:flags=bicubic,setsar=1,'+media_color.STAMP,
           '-c:v','libx264','-preset','veryfast','-threads','4','-crf','22','-pix_fmt','yuv420p',
           '-c:a','copy','-map_metadata','-1',*media_color.OUTPUT,staged)
        _store_shot(staged,path)
    return path,False

def shot(pool,c,cache,width,frames,ratio="9:16",previous=None,clean=None,lookup=False,reused_video=None,hw_encode=False,encoder=None):

    duration=round(c['end']-c['start'],4);d=frames/30
    m=pool[c['source']];o=pool.get(c['overlay']);p=verified(m);q=verified(o) if o else None
    W,H=size(ratio,width)
    extra=pool[c['_early']['screen']]['media_key'] if c.get('_early') else None
    if previous and (c.get('_enter') or c.get('_return')):
        extra=[extra,pool[previous['source']]['media_key']]
    prior=pool[previous["overlay"]] if previous and previous["overlay"] else None
    enc_args,enc_name=encoder or accelerate.video_encoder_args(width,hw_encode=hw_encode)
    if enc_name!='libx264':clean=None
    enc_tag=enc_name if enc_name!='libx264' else None
    identity=render_identity()
    key=digest([identity,enc_args,continuity.REV,media_color.REV,extra,previous,prior and prior["media_key"],ratio,width,frames,{k:v for k,v in c.items() if k not in ('id','voice','music','sfx')},m['media_key'],o and o['media_key'],bool(m.get('_proxy_view'))]+([enc_tag] if enc_tag else []))
    path=cache/(key+'.mov')
    if lookup:return path
    if _verified_shot(path):return path,True
    # Absolute cut positions are report metadata. Sample offsets and voice fades
    # change PCM only. Preserve all visual transition dependencies.
    picture={k:v for k,v in c.items() if k not in ('id','voice','music','sfx','volume','voice_window',
             '_audio_start','_audio_duration','_join_in','_join_out')}
    for edge in ('_enter','_return','_early'):
        if picture.get(edge):picture[edge]={k:v for k,v in picture[edge].items() if k!='boundary'}
    visual=digest(['visual-2',identity,enc_args,continuity.REV,media_color.REV,extra,previous,prior and prior['media_key'],
                   ratio,width,frames,picture,
                   m['media_key'],o and o['media_key'],bool(m.get('_proxy_view'))]+([enc_tag] if enc_tag else []))
    if clean:
        clean=shot(pool,clean[0],cache,width,frames,ratio,clean[1],lookup=True)
        if clean==path or _verified_shot(clean):clean=None
    with tempfile.TemporaryDirectory(dir=cache) as td:
        td=Path(td)
        args=[*RESTRICT,'-threads','2','-ss',c['start'],'-t',duration,'-i',p]
        if o:args += [*RESTRICT,'-threads','2',*(['-stream_loop','-1'] if c.get('loop') else []),'-ss',c['overlay_start'],'-t',d+.2,'-i',q]
        if c.get('motion'):
            args=['-f','rawvideo','-pix_fmt','rgb24','-video_size',f'{W}x{H}','-framerate',30,'-i','pipe:0']
            if m['audio']:args.extend([*RESTRICT,'-threads',1,'-ss',c.get('_audio_start',c['start']),'-t',c.get('_audio_duration',duration),'-i',p])
        if not c.get('motion'):
            m=grading.view(m,c,'main',td)
            o=grading.view(o,c,'overlay',td)
        parts,prev=compose(c,m,o,W,H,frames,args,td,fontpath(),wrap,cues)
        parts.append(f'[{prev}]trim=end_frame={frames},setpts=PTS-STARTPTS,format=yuv420p[v]')
        if m['audio']:af='[0:a:0]aresample=48000:async=1:first_pts=0,aformat=channel_layouts=stereo,volume='+str(c['volume'])+',apad'
        else:af='anullsrc=r=48000:cl=stereo'
        # Never dip a continuous voice solely because the composition or subtitle changed.
        fade_in='' if c.get('_join_in') else ',afade=t=in:d=0.006'
        fade_out='' if c.get('_join_out') else f',afade=t=out:st={d-.008}:d=0.007'
        from timeline import voice_filter
        parts.append(af+f',atrim=duration={d}'+voice_filter(c.get('voice_window'),frames*1600)+fade_in+fade_out+'[a]')
        if enc_name=='h264_copy':
            try:
                ff(*RESTRICT,'-i',p,'-filter_complex_threads',1,'-filter_complex',parts[-1],
                   '-map','0:v:0','-map','[a]','-c:v','copy','-c:a','pcm_s16le','-ar',48000,
                   '-video_track_timescale',90000,'-map_metadata','-1','out.mov',cwd=td)
                clip=probe(td/'out.mov')
                if int(clip['stream'].get('nb_frames') or 0)!=frames:
                    raise ValueError('原帧复用后帧数不符')
                _store_shot(td/'out.mov',path)
                if reused_video is not None:reused_video.append(c['id'])
                return path,False
            except (OSError,ValueError) as exc:raise EncoderFailed(enc_name) from exc
        if not clean and accelerate.remux(cache,visual,td,m,c,parts[-1],duration):
            _store_shot(td/'out.mov',path)
            if reused_video is not None:reused_video.append(c.get('id'))
            return path,False
        if c.get('motion') and m['audio']:parts[-1]=parts[-1].replace('[0:a:0]','[1:a:0]')
        def _build_cmd(v_enc):
            cmd_l=[*args,'-filter_complex_threads','2','-filter_complex',';'.join(parts),'-map','[v]','-map','[a]',*v_enc,'-c:a','pcm_s16le','-ar','48000','out.mov']
            cmd_l[-1:-1]=['-map_metadata','-1',*media_color.OUTPUT]
            return cmd_l
        command=_build_cmd(enc_args)
        try:
            if c.get('motion'):
                motion.stream(pool,c,previous,frames,W,H,command,td,dual=bool(clean))
                if clean and (td/'clean.mov').is_file():_store_shot(td/'clean.mov',clean)
            else:ff(*command,cwd=td)
        except (ValueError,OSError,RuntimeError,subprocess.SubprocessError) as exc:
            if enc_name=='libx264':raise
            if encoder is not None:raise EncoderFailed(enc_name) from exc
            return shot(pool,c,cache,width,frames,ratio,previous,reused_video=reused_video,
                        encoder=accelerate.video_encoder_args(width,force_cpu=True))
        shot_sha=_store_shot(td/'out.mov',path)
        accelerate.link(cache,visual,path,shot_sha)
    return path,False
def measure(inputs,target,cwd=None):
    opts=f'loudnorm=I={target}:TP=-1.8:LRA=9'
    raw=subprocess.run([str(x) for x in [shutil.which('ffmpeg') or 'ffmpeg','-nostdin','-hide_banner','-nostats',*inputs,'-vn','-af',opts+':print_format=json','-f','null','-']],cwd=cwd,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,timeout=1800,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    t=raw.stderr.decode('utf8','replace')
    if raw.returncode or '"input_i"' not in t:raise ValueError('响度分析失败 '+t[-300:])
    data=json.loads(t[t.rindex('{'):t.rindex('}')+1])
    def field(name):
        x=float(data[name]);return x if math.isfinite(x) else None
    metrics={'lufs':field('input_i'),'peak':field('input_tp')}
    if not all(field(k) is not None for k in ('input_i','input_tp','input_lra','input_thresh','target_offset')):return metrics,'anull'
    return metrics,opts+(':measured_I={input_i}:measured_TP={input_tp}:measured_LRA={input_lra}:measured_thresh={input_thresh}:offset={target_offset}:linear=true').format(**data)

import subprocess
class EncoderFailed(RuntimeError):pass

def render(pool,seq,folder,width,progress,on_shot,target=-16,ratio="9:16",prepare_draft=False,hw_encode=False,quick_copy=False):
    start=time.perf_counter()
    args=(pool,seq,folder,width,progress,on_shot,target,ratio,prepare_draft,hw_encode)
    with render_book.lease(render_book.book(folder)):
        options=dict(width=width,target=target,ratio=ratio,prepare_draft=prepare_draft,hw_encode=hw_encode,quick_copy=quick_copy,identity=render_identity())
        run=render_book.Run(folder,render_book.plan_for(pool,seq),options)
        try:
            for ref in {k for c in seq for k in (c['source'],c.get('overlay'),c.get('music',{}).get('source')) if k}:
                if width!=1080 and media_color.sha256(verified(pool[ref]))!=pool[ref]['sha256']:raise ValueError('原始素材校验失败，请重新导入')
            name,info=_attempt(args,start,quick_copy,run)
            run.finish(name,info)
            return name,info
        except BaseException:
            run.save(state='interrupted')
            raise

def _attempt(args,start,quick_copy,run):
    try:return _render(*args,quick_copy=quick_copy,run=run)
    except EncoderFailed as e:
        # Restart on one codec. Never concatenate mixed streams or alias CPU and HW caches.
        run.save(shots={})
        name,info=_render(*args,force_cpu=True,run=run)
        info['speed'].update(fallback_from=str(e),seconds=round(time.perf_counter()-start,3))
        return name,info

def _render(pool,seq,folder,width,progress,on_shot,target=-16,ratio="9:16",prepare_draft=False,hw_encode=False,force_cpu=False,quick_copy=False,run=None):
    cache=folder/'cache';cache.mkdir(exist_ok=True)
    start=time.perf_counter()
    grading.verify(seq,pool,folder)
    seq=handoff.prepare(seq,pool,ratio)
    bounds=list(frames_at(seq));n=len(seq)+3
    assets=sorted({m for c in seq for m in (c['source'],c['overlay']) if m})
    preview=width!=1080
    source_pool=pool
    # Explicitly opt into one CPU master pass for an already decided edit.
    # Only finalized, verified sources, with any masks baked by the normal media path.
    reuse_master=preview and not hw_encode and os.getenv('FRAME_MASTER_FIRST')=='1' and all(
        pool[k].get('color',{}).get('state')=='ready' for k in assets)
    sparse=preview and not reuse_master and _sparse_hdr(pool,seq,assets)
    if sparse:
        # A valid full proxy from another local project is cheaper still.
        # If a sibling cache is corrupt, stay on the source-shot path.
        for ref in assets:
            m=pool[ref]
            if m.get('proxy_deferred') and m['color']['route']=='tone_map':
                media_color.ensure_proxy(m,folder,cache_only=True)
        sparse=_sparse_hdr(pool,seq,assets)
    sparse=sparse or reuse_master
    pool=media_color.working_pool(pool,assets,folder,preview and not sparse)
    speech=None
    if voice.enabled(seq) or soundtrack.enabled(seq) or sound_design.enabled(seq):
        progress(0,n,'分析口播 · 降噪、音效与响度平衡')
        stem,speech=voice.bundle(source_pool,seq,folder,target)
        dialogue=stem
        beats_list=None
        if soundtrack.enabled(seq):
            stem,speech=soundtrack.mix(source_pool,seq,folder,stem,speech,target)
            m_ref=next((c['music']['source'] for c in seq if c.get('music')),None)
            if m_ref and any(c.get('music',{}).get('beat_sync') for c in seq):
                beats_list=sound_design.detect_beats(source_pool,m_ref,folder,duration=max(2.0,speech['samples']/48000)).get('beats')
        if sound_design.enabled(seq):
            sfx_wav,sfx_meta=sound_design.build_sfx_stem(source_pool,seq,folder,speech['samples'],ratio,speech_wav=dialogue,beats=beats_list)
            if sfx_wav:
                stem,speech=sound_design.mix_with_stem(folder,stem,speech,sfx_wav,sfx_meta,target)
            else:
                speech=dict(speech,sfx=sfx_meta)
    chosen=accelerate.video_encoder_args(width,hw_encode=hw_encode,force_cpu=force_cpu or sparse)
    if quick_copy and width==1080 and not force_cpu:chosen=([],'h264_copy')
    _,active_enc=chosen
    key=digest([render_identity(),chosen,continuity.REV,media_color.REV,ratio,width,target,prepare_draft,seq,[pool[ref]['media_key'] for ref in assets]]+([voice.REV,speech['sha256'],target] if speech else [])+([active_enc] if active_enc!='libx264' else []))
    if sparse:key=digest(['shot-preview-1',key])
    def details(name):
        return dict(media_report=media_color.render_log(pool,assets,folder,name,preview and not sparse,grading.report(seq)),
                    preview_source='master_shots' if sparse else 'proxy' if preview else None,
                    proxy_hits=sum(bool(pool[k].get('_proxy_hit')) for k in assets),
                    color_pending=[k for k in assets if pool[k]['color']['state']=='pending'])
    hit=reusable(folder,key)
    if hit:
        name,info=hit
        progress(n,n,'复用已校验的输出')
        return name,dict(info,**details(name),speed=dict(seconds=round(time.perf_counter()-start,3),cached=len(seq),workers=0,encoder=active_enc,output_reused=True,audio_reused=True))
    audio_key=digest(['voice-06',RENDER_REV,continuity.REV,media_color.REV,'audio',width,target if width==1080 else None,[(c.get('_audio_start'),c.get('_audio_duration'),pool[c['source']]['sha256'],pool[c['source']]['tools'],c['start'],c['end'],c['volume'],c.get('voice_window'),c.get('_join_in'),c.get('_join_out'),b-a) for c,(a,b) in zip(seq,bounds)]])
    if sparse:audio_key=digest(['shot-preview-1',audio_key])
    audio_hit=None if speech else reusable(folder,audio_key)
    unique={};paths=[None]*len(seq)
    for i,(c,(a,b)) in enumerate(zip(seq,bounds)):
        group=digest([motion.adjacent(seq,i),b-a,{k:v for k,v in c.items() if k!='id'}])
        unique.setdefault(group,[]).append(i)
    heavy_assets=any(pool[k]['w']*pool[k]['h']>4200000 for k in assets)
    parallel=workers(len(unique),'heavy' if heavy_assets else ('light' if preview else 'medium'))
    hits=done=0
    copied_video=[]
    stripped=draft_sequence(seq) if prepare_draft and not preview else None
    def work(i):
        c=seq[i];a,b=bounds[i]
        if sparse:return _shot_preview(pool,c,cache,width,b-a,ratio,motion.adjacent(seq,i))
        pair=None
        s=c.get('motion')
        if stripped and s and 'pack' not in s and not s.get('columns') and not c.get('_phase'):
            prev=motion.adjacent(seq,i)
            if not prev or not any(k in prev['motion'] for k in ('pack','columns')):
                pair=(stripped[i],motion.adjacent(stripped,i))
        return shot(pool,c,cache,width,b-a,ratio,motion.adjacent(seq,i),clean=pair,reused_video=copied_video,hw_encode=hw_encode,encoder=chosen)
    progress(0,n,f'开始合成 · {parallel} 路并行')
    with ThreadPoolExecutor(max_workers=parallel) as ex,ThreadPoolExecutor(max_workers=2) as still_pool:
        tasks={ex.submit(work,ix[0]):ix for ix in unique.values()}
        thumbs=[]
        try:
            for future in as_completed(tasks):
                path,cached=future.result()
                ix=tasks[future]
                hits+=len(ix) if cached else len(ix)-1
                for i in ix:
                    paths[i]=path;done+=1
                    if run:run.record(i,path,cached or i!=ix[0])
                    progress(done,n,('复用 ' if cached else '完成 ')+seq[i]['id']+f'  ·  {done}/{len(seq)}')
                    thumbs.append(still_pool.submit(on_shot,i,seq[i],path))
            for t in thumbs:t.result()
        except BaseException:
            for task in tasks:task.cancel()
            raise
    if run:run.save(stage='assembly')
    name=('master-' if width==1080 else 'preview-')+uuid.uuid4().hex[:10]+'.mp4'
    output=folder/name
    with tempfile.TemporaryDirectory(dir=cache) as tmp:
        f=Path(tmp)/'list.txt'
        f.write_text(''.join("file '../"+p.name+"'\nduration "+str((b-a)/30)+'\n' for (a,b),p in zip(bounds,paths)),encoding='ascii')
        inputs=['-f','concat','-safe','0','-i','list.txt']
        progress(n-3,n,'复用已校验音轨' if audio_hit else ('测量整片响度' if width==1080 and target is not None else '对齐音轨'))
        metrics={};chain='anull'
        if not speech and not audio_hit and width==1080 and target is not None:
            metrics,chain=measure(inputs,target,tmp)
        progress(n-2,n,'封装音画 · 48 kHz')
        samples=bounds[-1][1]*1600
        if speech:
            for attempt in range(3):
                adjust=0 if attempt==0 else adjust+min(-.2,-1.45-post['peak'])
                ff(*inputs,'-i',stem.resolve(),'-map','0:v:0','-map','1:a:0','-c:v','copy','-c:a','aac','-b:a','224k',
                   '-ar',48000,'-af',f'volume={adjust}dB,apad,atrim=end_sample={samples},asetpts=N/SR/TB','-movflags','+faststart',output.resolve(),cwd=tmp)
                post,_=measure(['-i',output],-16)
                if post['peak'] is None or post['peak']<=-1:break
            else:raise ValueError('人声音轨真峰值复核未通过')
        elif audio_hit:
            ff(*inputs,'-i',(folder/audio_hit[0]).resolve(),'-map','0:v:0','-map','1:a:0','-c','copy','-movflags','+faststart',output.resolve(),cwd=tmp)
        else:ff(*inputs,'-map','0:v:0','-map','0:a:0','-c:v','copy','-c:a','aac','-b:a','192k','-ar','48000','-af',chain+f',aresample=48000,apad,atrim=end_sample={samples},asetpts=N/SR/TB','-movflags','+faststart',output.resolve(),cwd=tmp)
    progress(n-1,n,'复核音轨和时长')
    stamp_sdr(output)
    info=probe(output)
    v=info['stream']
    if active_enc=='h264_copy' and (int(v.get('nb_frames') or 0)!=bounds[-1][1] or v['avg_frame_rate']!='30/1'):
        raise EncoderFailed(active_enc)
    if ([v.get(k) for k in media_color.FIELDS]!=['bt709','bt709','bt709','tv'] or v['rotation'] or
        v['avg_frame_rate']!='30/1' or v['audio'] is None or v['audio']['sample_rate']!='48000'):
        raise ValueError('导出色彩、旋转或时间基准校验失败')
    if not info['audio'] or (info['w'],info['h'])!=size(ratio,width) or abs(info['duration']-total(seq))>.08:
        raise ValueError('导出时长或音画检查失败')
    info['sound']={}
    if speech:
        sound=voice.summary(speech)
        sound.update(post,aac_gain_db=adjust)
        if target is not None and post['lufs'] is not None and abs(post['lufs']-target)>1:sound['warnings'].append('编码后响度偏离目标，请复听')
        info['sound']=sound
    elif audio_hit:info['sound']=audio_hit[1]['sound']
    elif width==1080:
        post,_=measure(['-i',output],target if target is not None else -16)
        info['sound']=dict(before=metrics.get('lufs'),target=target,**post)
    checksum=media_color.sha256(output)
    for tag in ((key,) if speech else (key,audio_key)):
        stamp=cache/('done-'+tag+'.json')
        temp=cache/(uuid.uuid4().hex+'.tmp')
        temp.write_text(json.dumps(dict(name=name,stamp=fingerprint(output),info=info,sha256=checksum)),encoding='utf8')
        os.replace(temp,stamp)
    info.update(details(name))
    info['speed']=dict(seconds=round(time.perf_counter()-start,3),cached=hits,workers=parallel,encoder=active_enc,video_stream_copies=len(copied_video),output_reused=False,audio_reused=bool(audio_hit or (speech and speech['reused'])))
    return name,info

def draft_sequence(seq):
    return [c if 'pack' in c.get('motion',{}) else dict(c,caption='') for c in seq]

def draft(pool,seq,folder,engine,ratio='9:16',target_lufs=-16,mode='standard',revision=None,progress=None,keyframes=None):
    if keyframes and mode!='editable':raise ValueError('请使用 editable 分轨模式添加关键帧')
    if mode=='editable':
        import editable_draft
        return editable_draft.export(pool,seq,folder,engine,ratio,target_lufs,revision,progress,keyframes)
    if mode!='standard':raise ValueError('无效草稿模式')
    refs=sorted({r for c in seq for r in (c['source'],c['overlay']) if r})
    pool=media_color.working_pool(pool,refs,folder,False)
    W,H=RATIOS[ratio];warnings=[]
    grading.verify(seq,pool,folder)
    seq=handoff.prepare(seq,pool,ratio)
    import build_draft as jy
    target=folder/'Drafts';jobdir=folder/('bundle-'+uuid.uuid4().hex[:8]);mroot=jobdir/'media';mroot.mkdir(parents=True)
    names={};assets={};clips=[];tracks=['演示','口播','人声','标题','字幕']
    def register(m):
        if m['id'] not in names:
            p=verified(m)
            normalize_source=m['w'] and (m['color']['route']!='passthrough' or m['color']['state']=='confirmed'
                or m['stream']['rotation'] or m['timing']['vfr'] or m['stream']['avg_frame_rate']!='30/1')
            key=m['id']+('.mov' if normalize_source else p.suffix.lower());names[m['id']]=key
            if normalize_source:
                media_color.transcode(m,p,mroot/key,proxy=False)
                warnings.append(m['id']+' 已从原片生成全分辨率 Rec.709 草稿素材。')
            else:shutil.copyfile(p,mroot/key)
            assets[key]=dict(w=m['w'],h=m['h'],duration=round(m['duration']*1e6),bytes=(mroot/key).stat().st_size)
        return names[m['id']]
    # Independent baked layers use the same cache as master rendering. Keep captions editable.
    jobs={};lookup={};cache=folder/'cache';cache.mkdir(exist_ok=True)
    styled={v['id'] for v in seq if 'pack' in v.get('motion',{})}
    stripped=draft_sequence(seq)
    if grading.report(seq):warnings.append('已调色镜头按 Rec.709 预合成，独立字幕保留。')
    if styled:warnings.append('动态包装与逐字字幕已合成到对应视频片段，剪映内可裁切。可在 zhenxuv 修改文字和动效后重出。')
    for i,(c,(a,b)) in enumerate(zip(stripped,frames_at(seq))):
        length=(round(b*1000000/30)-round(a*1000000/30))/1e6
        if c.get('voice_window') or c.get('grade') or c.get('motion') or c.get('attention') or (c['overlay'] and not c.get('loop') and c['overlay_start']+length>pool[c['overlay']]['duration']) or c['layout'] not in ('solo','clean','split','cover') or ratio!='9:16' or c['start']+length>pool[c['source']]['duration']+.000001:
            prev=motion.adjacent(stripped,i)
            key=digest([prev,b-a,{k:v for k,v in c.items() if k!='id'}])
            jobs[key]=(c,b-a,prev);lookup[c['id']]=key
    def bake(key):
        c,count,prev=jobs[key]
        return key,shot(pool,c,cache,1080,count,ratio,prev)[0]
    baked={}
    if jobs:
        with ThreadPoolExecutor(max_workers=workers(len(jobs),heavy=True)) as ex:baked=dict(ex.map(bake,jobs))
    pos=0
    for c,(f0,f1) in zip(seq,frames_at(seq)):
        d=round(f1*1000000/30)-pos
        def add(track,kind,file=None,rect=None,t=0,off=0,length=d,vol=0,text='',zoom=1):
            x,y,w,h=rect or [0,0,W,H];m=assets.get(file)
            sx=sy=1
            if m and m['w']:
                fit=min(W/m['w'],H/m['h']);sx=w/(fit*m['w']);sy=h/(fit*m['h'])
            sdy=(c.get('motion') or {}).get('strip_dy',0)
            ty=.6 if track=='标题' else (1-2*baseline(c,W,H) if H/W>1.55 or c.get("story_line") else max(-.88,min(.88,-.68-sdy*2/1920)))
            clips.append(dict(track=track,kind=kind,file=file,rect=[x,y,w,h],start=pos+off,duration=length,length=length,volume=vol,x=(x+w/2)*2/W-1,y=(1-(y+h/2)*2/H) if not text else ty,sx=sx,sy=sy,zoom=zoom,dx=(.5-c['x'])*w*2/W*zoom,dy=(c['y']-.5)*h*2/H*zoom,text=text,hidden=kind=='video' and rect is None,**{'in':t}))
        def add_captions():
            for first,last,txt in cues(c,f1-f0):
                start=round((f0+first)*1000000/30)
                end=round((f0+last)*1000000/30)
                add('字幕','text',text=txt,off=start-pos,length=end-start)
                clips[-1]['size']=jianying_size(txt,W,H)
        m=pool[c['source']];o=pool.get(c['overlay']);r1,r2=boxes(c,ratio)
        if c['id'] in lookup:
            path=baked[lookup[c['id']]]
            filename='scene'+c['id']+'.mov'
            shutil.copyfile(path,mroot/filename)
            assets[filename]=dict(w=W,h=H,duration=d,bytes=path.stat().st_size)
            add('口播','video',filename,(0,0,W,H),vol=1)
            if c['id'] not in styled and c['caption'] and c['layout']!='clean':add_captions()
            if not warnings:warnings.append('复杂构图或非竖屏按镜头预合成，镜头可裁切，字幕独立。')
            pos+=d
            continue
        add('口播' if m['w'] else '人声','video' if m['w'] else 'audio',register(m),r1,round(c['start']*1e6),vol=c['volume'],zoom=1 if o else c['zoom'])
        if o:
            t=round(c['overlay_start']*1e6);offset=0
            while offset<d:
                n=min(d-offset,round(o['duration']*1e6)-t)
                if n<=0 or len(clips)>10000:raise ValueError('录屏区间异常')
                add('演示','video',register(o),r2,t,offset,n,zoom=c['zoom']);offset+=n;t=0
        if c['title'] and c['layout']!='clean':add('标题','text',text=c['title'])
        if c['id'] not in styled and c['caption'] and c['layout']!='clean':add_captions()
        pos+=d
    if voice.enabled(seq) or soundtrack.enabled(seq) or sound_design.enabled(seq):
        stem,speech=voice.bundle(pool,seq,folder,target_lufs)
        gain=1
        beats_list=None
        if soundtrack.enabled(seq):
            _,mix=soundtrack.mix(pool,seq,folder,stem,speech,target_lufs)
            meta=mix['music'];gain=meta['gain']
            tracks.append('配乐')
            filename='music.wav'
            shutil.copyfile(folder/'Voice'/meta['bed'],mroot/filename)
            assets[filename]=dict(w=0,h=0,duration=pos,bytes=(mroot/filename).stat().st_size)
            m_ref=meta.get('source')
            if m_ref and meta.get('beat_sync'):
                beats_list=sound_design.detect_beats(pool,m_ref,folder,duration=max(2.0,speech['samples']/48000)).get('beats')
        sfx_ready=None
        if sound_design.enabled(seq):
            sfx_wav,sfx_meta=sound_design.build_sfx_stem(pool,seq,folder,speech['samples'],ratio,speech_wav=stem,beats=beats_list)
            if sfx_wav and sfx_meta.get('count',0)>0:
                sfx_ready=sfx_wav
                tracks.append('音效')
                shutil.copyfile(sfx_wav,mroot/'sfx.wav')
                assets['sfx.wav']=dict(w=0,h=0,duration=pos,bytes=(mroot/'sfx.wav').stat().st_size)
        # A dedicated stem avoids doubling source audio, including baked shots.
        clips=[x for x in clips if x['kind']!='audio']
        for x in clips:
            if x['kind']=='video':x['volume']=0
        if soundtrack.enabled(seq):add('配乐','audio','music.wav',off=-pos,length=pos,vol=gain)
        if sfx_ready:add('音效','audio','sfx.wav',off=-pos,length=pos,vol=gain)
        filename='dialogue.wav'
        shutil.copyfile(stem,mroot/filename)
        assets[filename]=dict(w=0,h=0,duration=pos,bytes=stem.stat().st_size)
        end=pos
        for c,(f0,f1) in zip(seq,frames_at(seq)):
            pos=round(f0*1000000/30)
            add('人声','audio',filename,t=pos,length=round(f1*1000000/30)-pos,vol=gain)
        pos=end
        warnings.append('已按镜头切分独立 48 kHz 人声轨，视频原声静音。效果已写入 WAV。')
    data=dict(canvas=[W,H],warnings=warnings,format='frame.jy/1',name='Live',tracks=tracks,assets=assets,duration=pos,clips=clips)
    path=jobdir/'job.json';jy.write(path,data)
    return jy.run(path,target,engine)


