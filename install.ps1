$ErrorActionPreference = "Stop"

$RepoRaw = "https://raw.githubusercontent.com/Dario-Dev-Labs/monitor-sefaz/main"
$InstallDir = Join-Path $env:LOCALAPPDATA "Monitor-SEFAZ"
$ScriptPath = Join-Path $InstallDir "monitor_sefaz.pyw"
$ReqPath = Join-Path $InstallDir "requirements.txt"

Write-Host "=== Instalador Monitor SEFAZ ===" -ForegroundColor Cyan

# 1. Localizar Python valido
$pythonExe = (Get-Command python.exe -ErrorAction SilentlyContinue).Source
if (-not $pythonExe) { $pythonExe = (Get-Command python3.exe -ErrorAction SilentlyContinue).Source }

$pythonOk = $false
if ($pythonExe) {
    $null = & $pythonExe -c "import sys; print(sys.executable)" 2>$null
    if ($LASTEXITCODE -eq 0) { $pythonOk = $true }
}

if (-not $pythonOk) {
    Write-Host "Python nao encontrado. Tentando instalar via winget..." -ForegroundColor Yellow
    if (Get-Command winget.exe -ErrorAction SilentlyContinue) {
        winget install -e --id Python.Python.3.13 --accept-package-agreements --accept-source-agreements
        $env:Path = [System.Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [System.Environment]::GetEnvironmentVariable("Path", "User")
        $pythonExe = (Get-Command python.exe -ErrorAction SilentlyContinue).Source
        if (-not $pythonExe) { $pythonExe = (Get-Command python3.exe -ErrorAction SilentlyContinue).Source }
        if ($pythonExe) {
            $null = & $pythonExe -c "import sys; print(sys.executable)" 2>$null
            if ($LASTEXITCODE -eq 0) { $pythonOk = $true }
        }
    }
}

if (-not $pythonOk) {
    Write-Host "Nao foi possivel localizar o Python. Instale em https://www.python.org/downloads/ e rode novamente." -ForegroundColor Red
    return
}

Write-Host "Python detectado: $pythonExe" -ForegroundColor Green

# 2. Criar pasta e baixar arquivos do GitHub
New-Item -ItemType Directory -Path $InstallDir -Force | Out-Null
Write-Host "Baixando arquivos do GitHub..." -ForegroundColor Cyan
Invoke-WebRequest -Uri "$RepoRaw/monitor_sefaz.pyw" -OutFile $ScriptPath -UseBasicParsing
Invoke-WebRequest -Uri "$RepoRaw/requirements.txt" -OutFile $ReqPath -UseBasicParsing

# 3. Instalar dependencias
Write-Host "Instalando dependencias Python..." -ForegroundColor Cyan
& $pythonExe -m pip install --upgrade pip --quiet
& $pythonExe -m pip install -r $ReqPath

# 4. Localizar pythonw correspondente
$pythonDir = Split-Path $pythonExe
$pythonName = Split-Path $pythonExe -Leaf
$pythonwCandidate = Join-Path $pythonDir ($pythonName -replace "^python", "pythonw")
if (Test-Path $pythonwCandidate) {
    $pythonwExe = $pythonwCandidate
} else {
    $pythonwExe = (Get-Command pythonw.exe -ErrorAction SilentlyContinue).Source
}
if (-not $pythonwExe) { $pythonwExe = $pythonExe }

# 5. Criar atalho na Inicializacao do Windows (limpa atalhos antigos se existirem)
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

Write-Host "Atalho de inicializacao criado em: $ShortcutPath" -ForegroundColor Green

# 6. Iniciar em segundo plano agora
Start-Process -FilePath $pythonwExe -ArgumentList "`"$ScriptPath`""
Write-Host "Monitor SEFAZ iniciado! Clique no icone perto do relogio para escolher seu estado." -ForegroundColor Green