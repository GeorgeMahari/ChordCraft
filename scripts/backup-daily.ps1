<#
.SYNOPSIS
  The daily backup (run by the "ChordCraft Backup" scheduled task, or by hand): a verified
  copy of the database in data\backups\, rotated, plus the off-site copy if configured.
.DESCRIPTION
  Exit codes (shown by Task Scheduler as "Last Run Result"):
    0  backup verified (and off-site copy made, if configured)
    1  backup FAILED: nothing usable was written; look at data\logs\backup.log
    2  local backup verified, but the off-site copy failed (folder missing, drive unplugged,
       sync client not running, disk full)
  Off-site folder (optional), e.g. a OneDrive folder or a USB drive:
    [Environment]::SetEnvironmentVariable('CHORDCRAFT_BACKUP_OFFSITE_DIR', 'D:\ChordCraftBackups', 'User')
  Keep: 14 daily and 8 weekly copies (CHORDCRAFT_BACKUP_KEEP_DAILY / _WEEKLY).
  Labelled copies (before-update, before-migration...) are never deleted automatically.
#>
$root = Split-Path -Parent $PSScriptRoot
$logDir = Join-Path $root "data\logs"
New-Item -ItemType Directory -Force $logDir | Out-Null
$log = Join-Path $logDir "backup.log"
foreach ($name in "CHORDCRAFT_BACKUP_OFFSITE_DIR", "CHORDCRAFT_BACKUP_KEEP_DAILY", "CHORDCRAFT_BACKUP_KEEP_WEEKLY") {
  $value = [Environment]::GetEnvironmentVariable($name, "User")
  if ($value -and -not [Environment]::GetEnvironmentVariable($name, "Process")) { Set-Item -Path "Env:$name" -Value $value }
}
$env:PYTHONUTF8 = "1"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8   # read Python's UTF-8 output correctly
Push-Location (Join-Path $root "backend")
try {
  $output = @(& .\.venv\Scripts\python.exe -m app.cli backup 2>&1 | ForEach-Object { "$_" })
  $code = $LASTEXITCODE
} finally { Pop-Location }
$output | ForEach-Object { Write-Host $_ }
# UTF-8 log, kept to its last 2000 lines (Tee-Object -Append would switch to UTF-16 in PowerShell 5.1).
$previous = if (Test-Path $log) { @(Get-Content $log -Encoding UTF8) } else { @() }
$lines = @($previous + $output) | Select-Object -Last 2000
[System.IO.File]::WriteAllLines($log, [string[]]$lines, (New-Object System.Text.UTF8Encoding $false))
exit $code
