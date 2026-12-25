# Build the customer installer. UTF-8 with BOM.
# Does not copy config.json account/password or logs.

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$cache = Join-Path $root '_redist_cache'
$stageRoot = Join-Path $root '_package_stage'
$publish = Join-Path $root '发布'
New-Item -ItemType Directory -Force -Path $cache, $publish | Out-Null

$pyZip = Join-Path $cache 'python-3.12.10-embed-amd64.zip'
$sharedZip = Join-Path (Split-Path -Parent $root) 'jince_ai_scraper\_redist_cache\python-3.12.10-embed-amd64.zip'
if (-not (Test-Path $pyZip) -or (Get-Item $pyZip).Length -lt 8000000) {
    if (Test-Path $sharedZip) {
        Copy-Item $sharedZip $pyZip
        Write-Host "copied python zip from scraper cache"
    }
    else {
        Write-Host 'download python embed zip'
        Invoke-WebRequest -Uri 'https://mirrors.huaweicloud.com/python/3.12.10/python-3.12.10-embed-amd64.zip' -OutFile $pyZip -UseBasicParsing
    }
}
if ((Get-Item $pyZip).Length -lt 8000000) { throw 'python zip is too small' }

if (Test-Path $stageRoot) { Remove-Item $stageRoot -Recurse -Force }
$stage = Join-Path $stageRoot 'pkg'
$payload = Join-Path $stage 'payload'
$redist = Join-Path $stage 'redist'
New-Item -ItemType Directory -Force -Path $payload, $redist | Out-Null

$files = @(
    'infini_launcher.py', 'winctl.py', 'start_v2.bat', 'test_run.bat',
    'register_task.bat', 'register_task_v2.ps1', 'uninstall.bat', 'open_cmd.bat',
    'config.example.json', 'README.md'
)
foreach ($name in $files) {
    Copy-Item (Join-Path $root $name) (Join-Path $payload $name)
}
Copy-Item $pyZip (Join-Path $redist 'python-3.12.10-embed-amd64.zip')

$utf8 = New-Object System.Text.UTF8Encoding $false
$utf8Bom = New-Object System.Text.UTF8Encoding $true
function Set-Utf8Bom([string]$path) {
    $text = [System.IO.File]::ReadAllText($path, $utf8)
    [System.IO.File]::WriteAllText($path, $text, $utf8Bom)
}

$localCfg = Get-Content (Join-Path $root 'config.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$secretAccount = [string]$localCfg.account
$secretPwd = [string]$localCfg.password
$example = Get-Content (Join-Path $payload 'config.example.json') -Raw -Encoding UTF8 | ConvertFrom-Json
if ([string]$example.account -ne '' -or [string]$example.password -ne '') {
    throw 'template account is not empty'
}
if ([string]$example.exe_path -ne 'C:\Program Files\InfiniTrader_WxyAllProgramBetaX64\autoupdate.exe') {
    throw 'template exe path is not the default'
}
if ($example.PSObject.Properties.Name -contains '_exe_path_云服务器') {
    throw 'template still has a second exe path'
}

$textExt = @('.py', '.bat', '.ps1', '.json', '.md', '.txt')
Get-ChildItem $payload -Recurse -File | Where-Object { $textExt -contains $_.Extension } | ForEach-Object {
    $text = [System.IO.File]::ReadAllText($_.FullName)
    if ($secretAccount -and $text.Contains($secretAccount)) {
        throw "local account leaked into $($_.Name)"
    }
    if ($secretPwd -and $secretPwd.Length -ge 4 -and $text.Contains($secretPwd)) {
        throw "local password leaked into $($_.Name)"
    }
}

Write-Host 'verify embedded python can import winctl'
$testRoot = Join-Path $env:TEMP 'infini_v2_pkg_test'
if (Test-Path $testRoot) { Remove-Item $testRoot -Recurse -Force }
$testPy = Join-Path $testRoot 'python'
New-Item -ItemType Directory -Force -Path $testPy | Out-Null
Expand-Archive -Path (Join-Path $redist 'python-3.12.10-embed-amd64.zip') -DestinationPath $testPy -Force
$pth = Get-ChildItem $testPy -Filter 'python*._pth' | Select-Object -First 1
$zipName = 'python312.zip'
foreach ($line in [System.IO.File]::ReadAllLines($pth.FullName)) {
    if ($line -like 'python*.zip') { $zipName = $line.Trim(); break }
}
[System.IO.File]::WriteAllText($pth.FullName, ($zipName + "`r`n..`r`n.`r`nimport site`r`n"), $utf8)
Copy-Item (Join-Path $payload 'winctl.py') (Join-Path $testRoot 'winctl.py')
& (Join-Path $testPy 'python.exe') -c "import winctl; print('winctl-ok')"
if ($LASTEXITCODE -ne 0) { throw 'winctl import failed in package test' }
Remove-Item $testRoot -Recurse -Force

$iscc = 'D:\Program Files\Inno Setup 7\ISCC.exe'
if (-not (Test-Path $iscc)) { throw "Inno Setup compiler not found: $iscc" }
$iss = Join-Path $root 'customer_setup\v2_setup.iss'
Set-Utf8Bom (Join-Path $root 'customer_setup\finish_install.ps1')
Set-Utf8Bom $iss
Write-Host 'compile installer'
& $iscc "/DStage=$stage" $iss
if ($LASTEXITCODE -ne 0) { throw 'ISCC failed' }

Remove-Item $stageRoot -Recurse -Force
$exeOut = Join-Path $publish '无限易定时启动_安装.exe'
if (-not (Test-Path $exeOut)) { throw "installer missing: $exeOut" }
$mb = [math]::Round((Get-Item $exeOut).Length / 1MB, 1)
Write-Host "OK $exeOut ($mb MB)"
