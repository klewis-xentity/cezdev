@echo off
setlocal EnableExtensions EnableDelayedExpansion
set "scriptdir=%~dp0"
if "%~1"=="" goto usage
if /i "%~1"=="--help" goto help
if /i "%~1"=="-h" goto help

set "count=0"
:validate
if "%~1"=="" goto stop
set "port=%~1"
echo(!port!| %SystemRoot%\System32\findstr.exe /r /x "[1-9][0-9]*" >nul
if errorlevel 1 goto invalid
if not "!port:~5!"=="" goto invalid
if !port! LSS 1024 goto invalid
if !port! GTR 65535 goto invalid
if defined seen.!port! (
    echo Duplicate port: !port! 1>&2
    exit /b 2
)
set "seen.!port!=1"
set /a count+=1
set "port.!count!=!port!"
shift
goto validate

:stop
set "failed=0"
pushd "!scriptdir!"
if errorlevel 1 exit /b 1
for /l %%I in (1,1,!count!) do (
    echo Stopping job for port !port.%%I!...
    call "!scriptdir!ollama.stop-ssh.bat" --port !port.%%I!
    if errorlevel 1 set "failed=1"
)
popd
exit /b !failed!

:invalid
echo Invalid port: !port! 1>&2
:usage
echo Usage: ollama.stop.bat PORT [PORT ...] 1>&2
exit /b 2

:help
echo Usage: ollama.stop.bat PORT [PORT ...]
echo Example: ollama.stop.bat 11434 11435
exit /b 0
