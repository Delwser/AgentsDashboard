@echo off
chcp 65001 >nul
setlocal EnableExtensions
title Agents Dashboard - Instalar
:: Instala o AgentsDashboard e o Email-Agent neste PC. Rodar de novo conserta sem apagar dados.
:: Opcoes de teste: --teste (pula winget, Ollama, contas, tarefa, atalho e abrir o painel)
::                  --sem-winget (finge que o winget nao existe)

set "ROOT=%~dp0"
set "DASH=%ROOT:~0,-1%"
set "MAIL=%ROOT%modules\Email-Agent"
set "TESTE=0"
set "SEMWINGET=0"
for %%A in (%*) do (
    if /i "%%~A"=="--teste" set "TESTE=1"
    if /i "%%~A"=="--sem-winget" set "SEMWINGET=1"
)
set "WINGET=0"
if "%SEMWINGET%"=="0" if "%TESTE%"=="0" (
    where winget >nul 2>&1 && set "WINGET=1"
)

echo.
echo  =========================================
echo   Agents Dashboard - Instalação
echo  =========================================
echo.
if not exist "%DASH%\backend\main.py" goto :faltam_pastas
if not exist "%MAIL%\email_agent.py" goto :faltam_pastas
:: Arquivos vindos de um ZIP baixado ganham a marca "veio da internet" e o Windows
:: mostraria um aviso de segurança toda vez que o atalho fosse aberto.
powershell -NoProfile -Command "Get-ChildItem -LiteralPath $env:ROOT -Recurse -File -Include *.bat,*.vbs,*.cmd,*.ps1 | Unblock-File" >nul 2>&1

:: ── 1. Python 3.14 ─────────────────────────────────────────────────────────
echo [1/8] Python 3.14...
if defined INSTALAR_FINGIR_SEM_PYTHON goto :sem_python
py -3.14 --version >nul 2>&1 && goto :python_ok
:sem_python
if "%WINGET%"=="0" goto :python_manual
set "R="
set /p "R=      O Python 3.14 não está instalado. Instalar agora pelo winget? (s/N) "
if /i "%R%"=="sim" set "R=s"
if /i not "%R%"=="s" goto :python_manual
call winget install -e --id Python.Python.3.14 --accept-package-agreements --accept-source-agreements || (
    echo.
    echo  [ERRO] O winget não conseguiu instalar o Python.
    goto :python_manual
)
py -3.14 --version >nul 2>&1 && goto :python_ok
echo.
echo  [ERRO] O Python foi instalado, mas este terminal ainda não o enxerga.
echo         Feche esta janela e dê dois cliques em INSTALAR.bat de novo.
goto :falhou
:python_manual
echo.
echo  [ERRO] Instale o Python 3.14 em https://www.python.org/downloads/ e rode de novo.
goto :falhou
:python_ok
for /f "delims=" %%V in ('py -3.14 --version') do echo       %%V

:: ── 2. Painel ───────────────────────────────────────────────────────────────
echo [2/8] Ambiente do painel...
"%DASH%\venv\Scripts\python.exe" -c "import pip" >nul 2>&1 || (
    echo       Criando o ambiente do painel...
    py -3.14 -m venv --clear "%DASH%\venv" || goto :falhou
)
"%DASH%\venv\Scripts\python.exe" -m pip install -q --disable-pip-version-check -r "%DASH%\backend\requirements.txt" || goto :falhou
pushd "%DASH%"
"%DASH%\venv\Scripts\python.exe" generate_icons.py >nul || (popd & goto :falhou)
popd

:: ── 3. Email-Agent ──────────────────────────────────────────────────────────
echo [3/8] Ambiente do Email-Agent...
"%MAIL%\venv\Scripts\python.exe" -c "import pip" >nul 2>&1 || (
    echo       Criando o ambiente do Email-Agent...
    py -3.14 -m venv --clear "%MAIL%\venv" || goto :falhou
)
"%MAIL%\venv\Scripts\python.exe" -m pip install -q --disable-pip-version-check -r "%MAIL%\requirements.txt" || goto :falhou

:: ── 4. Ollama + modelo ──────────────────────────────────────────────────────
echo [4/8] Ollama (IA local do Email-Agent)...
if "%TESTE%"=="1" (
    echo       pulado ^(--teste^)
    goto :ollama_fim
)
call :achar_ollama
if defined OLLAMA goto :ollama_ok
if "%WINGET%"=="0" (
    echo       O Ollama não está instalado. Baixe em https://ollama.com/download e rode de novo.
    goto :ollama_fim
)
set "R="
set /p "R=      O Ollama não está instalado. Instalar agora pelo winget? (s/N) "
if /i "%R%"=="sim" set "R=s"
if /i not "%R%"=="s" goto :ollama_fim
call winget install -e --id Ollama.Ollama --accept-package-agreements --accept-source-agreements || (
    echo       O winget não conseguiu instalar o Ollama. Baixe em https://ollama.com/download e rode de novo.
    goto :ollama_fim
)
call :achar_ollama
if not defined OLLAMA (
    echo       Não achei o Ollama depois da instalação. Rode INSTALAR.bat de novo.
    goto :ollama_fim
)
:ollama_ok
"%OLLAMA%" list >nul 2>&1 && goto :ollama_rodando
:: Liga o Ollama escondido e separado desta janela (fechar o instalador não derruba ele).
powershell -NoProfile -Command "Start-Process -WindowStyle Hidden -FilePath $env:OLLAMA -ArgumentList 'serve'" >nul 2>&1
for /l %%I in (1,1,20) do (
    ping -n 2 127.0.0.1 >nul
    "%OLLAMA%" list >nul 2>&1 && goto :ollama_rodando
)
echo       O Ollama não respondeu. Abra o Ollama pelo menu Iniciar e rode INSTALAR.bat de novo.
goto :ollama_fim
:ollama_rodando
"%OLLAMA%" list 2>nul | findstr /b /c:"qwen2.5:3b" >nul && (
    echo       Modelo qwen2.5:3b já baixado.
    goto :ollama_fim
)
set "R="
set /p "R=      Baixar o modelo qwen2.5:3b (cerca de 2 GB)? (s/N) "
if /i "%R%"=="sim" set "R=s"
if /i "%R%"=="s" "%OLLAMA%" pull qwen2.5:3b
:ollama_fim

:: ── 5. Cadastrar o Email-agent no painel ───────────────────────────────────
echo [5/8] Cadastrando o Email-agent no painel...
"%DASH%\venv\Scripts\python.exe" "%DASH%\installer\registrar_email.py" "%MAIL%" || goto :falhou

:: ── 6. Contas Gmail ─────────────────────────────────────────────────────────
echo [6/8] Contas Gmail...
if "%TESTE%"=="1" (
    echo       pulado ^(--teste^)
    goto :contas_fim
)
set "R="
set /p "R=      Configurar as contas Gmail agora? Precisa de uma senha de app por conta. (s/N) "
if /i "%R%"=="sim" set "R=s"
if /i "%R%"=="s" (
    pushd "%MAIL%"
    "%MAIL%\venv\Scripts\python.exe" configurar.py
    popd
)
:contas_fim

:: ── 7. Iniciar com o Windows + atalho ──────────────────────────────────────
echo [7/8] Inicialização e atalho...
if "%TESTE%"=="1" (
    echo       pulado ^(--teste^)
    goto :atalho_fim
)
set "R="
set /p "R=      Iniciar o painel junto com o Windows? Pede permissão de administrador. (s/N) "
if /i "%R%"=="sim" set "R=s"
if /i "%R%"=="s" powershell -NoProfile -Command "Start-Process -Verb RunAs -FilePath ($env:DASH + '\instalar_tarefa.bat')"
powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\Agents Dashboard.lnk'); $s.TargetPath=$env:DASH+'\abrir.bat'; $s.WorkingDirectory=$env:DASH; $s.WindowStyle=7; $s.Save()" && echo       Atalho "Agents Dashboard" criado na área de trabalho.
:atalho_fim

:: ── 8. Abrir ────────────────────────────────────────────────────────────────
echo [8/8] Pronto!
echo.
if "%TESTE%"=="1" exit /b 0
call "%DASH%\abrir.bat"
echo  Para abrir o painel depois: atalho "Agents Dashboard" na área de trabalho.
echo.
pause
exit /b 0

:achar_ollama
set "OLLAMA="
for /f "delims=" %%P in ('where ollama 2^>nul') do if not defined OLLAMA set "OLLAMA=%%P"
if not defined OLLAMA if exist "%LOCALAPPDATA%\Programs\Ollama\ollama.exe" set "OLLAMA=%LOCALAPPDATA%\Programs\Ollama\ollama.exe"
exit /b 0

:faltam_pastas
echo  [ERRO] Faltam arquivos: este INSTALAR.bat precisa estar na pasta do painel,
echo         com backend\ e modules\Email-Agent\ ao lado. Baixe o repositorio inteiro.
goto :falhou

:falhou
echo.
echo  A instalação parou. Corrija o problema acima e rode INSTALAR.bat de novo.
if "%TESTE%"=="0" pause
exit /b 1
