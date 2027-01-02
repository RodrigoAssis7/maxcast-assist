@echo off
rem Abre a tela do cliente do Maxcast Assist (Windows).
rem Dois cliques neste arquivo. Usa a venv do repositorio se
rem existir; senao, o Python instalado (pyw/pythonw).
setlocal
cd /d "%~dp0"

if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" -m app.ui.cliente
    exit /b 0
)

where pyw >nul 2>nul
if %errorlevel%==0 (
    start "" pyw -m app.ui.cliente
    exit /b 0
)

where pythonw >nul 2>nul
if %errorlevel%==0 (
    start "" pythonw -m app.ui.cliente
    exit /b 0
)

echo Python nao encontrado neste computador.
echo Instale o Python 3.11+ e, nesta pasta, rode:
echo     py -m venv .venv
echo     .venv\Scripts\activate
echo     pip install -r requirements.txt
echo Depois clique neste arquivo de novo.
pause
exit /b 1
