<#
.SYNOPSIS
  Updates the server on this PC to the latest code of the current branch, without losing data.
.DESCRIPTION
  1. Refuses if the working tree has uncommitted changes.
  2. Stops the server (scripts started by serve.ps1 / the scheduled task).
  3. Makes a labelled, verified backup (`...-before-update.db`, never rotated away). If the
     backup fails, the update stops and the server is started again unchanged.
  4. git pull --ff-only, then installs the Python packages from requirements.txt.
  5. Database migrations: listed, and applied only with -ApplyMigrations (after the backup).
     Without it, a pending migration stops the update before the server starts.
  6. Starts the server again (the scheduled task if installed, otherwise serve.ps1 in a new
     hidden window).
  The public frontend is not built here: Cloudflare Pages builds it from the GitHub repository.
  If something goes wrong after a migration, restore the before-update copy:
  docs/DEPLOYMENT.md, "Restaurare".
#>
param([switch]$ApplyMigrations)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root "backend"
$venvPython = Join-Path $backend ".venv\Scripts\python.exe"
$env:PYTHONUTF8 = "1"
$startDir = Get-Location

function Start-Server {
  if (Get-ScheduledTask -TaskName "ChordCraft Server" -ErrorAction SilentlyContinue) {
    Start-ScheduledTask -TaskName "ChordCraft Server"
    Write-Host "Server pornit (sarcina programata)."
  } else {
    # One quoted argument string: Start-Process does not quote paths with spaces itself.
    Start-Process powershell.exe -WindowStyle Hidden -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$(Join-Path $PSScriptRoot 'serve.ps1')`""
    Write-Host "Server pornit (serve.ps1, fereastra ascunsa)."
  }
}

Push-Location $root
try {
  if (git status --porcelain --untracked-files=no) { throw "Exista modificari necomise in proiect; actualizarea nu continua." }

  if (Get-ScheduledTask -TaskName "ChordCraft Server" -ErrorAction SilentlyContinue) { Stop-ScheduledTask -TaskName "ChordCraft Server" }
  & (Join-Path $PSScriptRoot "stop.ps1") -Quiet

  Push-Location $backend
  & $venvPython -m app.cli backup --label before-update
  $backedUp = $LASTEXITCODE
  Pop-Location
  if ($backedUp -eq 1) { Start-Server; throw "Copia de siguranta a esuat; codul nu a fost actualizat." }

  git pull --ff-only
  if ($LASTEXITCODE -ne 0) { Start-Server; throw "git pull a esuat; serverul a fost repornit cu versiunea veche." }
  & $venvPython -m pip install --disable-pip-version-check -q -r (Join-Path $backend "requirements.txt")
  if ($LASTEXITCODE -ne 0) { throw "Instalarea pachetelor Python a esuat; serverul NU a fost repornit." }

  Push-Location $backend
  $check = & $venvPython -m app.cli init-db
  $pending = $LASTEXITCODE
  if ($pending -eq 3) {
    $check | ForEach-Object { Write-Host $_ }
    if (-not $ApplyMigrations) { throw "Exista migrari noi. Copia before-update este facuta; ruleaza din nou cu -ApplyMigrations ca sa le aplici." }
    & $venvPython -m app.cli init-db --apply
    if ($LASTEXITCODE -ne 0) { throw "Migrarea a esuat; serverul NU a fost repornit. Restaureaza copia before-update (docs/DEPLOYMENT.md)." }
  } elseif ($pending -ne 0) { throw "Verificarea bazei de date a esuat." }
  Pop-Location

  Start-Server
} finally { Set-Location $startDir }
