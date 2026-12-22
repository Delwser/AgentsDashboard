@echo off
cd /d "%~dp0"

echo Iniciando Agents Dashboard...

:: O programa instalado usa a mesma porta: quem fecha ele e a pessoa, pelo icone perto do relogio.
for /f %%t in ('venv\Scripts\python.exe desktop\porta.py 51555 2^>nul') do if "%%t"=="programa" (
    echo O programa Agents Dashboard esta aberto.
    echo Clique com o botao direito no icone perto do relogio e escolha Sair.
    pause
    exit /b 1
)

:: Mata instancia existente na porta 51555
for /f "tokens=5" %%a in ('netstat -aon 2^>nul ^| findstr :51555 ^| findstr LISTENING') do (
    taskkill /PID %%a /F >nul 2>&1
)

:: Lanca em background, sem janela, log em dashboard.log (mesmo caminho da tarefa agendada).
:: O "cmd /c" com aspas aninhadas que havia aqui dava "A sintaxe do nome do arquivo... esta incorreta".
timeout /t 1 /nobreak >nul
wscript //nologo "%~dp0start_silent.vbs"

:: Aguarda servidor responder (ate 15s)
set /a tries=0
:waitloop
timeout /t 1 /nobreak >nul
set /a tries+=1
netstat -aon 2>nul | findstr ":51555" | findstr "LISTENING" >nul
if %errorlevel%==0 goto ready
if %tries% lss 15 goto waitloop
echo [ERRO] Servidor nao respondeu. Veja dashboard.log
goto end

:ready
echo [OK] Dashboard rodando em http://localhost:51555
start "" "http://localhost:51555"

:end
