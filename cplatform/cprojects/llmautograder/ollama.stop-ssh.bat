@echo off
setlocal
cd /d "%~dp0"
wsl.exe bash ./ollama.stop-ssh.sh %*
set "result=%errorlevel%"
if errorlevel 1 pause
exit /b %result%
