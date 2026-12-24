# Installs this folder's parsec_lock.ps1 as the work-hours lock (Windows asks for administrator rights).
#     powershell -ExecutionPolicy Bypass -File .\update_lock.ps1 -FirstDaysOff "2027-01-15,2027-01-18"
# -FirstDaysOff is only for the very first install: it's ignored once there is a days_off.txt.
param([string]$FirstDaysOff = "", [switch]$Elevated)
$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$lockDir = "C:\ProgramData\ObeliskLock"
if ($FirstDaysOff -and $FirstDaysOff -notmatch '^\d{4}-\d\d-\d\d(,\d{4}-\d\d-\d\d)*$') { throw "Write the dates like 2027-01-15,2027-01-18" }
if (-not (Test-Path $lockDir)) { throw "The lock isn't installed on this computer: run setup_desktop.ps1 first." }

if (-not $Elevated) {
    $a = '-NoProfile -ExecutionPolicy Bypass -File "' + $MyInvocation.MyCommand.Path + '" -Elevated'
    if ($FirstDaysOff) { $a += ' -FirstDaysOff "' + $FirstDaysOff + '"' }
    Start-Process powershell.exe -Verb RunAs -ArgumentList $a -Wait
    $new = (Get-FileHash (Join-Path $here "parsec_lock.ps1")).Hash
    if ((Get-FileHash (Join-Path $lockDir "parsec_lock.ps1")).Hash -ne $new) { throw "The administrator part didn't finish: the lock wasn't updated." }
    Get-Content (Join-Path $lockDir "status.txt")
    $list = Join-Path $lockDir "days_off.txt"
    if (Test-Path $list) { Write-Host "Days off:"; Get-Content $list } else { Write-Host "No days off are set." }
    exit 0
}

$list = Join-Path $lockDir "days_off.txt"
if ($FirstDaysOff -and -not (Test-Path $list)) { Set-Content -Path $list -Value ($FirstDaysOff -split ",") -Encoding ascii }
Copy-Item (Join-Path $here "parsec_lock.ps1") (Join-Path $lockDir "parsec_lock.ps1") -Force
Start-ScheduledTask -TaskName "Obelisk work-hours lock"
Start-Sleep -Seconds 6
exit 0
