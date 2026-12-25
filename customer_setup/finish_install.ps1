# Runs from the Inno Setup installer after files are copied.
# Account and password come from process environment variables, not the command line.
# UTF-8 with BOM.

param(
    [Parameter(Mandatory = $true)]
    [string]$Redist
)

$ErrorActionPreference = 'Continue'
$dest = Split-Path -Parent $MyInvocation.MyCommand.Path

function Add-Log([string]$msg) {
    $dir = Join-Path $dest 'logs'
    if (-not (Test-Path $dir)) {
        New-Item -ItemType Directory -Force -Path $dir | Out-Null
    }
    $line = (Get-Date -Format 'HH:mm:ss') + '  ' + $msg
    Add-Content -Path (Join-Path $dir 'install.log') -Value $line -Encoding UTF8
    Write-Host $line
}

function ConvertTo-JsonText([string]$value) {
    if ($null -eq $value) { return '' }
    return ($value.Replace('\', '\\').Replace('"', '\"').Replace("`r", '').Replace("`n", '\n').Replace("`t", '\t'))
}

function Set-JsonString([string]$text, [string]$key, [string]$value) {
    $escaped = ConvertTo-JsonText $value
    $pattern = '"' + [regex]::Escape($key) + '"\s*:\s*"(?:\\.|[^"\\])*"'
    $replacement = '"' + $key + '": "' + $escaped + '"'
    $updated = [regex]::Replace($text, $pattern, $replacement, 1)
    if ($updated -eq $text) {
        throw "配置模板里没有 $key"
    }
    return $updated
}

try {
    $account = [string][Environment]::GetEnvironmentVariable('INFINI_ACCOUNT', 'Process')
    $password = [string][Environment]::GetEnvironmentVariable('INFINI_PASSWORD', 'Process')
    $exePath = [string][Environment]::GetEnvironmentVariable('INFINI_EXE', 'Process')
    $at = [string][Environment]::GetEnvironmentVariable('INFINI_AT', 'Process')
    if ([string]::IsNullOrWhiteSpace($account) -or [string]::IsNullOrWhiteSpace($password)) {
        throw '账号或密码是空的，请返回上一步填写。'
    }
    if ([string]::IsNullOrWhiteSpace($exePath) -or -not (Test-Path -LiteralPath $exePath.Trim())) {
        throw "找不到无限易启动程序：$exePath"
    }
    if ($at -notmatch '^(?:[01]\d|2[0-3]):[0-5]\d$') {
        throw "启动时间不正确：$at"
    }

    $zip = Get-ChildItem -Path $Redist -Filter 'python-*-embed-amd64.zip' -ErrorAction SilentlyContinue | Select-Object -First 1
    $templatePath = Join-Path $dest 'config.example.json'
    if (-not $zip -or -not (Test-Path $templatePath)) {
        throw '安装包不完整，缺少运行环境或配置模板。'
    }

    Add-Log "安装到 $dest"
    $utf8 = New-Object System.Text.UTF8Encoding $false
    $text = [System.IO.File]::ReadAllText($templatePath, $utf8)
    $text = Set-JsonString $text 'exe_path' $exePath.Trim()
    $text = Set-JsonString $text 'account' $account.Trim()
    $text = Set-JsonString $text 'password' $password.Trim()
    [System.IO.File]::WriteAllText((Join-Path $dest 'config.json'), $text, $utf8)
    Add-Log "已写入路径和账号，密码不写入日志"

    $pyDir = Join-Path $dest 'python'
    $py = Join-Path $pyDir 'python.exe'
    if (-not (Test-Path $py)) {
        Add-Log '展开自带 Python'
        New-Item -ItemType Directory -Force -Path $pyDir | Out-Null
        Expand-Archive -Path $zip.FullName -DestinationPath $pyDir -Force
    }
    if (-not (Test-Path $py)) { throw 'Python 没有展开成功。' }

    $pth = Get-ChildItem -Path $pyDir -Filter 'python*._pth' | Select-Object -First 1
    if (-not $pth) { throw '找不到 Python 配置文件。' }
    $zipName = 'python312.zip'
    foreach ($line in [System.IO.File]::ReadAllLines($pth.FullName)) {
        if ($line -like 'python*.zip') { $zipName = $line.Trim(); break }
    }
    # ".." is the install folder, so infini_launcher.py can import winctl.
    [System.IO.File]::WriteAllText($pth.FullName, ($zipName + "`r`n..`r`n.`r`nimport site`r`n"), $utf8)

    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $py
    $psi.Arguments = '-c "import winctl; print(''ok'')"'
    $psi.WorkingDirectory = $dest
    $psi.UseShellExecute = $false
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.CreateNoWindow = $true
    $proc = New-Object System.Diagnostics.Process
    $proc.StartInfo = $psi
    [void]$proc.Start()
    $outTask = $proc.StandardOutput.ReadToEndAsync()
    $errTask = $proc.StandardError.ReadToEndAsync()
    $proc.WaitForExit()
    if ($proc.ExitCode -ne 0) {
        throw ("Python 组件检查失败。`r`n" + $outTask.Result + $errTask.Result)
    }
    Add-Log 'Python 可用'

    $taskScript = Join-Path $dest 'register_task_v2.ps1'
    Add-Log "登记工作日 $at 定时启动"
    $reg = New-Object System.Diagnostics.ProcessStartInfo
    $reg.FileName = 'powershell.exe'
    $reg.Arguments = "-NoProfile -ExecutionPolicy Bypass -File `"$taskScript`" -At $at -RemoveOld"
    $reg.WorkingDirectory = $dest
    $reg.UseShellExecute = $false
    $reg.RedirectStandardOutput = $true
    $reg.RedirectStandardError = $true
    $reg.CreateNoWindow = $true
    $regProc = New-Object System.Diagnostics.Process
    $regProc.StartInfo = $reg
    [void]$regProc.Start()
    $regOut = $regProc.StandardOutput.ReadToEndAsync()
    $regErr = $regProc.StandardError.ReadToEndAsync()
    $regProc.WaitForExit()
    $regText = $regOut.Result + $regErr.Result
    Add-Content -Path (Join-Path $dest 'logs\install.log') -Value $regText -Encoding UTF8
    if ($regProc.ExitCode -ne 0) {
        $tail = $regText
        if ($tail.Length -gt 1800) { $tail = $tail.Substring($tail.Length - 1800) }
        throw "定时任务没有登记成功。`r`n$tail"
    }
    Add-Log '安装完成'
    exit 0
}
catch {
    Add-Log $_.Exception.Message
    exit 1
}
