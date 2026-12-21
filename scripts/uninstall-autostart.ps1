<#
.SYNOPSIS
  Removes the "ChordCraft Server" and "ChordCraft Backup" scheduled tasks and stops the server
  they started. Data, backups and secrets are not touched.
#>
[CmdletBinding(SupportsShouldProcess)]
param()
$root = Split-Path -Parent $PSScriptRoot
foreach ($name in "ChordCraft Server", "ChordCraft Backup") {
  $task = Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
  if (-not $task) { Write-Host "$name nu este instalat."; continue }
  if ($PSCmdlet.ShouldProcess($name, "Stop and unregister scheduled task")) {
    Stop-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
    Unregister-ScheduledTask -TaskName $name -Confirm:$false
    Write-Host "Sters: $name"
  }
}
if (-not $WhatIfPreference) { & (Join-Path $PSScriptRoot "stop.ps1") -Quiet }
