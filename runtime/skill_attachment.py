"""M09. Text-only user attachment intake. No package extraction, code or network."""
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
import stat
import unicodedata
import zipfile

import editorial_profiles as profiles

LIMIT=8*1024*1024
MAX_DOCUMENTS=96
MAX_TOTAL=12*1024*1024


def decode(raw):
    try:
        text=raw.decode('utf-8-sig').replace('\r\n','\n').replace('\r','\n')
    except UnicodeError as exc:
        raise ValueError('Skill 文档需为 UTF-8') from exc
    if '\x00' in text:raise ValueError('不能把二进制文件当作 Skill')
    return text


def archive(blob):
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        entries={}
        if len(z.infolist())>512:raise ValueError('压缩包条目过多')
        for e in z.infolist():
            raw=unicodedata.normalize('NFC',e.orig_filename)
            path=PurePosixPath(raw)
            if ('\\' in raw or ':' in raw or path.is_absolute() or '..' in path.parts
                or any(ord(x)<32 for x in raw) or stat.S_ISLNK(e.external_attr>>16)):
                raise ValueError('Skill 包含无效文件路径或链接')
            if e.is_dir() or '__MACOSX' in path.parts:continue
            key=path.as_posix().casefold()
            if key in entries:raise ValueError('Skill 包含重名文件')
            entries[key]=(path,e)
        roots=[p for p,_ in entries.values() if p.name.casefold()=='skill.md']
        if len(roots)!=1:raise ValueError('ZIP 中应有且仅有一个 SKILL.md')
        base=roots[0].parent
        docs={}
        size=0
        for path,e in entries.values():
            if not path.is_relative_to(base):continue
            rel=path.relative_to(base)
            main=path==roots[0]
            if not main and (rel.parts[0].casefold()!='references' or
                             rel.suffix.lower() not in ('.md','.txt')):continue
            size+=e.file_size
            if (len(docs)>=MAX_DOCUMENTS or e.flag_bits&1 or size>MAX_TOTAL
                    or e.file_size>(65536 if main else 3*1024*1024)):
                raise ValueError('Skill 参考文档过大、数量过多或已加密')
            docs['SKILL.md' if main else rel.as_posix()]=decode(z.read(e))
        return docs


def load(path):
    file=Path(path)
    if not file.is_absolute() or str(file).startswith('\\\\'):
        raise ValueError('仅接受用户上传的本地 Skill 附件绝对路径')
    try:
        file=file.resolve(strict=True)
        ext=file.suffix.lower()
        if (str(file).startswith('\\\\') or not file.is_file() or
                ext not in ('.md','.zip','.json') or file.is_relative_to(profiles.ROOT.resolve())):
            raise ValueError('请上传独立的 Skill ZIP、SKILL.md 或 zhenxuv JSON，不能使用程序内置文件')
        with file.open('rb') as f:blob=f.read(LIMIT+1 if ext=='.zip' else 65537)
        if len(blob)>(LIMIT if ext=='.zip' else 65536):raise ValueError('Skill 附件过大')
        docs=archive(blob) if ext=='.zip' else {'SKILL.md':decode(blob)}
        text=docs['SKILL.md'].strip()
        if ext=='.json':
            data=json.loads(text)
            if not isinstance(data,dict) or not all(isinstance(data.get(k),str) and data[k].strip()
                                                    for k in ('name','instructions')):
                raise ValueError('zhenxuv JSON 必须含 name 和 instructions')
        else:
            header=re.match(r'\A---[ \t]*\n(.*?)\n---[ \t]*(?:\n|$)',text,re.S)
            named=header and re.search(r'(?m)^name:[ \t]*[^\s#]',header[1])
            explicit=(ext=='.zip' or file.name.casefold()=='skill.md') and re.search(r'(?m)^# +\S',text)
            body=text[header.end():] if header else text
            if (text.startswith('{') or not (named or explicit)
                    or not re.search(r'\w',re.sub(r'(?m)^#+.*$','',body))):
                raise ValueError('请提供含名称、正文和编导方法的 SKILL.md 或带 name 元数据的 Skill 文档')
        profile=profiles.parse(text,file.stem)
        if not re.search(r'[\w\u4e00-\u9fff]',profile['instructions']):raise ValueError('Skill 缺少编导说明')
        if ext=='.json':docs['SKILL.md']=profile['instructions']
        sha=hashlib.sha256(blob).hexdigest()
        profile['id']='upload-'+sha[:20]
        return profile,sha,docs
    except (OSError,zipfile.BadZipFile,NotImplementedError,RuntimeError) as exc:
        raise ValueError('Skill 附件不可读，或压缩格式无效') from exc


def index(docs):
    chunks={}
    for doc_no,file in enumerate(sorted(docs,key=lambda n:(n!='SKILL.md',n))):
        section=''
        buf=''
        num=0
        def add(txt,heading):
            nonlocal num
            txt=txt.strip()
            if not txt:return
            num+=1
            key=f'D{doc_no:02d}-{num:04d}'
            chunks[key]=dict(id=key,file=file,heading=heading,text=txt)
        for line in docs[file].splitlines():
            if re.match(r'^#{1,6}\s',line):
                add(buf,section)
                section=line.strip('# ')[:100]
                buf=''
                continue
            if len(buf)+len(line)>680:
                add(buf,section)
                buf=''
            for j in range(0,len(line),680):
                if j:add(buf,section);buf=''
                buf+=line[j:j+680]+'\n'
        add(buf,section)
    if not chunks:raise ValueError('未找到可用的 Skill 正文')
    return chunks


def search(chunks,query,limit=5,offset=0):
    terms=list(dict.fromkeys(re.findall(r'[\w]+',query[:240].casefold())))[:12]
    def score(row):
        title=row['heading'].casefold()
        path=row['file'].casefold()
        txt=row['text'].casefold()
        return sum(6*(q in title)+3*(q in path)+min(4,txt.count(q)) for q in terms)
    ranked=[(score(r),r) for r in chunks.values()]
    ranked.sort(key=lambda pair:-pair[0])
    return [r for s,r in ranked if s or not terms][offset:offset+limit]
