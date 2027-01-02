@echo off
rem Instala o Maxcast Assist neste Windows para teste:
rem cria a venv, instala o PySide6 e cria os atalhos
rem "Maxcast Assist (Atendente)" e "(Cliente)" na Area de
rem Trabalho. Dois cliques e esperar terminar.
setlocal
cd /d "%~dp0"

rem Acha um Python: py, python no PATH ou instalacao padrao
rem em %LOCALAPPDATA%\Programs\Python (fora do PATH).
set "PY="
where py >nul 2>nul && set "PY=py"
if not defined PY (
    where python >nul 2>nul && set "PY=python"
)
if not defined PY (
    for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*") do (
        if exist "%%D\python.exe" set "PY=%%D\python.exe"
    )
)
if not defined PY (
    echo Python nao encontrado. Instale o Python 3.11+ de
    echo https://www.python.org/downloads/ marcando
    echo "Add python.exe to PATH" e rode este arquivo de novo.
    pause
    exit /b 1
)
echo Usando Python: %PY%

if not exist ".venv\Scripts\python.exe" (
    echo Criando ambiente virtual...
    "%PY%" -m venv .venv
    if errorlevel 1 (
        echo Falha ao criar a venv.
        pause
        exit /b 1
    )
)

echo Instalando dependencias (PySide6)...
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
    echo.
    echo A instalacao falhou (rede?). Rode este arquivo de novo;
    echo ele continua de onde parou.
    pause
    exit /b 1
)

echo Criando atalhos na Area de Trabalho...
powershell -NoProfile -ExecutionPolicy Bypass -File "scripts\criar-atalhos-windows.ps1"
if errorlevel 1 (
    echo Nao consegui criar os atalhos, mas da para abrir pelos
    echo arquivos Maxcast-Assist-Atendente.bat e
    echo Maxcast-Assist-Cliente.bat nesta pasta.
    pause
    exit /b 1
)

echo.
echo Pronto! Abra pela Area de Trabalho:
echo   Maxcast Assist (Atendente)  - tela do tecnico
echo   Maxcast Assist (Cliente)    - tela de quem recebe suporte
echo.
echo Lembrete: o RustDesk precisa estar instalado neste PC.
echo No cliente o RustDesk comum serve; no atendente, o
echo modificado e o que registra atendimentos e encaixa a tela.
pause
exit /b 0
