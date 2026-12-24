@echo off
cd /d "%~dp0"
node editor\open.mjs
if errorlevel 1 pause
