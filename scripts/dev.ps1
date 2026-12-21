<#
.SYNOPSIS
  Starts the backend (FastAPI, port 8000), the frontend (Vite, port 5173) and a local analysis
  worker in the background, waits until they answer, and reports failures with the relevant
  log lines. Stop them with .\scripts\stop.ps1
  The worker gets a random token for this run only (kept in memory, never written to disk).
.PARAMETER Open
  Open the app in the default browser once it is ready.
.PARAMETER NoWorker
  Do not start the local analysis worker (uploads then wait in the queue).
#>
param([switch]$Open, [switch]$NoWorker, [int]$BackendPort = 8000, [int]$FrontendPort = 5173)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root "backend"
$frontend = Join-Path $root "frontend"
$runDir = Join-Path $root ".run"
New-Item -ItemType Directory -Force $runDir | Out-Null

$venvPython = Join-Path $backend ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPython)) { throw "Mediul Python lipseste. Ruleaza mai intai .\scripts\setup.ps1" }
if (-not (Test-Path (Join-Path $frontend "node_modules"))) { throw "Dependentele frontend lipsesc. Ruleaza mai intai .\scripts\setup.ps1" }

function Test-PortInUse($port) {
  return [bool](Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue)
}
foreach ($p in @($BackendPort, $FrontendPort)) {
  if (Test-PortInUse $p) { throw "Portul $p este deja folosit. Ruleaza .\scripts\stop.ps1 sau inchide aplicatia care il ocupa." }
}

$env:PYTHONUTF8 = "1"
$env:CHORDCRAFT_API_URL = "http://127.0.0.1:$BackendPort"

# Creates a new database; an existing one with pending migrations is never changed here.
Push-Location $backend
$migration = & $venvPython -m app.cli init-db
$migrated = $LASTEXITCODE
Pop-Location
if ($migrated -eq 3) {
  $migration | ForEach-Object { Write-Host $_ }
  throw "Baza de date are migrari neaplicate; scriptul nu o modifica. Dupa backup: cd backend; .venv\Scripts\python -m app.cli init-db --apply"
}
if ($migrated -ne 0) { throw "Initializarea bazei de date a esuat. Ruleaza manual: cd backend; .venv\Scripts\python -m app.cli init-db" }

# Token for the local worker, valid for this run only: the API gets its hash, the worker the token.
$bytes = New-Object byte[] 32
[System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
$token = [Convert]::ToBase64String($bytes).TrimEnd("=").Replace("+", "-").Replace("/", "_")
$sha = [System.Security.Cryptography.SHA256]::Create()
$hash = -join ($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($token)) | ForEach-Object { $_.ToString("x2") })
$env:CHORDCRAFT_WORKER_TOKEN_HASHES = "local:$hash"
$env:CHORDCRAFT_WORKER_TOKEN = $token

$backendLog = Join-Path $runDir "backend.log"
$frontendLog = Join-Path $runDir "frontend.log"
$be = Start-Process -FilePath $venvPython -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "$BackendPort", "--reload" `
  -WorkingDirectory $backend -RedirectStandardOutput $backendLog -RedirectStandardError "$backendLog.err" -PassThru -WindowStyle Hidden
$fe = Start-Process -FilePath "npm.cmd" -ArgumentList "run", "dev", "--", "--port", "$FrontendPort", "--host", "127.0.0.1" `
  -WorkingDirectory $frontend -RedirectStandardOutput $frontendLog -RedirectStandardError "$frontendLog.err" -PassThru -WindowStyle Hidden
$pids = @{ backend = $be.Id; frontend = $fe.Id }
if (-not $NoWorker) {
  $workerLog = Join-Path $runDir "worker.log"
  $wk = Start-Process -FilePath $venvPython -ArgumentList "-m", "app.worker_agent" `
    -WorkingDirectory $backend -RedirectStandardOutput $workerLog -RedirectStandardError "$workerLog.err" -PassThru -WindowStyle Hidden
  $pids.worker = $wk.Id
}
$pids | ConvertTo-Json | Set-Content (Join-Path $runDir "pids.json") -Encoding utf8
Remove-Item Env:CHORDCRAFT_WORKER_TOKEN

function Wait-Http($url, $proc, $name, $logs) {
  for ($i = 0; $i -lt 60; $i++) {
    if ($proc.HasExited) { break }
    try {
      $r = Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 2
      if ($r.StatusCode -lt 500) { return $true }
    } catch { }
    Start-Sleep -Milliseconds 500
  }
  Write-Host "`n[$name] nu a pornit. Ultimele linii din log:" -ForegroundColor Red
  foreach ($log in $logs) { if (Test-Path $log) { Get-Content $log -Tail 25 } }
  return $false
}

$okBackend = Wait-Http "http://127.0.0.1:$BackendPort/api/health" $be "backend" @($backendLog, "$backendLog.err")
$okFrontend = Wait-Http "http://127.0.0.1:$FrontendPort/" $fe "frontend" @($frontendLog, "$frontendLog.err")
if (-not ($okBackend -and $okFrontend)) {
  & (Join-Path $PSScriptRoot "stop.ps1") -Quiet
  exit 1
}

Write-Host ""
Write-Host "Aplicatia ruleaza:" -ForegroundColor Green
Write-Host "  Interfata:   http://127.0.0.1:$FrontendPort"
Write-Host "  API (docs):  http://127.0.0.1:$BackendPort/api/docs"
if (-not $NoWorker) { Write-Host "  Worker:      analizele ruleaza local (log: .run\worker.log.err)" }
Write-Host "  Loguri:      $runDir"
Write-Host "  Oprire:      .\scripts\stop.ps1"
if ($Open) { Start-Process "http://127.0.0.1:$FrontendPort" }
