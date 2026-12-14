# Instalador do Monitor SEFAZ
# Uso: cole no PowerShell (não precisa ser como administrador):
#   [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; irm https://raw.githubusercontent.com/Dario-Dev-Labs/monitor-sefaz/main/install.ps1 | iex

$ErrorActionPreference = "Stop"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$RepoRaw = "https://raw.githubusercontent.com/Dario-Dev-Labs/monitor-sefaz/main"
# Pasta do usuário, sem administrador e fora do OneDrive (o log é gravado a cada consulta).
$InstallDir = Join-Path $env:LOCALAPPDATA "Monitor-SEFAZ"
$Arquivos = @("monitor_sefaz.pyw", "sefaz.py", "painel.py", "inicializacao.py", "requirements.txt")
$ChaveRun = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run"
$NomeRun = "MonitorSEFAZ"

Write-Host "=== Instalador Monitor SEFAZ ===" -ForegroundColor Cyan

# 1. PowerShell
$versaoPS = $PSVersionTable.PSVersion
if ($versaoPS.Major -lt 5) {
    throw "PowerShell $versaoPS é antigo. Instale o PowerShell 7: winget install Microsoft.PowerShell"
}
Write-Host "PowerShell $versaoPS detectado." -ForegroundColor Green

function Obter-Python {
    foreach ($nome in @("python.exe", "python3.exe")) {
        $cmd = Get-Command $nome -ErrorAction SilentlyContinue
        if ($cmd) {
            $null = & $cmd.Source -c "import sys" 2>$null
            if ($LASTEXITCODE -eq 0) { return $cmd.Source }
        }
    }
    return $null
}

function Obter-Ultima-Versao-Python-Winget {
    # Procura os pacotes Python.Python.3.X disponíveis no winget e pega o maior.
    $busca = (winget search "Python.Python.3" --source winget --accept-source-agreements 2>$null) -join "`n"
    $versoes = [regex]::Matches($busca, 'Python\.Python\.(3\.\d+)') |
        ForEach-Object { $_.Groups[1].Value } |
        Select-Object -Unique
    return $versoes | Sort-Object { [version]$_ } | Select-Object -Last 1
}

# 2. Python: instalar ou atualizar para a versão mais recente disponível
$temWinget = [bool](Get-Command winget.exe -ErrorAction SilentlyContinue)
$pythonExe = Obter-Python

if ($temWinget) {
    $ultima = Obter-Ultima-Versao-Python-Winget
    if ($ultima) {
        $id = "Python.Python.$ultima"
        $listado = (winget list -e --id $id --accept-source-agreements 2>$null) -join "`n"
        if ($listado -match [regex]::Escape($id)) {
            Write-Host "Atualizando $id (se houver versão nova)..." -ForegroundColor Cyan
            winget upgrade -e --id $id --silent --accept-package-agreements --accept-source-agreements
        } else {
            Write-Host "Instalando $id..." -ForegroundColor Cyan
            winget install -e --id $id --silent --accept-package-agreements --accept-source-agreements
        }
    }
} elseif (-not $pythonExe) {
    throw "Python não encontrado e o winget não está disponível. Instale em https://www.python.org/downloads/ (marque 'Add python.exe to PATH') e rode novamente."
}

# Atualiza o PATH desta janela para enxergar o Python recém-instalado
$env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" +
            [Environment]::GetEnvironmentVariable("Path", "User")
$pythonExe = Obter-Python
if (-not $pythonExe) {
    throw "Não foi possível localizar o Python. Feche e abra o PowerShell e rode o comando novamente."
}
$versaoPy = & $pythonExe -c "import sys; print('%d.%d.%d' % sys.version_info[:3])"
Write-Host "Python $versaoPy em: $pythonExe" -ForegroundColor Green

# 3. Encerrar versão anterior em execução, se houver
Get-CimInstance Win32_Process -Filter "Name='pythonw.exe'" |
    Where-Object { $_.CommandLine -like "*monitor_sefaz.pyw*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }

# 4. Baixar arquivos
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

# 5. Dependências
Write-Host "Instalando dependências Python..." -ForegroundColor Cyan
& $pythonExe -m pip install --upgrade pip --quiet
& $pythonExe -m pip install -r (Join-Path $InstallDir "requirements.txt") --quiet --no-cache-dir

# 6. pythonw (sem janela de console)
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

# 7. Iniciar com o Windows (chave Run do usuário, igual à opção do painel)
# Remove atalhos antigos da pasta Inicializar, usados nas versões anteriores.
$StartupDir = [Environment]::GetFolderPath("Startup")
Remove-Item (Join-Path $StartupDir "SEFAZ SP Monitor.lnk") -ErrorAction SilentlyContinue
Remove-Item (Join-Path $StartupDir "Monitor SEFAZ SP.lnk") -ErrorAction SilentlyContinue
Remove-Item (Join-Path $StartupDir "Monitor SEFAZ.lnk") -ErrorAction SilentlyContinue

New-Item -Path $ChaveRun -Force | Out-Null
Set-ItemProperty -Path $ChaveRun -Name $NomeRun -Value "`"$pythonwExe`" `"$ScriptPath`""
Write-Host "Abertura com o Windows: ativada." -ForegroundColor Green

# 8. Iniciar agora, em segundo plano
Start-Process -FilePath $pythonwExe -ArgumentList "`"$ScriptPath`"" -WorkingDirectory $InstallDir

Write-Host ""
Write-Host "Instalação concluída." -ForegroundColor Green
Write-Host "Arquivos em: $InstallDir" -ForegroundColor Green
Write-Host "O ícone do monitor já deve aparecer na bandeja, perto do relógio." -ForegroundColor Green
Write-Host "Para desativar a abertura com o Windows, abra o painel, vá em Configurações e escolha Desligado em Iniciar com o Windows." -ForegroundColor Green