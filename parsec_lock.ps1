# The work-hours lock (home desktop, asked for Dec 21 2026): no Parsec on weekdays from 8:00 to 16:00.
#
# setup_desktop.ps1 copies this file to C:\ProgramData\ObeliskLock\ and makes a Windows scheduled
# task, "Obelisk work-hours lock", that runs it as SYSTEM at start-up and every 2 minutes. During work
# hours it switches the Parsec service off (Disabled + stopped) and closes any Parsec program; the rest
# of the time it switches Parsec back on. The game and the helper keep running either way.
#
# Each run writes the time to status.txt next to it. The helper reads that file: if it stops being
# updated (the task switched off or deleted), or Parsec is running during work hours, the helper pauses
# the Store's freebies until the end of the next work block.
#
# For testing without changing anything:
#     powershell -ExecutionPolicy Bypass -File .\parsec_lock.ps1 -DryRun -Now "2026-12-22 09:30"
param([switch]$DryRun, [string]$Now = "")

$START_HOUR = 8
$END_HOUR = 16

$t = if ($Now) { [datetime]$Now } else { Get-Date }
$weekday = $t.DayOfWeek -ne [DayOfWeek]::Saturday -and $t.DayOfWeek -ne [DayOfWeek]::Sunday
$locked = $weekday -and $t.Hour -ge $START_HOUR -and $t.Hour -lt $END_HOUR

$did = @()
function Act($what, [scriptblock]$how) {
    $script:did += $what
    if (-not $DryRun) { try { & $how } catch { $script:did += "  (failed: $($_.Exception.Message))" } }
}

$svc = Get-Service -Name Parsec -ErrorAction SilentlyContinue
if ($locked) {
    if ($svc -and $svc.StartType -ne "Disabled") { Act "set the Parsec service to Disabled" { Set-Service -Name Parsec -StartupType Disabled } }
    if ($svc -and $svc.Status -ne "Stopped") { Act "stopped the Parsec service" { Stop-Service -Name Parsec -Force } }
    foreach ($p in Get-Process -Name parsecd, pservice -ErrorAction SilentlyContinue) {
        Act "closed $($p.ProcessName) (pid $($p.Id))" { Stop-Process -Id $p.Id -Force }
    }
} else {
    if ($svc -and $svc.StartType -eq "Disabled") { Act "set the Parsec service to Automatic" { Set-Service -Name Parsec -StartupType Automatic } }
    if ($svc -and $svc.Status -ne "Running") { Act "started the Parsec service" { Start-Service -Name Parsec } }
}

$state = if ($locked) { "locked" } else { "open" }
$line = "{0:yyyy-MM-dd HH:mm:ss} {1}{2}" -f $t, $state, $(if ($did) { ": " + ($did -join "; ") } else { "" })
if ($DryRun) {
    Write-Host $line
    if (-not $svc) { Write-Host "(no Parsec service on this computer)" }
} else {
    $dir = Split-Path -Parent $MyInvocation.MyCommand.Path
    Set-Content -Path (Join-Path $dir "status.txt") -Value $line -Encoding ascii
    if ($did) { Add-Content -Path (Join-Path $dir "changes.log") -Value $line -Encoding ascii }
}
