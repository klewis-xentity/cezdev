@echo off
setlocal
cd /d "%~dp0"
wsl.exe bash ./ollama.stop-ssh.sh %*
if errorlevel 1 pause
