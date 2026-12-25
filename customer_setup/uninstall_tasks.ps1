# Remove the weekday auto-start task. ASCII-only.
$ErrorActionPreference = 'Continue'
foreach ($name in @('InfiniAutoStartV2', 'InfiniAutoStart')) {
    Unregister-ScheduledTask -TaskName $name -Confirm:$false -ErrorAction SilentlyContinue
    cmd /c "schtasks /Delete /TN `"$name`" /F >nul 2>nul"
}
exit 0
