@echo off
setlocal DisableDelayedExpansion
if "%~1"=="" (
  echo Drag a local video folder onto this file.
  pause
  exit /b 1
)
pushd "%~dp0"
call Run.cmd batch-repair "%~f1"
set "rc=%errorlevel%"
popd
pause
exit /b %rc%
