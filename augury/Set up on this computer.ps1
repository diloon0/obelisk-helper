# Lets the full Obelisk Helper run on a second computer (Dylan's laptop Augury, Dec 28 2026): installs its Python packages and
# makes the Start menu shortcut. No administrator rights, no power settings, and it doesn't start with Windows:
# that's what setup_desktop.ps1 is for. Running it again is harmless.
$ErrorActionPreference = "Stop"
$here = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$py = Get-Command python.exe -ErrorAction SilentlyContinue
if (-not $py -or $py.Source -like "*WindowsApps*") {
    Write-Host "Python isn't installed yet. Run this first, then start this again:  winget install --id Python.Python.3.13 -e" -ForegroundColor Yellow
    Read-Host "Press Enter to close"; exit 1
}
& $py.Source -m pip install --upgrade -r (Join-Path $here "requirements.txt")
if ($LASTEXITCODE) { Write-Host "The packages couldn't be installed (see above)." -ForegroundColor Yellow; Read-Host "Press Enter to close"; exit 1 }
& (Join-Path $here "icon\make_shortcut.ps1")
Write-Host ""
Write-Host "Done. Load your cloud save in the game first, then open Obelisk Helper from the Start menu." -ForegroundColor Green
Read-Host "Press Enter to close"
