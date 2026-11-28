# Full Sight start-up task. The installer runs this elevated.
#   -Install     register the "Full Sight" sign-in task, then start the engine now
#   -RemoveTask  remove the task (the "start when I sign in" box was unticked)
#   -Uninstall   stop the engine, remove the task and Full Sight's own firewall rules
param([switch]$Install, [switch]$RemoveTask, [switch]$Uninstall)
$ErrorActionPreference = 'Stop'
$app = Split-Path -Parent $PSScriptRoot
$task = 'Full Sight'

function Stop-Engine {
    Stop-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue
    Get-Process python, pythonw -ErrorAction SilentlyContinue |
        Where-Object { $_.Path -and $_.Path.StartsWith("$app\", [StringComparison]::OrdinalIgnoreCase) } |
        Stop-Process -Force -ErrorAction SilentlyContinue
}

if ($Install) {
    # The signed-in user, even when the installer was elevated with another account's password.
    $user = (Get-CimInstance Win32_ComputerSystem).UserName
    if (-not $user) { $user = "$env:USERDOMAIN\$env:USERNAME" }
    $action = New-ScheduledTaskAction -Execute (Join-Path $app 'python\pythonw.exe') -Argument '-B server.py --no-browser' -WorkingDirectory $app
    $trigger = New-ScheduledTaskTrigger -AtLogOn -User $user
    $principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Highest
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew
    Register-ScheduledTask -TaskName $task -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force `
        -Description 'Starts the Full Sight engine in the background when you sign in. The Start-menu shortcut opens the dashboard.' | Out-Null
    # Start it now, so "Open Full Sight now" finds a running engine and needs no admin prompt.
    Stop-Engine
    $url = Join-Path $app 'data\url.txt'
    Remove-Item $url -ErrorAction SilentlyContinue
    Start-ScheduledTask -TaskName $task
    for ($i = 0; $i -lt 60 -and -not (Test-Path $url); $i++) { Start-Sleep -Milliseconds 250 }
}
elseif ($RemoveTask) {
    Unregister-ScheduledTask -TaskName $task -Confirm:$false -ErrorAction SilentlyContinue
}
elseif ($Uninstall) {
    Stop-Engine
    Unregister-ScheduledTask -TaskName $task -Confirm:$false -ErrorAction SilentlyContinue
    # Only Full Sight's own rules (Fortress and port blocks). Nothing else is touched.
    Get-NetFirewallRule -ErrorAction SilentlyContinue | Where-Object { $_.Name -like 'FullSight-*' } |
        Remove-NetFirewallRule -ErrorAction SilentlyContinue
}
