<#
.SYNOPSIS
    Registers the daily startup task in Windows Task Scheduler to run at 6AM daily with wake capability.

.NOTES
    Run this script as Administrator to register the task.
#>

$ErrorActionPreference = "Stop"

$taskName = "DailyOmniRouteHermesStartup"
$scriptPath = "C:\Users\User\Documents\dev\AMIS\scripts\daily-startup.ps1"
$logPath = "C:\Users\User\Documents\dev\AMIS\logs\daily-startup-$(Get-Date -Format 'yyyy-MM-dd').log"

# Ensure log directory exists
$logDir = Split-Path $logPath
if (-not (Test-Path $logDir)) {
    New-Item -ItemType Directory -Path $logDir -Force | Out-Null
}

# Delete existing task if it exists
$existingTask = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
if ($existingTask) {
    Unregister-ScheduledTask -TaskName $taskName -Confirm:$false
    Write-Host "Removed existing task: $taskName"
}

# Create the action - PowerShell with execution policy bypass
$action = New-ScheduledTaskAction `
    -Execute "powershell.exe" `
    -Argument "-ExecutionPolicy Bypass -File `"$scriptPath`" *>&1 | Tee-Object -FilePath `"$logPath`""

# Create trigger for 6AM daily
$trigger = New-ScheduledTaskTrigger -Daily -At 06:00

# Settings: wake to run, run whether user is logged on or not, highest privileges
$settings = New-ScheduledTaskSettingsSet `
    -WakeToRun `
    -StartWhenAvailable `
    -DontStopOnIdleEnd `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -Hidden `
    -ExecutionTimeLimit (New-TimeSpan -Hours 2)

# Principal: run as current user with highest privileges
$principal = New-ScheduledTaskPrincipal `
    -UserId (Get-CimInstance Win32_ComputerSystem).UserName `
    -LogonType Interactive `
    -RunLevel Highest

# Register the task
Register-ScheduledTask `
    -TaskName $taskName `
    -Action $action `
    -Trigger $trigger `
    -Settings $settings `
    -Principal $principal `
    -Description "Daily 6AM startup: Wake computer, start OmniRoute server (with retry), then start Hermes Agent gateway."

Write-Host "Task '$taskName' registered successfully!"
Write-Host "Will run daily at 06:00 with wake capability."
Write-Host "Script: $scriptPath"
Write-Host "Logs: $logPath"

# Also show the task for verification
Get-ScheduledTask -TaskName $taskName | Format-List TaskName, State, Triggers, Actions, Settings, Principal