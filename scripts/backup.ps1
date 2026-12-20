<#
.SYNOPSIS
  Creates a consistent copy of the SQLite database in data\backups\ (safe while the server runs).
#>
$root = Split-Path -Parent $PSScriptRoot
$env:PYTHONUTF8 = "1"
Push-Location (Join-Path $root "backend")
& .\.venv\Scripts\python.exe -m app.cli backup
Pop-Location
