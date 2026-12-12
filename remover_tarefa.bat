@echo off
title Agents Dashboard - Remover tarefa
schtasks /Delete /F /TN "AgentsDashboard"
if %errorlevel% neq 0 (
    echo  [ERRO] Nao foi possivel remover a tarefa ^(ela existe? precisa de administrador?^).
    pause
    exit /b 1
)
echo  [OK] Tarefa "AgentsDashboard" removida.
pause
