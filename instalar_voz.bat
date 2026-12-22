@echo off
chcp 65001 >nul
setlocal EnableExtensions
title Agents Dashboard - Instalar a voz
:: Instala o reconhecimento de fala (opcional). Rodar de novo não baixa outra vez.
:: Use "instalar_voz.bat --sim" para não perguntar.
cd /d "%~dp0"
set "PY=%~dp0venv\Scripts\python.exe"
if not exist "%PY%" (
    echo [ERRO] Rode o INSTALAR.bat primeiro.
    goto :falhou
)
echo.
echo  O reconhecimento de fala roda no seu PC, sem enviar áudio para a internet.
echo  O download é de cerca de 500 MB, uma vez só.
echo.
if /i "%~1"=="--sim" goto :instalar
set "R="
set /p "R=Instalar agora? (s/N) "
if /i "%R%"=="sim" set "R=s"
if /i not "%R%"=="s" exit /b 0
:instalar
echo [1/2] Bibliotecas...
"%PY%" -m pip install --disable-pip-version-check -q --only-binary=:all: -r backend\requirements-voice.txt
if errorlevel 1 goto :erro
echo [2/2] Modelo de reconhecimento...
if exist "models\voz-small\model.bin" if exist "models\voz-small\tokenizer.json" goto :pronto
set "HF_HUB_DISABLE_TELEMETRY=1"
"%PY%" -c "from faster_whisper import download_model; download_model('small', output_dir='models/voz-small')"
if errorlevel 1 goto :erro
:pronto
echo.
echo  Pronto. Abra o painel, clique na engrenagem ao lado do microfone e ligue a voz.
echo  Se o painel já estava aberto, recarregue a página.
echo.
if /i not "%~1"=="--sim" pause
exit /b 0
:erro
echo.
echo  [ERRO] Não deu certo. Confira a internet e rode de novo.
:falhou
if /i not "%~1"=="--sim" pause
exit /b 1
