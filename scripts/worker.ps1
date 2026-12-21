<#
.SYNOPSIS
  Runs this PC as an analysis worker for a ChordCraft server (in this window; Ctrl+C stops it
  and returns its current job to the queue).
.DESCRIPTION
  Needs two Windows user environment variables (never put them in a file of the project):
    CHORDCRAFT_API_URL       e.g. https://chordcraft.example.com
    CHORDCRAFT_WORKER_TOKEN  from `python -m app.cli worker-token pc` (the API gets the hash)
  Set them once with:
    [Environment]::SetEnvironmentVariable('CHORDCRAFT_API_URL', 'https://...', 'User')
    [Environment]::SetEnvironmentVariable('CHORDCRAFT_WORKER_TOKEN', '<token>', 'User')
  The worker only makes outgoing HTTPS requests: no port needs to be opened on the router.
  If the PC sleeps or loses the network, the server returns the job to the queue and the
  worker picks work up again when it is back.
#>
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root "backend"
$venvPython = Join-Path $backend ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPython)) { throw "Mediul Python lipseste. Ruleaza mai intai .\scripts\setup.ps1" }

foreach ($name in "CHORDCRAFT_API_URL", "CHORDCRAFT_WORKER_TOKEN") {
  $value = [Environment]::GetEnvironmentVariable($name, "Process")
  if (-not $value) { $value = [Environment]::GetEnvironmentVariable($name, "User") }
  if (-not $value) { throw "Variabila de mediu $name lipseste (vezi: Get-Help .\scripts\worker.ps1 -Full)." }
  Set-Item -Path "Env:$name" -Value $value
}
$env:PYTHONUTF8 = "1"
Write-Host "Worker ChordCraft -> $env:CHORDCRAFT_API_URL (Ctrl+C pentru oprire; log: data\logs\worker.log)"
Push-Location $backend
try {
  $process = Start-Process -FilePath $venvPython -ArgumentList "-m", "app.worker_agent" -NoNewWindow -PassThru
  $process.PriorityClass = "BelowNormal"   # keep the PC responsive while it analyses
  $process.WaitForExit()
} finally { Pop-Location }
