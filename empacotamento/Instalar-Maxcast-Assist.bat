@echo off
rem Maxcast Assist - instalador de dois cliques (Windows).
rem Download unico: o RustDesk ja vem embutido nesta pasta
rem (rustdesk\rustdesk.exe); nao baixa nem instala mais nada,
rem nao precisa de Python nem de terminal.
rem
rem Garantia deste instalador (02/01: "nao tem app dnv" no
rem ciclo fechar/instalar): ele NUNCA deixa o PC sem app.
rem - A pasta antiga so e apagada DEPOIS que a nova esta no
rem   lugar, conferida, e os atalhos criados e conferidos.
rem - Se qualquer passo falhar no meio, a versao anterior
rem   volta (ou os atalhos apontam para ela) e o Cliente
rem   abre, com mensagem clara do que deu errado.
rem - Se uma instalacao anterior quebrou e sobrou so a pasta
rem   MaxcastAssist-antigo, ela e restaurada antes de tudo.
rem - Fechar o app antigo nao apaga atalho nenhum.
setlocal EnableExtensions
set "ORIGEM=%~dp0"
set "PAI=%LOCALAPPDATA%\Programs"
set "DESTINO=%LOCALAPPDATA%\Programs\MaxcastAssist"
set "LEGADO=%PAI%\MaxcastAssist-antigo"
set "NOVO=%PAI%\MaxcastAssist-novo-%RANDOM%%RANDOM%"
set "ANTIGO=%PAI%\MaxcastAssist-antigo-%RANDOM%%RANDOM%"
set "ALVO=%DESTINO%"

echo Instalando o Maxcast Assist em "%DESTINO%"...
if not exist "%ORIGEM%MaxcastAssist-Atendente.exe" goto erro_origem
if not exist "%ORIGEM%MaxcastAssist-Cliente.exe" goto erro_origem
if not exist "%ORIGEM%rustdesk\rustdesk.exe" goto erro_origem
if not exist "%PAI%" mkdir "%PAI%"

rem --- Recuperacao: instalacao anterior quebrada -----------
rem Destino sem app + pasta -antigo com app = restaura a
rem antiga ANTES de mexer em qualquer coisa. Nunca apagar o
rem -antigo com o destino quebrado: ele pode ser o unico app.
if exist "%DESTINO%\MaxcastAssist-Cliente.exe" goto recuperacao_ok
if not exist "%LEGADO%\MaxcastAssist-Cliente.exe" goto recuperacao_ok
echo AVISO: instalacao anterior incompleta; restaurando a
echo versao anterior de "%LEGADO%" antes de atualizar.
if not exist "%DESTINO%" goto restaura_legado
ren "%DESTINO%" "MaxcastAssist-incompleto-%RANDOM%%RANDOM%"
if errorlevel 1 goto legado_e_o_app
:restaura_legado
ren "%LEGADO%" "MaxcastAssist"
if errorlevel 1 goto legado_e_o_app
echo Versao anterior restaurada em "%DESTINO%".
goto recuperacao_ok
:legado_e_o_app
rem Nao deu para renomear: o app que existe e o do -antigo.
rem Atalhos e abertura apontam para ele; nada e apagado.
set "ALVO=%LEGADO%"
echo ERRO: nao consegui restaurar a pasta principal.
echo O app anterior continua em "%LEGADO%" e vai abrir
echo por ele. Feche o Maxcast Assist e rode de novo.
goto atalhos_e_abre_erro
:recuperacao_ok

rem --- Instalador rodando de dentro da pasta instalada -----
rem Trocar a pasta de onde o .bat esta rodando mata o proprio
rem instalador no meio (o cmd le o .bat aos poucos) e era um
rem caminho para sumir app/atalho. Nesse caso so confere,
rem recria os atalhos e abre o Cliente.
if /I "%ORIGEM%"=="%DESTINO%\" goto ja_instalado

rem --- Fecha so o Maxcast antigo (nunca o servico RustDesk) -
rem So processos cujo executavel esta na pasta instalada ou
rem na -antigo: o servico RustDesk de Program Files, que roda
rem como SYSTEM, nao e tocado. Atalhos nao sao apagados.
set "FECHAR_EM=%DESTINO%"
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ErrorActionPreference='SilentlyContinue';" ^
  "$pastas=@($env:FECHAR_EM, $env:LEGADO);" ^
  "Get-Process -Name 'MaxcastAssist-Atendente','MaxcastAssist-Cliente','rustdesk' |" ^
  "  Where-Object { $p=$_.Path; $p -and ($pastas | Where-Object { $p -like ($_ + '\*') }) } |" ^
  "  ForEach-Object { [void]$_.CloseMainWindow() };" ^
  "Start-Sleep -Milliseconds 800;" ^
  "Get-Process -Name 'MaxcastAssist-Atendente','MaxcastAssist-Cliente','rustdesk' |" ^
  "  Where-Object { $p=$_.Path; $p -and ($pastas | Where-Object { $p -like ($_ + '\*') }) } |" ^
  "  Stop-Process -Force"

rem --- Copia para pasta nova e confere ANTES da troca ------
robocopy "%ORIGEM%." "%NOVO%" /E /R:2 /W:1 /NFL /NDL /NJH /NJS /NP >nul
if errorlevel 8 goto falha_copia
if not exist "%NOVO%\MaxcastAssist-Atendente.exe" goto falha_copia
if not exist "%NOVO%\MaxcastAssist-Cliente.exe" goto falha_copia
if not exist "%NOVO%\rustdesk\rustdesk.exe" goto falha_copia

rem --- Troca: antiga vira backup, nova entra, confere ------
if not exist "%DESTINO%" goto poe_novo
for %%I in ("%ANTIGO%") do set "ANTIGO_NOME=%%~nxI"
ren "%DESTINO%" "%ANTIGO_NOME%"
if exist "%DESTINO%" goto falha_troca_antiga_intacta
if not exist "%ANTIGO%\MaxcastAssist-Cliente.exe" goto falha_troca_restaura
:poe_novo
ren "%NOVO%" "MaxcastAssist"
if errorlevel 1 goto falha_troca_restaura
if not exist "%DESTINO%\MaxcastAssist-Atendente.exe" goto falha_troca_restaura
if not exist "%DESTINO%\MaxcastAssist-Cliente.exe" goto falha_troca_restaura
if not exist "%DESTINO%\rustdesk\rustdesk.exe" goto falha_troca_restaura
set "ALVO=%DESTINO%"

rem --- Atalhos criados E conferidos ------------------------
call :criar_atalhos
if not errorlevel 1 goto atalhos_ok
echo AVISO: atalhos nao conferiram na 1a tentativa; repetindo.
call :criar_atalhos
if errorlevel 1 goto falha_atalhos
:atalhos_ok

rem So agora, com app novo conferido e atalhos conferidos, a
rem versao anterior pode sair. Se nao apagar (arquivo em
rem uso), fica la sem problema: a proxima instalacao limpa
rem somente com o destino saudavel.
if exist "%ANTIGO%" rmdir /s /q "%ANTIGO%" 2>nul
if exist "%LEGADO%" rmdir /s /q "%LEGADO%" 2>nul
for /d %%D in ("%PAI%\MaxcastAssist-antigo-*") do rmdir /s /q "%%D" 2>nul
for /d %%D in ("%PAI%\MaxcastAssist-novo-*") do rmdir /s /q "%%D" 2>nul

call :servico_rustdesk
echo.
echo Pronto! Maxcast Assist instalado e conferido em:
echo   "%DESTINO%"
echo Atalhos criados e conferidos na Area de Trabalho e no
echo Menu Iniciar:
echo   Maxcast Assist (Atendente) - equipe da Maxcast
echo   Maxcast Assist (Cliente)   - mostra o codigo ao tecnico
echo Abrindo o Maxcast Assist (Cliente) agora...
start "" "%DESTINO%\MaxcastAssist-Cliente.exe"
echo.
pause
exit /b 0

:ja_instalado
set "ALVO=%DESTINO%"
call :criar_atalhos
if errorlevel 1 goto falha_atalhos
call :servico_rustdesk
echo.
echo Pronto! O app ja estava instalado e conferido em:
echo   "%DESTINO%"
echo Atalhos recriados e conferidos. Abrindo o Cliente...
start "" "%DESTINO%\MaxcastAssist-Cliente.exe"
echo.
pause
exit /b 0

:erro_origem
echo ERRO: arquivos do app nao encontrados nesta pasta.
echo Extraia o .zip inteiro e rode o instalador de dentro
echo dele. Nada foi alterado na instalacao atual.
if exist "%DESTINO%\MaxcastAssist-Cliente.exe" set "ALVO=%DESTINO%"
if not exist "%DESTINO%\MaxcastAssist-Cliente.exe" if exist "%LEGADO%\MaxcastAssist-Cliente.exe" set "ALVO=%LEGADO%"
if exist "%ALVO%\MaxcastAssist-Cliente.exe" goto atalhos_e_abre_erro
pause
exit /b 1

:falha_copia
echo ERRO ao copiar a versao nova; instalacao antiga intacta.
if exist "%NOVO%" rmdir /s /q "%NOVO%" 2>nul
if exist "%DESTINO%\MaxcastAssist-Cliente.exe" set "ALVO=%DESTINO%"
if not exist "%DESTINO%\MaxcastAssist-Cliente.exe" if exist "%LEGADO%\MaxcastAssist-Cliente.exe" set "ALVO=%LEGADO%"
goto atalhos_e_abre_erro

:falha_troca_antiga_intacta
echo ERRO: nao consegui trocar a pasta antiga, entao nao
echo mexi em nada: a versao anterior continua instalada.
echo Feche o Maxcast Assist por completo e rode de novo.
if exist "%NOVO%" rmdir /s /q "%NOVO%" 2>nul
set "ALVO=%DESTINO%"
goto atalhos_e_abre_erro

:falha_troca_restaura
echo ERRO ao por a versao nova no lugar; voltando a anterior.
if exist "%NOVO%" rmdir /s /q "%NOVO%" 2>nul
if exist "%DESTINO%" ren "%DESTINO%" "MaxcastAssist-incompleto-%RANDOM%%RANDOM%"
if exist "%ANTIGO%\MaxcastAssist-Cliente.exe" ren "%ANTIGO%" "MaxcastAssist"
if exist "%DESTINO%\MaxcastAssist-Cliente.exe" set "ALVO=%DESTINO%"
if not exist "%DESTINO%\MaxcastAssist-Cliente.exe" if exist "%ANTIGO%\MaxcastAssist-Cliente.exe" set "ALVO=%ANTIGO%"
if not exist "%ALVO%\MaxcastAssist-Cliente.exe" if exist "%LEGADO%\MaxcastAssist-Cliente.exe" set "ALVO=%LEGADO%"
echo A versao anterior foi mantida em "%ALVO%".
goto atalhos_e_abre_erro

:falha_atalhos
echo ERRO: o app esta instalado em "%ALVO%", mas nao
echo consegui criar/conferir os atalhos na Area de Trabalho.
echo Abrindo o Cliente direto da pasta para voce usar agora;
echo rode o instalador de novo para recriar os atalhos.
if exist "%ALVO%\MaxcastAssist-Cliente.exe" start "" "%ALVO%\MaxcastAssist-Cliente.exe"
pause
exit /b 1

:atalhos_e_abre_erro
rem Mesmo no erro: atalhos apontando para o app que existe e
rem Cliente aberto, para nunca ficar sem app. Sai com erro
rem para o comando final saber que a atualizacao nao entrou.
call :criar_atalhos
if exist "%ALVO%\MaxcastAssist-Cliente.exe" start "" "%ALVO%\MaxcastAssist-Cliente.exe"
echo.
pause
exit /b 1

:criar_atalhos
rem Cria atalhos (Area de Trabalho + Menu Iniciar) para
rem %ALVO% e CONFERE cada um: arquivo .lnk existe e o alvo
rem dele existe. Qualquer falha volta errorlevel 1.
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ErrorActionPreference='Stop';" ^
  "try {" ^
  "  $ws = New-Object -ComObject WScript.Shell;" ^
  "  $alvo = $env:ALVO;" ^
  "  $pastas = @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs')) | Where-Object { $_ };" ^
  "  if (-not $pastas) { throw 'Area de Trabalho/Menu Iniciar nao encontrados' }" ^
  "  foreach ($par in @(@('Maxcast Assist (Atendente)','MaxcastAssist-Atendente.exe'), @('Maxcast Assist (Cliente)','MaxcastAssist-Cliente.exe'))) {" ^
  "    $exe = Join-Path $alvo $par[1];" ^
  "    if (-not (Test-Path $exe)) { throw ('executavel nao existe: ' + $exe) }" ^
  "    foreach ($pasta in $pastas) {" ^
  "      if (-not (Test-Path $pasta)) { New-Item -ItemType Directory -Force $pasta | Out-Null }" ^
  "      $lnk = Join-Path $pasta ($par[0] + '.lnk');" ^
  "      $atalho = $ws.CreateShortcut($lnk);" ^
  "      $atalho.TargetPath = $exe;" ^
  "      $atalho.WorkingDirectory = $alvo;" ^
  "      $atalho.IconLocation = $exe;" ^
  "      $atalho.Save();" ^
  "      if (-not (Test-Path $lnk)) { throw ('atalho nao foi criado: ' + $lnk) }" ^
  "      $confere = $ws.CreateShortcut($lnk);" ^
  "      if ($confere.TargetPath -ne $exe) { throw ('atalho aponta para outro lugar: ' + $lnk) }" ^
  "      Write-Host ('Atalho OK: ' + $lnk)" ^
  "    }" ^
  "  }" ^
  "} catch { Write-Host ('ERRO nos atalhos: ' + $_.Exception.Message); exit 1 }"
exit /b %errorlevel%

:servico_rustdesk
rem Servico RustDesk ja instalado (roda como SYSTEM, sem admin
rem o fechamento da "Acesso negado"): nao matar nem brigar
rem com ele -- o Cliente usa esse servico a favor e mostra o
rem codigo dele. So se ele existir parado e que pede admin
rem uma vez, de forma clara.
sc.exe query RustDesk >nul 2>&1
if errorlevel 1 goto :eof
sc.exe query RustDesk | find /I "RUNNING" >nul
if errorlevel 1 goto servico_parado
echo Servico de conexao ja instalado e rodando: o Cliente
echo vai usar ele e mostrar o codigo dele, sem precisar
echo fechar nada nem ser administrador.
goto :eof
:servico_parado
echo AVISO: o servico de conexao existe mas esta parado.
echo Tentando iniciar; se nao der, feche esta janela,
echo clique com o botao direito no instalador e escolha
echo "Executar como administrador" uma unica vez.
sc.exe start RustDesk >nul 2>&1
goto :eof
