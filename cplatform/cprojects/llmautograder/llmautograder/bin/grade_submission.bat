::-------------------------------------------------------------------------------------------------------
:: Name: grade_submission.bat
:: Usage: grade_submission <submission_id> [--output-dir directory] [meta] [port] [model]
:: Output: Outputs the grading results to a JSON file in the data/grade_submission/<submission_id>/ directory.
:: Example: grade_submission 2
::          grade_submission 2 11435
::          grade_submission 2 11435 llama3.2:3b
::          grade_submission 2 meta
::          grade_submission 2 meta 11435
::          grade_submission 2 meta 11435 llama3.2:3b
::-------------------------------------------------------------------------------------------------------

@echo off
setlocal EnableExtensions

set "outputdir="
if "%~2"=="--output-dir" if "%~3"=="" goto missing_outputdir
if "%~2"=="--output-dir" (
    set "outputdir=%~3"
    shift /2
    shift /2
)
set "submissionid=%~1"
set "meta=%~2"
set "port=%~3"
set "model=%~4"
if not "%~5"=="" (
    echo [ERROR] Too many arguments.
    exit /b 1
)
if not "%meta%"=="" if not "%meta%"=="meta" if not "%model%"=="" (
    echo [ERROR] Too many arguments.
    exit /b 1
)
if not "%meta%"=="" if not "%meta%"=="meta" set "model=%port%"
if not "%meta%"=="" if not "%meta%"=="meta" set "port=%meta%"
if not "%meta%"=="meta" set "meta="
if "%port%"=="" if defined OLLAMA_PORT set "port=%OLLAMA_PORT%"
if "%port%"=="" set "port=11434"
if "%model%"=="" set "model=llama3.1"
for %%i in ("%~dp0..") do set cautograderdirpath=%%~fi
set "sdkpath=%cautograderdirpath%\src\c3dclassessdk_py"

if "%submissionid%"=="" (
    echo Usage: %~nx0 ^<submission_id^> [--output-dir directory] [meta] [port] [model]
    exit /b 1
)

if defined PYTHONPATH (
    set "PYTHONPATH=%sdkpath%;%PYTHONPATH%"
) else (
    set "PYTHONPATH=%sdkpath%"
)

where pythonx >nul 2>nul
if "%ERRORLEVEL%"=="0" (
    set "pythoncmd=pythonx"
) else (
    set "pythoncmd=python"
)

:: Define each parameter separately for better readability and maintainability
set "submissionspath=%cautograderdirpath%\data\assignment_3\submissions\%submissionid%"
set "rubricpath=%cautograderdirpath%\data\rubric_questions.txt"
set "templatecodepath=%cautograderdirpath%\data\assignment_3\template_code"

if not exist "%submissionspath%\" (
    echo [ERROR] Submission folder not found: "%submissionspath%"
    echo [INFO] Choose an existing folder under "%cautograderdirpath%\data\assignment_3\submissions"
    exit /b 2
)

if not exist "%rubricpath%" (
    echo [ERROR] Rubric file not found: "%rubricpath%"
    exit /b 2
)

if not exist "%templatecodepath%\" (
    echo [ERROR] Template code folder not found: "%templatecodepath%"
    exit /b 2
)

:: Construct the command parameters
set "commonparams=%submissionspath% %rubricpath% %templatecodepath%"

:: Check if the 'meta' parameter is provided
if "%meta%"=="meta" (
    echo Mode: Meta Data Grading
    set "grademode=grade_submission_meta_data"
) else (
    echo Mode: Full Submission Grading
    set "grademode=grade_submission"
)
echo.
if defined outputdir (
    %pythoncmd% "%cautograderdirpath%\src\grade_submission.py" %grademode% "%submissionspath%" "%rubricpath%" "%templatecodepath%" "%model%" "%port%" "%outputdir%"
) else (
    %pythoncmd% "%cautograderdirpath%\src\grade_submission.py" %grademode% "%submissionspath%" "%rubricpath%" "%templatecodepath%" "%model%" "%port%"
)

set "GRADE_EXIT_CODE=%ERRORLEVEL%"

echo.
echo ============================================================
echo   GRADING COMPLETE
echo ============================================================
exit /b %GRADE_EXIT_CODE%

:missing_outputdir
echo [ERROR] --output-dir requires a directory.
exit /b 1
