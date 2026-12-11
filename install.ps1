$ErrorActionPreference = "Stop"

$RepoRaw = "https://raw.githubusercontent.com/Dario-Dev-Labs/monitor-sefaz/main"
$InstallDir = Join-Path $env:LOCALAPPDATA "Monitor-SEFAZ"
$Arquivos = @("monitor_sefaz.pyw", "sefaz.py", "painel.py", "requirements.txt")

Write-Host "=== Instalador Monitor SEFAZ ===" -ForegroundColor Cyan

# 1. Localizar Python válido
$pythonExe = (Get-Command python.exe -ErrorAction SilentlyContinue).Source
if (-not $pythonExe) { $pythonExe = (Get-Command python3.exe -ErrorAction SilentlyContinue).Source }

$pythonOk = $false
if ($pythonExe) {
    $null = & $pythonExe -c "import sys; print(sys.executable)" 2>$null
    if ($LASTEXITCODE -eq 0) { $pythonOk = $true }
}

if (-not $pythonOk) {
    Write-Host "Python não encontrado. Tentando instalar via winget..." -ForegroundColor Yellow
    if (Get-Command winget.exe -ErrorAction SilentlyContinue) {
        winget install -e --id Python.Python.3.13 --accept-package-agreements --accept-source-agreements
        $env:Path = [System.Environment]::GetEnvironmentVariable("Path", "Machine") + ";" +
                    [System.Environment]::GetEnvironmentVariable("Path", "User")
        $pythonExe = (Get-Command python.exe -ErrorAction SilentlyContinue).Source
        if (-not $pythonExe) { $pythonExe = (Get-Command python3.exe -ErrorAction SilentlyContinue).Source }
        if ($pythonExe) {
            $null = & $pythonExe -c "import sys; print(sys.executable)" 2>$null
            if ($LASTEXITCODE -eq 0) { $pythonOk = $true }
        }
    }
}

if (-not $pythonOk) {
    Write-Host "Não foi possível localizar o Python. Instale em https://www.python.org/downloads/ e rode novamente." -ForegroundColor Red
    return
}
Write-Host "Python detectado: $pythonExe" -ForegroundColor Green

# 2. Encerrar versão anterior em execução, se houver
Get-CimInstance Win32_Process -Filter "Name='pythonw.exe'" |
    Where-Object { $_.CommandLine -like "*monitor_sefaz.pyw*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }

# 3. Baixar arquivos
New-Item -ItemType Directory -Path $InstallDir -Force | Out-Null
foreach ($arq in $Arquivos) {
    Write-Host "Baixando $arq..." -ForegroundColor Cyan
    Invoke-WebRequest -Uri "$RepoRaw/$arq" -OutFile (Join-Path $InstallDir $arq) -UseBasicParsing
}

# config.json só é baixado na primeira instalação, para não sobrescrever preferências
$ConfigPath = Join-Path $InstallDir "config.json"
if (-not (Test-Path $ConfigPath)) {
    Invoke-WebRequest -Uri "$RepoRaw/config.json" -OutFile $ConfigPath -UseBasicParsing
}

# 4. Instalar dependências
Write-Host "Instalando dependências Python..." -ForegroundColor Cyan
& $pythonExe -m pip install --upgrade pip --quiet
& $pythonExe -m pip install -r (Join-Path $InstallDir "requirements.txt")

# 5. Localizar pythonw correspondente
$pythonDir = Split-Path $pythonExe
$pythonName = Split-Path $pythonExe -Leaf
$pythonwCandidate = Join-Path $pythonDir ($pythonName -replace "^python", "pythonw")
if (Test-Path $pythonwCandidate) {
    $pythonwExe = $pythonwCandidate
} else {
    $pythonwExe = (Get-Command pythonw.exe -ErrorAction SilentlyContinue).Source
}
if (-not $pythonwExe) { $pythonwExe = $pythonExe }

$ScriptPath = Join-Path $InstallDir "monitor_sefaz.pyw"

# 6. Atalho na inicialização do Windows
$StartupDir = [Environment]::GetFolderPath("Startup")
Remove-Item (Join-Path $StartupDir "SEFAZ SP Monitor.lnk") -ErrorAction SilentlyContinue
Remove-Item (Join-Path $StartupDir "Monitor SEFAZ SP.lnk") -ErrorAction SilentlyContinue

$ShortcutPath = Join-Path $StartupDir "Monitor SEFAZ.lnk"
$WshShell = New-Object -ComObject WScript.Shell
$Shortcut = $WshShell.CreateShortcut($ShortcutPath)
$Shortcut.TargetPath = $pythonwExe
$Shortcut.Arguments = "`"$ScriptPath`""
$Shortcut.WorkingDirectory = $InstallDir
$Shortcut.Description = "Monitor de disponibilidade SEFAZ"
$Shortcut.Save()
Write-Host "Atalho de inicialização criado em: $ShortcutPath" -ForegroundColor Green

# 7. Iniciar agora, em segundo plano
Start-Process -FilePath $pythonwExe -ArgumentList "`"$ScriptPath`""
Write-Host "Monitor SEFAZ iniciado. Clique no ícone perto do relógio para abrir o painel." -ForegroundColor Green