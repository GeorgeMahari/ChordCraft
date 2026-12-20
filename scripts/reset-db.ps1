<#
.SYNOPSIS
  DELETES ALL DATA and recreates an empty database. A backup is created first.
  You must type RESET to confirm.
#>
param([switch]$Seed)
$root = Split-Path -Parent $PSScriptRoot
$answer = Read-Host "Aceasta va sterge TOATE datele (conturi, aranjamente). Scrie RESET pentru a confirma"
if ($answer -ne "RESET") { Write-Host "Anulat."; exit 1 }
$env:PYTHONUTF8 = "1"
Push-Location (Join-Path $root "backend")
& .\.venv\Scripts\python.exe -m app.cli reset-db --confirm RESET
if ($Seed) { & .\.venv\Scripts\python.exe -m app.cli seed }
Pop-Location
