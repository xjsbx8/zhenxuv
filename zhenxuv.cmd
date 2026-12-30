@echo off
setlocal
set "PYTHONUTF8=1"
set "PYTHONNOUSERSITE=1"
if not exist "%~dp0.venv\Scripts\python.exe" (
  echo Run Run.cmd local-install first.
  exit /b 1
)
if "%~1"=="" (
  "%~dp0.venv\Scripts\python.exe" -B "%~dp0zhenxuv_cli.py" check
) else (
  "%~dp0.venv\Scripts\python.exe" -B "%~dp0zhenxuv_cli.py" "%~1"
)
exit /b %errorlevel%
