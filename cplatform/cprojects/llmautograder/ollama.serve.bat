:: Usage: ollama.serve.bat PORT:MEMORY [PORT:MEMORY ...]
:: MEMORY is SLURM system RAM, not GPU memory. Use a unique port from 1024 to 65535.
::
:: Usage Examples:
::   ollama.serve.bat 11434:32G
::   ollama.serve.bat 11434:96G 11435:48G
::   ollama.serve.bat 11434:32G 11435:48G 11436:96G
::
:: Stop the jobs by listing their ports:
::   ollama.stop.bat 11434 11435

@echo off
setlocal EnableExtensions EnableDelayedExpansion
set "scriptdir=%~dp0"
if "%~1"=="" goto usage
if /i "%~1"=="--help" goto help
if /i "%~1"=="-h" goto help

set "count=0"
:validate
if "%~1"=="" goto launch
set "spec=%~1"
echo(!spec!| %SystemRoot%\System32\findstr.exe /r /x /c:"[1-9][0-9]*:[1-9][0-9]*" /c:"[1-9][0-9]*:[1-9][0-9]*[KMGTP]" >nul
if errorlevel 1 goto invalid
for /f "tokens=1,2 delims=:" %%A in ("!spec!") do (
    set "port=%%A"
    set "mem=%%B"
)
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
set "mem.!count!=!mem!"
shift
goto validate

:launch
for /l %%I in (1,1,!count!) do (
    echo Launching port !port.%%I! with --mem !mem.%%I!...
    call "!scriptdir!ollama.serve-ssh.bat" --gpu any --mem !mem.%%I! --port !port.%%I! --time 02:00:00 --cpus 8
    if errorlevel 1 (
        echo Failed to launch port !port.%%I!. Check previously opened windows. 1>&2
        exit /b 1
    )
)
echo Launch requests submitted. Check each window for job and tunnel status.
exit /b 0

:invalid
echo Invalid port:memory argument: !spec! 1>&2
:usage
echo Usage: ollama.serve.bat PORT:MEMORY [PORT:MEMORY ...] 1>&2
exit /b 2

:help
echo Usage: ollama.serve.bat PORT:MEMORY [PORT:MEMORY ...]
echo Example: ollama.serve.bat 11434:96G 11435:48G
echo MEMORY is SLURM system memory; GPU selection is any.
exit /b 0
