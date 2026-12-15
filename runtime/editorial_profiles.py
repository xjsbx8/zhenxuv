"""Portable zhenxuv editorial profiles. Import only text, never run a bundle."""
import json, hashlib, re, zipfile, os, uuid
from pathlib import Path, PurePosixPath
from live_media import ROOT,label,number
from motion import THEMES

HOME=ROOT/'DirectorProfiles'
FIELDS={'name','instructions','profile','description'}
def safe_text(t,n):
    if not isinstance(t,str) or not t.strip() or len(t)>n or any(ord(k)<32 and k not in '\r\n\t' for k in t):
        raise ValueError(f'编导文本须为非空 UTF-8 文本，最多 {n} 字')
    return t.strip()
def parse(text,name):
    s=safe_text(text.replace('\r\n','\n').replace('\r','\n'),16000)
    if s.startswith('{'):
        d=json.loads(s)
    else:
        title=re.search(r'(?m)^(?:name:\s*|#\s+)([^\r\n]+)',s)
        rule=re.findall(r'(?ms)^~~~frame-director\s*\n(.*?)^~~~\s*$|^\x60{3}frame-director\s*\n(.*?)^\x60{3}\s*$',s)
        if len(rule)>1:raise ValueError('每个 Skill 只接受一组 frame-director 配置')
        d=dict(name=title[1].strip(' "’\'') if title else name,instructions=s,profile=json.loads(''.join(rule[0])) if rule else {})
    if not isinstance(d,dict) or set(d)-FIELDS:raise ValueError('仅接受 name、instructions、description、profile')
    profile=d.get('profile',{})
    if not isinstance(profile,dict) or set(profile)-{'theme','pace','max_seconds','avoid','opening','damping','scale','transition','brand_pack'}:
        raise ValueError('profile 含不支持的字段')
    for k,a,b in [('damping',.65,1),('scale',1,3),('transition',0,2),('max_seconds',.1,14400)]:
        if k in profile:number(profile[k],a,b)
    for k,options in [('theme',THEMES),('pace',('brisk','natural','relaxed')),('opening',('result','pain','scene','auto'))]:
        if k in profile and profile[k] not in options:raise ValueError('无效 Skill 字段 '+k)
    if 'brand_pack' in profile:
        import visual
        bp=profile['brand_pack']
        allowed_bp={'template','brand','accent','badge','align','safe','captions','highlight','pop','font_role','spotlight_dim','arrow_style','mascot'}
        if not isinstance(bp,dict) or set(bp)-allowed_bp:
            raise ValueError('无效 brand_pack 字段')
        if 'template' in bp and bp['template'] not in visual.PRESETS:raise ValueError('未知品牌模板')
        if 'captions' in bp and bp['captions'] not in visual.CAPTION_MODES:raise ValueError('无效品牌字幕模式')
        if 'highlight' in bp and bp['highlight'] not in visual.HIGHLIGHT_MODES:raise ValueError('无效品牌关键词高亮模式')
        if 'pop' in bp and bp['pop'] not in visual.POP_MODES:raise ValueError('无效品牌花字策略')
        if 'font_role' in bp and bp['font_role'] not in visual.FONT_ROLES:raise ValueError('无效品牌字体角色')
        if 'arrow_style' in bp and bp['arrow_style'] not in visual.ARROW_STYLES:raise ValueError('无效品牌箭头样式')
        if 'mascot' in bp and bp['mascot'] not in ('wave','nod','float','off'):raise ValueError('无效品牌吉祥物设置')
        if 'align' in bp and bp['align'] not in ('left','center'):raise ValueError('无效品牌对齐设置')
        if 'badge' in bp and not isinstance(bp['badge'],bool):raise ValueError('badge 须为布尔值')
        visual.clean(dict(bp),dict(layout='cover',overlay='A02'),10)
    if 'avoid' in profile:
        terms=profile['avoid']
        if not isinstance(terms,list) or len(terms)>32:raise ValueError('avoid 需要 32 项以内的数组')
        profile['avoid']=[safe_text(t,32) for t in terms]
    return dict(name=label(safe_text(d.get('name',name),64),64),instructions=safe_text(d.get('instructions'),16000),profile=profile)
def read_source(path):
    p=Path(path)
    if not p.is_absolute() or str(p).startswith('\\\\'):raise ValueError('请指定本机绝对路径')
    if p.is_dir():p=p/'SKILL.md'
    p=p.resolve(strict=True)
    if str(p).startswith(chr(92)*2):raise ValueError('仅限本地路径')
    if not p.is_file() or p.stat().st_size>8*1024*1024:raise ValueError('找不到 Skill 或超过 8 MB')
    if p.suffix.lower()=='.zip':
        with zipfile.ZipFile(p) as z:
            entries=[e for e in z.infolist() if not e.is_dir() and PurePosixPath(e.filename).name.lower()=='skill.md' and '__MACOSX' not in e.filename]
            if len(entries)!=1:raise ValueError('ZIP 中须有且仅有一个 SKILL.md')
            e=entries[0]
            if e.file_size>65536 or e.flag_bits&1:raise ValueError('不支持加密或过大的 SKILL.md')
            raw=z.read(e)
    elif p.suffix.lower() in ('.md','.txt','.json') and p.stat().st_size<=65536:raw=p.read_bytes()
    else:raise ValueError('接受 MD、TXT、JSON、SKILL.md 文件夹或 ZIP')
    return raw.decode('utf-8-sig'),p.stem
def identity(d):
    return 'ds-'+hashlib.sha256(json.dumps(d,sort_keys=True,ensure_ascii=False).encode()).hexdigest()[:16]
def summary(d):
    return {k:d[k] for k in ('id','name','profile')}
def select(a,save=True):
    sources=[k for k in ('skill','skill_path','skill_text') if k in a]
    if len(sources)>1:raise ValueError('请选择一种 Skill 输入方式')
    if not sources or a.get('skill')=='native':raise ValueError('不再提供默认编导，请上传 Skill')
    if 'skill' in a:
        key=a['skill']
        if not re.fullmatch('ds-[0-9a-f]{16}',key):raise ValueError('无效 Skill 编号')
        f=HOME/(key+'.json')
        if not f.is_file():raise ValueError('未找到 Skill，请重新导入')
        d=parse(f.read_text('utf8'),key)
        if identity(d)!=key:raise ValueError('Skill 校验失败，请重新导入')
    else:
        d=parse(*read_source(a['skill_path'])) if 'skill_path' in a else parse(a['skill_text'],'导入的编导方法')
        key=identity(d)
        if save:
            HOME.mkdir(exist_ok=True)
            dest=HOME/(key+'.json')
            if not dest.exists():
                tmp=HOME/(uuid.uuid4().hex+'.tmp')
                tmp.write_text(json.dumps(d,ensure_ascii=False),'utf8');os.replace(tmp,dest)
    return dict(d,id=key)
def manage(a):
    op=a['action']
    if op=='list':
        items=[]
        for f in sorted(HOME.glob('ds-*.json')):
            try:items.append(summary(select(dict(skill=f.stem))))
            except (ValueError,OSError):continue
        return dict(profiles=items)
    if op=='import' and not ('skill_path' in a or 'skill_text' in a):raise ValueError('导入需要 skill_path 或 skill_text')
    if op=='read' and ('skill_text' in a or 'skill_path' in a):raise ValueError('读取请用 skill 编号')
    result=select(a)
    return summary(result) if op=='import' else result
