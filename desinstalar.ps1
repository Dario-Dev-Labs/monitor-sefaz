# Desinstalador do Monitor SEFAZ
# Uso: irm https://raw.githubusercontent.com/Dario-Dev-Labs/monitor-sefaz/main/desinstalar.ps1 | iex

$ErrorActionPreference = "Stop"

$InstallDir = Join-Path $env:LOCALAPPDATA "Monitor-SEFAZ"
$ChaveRun = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run"
$NomeRun = "MonitorSEFAZ"

Write-Host "=== Desinstalar Monitor SEFAZ ===" -ForegroundColor Cyan

# 1. Encerrar o monitor em execução
Get-CimInstance Win32_Process -Filter "Name='pythonw.exe'" |
    Where-Object { $_.CommandLine -like "*monitor_sefaz.pyw*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }

# 2. Remover a abertura com o Windows
Remove-ItemProperty -Path $ChaveRun -Name $NomeRun -ErrorAction SilentlyContinue

# 3. Remover atalhos antigos da pasta Inicializar
$StartupDir = [Environment]::GetFolderPath("Startup")
Remove-Item (Join-Path $StartupDir "SEFAZ SP Monitor.lnk") -ErrorAction SilentlyContinue
Remove-Item (Join-Path $StartupDir "Monitor SEFAZ SP.lnk") -ErrorAction SilentlyContinue
Remove-Item (Join-Path $StartupDir "Monitor SEFAZ.lnk") -ErrorAction SilentlyContinue

# 4. Apagar a pasta (espera um pouco para o Windows soltar os arquivos)
Start-Sleep -Seconds 2
if (Test-Path $InstallDir) {
    Remove-Item $InstallDir -Recurse -Force -ErrorAction SilentlyContinue
}

if (Test-Path $InstallDir) {
    Write-Host "Não foi possível apagar tudo em $InstallDir. Feche o monitor e apague a pasta manualmente." -ForegroundColor Yellow
} else {
    Write-Host "Monitor SEFAZ removido." -ForegroundColor Green
}