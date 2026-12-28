# Menu catalog (Idle Obelisk Miner v2.2.64, looked up live on December 23, 2026)

Pictures of every screen below: `hits/menu_catalog_20261223/` (kept on this computer only, not in git).
"Never tap" means the farming tasks have no reason to touch it.

## How the screens fit together

- **Home:** the mine on the left, the Main menu on the right.
- **Right-side menus** (everything opened from the Main menu) keep the mine visible. The red X at the bottom closes them.
- **Mine-side windows** (Floor Select and Resources) cover the mine and have their own X. While one is open the
  helper can't see floors, stars or lootbugs, so it should be open for only a second or two.
- The game remembers each menu's last tab and scroll position. Never assume a menu opens at the top or on its first tab.

## Always readable, with nothing opened

| What | Where |
|---|---|
| Player level (174) | Green box, top left |
| Gold (98.46b) | Coin counter, top middle |
| Gems (5,777) | Under the gold (already read by the helper) |
| The current floor's two ores and its vein: total and rate per minute | Top right of the mine; the vein line comes and goes |
| Autobomb | Above the bomb menu: chosen bomb, charge bar, green "Stop" while it's on. Small pause button beside it: green = Cherry Bomb charges are saved, not spent on autobombing |

## Floor Select (up/down-arrows button on the mine's right edge)

- World 1 and World 2 tabs (3 and 4 are blank). The **current floor's button is green**.
- Tapping a floor travels there, and the list closes by itself.
- Looking at the other world does not move the mine; only a floor number does.
- Shows the symbol of each star beside the floor where it is right now.
- Each row is two floors that share two ores.

| Zone | Floors | Ores, row by row |
|---|---|---|
| Stone | 1-8 | Tin+Copper, Copper+Mithril, Mithril+Adamant, Adamant+Runite |
| Magma | 9-18 | Runite+Citrine, Citrine+Amethyst, Amethyst+Topaz, Topaz+Obsidian, Obsidian+Demonite |
| Virtual | 19-24 | VR-Tin+VR-Amethyst, VR-Amethyst+VR-Demonite, VR-Demonite+VR-ERROR |
| Space | 25-30 | Lunarium+Earth-C-137, Earth-C-137+Meteorite, Meteorite+Singularity |
| Cloud | 31-36 | Halium+Blasphemite, Blasphemite+Angelite, Angelite+Elysium |
| Atomic | 37-42 | Enemite+Beepboopium, Beepboopium+Radion-73, Radion-73+Cranium |
| Deep-Sea | 43-48 | Lapis+Quartz, Quartz+Glacialite, Glacialite+Twinklestone |
| Beach | 49-54 | Sandcasium+Clamite, Clamite+Thunderstone, Thunderstone+Crabrock |
| Valley | 55-60 | Hailstone+Frostbite, Frostbite+Icebloom, Icebloom+Pinguinus |
| Jungle | 61-62 | Macawrock+Cocore |

The ore names are matched from the icons and the order of the Resources list. Confirmed on screen: floor 46 gives Quartz and Glacialite.

## Resources (cart button, top middle)

| Tab | Shows |
|---|---|
| Backpack | Chests (Item, Relic, Mythic, Divine), Drone Points, Skill Points, every zone's Veins |
| Grey cart | World 1: every **ore and bar** total |
| Green cart | World 2: every **ore and bar** total |
| Star | **Super Stars and every discovered star** |

Two more tabs are blank. Large totals are rounded to four digits (194.5m).

## Main menu screens

| Menu | Tabs / parts seen | Readable and useful | Never tap |
|---|---|---|---|
| Drones | Upgrades, Suits, Fuel. Jump buttons on Upgrades: Drone Upgrades, Drone Suits, Suit Upgrades; on Fuel: Generator, Fuel Drones, Coal Upgrades | Coal, fuel, drone points, chosen suits | Every buy/fuel button, the suits |
| Store | One long page; Loot Tables | Freebie Pack banked count and timer | Everything except the free Claim |
| Workshop | One page, by world | Bars owned/needed per upgrade | Buy |
| Skill-Tree | One large map | Skill Points, Skill Bits | Skill nodes, the buy button |
| Challenges | One page | Challenge progress, coins | Upgrades |
| Cards | Cards, one locked tab; Card Odds | - | - |
| Pets | Pets, Skins, Quests | Total pet levels, quest XP | Pet tick boxes, Name, skins, purchases |
| Construct | Research, Statues, Monuments | Next unlock's progress | Buy |
| Stargazing (its star cards buy on the **first** tap, its upgrade cards on the second (orange); only todo.py may tap them) | Stars, Upgrades, Super Stars, one locked tab | Rotation timer; each star's floor and count; its up-arrow moves the mine | Upgrades |
| Archaeology | Digsite, Upgrades, Idols, one locked tab | Stage, stamina, fragments, stat points | Plus/minus buttons, banked-time buttons, idols |
| Craft | One page, by world; Quick Jump (World 1, World 2); 1x/5x/50x/500x/Max | Ore and bar totals; each up-arrow should move the mine | Craft, Craft All |
| Upgrades | One page | Ore/bars and gold owned against each cost | Buy, Buy All |
| Sell | One page; Quick Jump | Ore totals and value | Sell, locks, Toggle, the total-sale button |
| Contracts | One page | Contract number, contract points (top right), reward, bar type, progress, Auto Complete box; the numbered up-arrow moves the mine | Skip (5 gems), Respec, upgrades |

The three-line button at the top left of most menus wasn't opened, so its purpose isn't known.

**Contracts:** when the bar is full and Auto Complete is ticked, the bars are taken and a new contract is picked - but only at the
moment this menu opens: a bar that fills up while it's open waits, under a "Complete" button, until the menu is opened again. For about
0.2 s after opening it still shows the old contract, its bar full. The numbered up-arrow moves the mine; a sign
with the floor's name and number then shows over the mine for about 1.4 s. Unticked, a big red
"Complete" button appears under the progress bar and does the same (described by Dylan, not pictured yet).
The progress figure is simply the bars you own: 17.44m Singularity bars in both Contracts and Resources.

**Drone-pause button** (right of the autobomb box): each tap steps through off (red), Golden Floors, Rainbow Floors, G.Rainbow Floors (green, with a label saying which). To its right, a second button pauses the drones altogether (green, "Drones Paused"). The button right of the selected bomb's name pauses the chain bombs (green with a pause sign).
