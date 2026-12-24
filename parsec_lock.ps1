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
# Days off (Dec 23 2026): the dates in days_off.txt next to this file count like a weekend. Only this
# script writes that list. New dates arrive as small files in the "requests" folder (see days_off.py),
# and one is accepted only before that day starts - never for today - so it can't be done on the spur
# of the moment. Taking a day off the list again is always allowed. update_lock.ps1 installs changes
# to this file.
#
# For testing without changing anything:
#     powershell -ExecutionPolicy Bypass -File .\parsec_lock.ps1 -DryRun -Now "2026-12-22 09:30"
param([switch]$DryRun, [string]$Now = "")

$START_HOUR = 8
$END_HOUR = 16

$t = if ($Now) { [datetime]$Now } else { Get-Date }
$weekday = $t.DayOfWeek -ne [DayOfWeek]::Saturday -and $t.DayOfWeek -ne [DayOfWeek]::Sunday
$dir = Split-Path -Parent $MyInvocation.MyCommand.Path
$did = @()

# Returns the days off as "yyyy-MM-dd" text, after taking in any new requests.
function Update-DaysOff {
    $list = Join-Path $dir "days_off.txt"
    $inbox = Join-Path $dir "requests"
    $today = $t.ToString("yyyy-MM-dd", [Globalization.CultureInfo]::InvariantCulture)
    $days = @()
    if (Test-Path $list) { $days = @(Get-Content $list | Where-Object { $_ -match '^\d{4}-\d\d-\d\d$' }) }
    if ($DryRun) { return $days }
    if (-not (Test-Path $inbox)) {
        New-Item -ItemType Directory -Path $inbox | Out-Null
        icacls $inbox /grant "*S-1-5-32-545:(OI)(CI)M" | Out-Null      # anyone may ask; this script decides
    }
    $new = $days
    foreach ($f in @(Get-ChildItem -LiteralPath $inbox -Filter "*.txt" -File | Sort-Object Name)) {
        foreach ($line in @(Get-Content -LiteralPath $f.FullName -TotalCount 400)) {
            if ($line -notmatch '^([+-])(\d{4}-\d\d-\d\d)$') { continue }
            $sign = $Matches[1]; $day = $Matches[2]; $d = [datetime]::MinValue
            if (-not [datetime]::TryParseExact($day, "yyyy-MM-dd", [Globalization.CultureInfo]::InvariantCulture, "None", [ref]$d)) { continue }
            if ($sign -eq "-") {
                if ($new -contains $day) { $new = @($new | Where-Object { $_ -ne $day }); $script:did += "day off removed: $day" }
            } elseif ($d.Date -le $t.Date) { $script:did += "day off refused (must be asked for before the day starts): $day" }
            elseif ($new -notcontains $day) { $new = @($new) + $day; $script:did += "day off added: $day" }
        }
        Remove-Item -LiteralPath $f.FullName -Force
    }
    $new = @($new | Where-Object { $_ -ge $today } | Sort-Object -Unique)
    if (($new -join ",") -ne ($days -join ",")) { Set-Content -Path $list -Value $new -Encoding ascii }
    return $new
}
$daysOff = @()
try { $daysOff = @(Update-DaysOff) } catch { $did += "days off couldn't be read: $($_.Exception.Message)" }
$dayOff = $daysOff -contains $t.ToString("yyyy-MM-dd", [Globalization.CultureInfo]::InvariantCulture)
$locked = $weekday -and -not $dayOff -and $t.Hour -ge $START_HOUR -and $t.Hour -lt $END_HOUR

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
    Set-Content -Path (Join-Path $dir "status.txt") -Value $line -Encoding ascii
    if ($did) { Add-Content -Path (Join-Path $dir "changes.log") -Value $line -Encoding ascii }
}
