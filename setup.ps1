# ASCII-only. One-click setup for InfiniTrader auto_start v2.
# Usage: powershell -ExecutionPolicy Bypass -File .\setup.ps1

param(
    [switch]$SkipTest,
    [switch]$SkipRegister
)

$ErrorActionPreference = 'Stop'
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$configPath = Join-Path $scriptDir 'config.json'
$examplePath = Join-Path $scriptDir 'config.example.json'
$startBat = Join-Path $scriptDir 'start_v2.bat'

Write-Host ""
Write-Host "========================================"
Write-Host " InfiniTrader Auto Start v2 - Setup"
Write-Host "========================================"
Write-Host ""

function Find-Python {
    $overrideLine = Select-String -Path $startBat -Pattern 'set "PY_OVERRIDE=' -ErrorAction SilentlyContinue
    if ($overrideLine -and $overrideLine.Line -match 'set "PY_OVERRIDE=([^"]+)"') {
        $p = $Matches[1].Trim()
        if ($p -and (Test-Path $p)) { return $p }
    }
    $candidates = @(
        "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe",
        "$env:LOCALAPPDATA\Programs\Python\Python311\python.exe",
        "$env:LOCALAPPDATA\Programs\Python\Python310\python.exe",
        'C:\Python312\python.exe',
        'C:\Python311\python.exe'
    )
    foreach ($c in $candidates) {
        if (Test-Path $c) { return $c }
    }
    $py = Get-Command python -ErrorAction SilentlyContinue
    if ($py) { return $py.Source }
    $launcher = Get-Command py -ErrorAction SilentlyContinue
    if ($launcher) { return $launcher.Source }
    return $null
}

function Find-AutoupdateExe {
    $candidates = @()
    $here = $scriptDir
    for ($i = 0; $i -lt 6; $i++) {
        $parent = Split-Path -Parent $here
        if (-not $parent -or $parent -eq $here) { break }
        $candidates += (Join-Path $parent 'autoupdate.exe')
        $here = $parent
    }
    $candidates += @(
        "$env:ProgramFiles\InfiniTrader_WxyAllProgramBetaX64\autoupdate.exe",
        "${env:ProgramFiles(x86)}\InfiniTrader_WxyAllProgramBetaX64\autoupdate.exe",
        'D:\InfiniTrader_WxyAllProgramBetaX64\autoupdate.exe',
        "$env:APPDATA\InfiniTrader_WxyAllProgramBetaX64\autoupdate.exe"
    )
    foreach ($c in ($candidates | Select-Object -Unique)) {
        if ($c -and (Test-Path $c)) { return $c }
    }
    return $null
}

function Read-JsonFile([string]$path) {
    $raw = Get-Content -Path $path -Raw -Encoding UTF8
    return $raw | ConvertFrom-Json
}

function Write-JsonFile([string]$path, $obj) {
    $json = $obj | ConvertTo-Json -Depth 10
    [System.IO.File]::WriteAllText($path, $json + "`n", [System.Text.UTF8Encoding]::new($false))
}

# --- Python ---
$python = Find-Python
if (-not $python) {
    Write-Host "[FAIL] Python not found."
    Write-Host "       Install Python 3.11/3.12 and check 'Add to PATH',"
    Write-Host "       or edit start_v2.bat: set PY_OVERRIDE=C:\path\to\python.exe"
    exit 1
}
Write-Host "[OK] Python: $python"
& $python -c "import ctypes; print('[OK] ctypes ready')" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "[FAIL] Python cannot import ctypes"
    exit 1
}

# --- config.json ---
if (-not (Test-Path $configPath)) {
    if (Test-Path $examplePath) {
        Copy-Item $examplePath $configPath
        Write-Host "[OK] Created config.json from config.example.json"
    }
    else {
        Write-Host "[FAIL] config.json missing and no config.example.json"
        exit 1
    }
}

$cfg = Read-JsonFile $configPath

# --- exe_path ---
$detected = Find-AutoupdateExe
$currentExe = [string]$cfg.exe_path
if (-not (Test-Path $currentExe) -and $detected) {
    $cfg.exe_path = $detected
    Write-Host "[OK] Auto-detected exe: $detected"
}
elseif (Test-Path $currentExe) {
    Write-Host "[OK] exe_path: $currentExe"
}
else {
    Write-Host "[WARN] autoupdate.exe not found automatically"
    $manual = Read-Host "Enter full path to autoupdate.exe (or Enter to skip)"
    if ($manual -and (Test-Path $manual)) {
        $cfg.exe_path = $manual
    }
}

# --- environment ---
Write-Host ""
Write-Host "Environment: local = your PC, cloud = VPS / Windows Server"
$envChoice = Read-Host "environment [local/cloud] (current: $($cfg.environment))"
if ($envChoice -match '^(local|cloud)$') {
    $cfg | Add-Member -NotePropertyName environment -NotePropertyValue $envChoice -Force
}

# --- credentials ---
if (-not $cfg.account) {
    $acc = Read-Host "Login account (recommended)"
    if ($acc) { $cfg | Add-Member -NotePropertyName account -NotePropertyValue $acc -Force }
}
if (-not $cfg.password) {
    $sec = Read-Host "Login password" -AsSecureString
    $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec)
    $pwd = [Runtime.InteropServices.Marshal]::PtrToStringAuto($bstr)
    if ($pwd) { $cfg | Add-Member -NotePropertyName password -NotePropertyValue $pwd -Force }
}

if (-not $cfg.PSObject.Properties['skip_weekends']) {
    $cfg | Add-Member -NotePropertyName skip_weekends -NotePropertyValue $true -Force
}

Write-JsonFile $configPath $cfg
Write-Host "[OK] Saved $configPath"

# --- test run ---
if (-not $SkipTest) {
    Write-Host ""
    $doTest = Read-Host "Run full test now? [Y/n]"
    if ($doTest -eq '' -or $doTest -match '^[Yy]') {
        Write-Host "[*] Starting test (weekend bypass with --force)..."
        Push-Location $scriptDir
        & $python (Join-Path $scriptDir 'infini_launcher.py') --force
        $testRc = $LASTEXITCODE
        Pop-Location
        if ($testRc -ne 0 -and $testRc -ne 11) {
            Write-Host "[WARN] Test exit code $testRc - check logs\run_*.log before registering task"
            $cont = Read-Host "Continue to register scheduled task anyway? [y/N]"
            if ($cont -notmatch '^[Yy]') {
                Write-Host "[--] Setup paused. Fix issues then run register_task.bat"
                exit $testRc
            }
        }
        else {
            Write-Host "[OK] Test finished (exit $testRc)"
        }
    }
}

# --- register task ---
if (-not $SkipRegister) {
    Write-Host ""
    $doReg = Read-Host "Register weekday 20:30 task now? [Y/n]"
    if ($doReg -eq '' -or $doReg -match '^[Yy]') {
        $regPs1 = Join-Path $scriptDir 'register_task_v2.ps1'
        & powershell -NoProfile -ExecutionPolicy Bypass -File $regPs1 -RemoveOld
        if ($LASTEXITCODE -ne 0) {
            Write-Host "[FAIL] Task registration failed. Try register_task.bat as admin."
            exit 1
        }
    }
}

Write-Host ""
Write-Host "========================================"
Write-Host " Setup complete"
Write-Host "========================================"
Write-Host " Config : $configPath"
Write-Host " Logs   : $scriptDir\logs\"
Write-Host " Test   : double-click test_run.bat"
Write-Host " Task   : InfiniAutoStartV2 (Mon-Fri 20:30, weekends skipped)"
Write-Host ""
exit 0
