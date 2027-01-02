@echo off
rem Abre a tela do atendente do Maxcast Assist (Windows).
rem Dois cliques neste arquivo. Usa a venv do repositorio se
rem existir; senao, o Python instalado (pyw/pythonw).
setlocal
cd /d "%~dp0"

if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" -m app.ui.main
    exit /b 0
)

where pyw >nul 2>nul
if %errorlevel%==0 (
    start "" pyw -m app.ui.main
    exit /b 0
)

where pythonw >nul 2>nul
if %errorlevel%==0 (
    start "" pythonw -m app.ui.main
    exit /b 0
)

echo Python nao encontrado neste computador.
echo Rode primeiro o Instalar-Maxcast-Assist.bat nesta pasta.
pause
exit /b 1
