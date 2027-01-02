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

rem Troca segura: nunca copiar por cima de .exe rodando (a
rem atualizacao ficava pela metade e a versao velha seguia
rem rodando). Copia para pasta nova ao lado, renomeia a antiga
rem e so entao poe a nova no lugar; se falhar, a antiga volta.
tasklist /FI "IMAGENAME eq MaxcastAssist-Atendente.exe" 2>nul | find /I "MaxcastAssist" >nul
if not errorlevel 1 (
  echo AVISO: o Maxcast Assist antigo esta aberto.
  echo A versao nova entra no lugar agora, mas so vale ao
  echo fechar o app antigo por completo e abrir de novo.
)
set "NOVO=%DESTINO%-novo"
set "ANTIGO=%DESTINO%-antigo"
if exist "%NOVO%" rmdir /s /q "%NOVO%"
if exist "%ANTIGO%" rmdir /s /q "%ANTIGO%"
robocopy "%ORIGEM%." "%NOVO%" /E /NFL /NDL /NJH /NJS >nul
if errorlevel 8 (
  echo ERRO ao copiar os arquivos; instalacao antiga intacta.
  if exist "%NOVO%" rmdir /s /q "%NOVO%"
  pause
  exit /b 1
)
if exist "%DESTINO%" (
  ren "%DESTINO%" "MaxcastAssist-antigo"
  if errorlevel 1 (
    echo ERRO: nao consegui trocar a pasta antiga.
    echo Feche o Maxcast Assist e o RustDesk e rode de novo.
    rmdir /s /q "%NOVO%"
    pause
    exit /b 1
  )
)
ren "%NOVO%" "MaxcastAssist"
if errorlevel 1 (
  echo ERRO ao por a versao nova no lugar; voltando a antiga.
  if exist "%ANTIGO%" ren "%ANTIGO%" "MaxcastAssist"
  pause
  exit /b 1
)
if exist "%ANTIGO%" rmdir /s /q "%ANTIGO%" 2>nul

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
