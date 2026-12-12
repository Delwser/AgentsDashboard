@echo off
cd /d "%~dp0"

echo Parando Agents Dashboard...

set found=0
for /f "tokens=5" %%a in ('netstat -aon 2^>nul ^| findstr :51555 ^| findstr LISTENING') do (
    taskkill /PID %%a /F >nul 2>&1
    echo [OK] Processo %%a encerrado.
    set found=1
)

if %found%==0 echo [INFO] Nenhum processo na porta 51555.
echo Pronto.
