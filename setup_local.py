"""Install in this package only. Do not register MCP, edit PATH, or modify user settings."""
import os,subprocess as sp,sys,shutil
from pathlib import Path
from setup_doubao import check_media

ROOT=Path(__file__).resolve().parent

def run(cmd,**kw):
    sp.run(cmd,cwd=ROOT,check=True,**kw)

def install():
    if sys.version_info[:2] not in ((3,11),(3,12)):
        raise RuntimeError('请使用 Python 3.11 或 3.12 运行 setup_local.py')
    check_media()
    exe=ROOT/'.venv/Scripts/python.exe'
    ai=ROOT/'.ai/Scripts/python.exe'
    uv=shutil.which('uv')
    for env in (exe,ai):
        if not env.is_file():
            run([sys.executable,'-m','venv',str(env.parents[1])])
        req=['-r','runtime/requirements-ai.txt']
        if uv:
            run([uv,'pip','install','--python',env,*req])
        else:
            if sp.run([env,'-c','import pip'],capture_output=True).returncode:
                run([env,'-m','ensurepip'])
            run([env,'-m','pip','install','--disable-pip-version-check',*req])
        run([env,'-B','-c','import cv2, numpy, av, PIL, faster_whisper, rapidocr_onnxruntime, mediapipe'])
    env=dict(os.environ,FRAME_AI_PYTHON=str(ai),PYTHONUTF8='1')
    run([exe,'-B','verify_platform.py'],env=env)
    run([exe,'-B','zhenxuv_cli.py','check'],env=env)

if __name__=='__main__':
    try:install()
    except Exception as e:
        print('安装尚未完成',str(e),file=sys.stderr)
        sys.exit(1)
