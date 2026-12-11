@echo off
setlocal
for /f "delims=" %%P in ('wsl wslpath -a "%~dp0ollama.chat.py"') do set "CHAT_SCRIPT=%%P"
if not defined CHAT_SCRIPT exit /b 1
wsl python3 "%CHAT_SCRIPT%" %*
exit /b %errorlevel%
