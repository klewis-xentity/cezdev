@echo off
setlocal

set "PORT=%~1"
if not defined PORT set "PORT=11434"

echo Checking local port %PORT%...
wsl sudo fuser -v %PORT%/tcp

choice /C YN /M "Terminate processes using this port"
if errorlevel 2 exit /b 0

wsl sudo fuser -k -TERM %PORT%/tcp

timeout /t 2 /nobreak >nul

echo.
echo Checking remaining listeners...
wsl ss -ltnp "sport = :%PORT%"

endlocal