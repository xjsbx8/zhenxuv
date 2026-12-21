"""Platform paths for the local helpers. Tool names and MCP stay unchanged."""
import os
import sys
from pathlib import Path

RUNTIME = Path(__file__).resolve().parent


def darwin():
    return sys.platform == 'darwin'


def ocr_helper():
    path = RUNTIME / ('screen_ocr' if darwin() else 'screen_ocr.exe')
    if not path.is_file():
        raise ValueError('本机 OCR 不可用：缺少 ' + path.name)
    return path


def optics_lib():
    return RUNTIME / ('optics.dylib' if darwin() else 'optics.dll')


def voice_bin():
    return RUNTIME / ('voice_dsp' if darwin() else 'voice_dsp.exe')


def ai_python(root):
    override = os.getenv('FRAME_AI_PYTHON')
    if override:
        return Path(override)
    root = Path(root)
    if os.name == 'nt':
        return root / '.ai/Scripts/python.exe'
    return root / '.ai/bin/python'


def lock_nb(handle):
    """Non-blocking exclusive lock of the first byte. Raises OSError if busy."""
    handle.seek(0)
    if os.name == 'nt':
        import msvcrt
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        return
    import fcntl
    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)


def unlock(handle):
    handle.seek(0)
    if os.name == 'nt':
        import msvcrt
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        return
    import fcntl
    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def media_path():
    if darwin():
        paths=['/opt/homebrew/opt/ffmpeg-full/bin','/usr/local/opt/ffmpeg-full/bin','/opt/homebrew/bin','/usr/local/bin']
        os.environ['PATH']=os.pathsep.join(dict.fromkeys([s for s in paths if Path(s).is_dir()]+os.get_exec_path()))

def media_tool(name):
    """Return ffmpeg/ffprobe, preferring a zscale-capable macOS build when present."""
    import shutil
    found = shutil.which(name)
    if found:
        return found
    local = RUNTIME.parent / 'bin' / (name + ('.exe' if os.name == 'nt' else ''))
    if local.is_file():
        return str(local)
    return name
