@echo off
setlocal EnableExtensions

if "%~1"=="" goto usage
if not "%~4"=="" goto usage
if "%~2"=="" if not "%~3"=="" goto usage
if not "%~2"=="" if not "%~2"=="--test-weights" goto usage
if "%~2"=="--test-weights" if "%~3"=="" goto usage
if "%~2"=="--test-weights" if not exist "%~3" (
    echo [ERROR] Test weights file not found: "%~3"
    exit /b 2
)

for %%i in ("%~dp0..") do set "autograderdir=%%~fi"
where pythonx >nul 2>nul
if errorlevel 1 (
    set "pythoncmd=python"
) else (
    set "pythoncmd=pythonx"
)

if "%~2"=="--test-weights" (
    call %pythoncmd% "%autograderdir%\src\grade_submission_c2.py" "%~1" --test-weights "%~3"
) else (
    call %pythoncmd% "%autograderdir%\src\grade_submission_c2.py" "%~1"
)
exit /b %ERRORLEVEL%

:usage
echo Usage: %~nx0 ^<submission_id^> [--test-weights ^<file.json^>]
exit /b 1
