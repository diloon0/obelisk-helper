# Running the game and helper on the home desktop, around the clock

The plan: the desktop runs Idle Obelisk Miner and the helper all the time. You check in and buy
upgrades from the laptop (or your phone) with **Parsec**. **Tailscale** joins the two computers in a
private network, so Claude can look after the helper there later.

## 1. Install the programs (PowerShell, about 10 minutes)

Run these one at a time and accept Windows' prompts:

```powershell
winget install --id Git.Git -e
winget install --id Python.Python.3.13 -e
winget install --id Parsec.Parsec -e
winget install --id Tailscale.Tailscale -e
winget install --id Microsoft.Sysinternals.Autologon -e
```

Install **Google Play Games** from play.google.com/googleplaygames, sign in, and install
Idle Obelisk Miner.

## 2. Sign in to Parsec and Tailscale (you do these; they're your accounts)

- **Parsec:** sign in with the same account on both computers.
  - On the desktop, open Settings, then Host, and check that hosting is on.
  - Leave **Resolution** on "Keep host resolution". Changing it would resize the game window.
- **Tailscale:** sign in on both computers with the same account. Both then appear in each other's
  Tailscale menu.

## 3. Get the helper

In a **new** PowerShell window (so it finds Git and Python):

```powershell
git clone https://github.com/diloon0/obelisk-helper "$HOME\Documents\ObeliskHelper"
```

To bring the laptop's learned data across (settings.json and data/), ask Claude on the laptop to
"pack the helper for the desktop". It makes one zip. Send it with Tailscale (right-click, then
"Send with Tailscale") and unzip it into the folder above **before** step 4.

## 4. Run the setup script

```powershell
cd "$HOME\Documents\ObeliskHelper"; powershell -ExecutionPolicy Bypass -File .\setup_desktop.ps1
```

What it does:

- installs the helper's Python packages;
- adds the Start menu shortcut, plus a copy in Startup so the helper starts when you sign in;
- turns on the helper's **Keep the game open**, after backing up settings.json;
- checks that Parsec and Tailscale are installed;
- then asks for administrator rights once, to:
  - stop the computer from sleeping or hibernating while plugged in;
  - ask Windows Update not to restart by itself while you're signed in;
  - set up the **work-hours lock**: no Parsec on weekdays from 8 am to 4 pm. The game and the helper
    keep running. If the lock is got around, the helper pauses the Store's freebies until 4 pm on the
    next weekday.

## 5. By hand (a few minutes)

- **Automatic sign-in:** start **Autologon** from the Start menu, type your Windows password into
  *its* window, and press Enable.
  - It stores the password encrypted, so after a restart the desktop signs in by itself and the helper starts.
  - Anyone sitting at the desktop gets in too, which is fine at home.
  - If you sign in with a PIN only: first turn off Settings → Accounts → Sign-in options → "For improved
    security, only allow Windows Hello sign-in".
- **Windows Update:** in Settings → Windows Update → Advanced options → Active hours, choose
  Manually and set the widest range (18 hours).
- **Don't minimise the game.** Covering it with other windows is fine. Keep the game open un-minimises it
  anyway, once nobody has used the computer for the "away" time.

## 6. Tests before you leave it

Once your save is safely on the desktop (the game's cloud-save upload), you can uninstall the game from
the laptop.

1. **Restart test:** restart the desktop and touch nothing. It should sign in, the helper should start, and
   about 2 minutes later, the game should start. The helper's log says
   "The game was closed for … min - started it through Google Play Games".
2. **Screen-off test:** turn the monitor off (or let Windows turn it off). Ten minutes later, look in
   through Parsec from the laptop.
   - The helper's status should still be collecting, with no "Game window not found" and no "smooth way of
     taking pictures isn't working".
   - If it breaks with the monitor off, a cheap HDMI "dummy plug" (about $10) fixes it by acting as a
     monitor that's always on.
3. **Work-hours lock:** run the setup script outside work hours (it would cut off a Parsec connection
   between 8 and 4). The helper's log should soon say "Work-hours lock: found the lock task running".
4. **Remote shopping test:** from the laptop, open Parsec, connect, buy something small. While you
   click, the helper says it's backing off.
