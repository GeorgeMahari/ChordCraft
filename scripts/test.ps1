<#
.SYNOPSIS
  Runs backend (pytest) and frontend (TypeScript check + Vitest) tests. Tests use temporary
  databases only; the real data\ directory is never touched.
#>
$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $PSScriptRoot
$env:PYTHONUTF8 = "1"
$failed = @()

Write-Host "`n==> Backend: pytest" -ForegroundColor Magenta
Push-Location (Join-Path $root "backend")
& .\.venv\Scripts\python.exe -m pytest -q
if ($LASTEXITCODE -ne 0) { $failed += "backend" }
Pop-Location

Write-Host "`n==> Frontend: typecheck + vitest" -ForegroundColor Magenta
Push-Location (Join-Path $root "frontend")
npx tsc --noEmit -p .
if ($LASTEXITCODE -ne 0) { $failed += "typecheck" }
npx vitest run
if ($LASTEXITCODE -ne 0) { $failed += "frontend" }
Pop-Location

if ($failed.Count) { Write-Host "`nEsuat: $($failed -join ', ')" -ForegroundColor Red; exit 1 }
Write-Host "`nToate testele au trecut." -ForegroundColor Green
