@echo off
setlocal
cd /d "%~dp0"
call Run.cmd rebuild-draft
exit /b %errorlevel%
