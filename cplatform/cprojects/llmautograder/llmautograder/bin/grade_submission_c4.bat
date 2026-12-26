@echo off
:: Usage: grade_submission_c4 <submissionnumber> <port>:<model>
:: Example: grade_submission_c4 1 11434:qwen2.5:32b
setlocal EnableExtensions
where pythonx >nul 2>nul
if errorlevel 1 (set "pythoncmd=python") else (set "pythoncmd=pythonx")
call %pythoncmd% "%~dp0..\src\grade_submission_c4.py" %*
exit /b %errorlevel%
