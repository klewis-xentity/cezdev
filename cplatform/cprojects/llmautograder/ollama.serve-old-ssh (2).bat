@echo off
setlocal
start "Ollama SSH - Slurm" /D "%~dp0." cmd.exe /k wsl.exe bash ./ollama.serve-ssh.sh %*
endlocal
