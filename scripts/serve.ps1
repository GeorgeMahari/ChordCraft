<#
.SYNOPSIS
  Single-process mode: builds the frontend and serves it from FastAPI on one port
  (closest to a packaged / desktop deployment). Stop with .\scripts\stop.ps1
#>
param([int]$Port = 8000, [switch]$SkipBuild)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root "backend"
$runDir = Join-Path $root ".run"
New-Item -ItemType Directory -Force $runDir | Out-Null
$env:PYTHONUTF8 = "1"
if (-not $SkipBuild) {
  Push-Location (Join-Path $root "frontend")
  npm run build
  $built = $LASTEXITCODE
  Pop-Location
  if ($built -ne 0) { throw "Build-ul frontend a esuat." }
}
$venvPython = Join-Path $backend ".venv\Scripts\python.exe"
Push-Location $backend
$migration = & $venvPython -m app.cli init-db
$migrated = $LASTEXITCODE
Pop-Location
if ($migrated -eq 3) {
  $migration | ForEach-Object { Write-Host $_ }
  throw "Baza de date are migrari neaplicate; scriptul nu o modifica. Dupa backup: cd backend; .venv\Scripts\python -m app.cli init-db --apply"
}
if ($migrated -ne 0) { throw "Initializarea bazei de date a esuat." }
$log = Join-Path $runDir "serve.log"
$p = Start-Process -FilePath $venvPython -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "$Port" `
  -WorkingDirectory $backend -RedirectStandardOutput $log -RedirectStandardError "$log.err" -PassThru -WindowStyle Hidden
@{ server = $p.Id } | ConvertTo-Json | Set-Content (Join-Path $runDir "pids.json") -Encoding utf8
$ready = $false
for ($i = 0; $i -lt 60; $i++) {
  try { if ((Invoke-WebRequest "http://127.0.0.1:$Port/api/health" -UseBasicParsing -TimeoutSec 2).StatusCode -eq 200) { $ready = $true; break } } catch { }
  if ($p.HasExited) { break }
  Start-Sleep -Milliseconds 500
}
if (-not $ready) { Get-Content "$log.err" -Tail 25; throw "Serverul nu a pornit." }
Write-Host "Aplicatia ruleaza la http://127.0.0.1:$Port (oprire: .\scripts\stop.ps1)" -ForegroundColor Green
