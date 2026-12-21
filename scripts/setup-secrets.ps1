<#
.SYNOPSIS
  Creates the secrets of the public setup as Windows user environment variables (never in a
  file of the project) and shows, once, the value to paste into Cloudflare Pages.
.DESCRIPTION
  CHORDCRAFT_ORIGIN_SECRET        shared by the API (checks it) and the Pages function (sends it)
  CHORDCRAFT_WORKER_TOKEN         the local worker's token
  CHORDCRAFT_WORKER_TOKEN_HASHES  what the API keeps of it: local:<sha256>

  Existing secrets are kept unless -Rotate is given. After -Rotate, update ORIGIN_SECRET in
  Cloudflare Pages and restart .\scripts\serve.ps1: until both are done the site shows
  "server offline".

  The value is printed only to this console. Do not paste it into chats, issues or files.
#>
param([switch]$Rotate)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$venvPython = Join-Path $root "backend\.venv\Scripts\python.exe"
if (-not (Test-Path $venvPython)) { throw "Mediul Python lipseste. Ruleaza mai intai .\scripts\setup.ps1" }

function New-Secret { & $venvPython -c "import secrets; print(secrets.token_urlsafe(48))" }
function Get-UserVar([string]$Name) { [Environment]::GetEnvironmentVariable($Name, "User") }
function Set-UserVar([string]$Name, [string]$Value) { [Environment]::SetEnvironmentVariable($Name, $Value, "User") }

$origin = Get-UserVar "CHORDCRAFT_ORIGIN_SECRET"
$originIsNew = $false
if ($Rotate -or -not $origin) {
  $origin = New-Secret
  Set-UserVar "CHORDCRAFT_ORIGIN_SECRET" $origin
  $originIsNew = $true
}
if ($Rotate -or -not (Get-UserVar "CHORDCRAFT_WORKER_TOKEN") -or -not (Get-UserVar "CHORDCRAFT_WORKER_TOKEN_HASHES")) {
  $token = New-Secret
  $hash = & $venvPython -c "import hashlib, sys; print(hashlib.sha256(sys.argv[1].encode()).hexdigest())" $token
  Set-UserVar "CHORDCRAFT_WORKER_TOKEN" $token
  Set-UserVar "CHORDCRAFT_WORKER_TOKEN_HASHES" "local:$hash"
  Write-Host "Token nou pentru workerul local salvat in variabilele de utilizator."
} else {
  Write-Host "Tokenul workerului local exista deja (pastrat)."
}

if ($originIsNew) {
  Write-Host ""
  Write-Host "Secret de origine NOU. Copiaza-l in Cloudflare Pages > Settings > Variables and Secrets," -ForegroundColor Yellow
  Write-Host "mediul Production, ca secret (Encrypt) cu numele ORIGIN_SECRET:" -ForegroundColor Yellow
  Write-Host ""
  Write-Host "  $origin"
  Write-Host ""
  Write-Host "Valoarea nu mai este afisata a doua oara; o poti citi oricand din variabila de utilizator CHORDCRAFT_ORIGIN_SECRET."
} else {
  Write-Host "Secretul de origine exista deja (pastrat; foloseste -Rotate pentru unul nou)."
}
Write-Host "Ferestrele PowerShell deschise inainte nu vad variabilele noi: deschide una noua."
