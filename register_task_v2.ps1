# ASCII-only on purpose. PowerShell 5.1 on Chinese Windows reads UTF-8
# without BOM as GBK, which garbles CJK strings and breaks the parser.
# Usage (admin or current user):
#   powershell -ExecutionPolicy Bypass -File .\register_task_v2.ps1
#   powershell -ExecutionPolicy Bypass -File .\register_task_v2.ps1 -At 20:25 -RemoveOld

param(
    [string]$At = '20:30',
    [string]$TaskName = 'InfiniAutoStartV2',
    [switch]$RemoveOld
)

# Do NOT use Stop globally. schtasks writes to stderr when a task is missing,
# and PowerShell 5.1 turns that into a terminating NativeCommandError.
$ErrorActionPreference = 'Continue'

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$batPath = Join-Path $scriptDir 'start_v2.bat'

if (-not (Test-Path $batPath)) {
    Write-Host "[FATAL] start_v2.bat not found: $batPath"
    exit 1
}

Write-Host "[*] Task name : $TaskName"
Write-Host "[*] Run       : $batPath"
Write-Host "[*] Workdir   : $scriptDir"
Write-Host "[*] Trigger   : weekdays $At"
Write-Host "[*] User      : $env:USERDOMAIN\$env:USERNAME"

function Test-TaskExists([string]$name) {
    $t = Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
    return [bool]$t
}

function Remove-TaskIfExists([string]$name) {
    if (-not (Test-TaskExists $name)) {
        Write-Host "[--] No old task $name"
        return
    }
    try {
        Unregister-ScheduledTask -TaskName $name -Confirm:$false -ErrorAction Stop
        Write-Host "[OK] Removed old task $name"
    }
    catch {
        Write-Host "[WARN] Could not remove $name : $($_.Exception.Message)"
    }
}

function Register-ViaSchtasks {
    $tr = '"' + $batPath + '"'
    cmd /c "schtasks /Create /F /TN `"$TaskName`" /TR $tr /SC WEEKLY /D MON,TUE,WED,THU,FRI /ST $At /IT /RL LIMITED"
    if ($LASTEXITCODE -ne 0) {
        throw "schtasks /Create failed, exit $LASTEXITCODE"
    }
}

$created = $false
try {
    if (Get-Command New-ScheduledTaskAction -ErrorAction SilentlyContinue) {
        $action = New-ScheduledTaskAction -Execute $batPath -WorkingDirectory $scriptDir
        $trigger = New-ScheduledTaskTrigger `
            -Weekly `
            -DaysOfWeek Monday, Tuesday, Wednesday, Thursday, Friday `
            -At $At
        try {
            $settings = New-ScheduledTaskSettingsSet `
                -AllowStartIfOnBatteries `
                -DontStopIfGoingOnBatteries `
                -StartWhenAvailable `
                -WakeToRun `
                -ExecutionTimeLimit (New-TimeSpan -Hours 1) `
                -MultipleInstances IgnoreNew
        }
        catch {
            Write-Host "[!] Full settings not supported, using a slim set"
            $settings = New-ScheduledTaskSettingsSet `
                -StartWhenAvailable `
                -ExecutionTimeLimit (New-TimeSpan -Hours 1)
        }
        $principal = New-ScheduledTaskPrincipal `
            -UserId "$env:USERDOMAIN\$env:USERNAME" `
            -LogonType Interactive `
            -RunLevel Highest

        if (Test-TaskExists $TaskName) {
            Write-Host "[!] $TaskName already exists, replacing it"
            Remove-TaskIfExists $TaskName
        }
        Register-ScheduledTask `
            -TaskName $TaskName `
            -Action $action `
            -Trigger $trigger `
            -Settings $settings `
            -Principal $principal `
            -Description "InfiniTrader v2 auto start on weekdays at $At" | Out-Null
        $created = $true
        Write-Host "[OK] Created $TaskName (ScheduledTask cmdlets)"
    }
    else {
        throw "ScheduledTask cmdlets not available"
    }
}
catch {
    Write-Host "[!] Register-ScheduledTask failed: $($_.Exception.Message)"
    Write-Host "[!] Falling back to schtasks"
    try {
        Register-ViaSchtasks
        $created = $true
        Write-Host "[OK] Created $TaskName (schtasks)"
    }
    catch {
        Write-Host "[FATAL] $($_.Exception.Message)"
        exit 1
    }
}

if ($RemoveOld) {
    Remove-TaskIfExists 'InfiniAutoStart'
}

if (-not (Test-TaskExists $TaskName)) {
    Write-Host "[FATAL] $TaskName is still missing after register. Open taskschd.msc and look under Task Scheduler Library (root), name is InfiniAutoStartV2 not InfiniAutoStart."
    exit 1
}

Write-Host ""
Write-Host "[OK] Verified $TaskName exists"
Write-Host "[OK] Look in taskschd.msc -> Task Scheduler Library (the root, not a subfolder)"
Write-Host "[OK] Name must be InfiniAutoStartV2"
Write-Host "[TIP] Refresh the list with F5"
Write-Host "[TIP] Test now: schtasks /Run /TN $TaskName"
exit 0
