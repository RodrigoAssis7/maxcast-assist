# Cria os atalhos "Maxcast Assist (Atendente)" e
# "Maxcast Assist (Cliente)" na Area de Trabalho do Windows.
# Chamado pelo Instalar-Maxcast-Assist.bat; pode rodar sozinho:
#   powershell -ExecutionPolicy Bypass -File scripts\criar-atalhos-windows.ps1
$ErrorActionPreference = "Stop"
$raiz = Split-Path -Parent $PSScriptRoot
$pythonw = Join-Path $raiz ".venv\Scripts\pythonw.exe"
if (-not (Test-Path $pythonw)) {
    throw "venv nao encontrada em $pythonw. Rode o Instalar-Maxcast-Assist.bat primeiro."
}
$mesa = [Environment]::GetFolderPath("Desktop")
$shell = New-Object -ComObject WScript.Shell
$atalhos = @(
    @{ Nome = "Maxcast Assist (Atendente)"; Modulo = "app.ui.main" },
    @{ Nome = "Maxcast Assist (Cliente)";   Modulo = "app.ui.cliente" }
)
foreach ($a in $atalhos) {
    $caminho = Join-Path $mesa ($a.Nome + ".lnk")
    $atalho = $shell.CreateShortcut($caminho)
    $atalho.TargetPath = $pythonw
    $atalho.Arguments = "-m " + $a.Modulo
    $atalho.WorkingDirectory = $raiz
    $atalho.Description = $a.Nome + " - suporte remoto da Maxcast"
    $atalho.Save()
    Write-Host "Atalho criado: $caminho"
}
