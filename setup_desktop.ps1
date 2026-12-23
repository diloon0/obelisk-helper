# Sets up a computer to run Idle Obelisk Miner and the helper around the clock (the home desktop, Dec 21).
# See DESKTOP_SETUP.md for the whole list. Run this from the helper's folder in a normal PowerShell window:
#     powershell -ExecutionPolicy Bypass -File .\setup_desktop.ps1
# It does the parts for your account, then asks Windows once for administrator rights for the power
# and Windows Update settings and the work-hours lock. Running it again is harmless.
param([switch]$Elevated)
$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path

function Say($t) { Write-Host "  $t" }
function Head($t) { Write-Host ""; Write-Host "== $t" -ForegroundColor Cyan }

function Find-Python {
    $py = Get-Command python.exe -ErrorAction SilentlyContinue
    if (-not $py -or $py.Source -like "*WindowsApps*") {
        throw "Python isn't installed yet: run  winget install --id Python.Python.3.13 -e  then open a new PowerShell window."
    }
    $py.Source
}

# Switches one of the helper's settings on in settings.json (with a backup first), unless the
# helper is running - it would write its own copy over the change when it closes.
function Set-HelperSetting($key, $tickBox) {
    $running = Get-Process pythonw -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowTitle -eq "Obelisk Helper" }
    if ($running) {
        Say "The helper is running, so its settings weren't touched: $tickBox"
        return
    }
    $code = @'
import json, os, shutil, sys
key = sys.argv[1]
p = "settings.json"
s = {}
if os.path.exists(p):
    shutil.copy2(p, "settings_backup_before_" + key + ".json")
    with open(p, encoding="utf-8") as f:
        s = json.load(f)
s[key] = True
with open(p, "w", encoding="utf-8") as f:
    json.dump(s, f, indent=2)
print("  " + key + " is on")
'@
    Push-Location $here
    try { $code | & (Find-Python) - $key } finally { Pop-Location }
}

if ($Elevated) {
    Head "Power: never sleep or hibernate while plugged in"
    powercfg /change standby-timeout-ac 0
    powercfg /change hibernate-timeout-ac 0
    powercfg /hibernate off            # also turns off Fast Startup, so a restart starts fresh
    Say "done (the screen may still turn off - that's tested separately)"

    Head "Windows Update: don't restart by itself while you're signed in"
    $au = "HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate\AU"
    try {
        if (-not (Test-Path $au)) { New-Item -Path $au -Force | Out-Null }
        New-ItemProperty -Path $au -Name NoAutoRebootWithLoggedOnUsers -Value 1 -PropertyType DWord -Force | Out-Null
        Say "done (Windows Home may ignore this; automatic sign-in + the helper starting the game cover a restart anyway)"
    } catch {
        # optional: some PCs refuse this key even for administrators; active hours + automatic sign-in cover it
        Write-Host "  skipped - Windows refused the setting ($($_.Exception.Message)). Set active hours by hand instead." -ForegroundColor Yellow
    }

    Head "Work-hours lock: no Parsec on weekdays from 8:00 to 16:00"
    $lockDir = "C:\ProgramData\ObeliskLock"
    if (-not (Test-Path $lockDir)) { New-Item -ItemType Directory -Path $lockDir | Out-Null }
    Copy-Item (Join-Path $here "parsec_lock.ps1") (Join-Path $lockDir "parsec_lock.ps1") -Force
    # only Windows itself (SYSTEM) and administrators may change it; everyone else can only read it
    icacls $lockDir /inheritance:r /grant:r "*S-1-5-18:(OI)(CI)F" "*S-1-5-32-544:(OI)(CI)F" "*S-1-5-32-545:(OI)(CI)RX" | Out-Null
    $action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument ('-NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File "' + (Join-Path $lockDir "parsec_lock.ps1") + '"')
    $triggers = @((New-ScheduledTaskTrigger -AtStartup),
                  (New-ScheduledTaskTrigger -Once -At (Get-Date).Date -RepetitionInterval (New-TimeSpan -Minutes 2)))
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable `
                    -ExecutionTimeLimit (New-TimeSpan -Minutes 1) -MultipleInstances IgnoreNew
    $principal = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest
    Register-ScheduledTask -TaskName "Obelisk work-hours lock" -Action $action -Trigger $triggers -Principal $principal `
        -Settings $settings -Description "No Parsec on weekdays 8:00-16:00 (asked for Dec 21 2026). The Obelisk helper watches that this keeps running." `
        -Force | Out-Null
    Start-ScheduledTask -TaskName "Obelisk work-hours lock"
    Start-Sleep -Seconds 5
    $status = Join-Path $lockDir "status.txt"
    if (Test-Path $status) { Say ("first run: " + (Get-Content $status)) }
    else { Say "the task is set up, but hasn't written its status yet - check $status in a minute" }
    Set-HelperSetting "work_lock" "ask Claude to switch on work_lock with the helper closed."

    Write-Host ""
    Read-Host "Finished. Press Enter to close this window"
    exit
}

Head "Python"
$py = Find-Python
Say $py
& $py -m pip install --upgrade -r (Join-Path $here "requirements.txt")
if ($LASTEXITCODE) { throw "pip couldn't install the helper's packages (see above)." }

Head "Shortcuts: Start menu, and start the helper when you sign in"
& (Join-Path $here "icon\make_shortcut.ps1")
$lnk = Join-Path ([Environment]::GetFolderPath("Programs")) "Obelisk Helper.lnk"
$startup = Join-Path ([Environment]::GetFolderPath("Startup")) "Obelisk Helper.lnk"
Copy-Item $lnk $startup -Force
Say "Startup: $startup"

Head "Helper setting: Keep the game open"
Set-HelperSetting "keep_game_open" "tick 'Keep the game open' on its Controls tab."

Head "Remote access"
if (Get-Service -Name Parsec -ErrorAction SilentlyContinue) { Say "Parsec: installed for all users (works at the sign-in screen too)" }
else { Say "Parsec: not found as a service - install it with  winget install --id Parsec.Parsec -e  and pick 'Shared' if asked" }
if (Get-Service -Name Tailscale -ErrorAction SilentlyContinue) { Say "Tailscale: installed" }
else { Say "Tailscale: not found - install it with  winget install --id Tailscale.Tailscale -e" }

Head "Administrator part (Windows will ask)"
Start-Process powershell.exe -Verb RunAs -ArgumentList "-ExecutionPolicy Bypass -File `"$PSCommandPath`" -Elevated"
Say "Then carry on with the hand-done steps in DESKTOP_SETUP.md (automatic sign-in, the screen-off test)."
