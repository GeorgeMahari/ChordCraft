<#
.SYNOPSIS
  One-time setup: Python venv + backend deps, frontend deps, .env, database migrations.
.PARAMETER Seed
  Also insert the demo songs (public-domain / traditional content, labeled "Demo").
.PARAMETER SkipAudio
  Skip all audio-analysis dependencies.
.PARAMETER SkipModels
  Install only the classical chord estimator, without the pretrained models (saves about 2.5 GB).
#>
param([switch]$Seed, [switch]$SkipAudio, [switch]$SkipModels)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root "backend"
$frontend = Join-Path $root "frontend"
$env:PYTHONUTF8 = "1"

function Step($text) { Write-Host "`n==> $text" -ForegroundColor Magenta }
function Require($cmd, $hint) {
  if (-not (Get-Command $cmd -ErrorAction SilentlyContinue)) { throw "Lipseste '$cmd'. $hint" }
}

Require "python" "Instaleaza Python 3.11+ de pe https://www.python.org/downloads/ (bifeaza 'Add to PATH')."
Require "npm" "Instaleaza Node.js 20 LTS de pe https://nodejs.org/."

$pyVersion = & python -c "import sys; print('%d.%d' % sys.version_info[:2])"
if ([version]$pyVersion -lt [version]"3.11") { throw "Este necesar Python 3.11+ (gasit $pyVersion)." }

Step "Mediu virtual Python (backend\.venv)"
$venvPython = Join-Path $backend ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPython)) { & python -m venv (Join-Path $backend ".venv") }
& $venvPython -m pip install --upgrade pip --quiet
& $venvPython -m pip install -r (Join-Path $backend "requirements.txt") --quiet
if ($LASTEXITCODE -ne 0) { throw "Instalarea dependentelor backend a esuat." }
if (-not $SkipAudio) {
  & $venvPython -m pip install -r (Join-Path $backend "requirements-audio.txt") --quiet
  if ($LASTEXITCODE -ne 0) { Write-Warning "Dependentele pentru analiza audio nu s-au instalat; restul aplicatiei functioneaza." }
  if (-not $SkipModels) {
    Step "Modele pentru acorduri, ritm, voce si versuri (descarcare mare)"
    if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) { Write-Warning "Lipseste FFmpeg, necesar analizei cu modele. Instaleaza: winget install Gyan.FFmpeg" }
    & $venvPython -m pip install -r (Join-Path $backend "requirements-ml.txt") --quiet
    if ($LASTEXITCODE -eq 0) {
      Push-Location $backend
      & $venvPython -m app.cli download-models
      Pop-Location
    }
    if ($LASTEXITCODE -ne 0) { Write-Warning "Modelele nu s-au instalat complet; ramane disponibil estimatorul clasic." }
  }
}
& $venvPython -m pip install "pytest==8.3.4" --quiet

Step "Dependente frontend (npm ci)"
Push-Location $frontend
try {
  if (Test-Path "package-lock.json") { npm ci --no-audit --no-fund } else { npm install --no-audit --no-fund }
  if ($LASTEXITCODE -ne 0) { throw "npm install a esuat." }
} finally { Pop-Location }

Step "Fisier de configurare .env"
$envFile = Join-Path $root ".env"
if (-not (Test-Path $envFile)) {
  Copy-Item (Join-Path $root ".env.example") $envFile
  Write-Host "Creat .env din .env.example"
} else { Write-Host ".env exista deja (nu a fost modificat)" }

Step "Baza de date (migratii Alembic)"
Push-Location $backend
try {
  & $venvPython -m app.cli init-db
  if ($LASTEXITCODE -eq 3) { Write-Host "Migrarile nu au fost aplicate (baza exista deja). Dupa backup: python -m app.cli init-db --apply" -ForegroundColor Yellow }
  elseif ($LASTEXITCODE -ne 0) { throw "Initializarea bazei de date a esuat." }
  if ($Seed) { & $venvPython -m app.cli seed }
} finally { Pop-Location }

Write-Host "`nGata. Porneste aplicatia cu: .\scripts\dev.ps1" -ForegroundColor Green
