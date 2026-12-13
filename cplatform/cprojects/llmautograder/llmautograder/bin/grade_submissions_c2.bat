@echo off
setlocal EnableExtensions EnableDelayedExpansion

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
set "idfilepath=%autograderdir%\data\submission_ids\%~1"
if not exist "%idfilepath%" (
    echo [ERROR] Submission IDs file not found: "%idfilepath%"
    exit /b 2
)

set /a total=0, passed=0, failed=0
for /f "usebackq eol=# tokens=* delims=" %%i in ("%idfilepath%") do (
    set "submissionid=%%i"
    set /a total+=1
    echo(!submissionid!| %SystemRoot%\System32\findstr.exe /r /x "[0-9][0-9]*" >nul
    if errorlevel 1 (
        echo [ERROR] Invalid submission ID: !submissionid!
        set /a failed+=1
    ) else (
        echo [!total!] C2 grading submission !submissionid!
        if "%~2"=="--test-weights" (
            call "%~dp0grade_submission_c2.bat" "!submissionid!" --test-weights "%~3"
        ) else (
            call "%~dp0grade_submission_c2.bat" "!submissionid!"
        )
        if errorlevel 1 (
            set /a failed+=1
            echo [FAILED] Submission !submissionid!
        ) else (
            set /a passed+=1
        )
    )
)
echo C2 summary: !total! processed, !passed! succeeded, !failed! failed
if !total! equ 0 (
    echo [ERROR] No submission IDs found.
    exit /b 2
)
if !failed! neq 0 exit /b 1
exit /b 0

:usage
echo Usage: %~nx0 ^<submission_ids_filename^> [--test-weights ^<file.json^>]
exit /b 1
