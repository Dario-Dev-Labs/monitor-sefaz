# Instalador do Monitor SEFAZ
# Uso: [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; irm https://raw.githubusercontent.com/Dario-Dev-Labs/monitor-sefaz/main/install.ps1 | iex

$ErrorActionPreference = "Stop"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$RepoRaw = "https://raw.githubusercontent.com/Dario-Dev-Labs/monitor-sefaz/main"
$InstallDir = Join-Path $env:LOCALAPPDATA "Monitor-SEFAZ"
$Arquivos = @("monitor_sefaz.pyw", "sefaz.py", "painel.py", "inicializacao.py", "requirements.txt")
$ChaveRun = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run"
$NomeRun = "MonitorSEFAZ"
$ArquivoVersao = Join-Path $InstallDir "versao.json"
$ScriptPath = Join-Path $InstallDir "monitor_sefaz.pyw"

Write-Host "=== Instalador Monitor SEFAZ ===" -ForegroundColor Cyan

# ---------- 1. Windows PowerShell ----------
if ($PSVersionTable.PSVersion.Major -lt 5) {
    throw "PowerShell $($PSVersionTable.PSVersion) é antigo. Instale o PowerShell 7: winget install Microsoft.PowerShell"
}
Write-Host "PowerShell $($PSVersionTable.PSVersion) detectado." -ForegroundColor Green

# ---------- 2. Versão publicada x versão instalada ----------
New-Item -ItemType Directory -Path $InstallDir -Force | Out-Null

# Parâmetro na URL evita que o GitHub entregue uma cópia em cache
$urlVersao = "$RepoRaw/versao.json?t=$([DateTimeOffset]::UtcNow.ToUnixTimeSeconds())"
$textoVersao = (Invoke-WebRequest -Uri $urlVersao -UseBasicParsing).Content
$remoto = $textoVersao | ConvertFrom-Json

$versaoLocal = $null
if (Test-Path $ArquivoVersao) {
    try { $versaoLocal = (Get-Content $ArquivoVersao -Raw | ConvertFrom-Json).versao } catch { $versaoLocal = $null }
}
$jaInstalado = Test-Path $ScriptPath
$atualizarArquivos = -not ($jaInstalado -and $versaoLocal -eq $remoto.versao)

if (-not $jaInstalado) {
    Write-Host "Instalando versão $($remoto.versao)..." -ForegroundColor Cyan
} elseif ($atualizarArquivos) {
    Write-Host "Atualizando de $versaoLocal para $($remoto.versao)..." -ForegroundColor Cyan
} else {
    Write-Host "Monitor já está na versão $($remoto.versao)." -ForegroundColor Green
}

# ---------- funções auxiliares ----------

function Get-UltimaPythonWinget {
    # Ex.: "3.14": maior série 3.x publicada no winget
    $busca = (winget search "Python.Python.3" --source winget --accept-source-agreements 2>$null) -join "`n"
    [regex]::Matches($busca, 'Python\.Python\.(3\.\d+)') |
        ForEach-Object { $_.Groups[1].Value } |
        Select-Object -Unique |
        Sort-Object { [version]$_ } |
        Select-Object -Last 1
}

function Get-UltimaPythonOrg {
    # Ex.: "3.14.2": maior versão estável listada em python.org
    try {
        $pagina = (Invoke-WebRequest -Uri "https://www.python.org/ftp/python/" -UseBasicParsing).Content
        return [regex]::Matches($pagina, 'href="(3\.\d+\.\d+)/"') |
            ForEach-Object { $_.Groups[1].Value } |
            Select-Object -Unique |
            Sort-Object { [version]$_ } |
            Select-Object -Last 1
    } catch {
        return $null
    }
}

function Get-Pythons {
    # Todos os Python utilizáveis no PATH, do mais novo para o mais antigo
    $achados = @()
    foreach ($nome in @("python.exe", "python3.exe")) {
        foreach ($cmd in @(Get-Command $nome -All -ErrorAction SilentlyContinue)) {
            if ($cmd.Source -like "*\WindowsApps\*") { continue }  # alias vazio da Microsoft Store
            $v = & $cmd.Source -c "import sys; print('%d.%d.%d' % sys.version_info[:3])" 2>$null
            if ($LASTEXITCODE -eq 0 -and $v) {
                $achados += [pscustomobject]@{ Caminho = $cmd.Source; Versao = [version]$v }
            }
        }
    }
    $achados | Sort-Object Versao -Descending
}

# ---------- 3. Encerrar a versão em execução ----------
# Feito antes de atualizar o Python, para não haver arquivos travados.
Get-CimInstance Win32_Process -Filter "Name='pythonw.exe'" |
    Where-Object { $_.CommandLine -like "*monitor_sefaz.pyw*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }

# ---------- 4. PowerShell 7 mais novo (opcional) ----------
$temWinget = [bool](Get-Command winget.exe -ErrorAction SilentlyContinue)

if ($temWinget) {
    try {
        $pwshListado = (winget list -e --id Microsoft.PowerShell --accept-source-agreements 2>$null) -join "`n"
        if ($pwshListado -match "Microsoft\.PowerShell") {
            Write-Host "Verificando atualização do PowerShell 7..." -ForegroundColor Cyan
            winget upgrade -e --id Microsoft.PowerShell --silent --accept-package-agreements --accept-source-agreements | Out-Null
        } else {
            Write-Host "Instalando PowerShell 7..." -ForegroundColor Cyan
            winget install -e --id Microsoft.PowerShell --silent --accept-package-agreements --accept-source-agreements | Out-Null
        }
    } catch {
        Write-Host "Não foi possível atualizar o PowerShell 7. Seguindo com a versão atual." -ForegroundColor Yellow
    }
} else {
    Write-Host "winget não encontrado: o PowerShell 7 não será atualizado (o instalador segue normalmente)." -ForegroundColor Yellow
}

# ---------- 5. Python mais novo ----------
$minimo = [version]$remoto.python_minimo
$usouWinget = $false

if ($temWinget) {
    $ultimaMinor = Get-UltimaPythonWinget
    if ($ultimaMinor) {
        $usouWinget = $true
        $id = "Python.Python.$ultimaMinor"
        $listado = (winget list -e --id $id --accept-source-agreements 2>$null) -join "`n"
        if ($listado -match [regex]::Escape($id)) {
            Write-Host "Verificando atualização de $id..." -ForegroundColor Cyan
            winget upgrade -e --id $id --silent --accept-package-agreements --accept-source-agreements
        } else {
            Write-Host "Instalando $id..." -ForegroundColor Cyan
            winget install -e --id $id --silent --accept-package-agreements --accept-source-agreements
        }
    }
}

if (-not $usouWinget) {
    # Sem winget, ou se a busca falhar: instala do python.org só se houver versão mais nova que a maior instalada
    $melhorAtual = Get-Pythons | Select-Object -First 1
    $ultima = Get-UltimaPythonOrg
    if ($ultima -and (-not $melhorAtual -or [version]$ultima -gt $melhorAtual.Versao)) {
        Write-Host "Baixando Python $ultima do python.org..." -ForegroundColor Cyan
        $instalador = Join-Path $env:TEMP "python-$ultima-amd64.exe"
        Invoke-WebRequest -Uri "https://www.python.org/ftp/python/$ultima/python-$ultima-amd64.exe" `
            -OutFile $instalador -UseBasicParsing
        Start-Process -FilePath $instalador `
            -ArgumentList "/quiet InstallAllUsers=0 PrependPath=1 Include_tcltk=1 Include_launcher=0" -Wait
    }
}

# Atualiza o PATH desta janela e escolhe o Python mais novo que atende ao mínimo
$env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" +
            [Environment]::GetEnvironmentVariable("Path", "User")
$escolhido = Get-Pythons | Where-Object { $_.Versao -ge $minimo } | Select-Object -First 1
if (-not $escolhido) {
    throw "Nenhum Python $minimo ou mais novo foi encontrado. Feche e abra o PowerShell e rode o comando novamente."
}
$pythonExe = $escolhido.Caminho
Write-Host "Python $($escolhido.Versao) em: $pythonExe" -ForegroundColor Green

# ---------- 6. Atualização dos arquivos do monitor (só quando necessário) ----------
if ($atualizarArquivos) {
    foreach ($arq in $Arquivos) {
        Write-Host "Baixando $arq..." -ForegroundColor Cyan
        Invoke-WebRequest -Uri "$RepoRaw/$arq" -OutFile (Join-Path $InstallDir $arq) -UseBasicParsing
    }

    # config.json só na primeira instalação, para não sobrescrever preferências
    $ConfigPath = Join-Path $InstallDir "config.json"
    if (-not (Test-Path $ConfigPath)) {
        Invoke-WebRequest -Uri "$RepoRaw/config.json" -OutFile $ConfigPath -UseBasicParsing
    }

    Write-Host "Instalando dependências Python..." -ForegroundColor Cyan
    & $pythonExe -m pip install --upgrade pip --quiet
    & $pythonExe -m pip install -r (Join-Path $InstallDir "requirements.txt") --quiet --no-cache-dir

    # Grava a versão sem BOM: o Python lê com utf-8-sig, mas outros leitores podem não aceitar o BOM.
    [IO.File]::WriteAllText($ArquivoVersao, $textoVersao, (New-Object System.Text.UTF8Encoding $false))
}

# ---------- 7. pythonw (sem janela de console) ----------
$pythonDir = Split-Path $pythonExe
$pythonName = Split-Path $pythonExe -Leaf
$pythonwCandidate = Join-Path $pythonDir ($pythonName -replace "^python", "pythonw")
if (Test-Path $pythonwCandidate) {
    $pythonwExe = $pythonwCandidate
} else {
    $pythonwExe = (Get-Command pythonw.exe -ErrorAction SilentlyContinue).Source
}
if (-not $pythonwExe) { $pythonwExe = $pythonExe }

# ---------- 8. Abertura com o Windows (sempre reaplicada, é barato) ----------
$StartupDir = [Environment]::GetFolderPath("Startup")
Remove-Item (Join-Path $StartupDir "SEFAZ SP Monitor.lnk") -ErrorAction SilentlyContinue
Remove-Item (Join-Path $StartupDir "Monitor SEFAZ SP.lnk") -ErrorAction SilentlyContinue
Remove-Item (Join-Path $StartupDir "Monitor SEFAZ.lnk") -ErrorAction SilentlyContinue

New-Item -Path $ChaveRun -Force | Out-Null
Set-ItemProperty -Path $ChaveRun -Name $NomeRun -Value "`"$pythonwExe`" `"$ScriptPath`""
Write-Host "Abertura com o Windows: ativada." -ForegroundColor Green

# ---------- 9. Iniciar agora ----------
Start-Process -FilePath $pythonwExe -ArgumentList "`"$ScriptPath`"" -WorkingDirectory $InstallDir

Write-Host ""
Write-Host "Concluído. Versão $($remoto.versao) em: $InstallDir" -ForegroundColor Green
Write-Host "O ícone do monitor já deve aparecer na bandeja, perto do relógio." -ForegroundColor Green
Write-Host "Para desativar a abertura com o Windows, abra o painel, vá em Configurações e escolha Desligado." -ForegroundColor Green