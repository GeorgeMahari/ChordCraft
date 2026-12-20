<#
.SYNOPSIS
  Starts the backend (FastAPI, port 8000) and frontend (Vite, port 5173) in the background,
  waits until both answer, and reports failures with the relevant log lines.
  Stop them with .\scripts\stop.ps1
.PARAMETER Open
  Open the app in the default browser once it is ready.
#>
param([switch]$Open, [int]$BackendPort = 8000, [int]$FrontendPort = 5173)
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

# Apply pending migrations (never deletes data).
Push-Location $backend
& $venvPython -m app.cli init-db | Out-Null
$migrated = $LASTEXITCODE
Pop-Location
if ($migrated -ne 0) { throw "Migrarea bazei de date a esuat. Ruleaza manual: cd backend; .venv\Scripts\python -m app.cli init-db" }

$backendLog = Join-Path $runDir "backend.log"
$frontendLog = Join-Path $runDir "frontend.log"
$be = Start-Process -FilePath $venvPython -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "$BackendPort", "--reload" `
  -WorkingDirectory $backend -RedirectStandardOutput $backendLog -RedirectStandardError "$backendLog.err" -PassThru -WindowStyle Hidden
$fe = Start-Process -FilePath "npm.cmd" -ArgumentList "run", "dev", "--", "--port", "$FrontendPort", "--host", "127.0.0.1" `
  -WorkingDirectory $frontend -RedirectStandardOutput $frontendLog -RedirectStandardError "$frontendLog.err" -PassThru -WindowStyle Hidden
@{ backend = $be.Id; frontend = $fe.Id } | ConvertTo-Json | Set-Content (Join-Path $runDir "pids.json") -Encoding utf8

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
Write-Host "  Loguri:      $runDir"
Write-Host "  Oprire:      .\scripts\stop.ps1"
if ($Open) { Start-Process "http://127.0.0.1:$FrontendPort" }
