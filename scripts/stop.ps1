<#
.SYNOPSIS
  Stops the processes started by dev.ps1 / serve.ps1 (including their child processes).
#>
param([switch]$Quiet)
$root = Split-Path -Parent $PSScriptRoot
$pidFile = Join-Path $root ".run\pids.json"
if (-not (Test-Path $pidFile)) {
  if (-not $Quiet) { Write-Host "Nu exista procese pornite de scripturi (.run\pids.json lipseste)." }
  exit 0
}
$pids = Get-Content $pidFile -Raw | ConvertFrom-Json
foreach ($name in $pids.PSObject.Properties.Name) {
  $id = $pids.$name
  if (Get-Process -Id $id -ErrorAction SilentlyContinue) {
    & taskkill.exe /PID $id /T /F | Out-Null
    if (-not $Quiet) { Write-Host "Oprit $name (PID $id)" }
  } elseif (-not $Quiet) { Write-Host "$name (PID $id) nu mai rula" }
}
Remove-Item $pidFile -Force
