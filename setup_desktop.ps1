# Sets up a computer to run Idle Obelisk Miner and the helper around the clock (the home desktop, Dec 21).
# See DESKTOP_SETUP.md for the whole list. Run this from the helper's folder in a normal PowerShell window:
#     powershell -ExecutionPolicy Bypass -File .\setup_desktop.ps1
# It does the parts for your account, then asks Windows once for administrator rights for the power
# and Windows Update settings. Running it again is harmless.
param([switch]$Elevated)
$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path

function Say($t) { Write-Host "  $t" }
function Head($t) { Write-Host ""; Write-Host "== $t" -ForegroundColor Cyan }

if ($Elevated) {
    Head "Power: never sleep or hibernate while plugged in"
    powercfg /change standby-timeout-ac 0
    powercfg /change hibernate-timeout-ac 0
    powercfg /hibernate off            # also turns off Fast Startup, so a restart starts fresh
    Say "done (the screen may still turn off - that's tested separately)"

    Head "Windows Update: don't restart by itself while you're signed in"
    $au = "HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate\AU"
    if (-not (Test-Path $au)) { New-Item -Path $au | Out-Null }
    New-ItemProperty -Path $au -Name NoAutoRebootWithLoggedOnUsers -Value 1 -PropertyType DWord -Force | Out-Null
    Say "done (Windows Home may ignore this; automatic sign-in + the helper starting the game cover a restart anyway)"
    Write-Host ""
    Read-Host "Finished. Press Enter to close this window"
    exit
}

Head "Python"
$py = Get-Command python.exe -ErrorAction SilentlyContinue
if (-not $py -or $py.Source -like "*WindowsApps*") {
    throw "Python isn't installed yet: run  winget install --id Python.Python.3.13 -e  then open a new PowerShell window."
}
Say $py.Source
& $py.Source -m pip install --upgrade -r (Join-Path $here "requirements.txt")
if ($LASTEXITCODE) { throw "pip couldn't install the helper's packages (see above)." }

Head "Shortcuts: Start menu, and start the helper when you sign in"
& (Join-Path $here "icon\make_shortcut.ps1")
$lnk = Join-Path ([Environment]::GetFolderPath("Programs")) "Obelisk Helper.lnk"
$startup = Join-Path ([Environment]::GetFolderPath("Startup")) "Obelisk Helper.lnk"
Copy-Item $lnk $startup -Force
Say "Startup: $startup"

Head "Helper setting: Keep the game open"
$running = Get-Process pythonw -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowTitle -eq "Obelisk Helper" }
if ($running) {
    Say "The helper is running, so its settings weren't touched: tick 'Keep the game open' on its Controls tab."
} else {
    $code = @'
import json, os, shutil
p = "settings.json"
s = {}
if os.path.exists(p):
    shutil.copy2(p, "settings_backup_before_keep_game_open.json")
    with open(p, encoding="utf-8") as f:
        s = json.load(f)
s["keep_game_open"] = True
with open(p, "w", encoding="utf-8") as f:
    json.dump(s, f, indent=2)
print("  keep_game_open is on")
'@
    Push-Location $here
    try { $code | & $py.Source - } finally { Pop-Location }
}

Head "Remote access"
if (Get-Service -Name Parsec -ErrorAction SilentlyContinue) { Say "Parsec: installed for all users (works at the sign-in screen too)" }
else { Say "Parsec: not found as a service - install it with  winget install --id Parsec.Parsec -e  and pick 'Shared' if asked" }
if (Get-Service -Name Tailscale -ErrorAction SilentlyContinue) { Say "Tailscale: installed" }
else { Say "Tailscale: not found - install it with  winget install --id Tailscale.Tailscale -e" }

Head "Administrator part (Windows will ask)"
Start-Process powershell.exe -Verb RunAs -ArgumentList "-ExecutionPolicy Bypass -File `"$PSCommandPath`" -Elevated"
Say "Then carry on with the hand-done steps in DESKTOP_SETUP.md (automatic sign-in, the screen-off test)."
