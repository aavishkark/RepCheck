# RepCheck — One-command local bootstrap & launcher (Windows PowerShell 5.1+)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$backendDir = Join-Path $root "backend"
$frontendDir = Join-Path $root "frontend"
$venvDir = Join-Path $backendDir ".venv"
$venvPython = Join-Path $venvDir "Scripts\python.exe"
$envFile = Join-Path $root ".env"
$viteBin = Join-Path $frontendDir "node_modules\.bin\vite.cmd"

function Refresh-SessionPath {
    $machinePath = [Environment]::GetEnvironmentVariable("Path", "Machine")
    $userPath = [Environment]::GetEnvironmentVariable("Path", "User")
    $combined = @($machinePath, $userPath) | Where-Object { -not [string]::IsNullOrWhiteSpace($_) }
    if ($combined.Count -gt 0) {
        $env:Path = $combined -join ";"
    }
}

function Test-RealPython {
    param(
        [Parameter(Mandatory = $true)][string]$Exe,
        [string[]]$PrefixArgs = @()
    )
    if ($Exe -match "\\Microsoft\\WindowsApps\\") {
        return $false
    }
    try {
        $ver = & $Exe @PrefixArgs -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')" 2>$null
        if ($LASTEXITCODE -ne 0 -or -not $ver) {
            return $false
        }
        $parts = ($ver | Select-Object -Last 1).ToString().Trim().Split(".")
        if ($parts.Count -lt 2) { return $false }
        $major = [int]$parts[0]
        $minor = [int]$parts[1]
        return ($major -gt 3 -or ($major -eq 3 -and $minor -ge 11))
    } catch {
        return $false
    }
}

function Find-Python {
    # 1. Check py launcher in PATH, then standard per-user winget/python.org location
    $launcherCandidates = @()
    $pyCmd = Get-Command py -ErrorAction SilentlyContinue
    if ($pyCmd -and $pyCmd.Source) {
        $launcherCandidates += $pyCmd.Source
    }
    $localLauncher = Join-Path $env:LocalAppData "Programs\Python\Launcher\py.exe"
    if (Test-Path $localLauncher) {
        $launcherCandidates += $localLauncher
    }

    foreach ($launcher in ($launcherCandidates | Select-Object -Unique)) {
        foreach ($flag in @("-3.13", "-3.12", "-3.11", "-3")) {
            if (Test-RealPython -Exe $launcher -PrefixArgs @($flag)) {
                return @{ Exe = $launcher; Args = @($flag) }
            }
        }
    }

    # 2. Check python / python3 on PATH (explicitly skipping Microsoft Store WindowsApps stubs)
    foreach ($name in @("python", "python3")) {
        $cmds = Get-Command $name -All -ErrorAction SilentlyContinue
        foreach ($c in $cmds) {
            if ($c.Source -and (Test-RealPython -Exe $c.Source)) {
                return @{ Exe = $c.Source; Args = @() }
            }
        }
    }

    # 3. Direct fallback paths for standard Windows Python installs
    $directPaths = @(
        (Join-Path $env:LocalAppData "Programs\Python\Python313\python.exe"),
        (Join-Path $env:LocalAppData "Programs\Python\Python312\python.exe"),
        (Join-Path $env:LocalAppData "Programs\Python\Python311\python.exe"),
        "C:\Python313\python.exe",
        "C:\Python312\python.exe",
        "C:\Python311\python.exe"
    )
    foreach ($p in $directPaths) {
        if ((Test-Path $p) -and (Test-RealPython -Exe $p)) {
            return @{ Exe = $p; Args = @() }
        }
    }

    return $null
}

# 1. Reload PATH so newly installed Python / Node.js are detected immediately
Refresh-SessionPath

# 2. Verify Node.js & npm (required for Vite frontend)
$nodeCmd = Get-Command node -ErrorAction SilentlyContinue
$npmCmd = Get-Command npm -ErrorAction SilentlyContinue
if (-not $nodeCmd -or -not $npmCmd) {
    Write-Host "ERROR: Node.js (18+) and npm are required for the frontend." -ForegroundColor Red
    Write-Host "Install via: winget install -e --id OpenJS.NodeJS.LTS" -ForegroundColor Yellow
    Write-Host "Or download from https://nodejs.org/ and re-run .\start.ps1." -ForegroundColor Yellow
    exit 1
}
$nodeVerRaw = (& $nodeCmd.Source -v 2>$null).Trim().TrimStart("v")
$nodeMajor = 0
if ($nodeVerRaw -match "^(\d+)\.") { $nodeMajor = [int]$Matches[1] }
if ($nodeMajor -lt 18) {
    Write-Host "ERROR: Node.js v$nodeVerRaw detected, but RepCheck requires Node.js 18+." -ForegroundColor Red
    exit 1
}

# 3. Warn (do not block) if .env is missing
if (-not (Test-Path $envFile)) {
    Write-Host "NOTE: No .env file found at repo root." -ForegroundColor Yellow
    Write-Host "      RepCheck will run in deterministic fallback mode." -ForegroundColor Yellow
    Write-Host "      For Groq LLM assessment: Copy-Item .env.example .env and add GROQ_API_KEY." -ForegroundColor Yellow
}

# 4. Create backend\.venv if missing
if (-not (Test-Path $venvPython)) {
    $py = Find-Python
    if (-not $py) {
        Write-Host "ERROR: Python 3.11+ was not found (Microsoft Store WindowsApps stubs are ignored)." -ForegroundColor Red
        Write-Host "Install via: winget install -e --id Python.Python.3.13" -ForegroundColor Yellow
        Write-Host "Or install from https://www.python.org/downloads/ with 'Add python.exe to PATH' and 'py launcher' checked." -ForegroundColor Yellow
        Write-Host "Then restart PowerShell (or run .\start.ps1 again)." -ForegroundColor Yellow
        exit 1
    }
    Write-Host "Creating Python virtual environment in backend\.venv using $($py.Exe) $($py.Args -join ' ') ..." -ForegroundColor Cyan
    & $py.Exe @($py.Args) -m venv $venvDir
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path $venvPython)) {
        Write-Host "ERROR: Failed to create virtual environment at $venvDir." -ForegroundColor Red
        exit 1
    }
}

# 5. Install backend requirements if core imports (including OpenCV CSRT) are missing
$importsOk = $false
try {
    & $venvPython -c "import fastapi, uvicorn, multipart, dotenv, pydantic, openai, numpy, cv2, mediapipe; assert hasattr(cv2, 'TrackerCSRT_create') or hasattr(getattr(cv2, 'legacy', None), 'TrackerCSRT_create')" 2>$null
    if ($LASTEXITCODE -eq 0) { $importsOk = $true }
} catch {
    $importsOk = $false
}
if (-not $importsOk) {
    Write-Host "Installing backend Python dependencies (first run may take 1-2 minutes)..." -ForegroundColor Cyan
    & $venvPython -m pip install --upgrade pip
    if ($LASTEXITCODE -ne 0) {
        Write-Host "ERROR: pip upgrade failed." -ForegroundColor Red
        exit 1
    }
    & $venvPython -m pip install -r (Join-Path $backendDir "requirements.txt")
    if ($LASTEXITCODE -ne 0) {
        Write-Host "ERROR: Failed to install backend\requirements.txt." -ForegroundColor Red
        exit 1
    }
}

# 6. Install frontend dependencies if Vite is missing
if (-not (Test-Path $viteBin)) {
    Write-Host "Installing frontend dependencies in frontend\ ..." -ForegroundColor Cyan
    Push-Location $frontendDir
    try {
        npm install
        if ($LASTEXITCODE -ne 0) {
            throw "npm install failed with exit code $LASTEXITCODE."
        }
    } finally {
        Pop-Location
    }
}

# 7. Launch backend and frontend in separate PowerShell windows (escape single quotes in paths)
$backendDirEsc = $backendDir.Replace("'", "''")
$frontendDirEsc = $frontendDir.Replace("'", "''")

Write-Host "Starting RepCheck backend on http://127.0.0.1:8000 ..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList @(
    "-NoExit",
    "-Command",
    "Set-Location '$backendDirEsc'; & '.\.venv\Scripts\python.exe' -m uvicorn main:app --host 127.0.0.1 --port 8000 --reload"
)

Start-Sleep -Seconds 2

Write-Host "Starting RepCheck frontend on http://localhost:5173 ..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList @(
    "-NoExit",
    "-Command",
    "Set-Location '$frontendDirEsc'; npm run dev"
)

Write-Host ""
Write-Host "RepCheck launched!" -ForegroundColor Green
Write-Host "  Frontend: http://localhost:5173" -ForegroundColor Green
Write-Host "  Backend:  http://127.0.0.1:8000/api/health" -ForegroundColor Green
