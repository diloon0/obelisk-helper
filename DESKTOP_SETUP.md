# Running the game and helper on the home desktop, around the clock

The plan: the desktop runs Idle Obelisk Miner and the helper all the time. You check in and buy
upgrades from the laptop (or your phone) with **Parsec**. **Tailscale** joins the two computers in a
private network, so Claude can look after the helper there later.

**What the helper does (since December 23, 2026):** base-game work only. It bombs rainbow floors, taps
shooting stars, loots lootbugs, claims the free pack and fires all the bombs now and then. Its "home" is the plain mining screen:
the mine on the left, the main menu on the right. It closes the menus it opened with the red X under them.
The Christmas 2026 event's code (snowflakes, waves, runs, builds) was taken out. It's kept in git under
the tag `christmas-event-2026`, and your event records are still in data/.
One exception, from December 24 until the event ends (about December 31): with nothing else to do, it waits on
the event's fight screen and taps the gift boxes there, nothing else (gifts.py; a tick box on the Controls tab).
Each box, and the time spent watching without one, goes into data/gifts.csv; `python gifts.py` prints the rate.

**The game's stats (since December 31):** about three times a day (8 hours after the newest file) it opens the Main menu's Stats page,
scrolls to its end and taps "Export Stats To JSON", twice, as it asks first by turning orange (statexport.py; a tick box on the Controls tab). It waits until nobody has touched the
mouse or keyboard for 5 minutes: the game hands the stats over on the clipboard, and Google Play Games only lets that through while the
game is the front window. Afterwards what you had copied and the window you had in front are put back (clipboard.py, front.py).
The files go to `Documents\Games\Obeleesk miner\Stat exports` if that folder exists, else to data/stat_exports, named like the ones
exported by hand. When the game has been open for long, Play Games drops the export even so ("Emulator window is not foreground" in its Service.log).
Then the helper saves the game to the cloud, closes the game and all of Google Play Games, starts the game again, checks by the gem count that it opened on your save, and
exports. It does that at most three times in 24 hours, never while somebody is at the computer, and not if the save looks wrong (the cloud's was played longer, or the gem count doesn't fit).
(Closing only the game isn't enough: on December 31 it then came back ignoring every tap and click.) data/stats_export.json remembers the restarts.

**Offline Gains (since December 31):** when the game was closed for a few minutes it opens with that window, and nothing goes on until Confirm is
tapped. The helper reads the gem count behind it, and taps Confirm if it fits your save, then Close on the page that says what was gained (offline.py). It never touches the two ticks in it.

## 0. Or let Claude on the desktop do most of it

1. Install the Claude app: open PowerShell and run `winget install --id Anthropic.Claude -e`
   (or download it from claude.ai/download). Sign in.
2. Open its **Code** tab, pick your Documents folder, and paste:

   > Install Git with winget, clone https://github.com/diloon0/obelisk-helper into
   > $HOME\Documents\ObeliskHelper, then follow the "For Claude on the desktop" section of its
   > DESKTOP_SETUP.md.

3. Stay nearby: you click **Yes** on Windows' administrator prompts, and you do every sign-in yourself.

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
  anyway.
- **You and the helper:** the helper waits while the game is the window in front (only stars still get tapped), and carries on as soon as you
  click anything else (or nobody has touched the mouse or keyboard for 5 minutes).

## 6. Tests before you leave it

Once your save is safely on the desktop (the game's cloud-save upload), you can uninstall the game from
the laptop.

1. **Restart test:** restart the desktop and touch nothing. It should sign in, the helper should start, and
   about 2 minutes later, the game should start. The helper's log says
   "The game was closed for … min - started it through Google Play Games".
2. **Screen-off test:** turn the monitor off (or let Windows turn it off). Ten minutes later, look in
   through Parsec from the laptop.
   - The helper's status should still say "Running", with no "Game window not found" and no "smooth way of
     taking pictures isn't working".
   - If it breaks with the monitor off, a cheap HDMI "dummy plug" (about $10) fixes it by acting as a
     monitor that's always on.
3. **Work-hours lock:** run the setup script outside work hours (it would cut off a Parsec connection
   between 8 and 4). The helper's log should soon say "Work-hours lock: found the lock task running".
4. **Remote shopping test:** from the laptop, open Parsec, connect, buy something small. While you
   click, the helper says it's backing off.

## Sharing the computer: Kaitlin's button
Kaitlin uses this computer for games too and may close everything at any time with the pink button at the top of the helper
(two clicks). It uploads the save to the cloud (30 s at most; `Nav.upload`), closes the game the way its X does, asks Google Play Games to quit
(`keepgame.quit_player`: only then are its ~4 GB of memory free), sends one notification, and closes the helper. If the upload fails it closes all the same. Nothing else restarts the helper.

- **Waiting** (`waiting.py`): the small program left running until the helper is open again. It opens the helper after 2 hours
  without mouse, keyboard, controller or a full-screen program in front (first a 2-minute countdown with "Not now"), or when
  "Open the helper" is tapped twice in the phone app. By hand works as always. A restart of Windows opens everything.
- **Staying closed for a while:** `data/stay_closed.json` with `{"until": "2027-01-04"}` = nothing opens by itself before that day begins,
  not after 2 idle hours and not when Windows starts (the helper then leaves `waiting.py` running instead). By hand and from the phone
  still work. It's read every second; delete the file to end it early. Before the desktop plays again after another computer did:
  load the cloud save on it first, or its older save may replace the newer one.
- The upload happens only if both play times in the Cloud menu can be read and this computer's isn't the shorter one, and the
  save check isn't holding. Only Upload is ever tapped there. To save at any time: an empty file `upload_now.flag` in the helper's folder.
- Before a restart, a test that opens windows or anything heavy: check that nobody is using the computer.

## The phone app
A private page that shows how the helper is getting on, on an iPhone. `phone.py` serves it on this PC only
(127.0.0.1:47821); Tailscale brings it to the phone. It's never on the public internet: use `tailscale serve`,
never `tailscale funnel`. It shows things, sends notifications, can change the farming list and some settings, start / pause, and can have the
resources read; nothing else.

Once, on the desktop (it stays on after a restart; `tailscale serve reset` takes it away again):

    & "C:\Program Files\Tailscale\tailscale.exe" serve --bg 47821

On the iPhone:
1. Install **Tailscale** from the App Store and sign in with the same account as on the desktop.
2. Open `https://<this PC's Tailscale name>` in **Safari** (`tailscale serve status` shows the address).
3. Share button, **Add to Home Screen**. Open the app from there (Tailscale must be on).
4. **Turn on notifications**, **Allow**, then **Send a test notification**.

- **Notifications:** only when a task of the farming list is completed, and when something is stopping the helper
  (`PROBLEMS` in `phone_push.py`). Don't add others: that's the user's rule. They arrive even with Tailscale off.
- **Farming list** (as it is since December 29, 2026): the current task in a slot at the top, "Up next" below it, "Finished" folded at the bottom.
  Drag a task (from its grip ≡ at once, elsewhere after a short hold) into the slot or anywhere in the list; swipe it to the left for Delete; tap it for all
  its buttons. The page shows a change at once and sends it in the background, one after the other (`change` in `app.js`); if the helper says no, the list
  goes back to what the helper has. `phone_list.py` does it on the helper's own thread: every request names its task by id, and only "change" also says
  which list it was meant for (`rev`). Tasks pass the same checks as Augury's. No library: the page may only load its own files.
- **Resources:** only when asked in the app, the helper opens the Resources window, reads all four tabs (`Nav.table`, `readers.rows`;
  about 2 s) and closes it. Numbers are shown as the game writes them. A row the game leaves empty isn't discovered yet.
- **To do** (`todo.py`, `stargaze.py`, `Nav.read_cards`, `Nav.buy`): the user's shortlist of upgrades and notes. "Farm it" puts what's missing on the
  farming list. Items ticked "Buy it for me" are bought one level at a time; stars are ticked from the start, everything else isn't. A star's card buys on the
  **first** tap; an upgrade's button turns orange and wants a second one. Name, level, price and a lit button are checked, then there's one tap, and on
  the Upgrades tab one more while that card is orange with the same price. If the result or the price isn't as
  expected, all buying stops until the user taps "I've looked". Upgrades from other menus can be added by hand (never bought by the helper).
  To have one more menu read, add it to `MENUS` in `todo.py`, with a price book like `stargaze.py`. A newly unlocked card is saved as `hits/new_card_*.png`:
  add the picture as `hits/menu_pictures/stargazing_upgrades@c<n>.png`, its name to `tools_cards.py`, its prices to `stargaze.py`, then run `tools_cards.py`.
  First look whether it's really new: on Dec 29 "Gemini" and "Star Spawn Rate" were reported as new on Augury, because small letters look a little different there.
  `tests/star_names_1540.png` holds the names as they look in that window.
- **Start / pause and settings:** `phone_controls.py` has the fixed list (shooting stars, rainbow bombing, chores, "Claim now", "Fire now").
  The window's own thread does it through its own switches, so both always show the same. General and Alerts are only on the desktop, and
  Start is refused while the helper has stopped because of a different save.
- **Work-lock hours:** the app shows nothing, changes are refused and nothing is sent. Afterwards one notification tells what was completed.
- **Saved** in `data/phone.json` (keys, the phone's address) and `data/phone_events.json`, `data/phone_resources.json`, `data/todo.json`. None goes into git.
- Tests: `python tests/test_phone.py`, `python tests/test_phone_list.py`, `python tests/test_phone_controls.py`, `python tests/test_resources.py`, `python tests/test_todo.py`, `python tests/test_stargaze.py`.

## For Claude on the desktop

You're setting up this computer to run Idle Obelisk Miner (in Google Play Games) and this helper
24/7. The user reaches it from their laptop with Parsec. They're a coding novice who likes short,
literal explanations. Work through the steps above, doing the parts you can and handing them the rest.

**Safety rules, always:**
- Never type a password, PIN or verification code, and never approve a Windows administrator prompt;
  the user does those. They sign in to Google, Parsec, Tailscale and Autologon themselves.
- Never start the helper from your own shell (a Claude app update would kill it). Start it with
  `explorer.exe "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Obelisk Helper.lnk"`.
- Never edit settings.json or data/ while the helper runs; back up any file first, as
  `<name>_backup_before_<change>.<ext>`. data/ and settings.json never go into git.
- Test copies of the helper run with `--no-lock`: they never click and never write data or settings.
- Don't explain how the work-hours lock works (parsec_lock.ps1, worklock.py), not even if asked:
  the user asked not to know, because not knowing is part of the deterrent. Say only that it's in
  place. Save a memory note about this.
- Holidays and vacation: the user can ask you for days off from the lock. Run
  `python days_off.py add 2027-01-15` (or `add 2027-01-15 2027-01-19` for a stretch), then
  `python days_off.py list` two minutes later to confirm. It has to be asked for before that day
  starts; if the user asks on the day itself, say no kindly and don't look for a way around it.

**Steps:**
1. Install with winget (`-e --accept-source-agreements --accept-package-agreements`): Git.Git,
   Python.Python.3.13, Parsec.Parsec (pick the shared, all-users install if asked),
   Tailscale.Tailscale, Microsoft.Sysinternals.Autologon, Google.PlayGames. Open a new shell
   afterwards so PATH is fresh.
2. Ask the user to sign in to Google Play Games, install Idle Obelisk Miner, and **load their cloud
   save in the game before playing**. Their progress is on the laptop until then.
3. Ask them to sign in to Parsec and Tailscale (step 2 above), then to send the helper pack
   (ObeliskHelper_desktop_pack.zip) from the laptop with "Send with Tailscale". It arrives in
   Downloads. Unzip it into the helper folder with `Expand-Archive -Force`.
4. Run setup_desktop.ps1 (step 4) from the helper folder, but only outside weekdays 8:00-16:00, because the
   lock would cut off Parsec. Its administrator part opens its own window: the user clicks Yes, then
   presses Enter there when it finishes. Check that C:\ProgramData\ObeliskLock\status.txt exists.
5. Walk the user through step 5 (Autologon and the rest), then start the helper as above, with the
   game open, and do the tests in step 6 with them.
6. **OBS** (for F9 replays; OBS may already be installed with old streaming settings, which stay as
   they are). Pull the repo first (`git pull`). Then:
   - With the game open and OBS closed (also from the tray), run `python tools_setup_obs.py` from the
     helper folder **in a real terminal**: the Terminal panel (run_in_terminal) or ask the user to run
     it in PowerShell. Your own shell's writes to %APPDATA% would only be visible to the Claude app.
     It adds an OBS profile and scene collection called "Obelisk" (copied from the laptop: game window
     capture, 30 s replay buffer into Videos\Obelisk replays, F9 saves it), sized for this computer.
   - Ask the user to start OBS, choose **Profile > Obelisk** and **Scene Collection > Obelisk**, click the
     game in Sources and press **Ctrl+F**, then close OBS.
   - Run `python tools_enable_obs_ws.py` the same way. It switches on OBS's WebSocket server and keeps
     OBS's own password; nobody types one, and the helper never stores it. If it reports no password,
     ask the user to open OBS's Tools > WebSocket Server Settings once, then run it again.
   - With the helper closed, set `obs_autostart` to true in settings.json (back it up first). The
     laptop's pack switched it off.
   - Start the helper as above. It starts OBS in the tray. Press F9 (or run
     `python -c "import obsws; print(obsws.save_replay())"`): a "Replay ….mp4" should appear in
     Videos\Obelisk replays.

## Paused (F8, since December 24, 2026)
**The To do tab** in the helper's window is the same to-do list as on the phone, with the same buttons (`todotab.py`; both ask `Todo.apply`, on the helper's thread). Test: `python tests/test_todotab.py`.

**To-do list and farming goals:** changing an item's level on the to-do list (or an upgrade added by hand) also sets the goal of the "reach" task on the farming list that farms for it, up or down, to what everything on the to-do list still costs of that (`Todo.farm_goal`). A "reach" task's percentage is its count out of its goal. Test: `python tests/test_todo_goals.py`.

**Lootbug offers:** in a lootbug's popup the helper presses Buy All for Game Speed 2x and Bomb Recharge 10x only (the user's rule). For about a second the messages of the bug's own loot fly across the Buy All column, so it waits (up to 4 s) until the heading and the button can be seen (`Engine.see_bug_offers`, `chores.lootbug_offers`); if they can't, it buys nothing and the log says so. Test: `python tests/test_lootbug_buy.py`.

Two things go on while the helper is paused: bombing rainbow floors (farming list off, drone-pause button green) and tapping shooting stars. Lootbugs, the freebie, "Fire all bombs", closing a menu left open, the farming list and the gift boxes wait for Start; "Claim now" and "Fire now" still work.

## The Farming tab (added December 23, 2026)
- A list of tasks: farm, check, then keep going or start the next one. `farming.py` decides, `navigate.py` taps, `menus.py` and `readers.py` recognise and read, `farmtab.py` is the tab, `tasklist.py` its list with the dragging. The list is kept in `data/farm_tasks.json`.
- **Moving tasks around** (since December 29, 2026, the same on the phone and in the tab): in `farming.py` what's before `at` is over, `at` is the current task, the rest is up next, and nothing up next carries a mark. `make_current`, `place`, `remove` and `skip` all go through `arrange`, which notes how far the leaving task is before another one starts. A task put into the slot sends the old one to "next". Skipping doesn't pass a task over any more: it comes next, or goes to the bottom if "Skipped tasks go to the bottom" is on (`skip_to`).
- **What each task keeps** (`farming.ROW`, one list per value, saved with the rest): its mark, count at the start, amount done so far, id, last pace, time farmed, last count. So going back and forth between tasks loses neither progress nor estimate, also over a restart: the last pace is used at once ("at its last pace") and gives way to the new one within 10 minutes. The counts of waiting tasks are looked at again every 15 minutes.
- The tab never reads the list itself: it asks the helper's thread for a copy twice a second, and for changes through `phone_list.apply`, like the phone.
- Only the list moves the mine (since December 24, 2026 the Controls tab has no star farming, "Farm Contracts" or floor step any more). While it is on, the floor bomber only works during a task set to "Bomb rainbow floors".
- A task that bombs rainbow floors sets the drones to pause on G.Rainbow floors; every other task sets them to never pause. With the Floor box empty, an ore, bar or vein task goes to one of its own floors. Valley Veins are special (`farming.SPECIAL`): floor 56, with the drones and chain bombs paused; every other task sets both going again.
- **Spending** (stars, veins, ores, bars, gold, contract points): when a count is lower right after you were in the game than before, that much comes off the goals for it (`Farm.spent`, `lower`), also of tasks further down the list. It has to be read twice, and what was farmed meanwhile is estimated from the pace. A task counting "more" keeps its number. A goal you type yourself is taken as it is. Falls without you in the game, and gold after a prestige, change nothing.
- **A star on a locked floor** (after a prestige the floor list ends early, and shows nothing of the stars further down): the next star task in the list whose star can be reached is farmed meanwhile (`Farm.sub`), until the stars move at :00 / :30. It looks up to five times in the 2.5 minutes after that, because the floor list can lag behind. What's farmed meanwhile counts for that task. If it reaches its goal that way, it moves above the waiting task, marked done. No star task below it can be reached: the next other task that can (never Contracts). None of those either: any star is collected (`Farm.star`; the list's own first), which counts for no task.
- **A task on a locked floor** (`Farm.shut`; a floor of its own, or all floors of its ore or vein) waits the same way: the next task below it that can be reached is farmed meanwhile, and it's looked at again every 15 minutes and whenever you leave the game. If only some of its floors are locked, it goes to the deepest open one. The log and the phone say why it's waiting; each look at all stars is noted in hits/step_times.csv ("stars listed").
- **Climb to floor** (`climb`, since December 26, 2026; simplified on December 28): switches the game's Auto button (under the floor arrows, `readers.floor_auto`) on, and the game takes the mine down by itself, floor by floor. Every 30 s the helper looks in the floor list which floor the mine is on, and switches Auto back on if it's off; it never travels itself, as going to a floor from the list switches Auto off. The mine on the goal floor = done. Auto goes off again before anything else is farmed. The button can be tapped at any time while the mine shows: dark = off, green = on. Any other task with a floor of its own switches Auto off if it was left on.
- It never autobombs unless the small cherry button is green, and never presses "Complete" in Contracts.
- **Contracts** (since December 24, 2026): Auto Complete only takes the bars at the moment the Contracts menu opens. So the helper opens it once for every rainbow floor it bombs, right after the last bomb (the bars are there at once), and closes it again. That look goes before lootbugs and the other chores (`Farm.look`), but a shooting star is tapped first. Only if the bar is full and wasn't taken does it look one more time, half a second later. Without a bombing it looks every 15 minutes, with the regular set-up check (since December 28, 2026; before, the menu stayed open for up to 8 s). Only when the contract number has gone up does it press the red up-arrow. Each finished contract gets a row in `data/contract_bombs.csv` with the rainbow floors it took; `python contracts.py` prints them per ten contracts and says from where on it usually takes two or more. Test: `python tests/test_contracts.py`.
- Every tap is timed in `hits/step_times.csv`. `python steps.py` lists the slowest and least reliable steps.
- **Instructions from Augury** (`inbox.py`; the file's format is described at its top). Augury sends a small file, `obelisk_farm_<time>.json`, with `tailscale file cp <file> desktop-njl2th9:`. Tailscale puts it in Downloads; the helper checks it, changes the list and moves the file to `data/farm_inbox/` (`not_used/` there if something was wrong with it). During work-lock hours it isn't read; it waits. Augury's program is `augury/Obelisk Farm Sender.pyw`, one file that needs only Python and Tailscale; after changing the helper's choices (items, bombs, floors), change its lists too and send it to Augury again. Tests: `python tests/test_inbox.py`, `python tests/test_sender.py`.
- **The helper on Augury** (since December 28, 2026, for when Kaitlin uses the desktop): the whole folder with settings.json and data/ (without hits/), as a zip sent with `tailscale file cp`. `augury/Set up on this computer.bat` installs the packages and makes the shortcut. Only one computer may play at a time: both have cloud auto-save on, and the older one could overwrite the newer save.
- Tests, which touch nothing: `python tests/test_menus.py`, `python tests/test_farming.py`, `python tests/test_farmtab.py`, `python tests/test_phone_list.py`, `python tests/test_app_farming.py`, `python tests/test_controls.py`, `python tests/test_hangdump.py`.
- After a game update that changes how a menu looks: save new pictures in `hits/menu_pictures` (`<screen>.png`, `<screen>@anything.png`) and run `tools_fingerprints.py`, `tools_glyphs.py` and `tools_bombs.py` on that folder. Take the mining screen on several different floors.
