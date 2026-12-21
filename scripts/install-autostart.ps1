<#
.SYNOPSIS
  Registers two scheduled tasks for the current Windows user (no administrator rights):
    "ChordCraft Server"  at logon: .\scripts\serve.ps1 (API + worker), hidden, restarted
                         up to 3 times, 1 minute apart, if it fails
    "ChordCraft Backup"  every day at 03:00: .\scripts\backup-daily.ps1; if the PC was off
                         at 03:00 it runs as soon as possible afterwards
.DESCRIPTION
  Run it yourself when you decide to; nothing else in the project registers tasks.
  Undo with .\scripts\uninstall-autostart.ps1. Re-running replaces both tasks.
  Before installing: .\scripts\setup-secrets.ps1 must have been run, and the database must be
  migrated (serve.ps1 refuses to start otherwise; the task would only retry and stop).
  The tasks run only while you are logged in (no stored password). With "Sleep" enabled in
  the Windows power plan the site goes offline when the PC sleeps (docs/DEPLOYMENT.md).
  Use -WhatIf to see what would be registered without changing anything.
#>
[CmdletBinding(SupportsShouldProcess)]
param([string]$BackupTime = "03:00")
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$user = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$powershell = Join-Path $env:SystemRoot "System32\WindowsPowerShell\v1.0\powershell.exe"
function New-ScriptAction([string]$Script) {
  New-ScheduledTaskAction -Execute $powershell -WorkingDirectory $root `
    -Argument "-NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$(Join-Path $root "scripts\$Script")`""
}
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited

$serverSettings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable `
  -MultipleInstances IgnoreNew -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero)
$serverTrigger = New-ScheduledTaskTrigger -AtLogOn -User $user
$serverTrigger.Delay = "PT30S"   # let the network and Tailscale come up first

$backupSettings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable `
  -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 30)
$backupTrigger = New-ScheduledTaskTrigger -Daily -At $BackupTime

$tasks = @(
  @{ Name = "ChordCraft Server"; Action = (New-ScriptAction "serve.ps1"); Trigger = $serverTrigger; Settings = $serverSettings;
     Description = "API ChordCraft pe 127.0.0.1:8000 si workerul de analiza (scripts\serve.ps1)." },
  @{ Name = "ChordCraft Backup"; Action = (New-ScriptAction "backup-daily.ps1"); Trigger = $backupTrigger; Settings = $backupSettings;
     Description = "Copie de siguranta verificata a bazei ChordCraft, cu rotatie (scripts\backup-daily.ps1)." }
)
foreach ($task in $tasks) {
  if ($PSCmdlet.ShouldProcess($task.Name, "Register scheduled task for $user")) {
    Register-ScheduledTask -TaskName $task.Name -Action $task.Action -Trigger $task.Trigger -Settings $task.Settings `
      -Principal $principal -Description $task.Description -Force | Out-Null
    Write-Host "Inregistrat: $($task.Name)" -ForegroundColor Green
  }
}
if (-not $WhatIfPreference) {
  Write-Host "Serverul porneste la urmatoarea autentificare; acum: Start-ScheduledTask -TaskName 'ChordCraft Server'"
  Write-Host "Starea: Get-ScheduledTaskInfo -TaskName 'ChordCraft Backup' (LastTaskResult 0 = ok, 2 = copia externa a esuat)"
}
