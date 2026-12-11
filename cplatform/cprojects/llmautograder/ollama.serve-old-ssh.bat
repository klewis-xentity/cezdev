@echo off
setlocal
cd /d "%~dp0"
wsl.exe bash ./ollama.serve-ssh.sh %*
if errorlevel 1 pause
