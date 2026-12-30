@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
set "PYTHONUTF8=1"
set "PYTHONNOUSERSITE=1"
set "PY="
if exist ".venv\Scripts\python.exe" set PY=".venv\Scripts\python.exe"
if defined PY goto run
py -3.12 -V >nul 2>&1
if not errorlevel 1 set "PY=py -3.12"
if defined PY goto run
py -3 -c "import tomllib" >nul 2>&1
if not errorlevel 1 set "PY=py -3"
if defined PY goto run
for /f "delims=" %%p in ('uv python find --no-cache --offline --no-python-downloads 3.12 2^>nul') do set PY="%%p"
if defined PY goto run
python -c "import tomllib" >nul 2>&1
if not errorlevel 1 set "PY=python"
if defined PY goto run
echo Install Python 3.11 or 3.12, then retry.
exit /b 1
:run
if "%~1"=="" goto local-install
if /i "%~1"=="local-install" goto local-install
if /i "%~1"=="doubao" goto doubao
if /i "%~1"=="batch-projects" goto batch-projects
if /i "%~1"=="batch-proofs" goto batch-proofs
if /i "%~1"=="batch-scan" goto batch-scan
if /i "%~1"=="batch-repair" goto batch-repair
if /i "%~1"=="verify-export" goto verify-export
if /i "%~1"=="install-local" goto install-local
if /i "%~1"=="rebuild-draft" goto rebuild-draft
if /i "%~1"=="demo" goto demo
if /i "%~1"=="sdk" goto sdk
if /i "%~1"=="ai" goto ai
if /i "%~1"=="flash-report" goto flash-report
%PY% -B setup_live.py %1
exit /b %errorlevel%
:local-install
%PY% -B -u setup_local.py
exit /b %errorlevel%
:doubao
%PY% -B -u setup_doubao.py
exit /b %errorlevel%
:flash-report
%PY% -B flash_report.py
exit /b %errorlevel%
:batch-projects
%PY% -B -u runtime\batch_proof.py "%~2"
exit /b %errorlevel%
:batch-proofs
%PY% -B -u runtime\batch_proof.py "%~2" --rerender
exit /b %errorlevel%
:batch-scan
%PY% -B -u runtime\batch_media.py "%~2"
exit /b %errorlevel%
:batch-repair
%PY% -B -u runtime\batch_media.py "%~2" --repair
exit /b %errorlevel%
:verify-export
%PY% -B -u runtime\verify_jy_export.py "%~2" "%~3"
exit /b %errorlevel%
:install-local
%PY% -B -u runtime\jy_client.py "%~2"
exit /b %errorlevel%
:demo
%PY% -B -u runtime\demo_client.py
exit /b %errorlevel%
:rebuild-draft
%PY% -B runtime\build_draft.py
exit /b %errorlevel%
:sdk
if not exist ".venv\Scripts\python.exe" %PY% -m venv .venv
".venv\Scripts\python.exe" -m pip install -r runtime\requirements.txt
if errorlevel 1 exit /b 1
".venv\Scripts\python.exe" -c "import pyJianYingDraft as jy; assert hasattr(jy,'TrackSpec'); print('SDK ready. Run Connect-Codex.cmd again.')"
exit /b %errorlevel%
:ai
if not exist ".ai\Scripts\python.exe" %PY% -m venv .ai
".ai\Scripts\python.exe" -m pip install -r runtime\requirements-ai.txt
if errorlevel 1 exit /b 1
".ai\Scripts\python.exe" -c "from faster_whisper import WhisperModel; from rapidocr_onnxruntime import RapidOCR; print('AI modules ready.')"
exit /b %errorlevel%
