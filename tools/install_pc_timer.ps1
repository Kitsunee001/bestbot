# BestBot timer on this PC (2026-12-07, user request): Windows runs tools\pc_timer.py every 5 minutes, which starts
# the hosted GitHub check at each slot (see that file). Runs as you, only while you're logged in; it can wake the PC
# from sleep if Windows allows wake timers. Remove it with:  Unregister-ScheduledTask -TaskName "BestBot timer"
$root = Split-Path -Parent $PSScriptRoot
$pythonw = Join-Path $env:LOCALAPPDATA "Programs\Python\Python315\pythonw.exe"
if (-not (Test-Path $pythonw)) { throw "pythonw.exe not found at $pythonw" }
$script = Join-Path $root "tools\pc_timer.py"
$action = New-ScheduledTaskAction -Execute $pythonw -Argument "`"$script`"" -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).Date -RepetitionInterval (New-TimeSpan -Minutes 5)
$settings = New-ScheduledTaskSettingsSet -WakeToRun -StartWhenAvailable -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 3) -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName "BestBot timer" -Action $action -Trigger $trigger -Settings $settings `
    -Description "Starts BestBot's GitHub check at each slot (tools\pc_timer.py). Alerts only; never trades." -Force | Out-Null
$t = Get-ScheduledTask -TaskName "BestBot timer"
"Registered: $($t.TaskName), state $($t.State), every 5 minutes"
