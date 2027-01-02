@echo off
rem Maxcast Assist - instalador de dois cliques (Windows).
rem Download unico: o RustDesk ja vem embutido nesta pasta
rem (rustdesk\rustdesk.exe); nao baixa nem instala mais nada,
rem nao precisa de Python nem de terminal.
setlocal
set "ORIGEM=%~dp0"
set "DESTINO=%LOCALAPPDATA%\Programs\MaxcastAssist"

echo Instalando o Maxcast Assist em "%DESTINO%"...
if not exist "%ORIGEM%MaxcastAssist-Atendente.exe" (
  echo ERRO: MaxcastAssist-Atendente.exe nao encontrado nesta pasta.
  echo Extraia o .zip inteiro e rode o instalador de dentro dele.
  pause
  exit /b 1
)
if not exist "%ORIGEM%rustdesk\rustdesk.exe" (
  echo ERRO: rustdesk\rustdesk.exe embutido nao encontrado.
  echo O pacote esta incompleto; baixe o .zip de novo.
  pause
  exit /b 1
)

robocopy "%ORIGEM%." "%DESTINO%" /E /NFL /NDL /NJH /NJS >nul
if errorlevel 8 (
  echo ERRO ao copiar os arquivos.
  pause
  exit /b 1
)

rem Atalhos na Area de Trabalho e no Menu Iniciar.
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ws = New-Object -ComObject WScript.Shell;" ^
  "$destino = '%DESTINO%';" ^
  "foreach ($par in @(@('Maxcast Assist (Atendente)','MaxcastAssist-Atendente.exe'), @('Maxcast Assist (Cliente)','MaxcastAssist-Cliente.exe'))) {" ^
  "  foreach ($pasta in @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'))) {" ^
  "    $atalho = $ws.CreateShortcut((Join-Path $pasta ($par[0] + '.lnk')));" ^
  "    $atalho.TargetPath = Join-Path $destino $par[1];" ^
  "    $atalho.WorkingDirectory = $destino;" ^
  "    $atalho.Save();" ^
  "  }" ^
  "}"

echo.
echo Pronto! Atalhos criados na Area de Trabalho:
echo   Maxcast Assist (Atendente) - equipe da Maxcast
echo   Maxcast Assist (Cliente)   - mostra o codigo ao tecnico
echo.
pause
endlocal
