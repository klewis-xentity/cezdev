@echo off
:: Usage:
:: grade_submission_by_port_model 1 11434:qwen2.5:32b 11435:llama3.1
setlocal EnableExtensions
where pythonx >nul 2>nul
if errorlevel 1 (set "pythoncmd=python") else (set "pythoncmd=pythonx")
call %pythoncmd% "%~dp0..\src\grade_submission_by_port_model.py" submission %*
exit /b %errorlevel%
