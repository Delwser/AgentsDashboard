@echo off
:: Abre o painel. Se ele ainda não estiver rodando, liga em segundo plano antes.
:: (Diferente do start.bat, nunca derruba um painel que já está rodando.)
cd /d "%~dp0"
netstat -aon 2>nul | findstr ":51555" | findstr "LISTENING" >nul
if %errorlevel%==0 goto :abrir
wscript //nologo "%~dp0start_silent.vbs"
set /a tries=0
:espera
ping -n 2 127.0.0.1 >nul
set /a tries+=1
netstat -aon 2>nul | findstr ":51555" | findstr "LISTENING" >nul
if %errorlevel%==0 goto :abrir
if %tries% lss 15 goto :espera
echo [ERRO] O painel não respondeu. Veja dashboard.log nesta pasta.
pause
exit /b 1
:abrir
start "" "http://localhost:51555"
exit /b 0
