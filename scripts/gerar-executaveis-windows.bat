@echo off
rem Gera os executaveis Windows das duas telas com PyInstaller:
rem   dist\Maxcast Assist Atendente\Maxcast Assist Atendente.exe
rem   dist\Maxcast Assist Cliente\Maxcast Assist Cliente.exe
rem Rodar no Windows, depois do Instalar-Maxcast-Assist.bat.
rem O RustDesk continua externo (instalado na maquina); estes
rem executaveis sao so a interface do Maxcast Assist.
setlocal
cd /d "%~dp0.."

if not exist ".venv\Scripts\python.exe" (
    echo Rode primeiro o Instalar-Maxcast-Assist.bat.
    pause
    exit /b 1
)

".venv\Scripts\python.exe" -m pip install pyinstaller
if errorlevel 1 (
    echo Falha ao instalar o PyInstaller (rede?).
    pause
    exit /b 1
)

".venv\Scripts\python.exe" -m PyInstaller --noconfirm --windowed ^
    --name "Maxcast Assist Atendente" packaging\entrada_atendente.py
if errorlevel 1 (
    echo Falha ao gerar o executavel do atendente.
    pause
    exit /b 1
)

".venv\Scripts\python.exe" -m PyInstaller --noconfirm --windowed ^
    --name "Maxcast Assist Cliente" packaging\entrada_cliente.py
if errorlevel 1 (
    echo Falha ao gerar o executavel do cliente.
    pause
    exit /b 1
)

echo.
echo Pronto. Executaveis em:
echo   dist\Maxcast Assist Atendente\
echo   dist\Maxcast Assist Cliente\
pause
exit /b 0
