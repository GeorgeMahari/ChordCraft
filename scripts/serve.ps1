<#
.SYNOPSIS
  Production mode on this PC: the API on 127.0.0.1:8000 plus the local analysis worker,
  restarted if either stops. Stop with .\scripts\stop.ps1 (or Ctrl+C in its window).
.DESCRIPTION
  The public site is served by Cloudflare Pages; visitors reach this API only through the
  Pages function and Tailscale Funnel (docs/DEPLOYMENT.md). This script therefore does not
  build or serve the frontend.

  Refuses to start when:
    - the secrets are missing (create them once with .\scripts\setup-secrets.ps1);
    - the database has migrations that were not applied (it never migrates by itself:
      back up first, then `cd backend; .venv\Scripts\python -m app.cli init-db --apply`).

  The API listens only on 127.0.0.1: nothing on the local network can reach it directly, and
  every request must carry the origin secret (backend/app/core/origin.py).
  Logs: .run\api.log(.err), data\logs\worker.log.
#>
param([int]$Port = 8000, [switch]$NoWorker)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root "backend"
$runDir = Join-Path $root ".run"
$venvPython = Join-Path $backend ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPython)) { throw "Mediul Python lipseste. Ruleaza mai intai .\scripts\setup.ps1" }
New-Item -ItemType Directory -Force $runDir | Out-Null

function Read-Secret([string]$Name) {
  $value = [Environment]::GetEnvironmentVariable($Name, "Process")
  if (-not $value) { $value = [Environment]::GetEnvironmentVariable($Name, "User") }
  if (-not $value) { throw "Lipseste variabila de mediu $Name. Ruleaza o data .\scripts\setup-secrets.ps1" }
  Set-Item -Path "Env:$Name" -Value $value
}
Read-Secret "CHORDCRAFT_ORIGIN_SECRET"
Read-Secret "CHORDCRAFT_WORKER_TOKEN_HASHES"
if (-not $NoWorker) { Read-Secret "CHORDCRAFT_WORKER_TOKEN" }
$offsite = [Environment]::GetEnvironmentVariable("CHORDCRAFT_BACKUP_OFFSITE_DIR", "User")
if ($offsite) { $env:CHORDCRAFT_BACKUP_OFFSITE_DIR = $offsite }

$env:PYTHONUTF8 = "1"
$env:CHORDCRAFT_ENV = "production"
$env:CHORDCRAFT_COOKIE_SECURE = "true"     # the public site is HTTPS only
$env:CHORDCRAFT_CORS_ORIGINS = ""          # same origin through the proxy: no CORS at all
$env:CHORDCRAFT_API_URL = "http://127.0.0.1:$Port"   # the local worker talks to the API directly

Push-Location $backend
$migration = & $venvPython -m app.cli init-db
$migrated = $LASTEXITCODE
Pop-Location
if ($migrated -eq 3) {
  $migration | ForEach-Object { Write-Host $_ }
  throw "Baza de date are migrari neaplicate; serverul nu porneste si nu o modifica. Fa un backup (.\scripts\backup.ps1), apoi: cd backend; .venv\Scripts\python -m app.cli init-db --apply"
}
if ($migrated -ne 0) { throw "Verificarea bazei de date a esuat." }

$apiLog = Join-Path $runDir "api.log"
$workerLog = Join-Path $runDir "worker.log"
function Start-Api {
  # --no-proxy-headers: the visitor's IP comes only from the proxy, with the secret (core/origin.py).
  Start-Process -FilePath $venvPython -WorkingDirectory $backend -PassThru -WindowStyle Hidden `
    -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "$Port", "--no-proxy-headers", "--no-server-header", "--timeout-keep-alive", "30" `
    -RedirectStandardOutput $apiLog -RedirectStandardError "$apiLog.err"
}
function Start-Worker {
  $p = Start-Process -FilePath $venvPython -WorkingDirectory $backend -PassThru -WindowStyle Hidden `
    -ArgumentList "-m", "app.worker_agent" -RedirectStandardOutput $workerLog -RedirectStandardError "$workerLog.err"
  try { $p.PriorityClass = "BelowNormal" } catch { }   # keep the PC responsive while it analyses
  $p
}
function Save-Pids($api, $worker) {
  $pids = [ordered]@{ supervisor = $PID; server = $api.Id }
  if ($worker) { $pids.worker = $worker.Id }
  $pids | ConvertTo-Json | Set-Content (Join-Path $runDir "pids.json") -Encoding utf8
}
function Wait-Healthy($api) {
  $headers = @{ "X-ChordCraft-Origin" = $env:CHORDCRAFT_ORIGIN_SECRET }
  for ($i = 0; $i -lt 60; $i++) {
    try { if ((Invoke-WebRequest "http://127.0.0.1:$Port/api/health" -Headers $headers -UseBasicParsing -TimeoutSec 2).StatusCode -eq 200) { return $true } } catch { }
    if ($api.HasExited) { return $false }
    Start-Sleep -Milliseconds 500
  }
  $false
}

$api = Start-Api
if (-not (Wait-Healthy $api)) { Get-Content "$apiLog.err" -Tail 25 -ErrorAction SilentlyContinue; throw "API-ul nu a pornit." }
$worker = if ($NoWorker) { $null } else { Start-Worker }
Save-Pids $api $worker
Write-Host "ChordCraft ruleaza (productie): API pe 127.0.0.1:$Port$(if ($worker) { ' + worker local' }). Oprire: .\scripts\stop.ps1" -ForegroundColor Green

# Supervise: restart whatever stops; give up (exit 1, so Task Scheduler restarts this script)
# when the API fails 5 times within 10 minutes.
$failures = New-Object System.Collections.Generic.List[datetime]
try {
  while ($true) {
    Start-Sleep -Seconds 5
    if ($api.HasExited) {
      $failures.Add((Get-Date))
      $recent = @($failures | Where-Object { $_ -gt (Get-Date).AddMinutes(-10) })
      Write-Warning "$(Get-Date -Format s) API-ul s-a oprit (cod $($api.ExitCode)); repornire ($($recent.Count)/5 in 10 minute)."
      if ($recent.Count -ge 5) { throw "API-ul se opreste repetat; vezi $apiLog.err" }
      $api = Start-Api
      if (-not (Wait-Healthy $api)) { continue }
      Save-Pids $api $worker
    }
    if ($worker -and $worker.HasExited) {
      Write-Warning "$(Get-Date -Format s) Workerul s-a oprit (cod $($worker.ExitCode)); repornire in 30 s."
      Start-Sleep -Seconds 30
      $worker = Start-Worker
      Save-Pids $api $worker
    }
  }
} finally {
  foreach ($p in @($worker, $api)) { if ($p -and -not $p.HasExited) { & taskkill.exe /PID $p.Id /T /F | Out-Null } }
}
