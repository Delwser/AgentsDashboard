@echo off
cd /d "%~dp0"

echo Parando Agents Dashboard...

:: O programa instalado usa a mesma porta: quem fecha ele e a pessoa, pelo icone perto do relogio.
for /f %%t in ('venv\Scripts\python.exe desktop\porta.py 51555 2^>nul') do if "%%t"=="programa" (
    echo O programa Agents Dashboard esta aberto.
    echo Clique com o botao direito no icone perto do relogio e escolha Sair.
    pause
    exit /b 1
)

set found=0
for /f "tokens=5" %%a in ('netstat -aon 2^>nul ^| findstr :51555 ^| findstr LISTENING') do (
    taskkill /PID %%a /F >nul 2>&1
    echo [OK] Processo %%a encerrado.
    set found=1
)

if %found%==0 echo [INFO] Nenhum processo na porta 51555.
echo Pronto.
