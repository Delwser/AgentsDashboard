@echo off
title Agents Dashboard - Iniciar com o Windows
:: Cria a tarefa agendada que sobe o painel (sem abrir o navegador) 1 minuto apos o logon.
:: Precisa ser executado como administrador (clique direito > Executar como administrador).

net session >nul 2>&1
if %errorlevel% neq 0 (
    echo.
    echo  [ERRO] Rode este arquivo como administrador:
    echo         clique direito em instalar_tarefa.bat ^> Executar como administrador.
    echo.
    pause
    exit /b 1
)

schtasks /Create /F /TN "AgentsDashboard" /SC ONLOGON /DELAY 0001:00 /RL LIMITED /IT /RU "%USERDOMAIN%\%USERNAME%" /TR "wscript.exe \"%~dp0start_silent.vbs\""
if %errorlevel% neq 0 (
    echo.
    echo  [ERRO] Nao foi possivel criar a tarefa.
    pause
    exit /b 1
)

echo.
echo  [OK] Tarefa "AgentsDashboard" criada: o painel sobe 1 minuto apos o logon.
echo       Para conferir: schtasks /Query /TN AgentsDashboard /V /FO LIST
echo       Para remover:  remover_tarefa.bat
echo.
pause
