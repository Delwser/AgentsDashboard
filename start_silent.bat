@echo off
:: Sobe o painel em segundo plano, sem abrir o navegador (usado pela tarefa agendada).
:: Diferente do start.bat: se o painel ja estiver rodando, nao mata a instancia, so sai.
cd /d "%~dp0"

netstat -aon 2>nul | findstr ":51555" | findstr "LISTENING" >nul
if %errorlevel%==0 exit /b 0

:: The started process inherits the redirected output, so it goes to dashboard.log.
start "" /B "%~dp0venv\Scripts\python.exe" "%~dp0backend\main.py" >> "%~dp0dashboard.log" 2>&1
exit /b 0
