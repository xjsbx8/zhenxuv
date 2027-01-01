"""Offline font identity check. Never infer rights from an extension or a family name."""
import ctypes as ct
import hashlib
import json
import os
import struct
import sys

def sys_darwin():
    return sys.platform=='darwin'
from functools import lru_cache
from pathlib import Path

MANIFEST=Path(__file__).with_name('font-fingerprints.json')


def metadata(blob):
    if blob[:4] not in (b'\0\1\0\0',b'OTTO',b'ttcf'):
        return {},''
    base=struct.unpack_from('>I',blob,12)[0] if blob[:4]==b'ttcf' else 0
    count=struct.unpack_from('>H',blob,base+4)[0]
    if not 0<count<=256:return {},''
    tables={}
    for i in range(count):
        tag,_,start,size=struct.unpack_from('>4sIII',blob,base+12+16*i)
        if start+size>len(blob):return {},''
        tables[tag]=start
    if not {b'name',b'cmap',b'head',b'maxp'}<=tables.keys():return {},''
    start=tables[b'name']
    _,count,offset=struct.unpack_from('>3H',blob,start)
    names={}
    for i in range(min(count,4096)):
        platform,_,lang,k,n,at=struct.unpack_from('>6H',blob,start+6+i*12)
        if platform==3 and lang==1033 and k in (1,13,14,16):
            loc=start+offset+at
            names[k]=blob[loc:loc+n].decode('utf-16be',errors='replace')
    return names,hashlib.sha256(blob).hexdigest()


def identify(blob,expected='',manifest=MANIFEST):
    result=dict(commercial_safe=False,status='review',license='Unverified',family=expected)
    try:
        names,fingerprint=metadata(blob)
        if not fingerprint:return result
        family=names.get(16,names.get(1,''))
        result.update(family=family,sha256=fingerprint)
        entry=json.loads(manifest.read_text('utf8')).get(fingerprint,{})
        if (family and entry.get('family')==family and (not expected or expected==family)
                and entry.get('license')=='SIL OFL 1.1'
                and 'sil open font license' in names.get(13,'').lower() and '1.1' in names[13]):
            result.update(commercial_safe=True,status='fingerprint_and_metadata',license=entry['license'])
    except (ValueError,OSError,struct.error,AttributeError,TypeError):
        pass
    return result


@lru_cache(maxsize=64)
def inspect_file(path,expected,mtime,size,manifest_time):
    if size>96*1024*1024:return {}
    return identify(path.read_bytes(),expected)


def probe(path,expected):
    try:
        stat=path.stat()
        return inspect_file(path,expected,stat.st_mtime_ns,stat.st_size,MANIFEST.stat().st_mtime_ns)
    except OSError:
        return {}


MAC_FONTS = {'sans': ('NotoSansSC-VF.ttf','Noto Sans SC'),
             'serif': ('NotoSerifSC-VF.ttf','Noto Serif SC')}


def mac_bundle():
    root=MANIFEST.resolve().parent.parent/'fonts'
    paths={}
    for role,(filename,family) in MAC_FONTS.items():
        path=root/filename
        if not probe(path,family).get('commercial_safe'):
            raise ValueError(f'随包字体缺失或未通过 OFL 校验，请重新解压 fonts/{filename}')
        paths[role]=path
    return paths


def register_mac_fonts():
    """Support the shipped dylib before its first, once-only font lookup."""
    paths=mac_bundle()
    cf=ct.CDLL('/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation')
    core=ct.CDLL('/System/Library/Frameworks/CoreText.framework/CoreText')
    url_for=cf.CFURLCreateFromFileSystemRepresentation
    url_for.argtypes=[ct.c_void_p,ct.c_char_p,ct.c_long,ct.c_ubyte]
    url_for.restype=ct.c_void_p
    release=cf.CFRelease
    release.argtypes=[ct.c_void_p]
    release.restype=None
    register=core.CTFontManagerRegisterFontsForURL
    register.argtypes=[ct.c_void_p,ct.c_uint32,ct.c_void_p]
    register.restype=ct.c_ubyte
    for path in paths.values():
        raw=os.fsencode(path)
        url=url_for(None,raw,len(raw),0)
        if not url:
            raise ValueError(f'无法创建字体 URL {path}')
        try:
            # Already registered fonts also return false. Audit the selected
            # file via fontFile in render_fonts, never trust registration alone.
            register(url,1,None)  # kCTFontManagerScopeProcess
        finally:
            release(url)


def mac_bytes(name):
    if not name:return b''
    try:
        import ctypes as ct
        import motion
        lib=motion.native()
        lib.fontFile.argtypes=[ct.c_int,ct.c_char_p,ct.c_int]
        lib.fontFile.restype=ct.c_int
        for role in range(3):
            buf=ct.create_unicode_buffer(64)
            if lib.fontFamily(role,buf,64) and buf.value==name:
                path=ct.create_string_buffer(1024)
                if lib.fontFile(role,path,1024):
                    file=Path(path.value.decode())
                    if file.is_file() and file.stat().st_size<96*1024*1024:
                        return file.read_bytes()
    except (OSError,ValueError,AttributeError):
        return b''
    return b''


def gdi_bytes(name,weight):
    if os.name!='nt':
        return mac_bytes(name) if sys_darwin() else b''
    if not name:return b''
    g=ct.WinDLL('gdi32')
    handle=ct.c_void_p
    g.CreateCompatibleDC.restype=g.CreateFontW.restype=g.SelectObject.restype=handle
    g.SelectObject.argtypes=[handle,handle]
    g.GetFontData.argtypes=[handle,ct.c_uint32,ct.c_uint32,handle,ct.c_uint32]
    g.GetFontData.restype=ct.c_uint32
    dc=g.CreateCompatibleDC(None)
    font=g.CreateFontW(-60,0,0,0,weight,0,0,0,1,8,0,5,0,ct.c_wchar_p(name))
    old=g.SelectObject(dc,font) if dc and font else None
    try:
        if not old:return b''
        n=g.GetFontData(dc,0,0,None,0)
        if not 0<n<96*1024*1024:return b''
        buf=ct.create_string_buffer(n)
        return buf.raw if g.GetFontData(dc,0,0,buf,n)==n else b''
    finally:
        if old:g.SelectObject(dc,old)
        if font:g.DeleteObject(handle(font))
        if dc:g.DeleteDC(handle(dc))


@lru_cache(maxsize=24)
def role(name,weight):
    return identify(gdi_bytes(name,weight),name)


def roles(fonts):
    return {name:[role(family,w) for w in (400,700)] for name,family in fonts.items()}
