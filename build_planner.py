import sys
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter as CL
from openpyxl.comments import Comment
from openpyxl.formatting.rule import FormulaRule
from openpyxl.worksheet.datavalidation import DataValidation

OUT = sys.argv[1]
BOSS_JSON = sys.argv[2]
F = "Arial"
BLUE = Font(name=F, color="0000FF")
BLACK = Font(name=F)
GREEN = Font(name=F, color="008000")
BOLD = Font(name=F, bold=True)
TITLE = Font(name=F, bold=True, size=14)
HDR = Font(name=F, bold=True, color="FFFFFF")
HFILL = PatternFill("solid", fgColor="4B3B78")
YEL = PatternFill("solid", fgColor="FFFF00")
GREY = PatternFill("solid", fgColor="EEEEEE")
WRAP = Alignment(wrap_text=True, vertical="top")

# key, name, unit note, display unit, in-game value, model delta (None = not in health model)
STATS = [
    ("HP", "Max Health (flat)", "+1 health", 10, 549, 1),
    ("HPx", "Max Health multiplier", "+1 means 1.01x", 1, None, 1),
    ("AD", "Attack Damage (flat)", "+1 damage", 1, 107, 1),
    ("ADx", "Attack Damage multiplier", "+1 means 1.01x", 1, None, 1),
    ("ARM", "Armor", "+1 armor", 1, 46, 1),
    ("ACC", "Accuracy", "points: 15.5 = 15.5%", 1, 15.5, 1),
    ("DOD", "Dodge", "points: 33 = 33%", 1, 33, 1),
    ("CC", "Crit Chance", "points: 56 = 56%", 1, 56, 1),
    ("CD", "Crit Damage", "x: 4.70", 0.1, 4.70, 0.05),
    ("LSC", "Lifesteal Chance", "points: 2.1 = 2.1%", 0.1, 2.1, 0.1),
    ("LSA", "Lifesteal Amount", "points: 10 = 10%", 1, 10, 0.5),
    ("REG", "Health Regen", "health per second", 0.1, 6, 0.1),
    ("AT", "Attack Time (flat)", "seconds; negative = faster", -0.01, 1.28, -0.01),
    ("ASPD", "Attack Speed", "attacks per second", 0.01, None, 0.01),
    ("EARM", "Enemy Armor reduction", "+1 = enemy armor -1", 1, None, 1),
    ("EAD", "Enemy Attack Damage reduction", "+1 = enemy hit -1", 1, None, 1),
    ("ECD", "Enemy Crit Damage reduction", "x: +0.05 = enemy crit -0.05x", 0.01, None, 0.01),
    ("EAT", "Enemy Attack Time increase", "seconds", 0.01, None, 0.01),
    ("COIN", "Coin Income (additive %)", "points", 1, 651, None),
    ("COINx", "Coin Income multiplier", "+20 means 1.20x", 1, None, None),
    ("TAP", "Tap Damage (flat)", "+1 tap damage", 1, 15, None),
    ("TAPx", "Tap Damage multiplier", "+5 means 1.05x", 1, None, None),
    ("SPAWN", "Resource Spawn Time reduction", "seconds", 0.1, None, None),
    ("AUTO", "Auto Mine", "points", 1, 45, None),
    ("GOLDC", "Golden Chance", "points", 1, 19, None),
    ("GOLDM", "Golden Multi (+%)", "points", 1, None, None),
    ("REFINE", "Refine Speed", "points", 1, None, None),
]
KEYS = [s[0] for s in STATS]
NS = len(STATS)
COMBAT = [s[0] for s in STATS if s[5] is not None]

# name, tier, wave, effect, max, owned, base, growth, lockedout, req1, lvl1, req2, lvl2, {stat: per level}
TREE = [
 ("Vitality (corrupted)",1,0,"+4 Max Health",99,31,40,1.15,"",None,None,None,None,{"HP":4}),
 ("Strength",2,0,"+1 Attack Damage",20,20,80,1.15,"",None,None,None,None,{"AD":1}),
 ("Swiftness",2,0,"+0.02 Attack Speed",20,20,110,1.2,"",None,None,None,None,{"ASPD":0.02}),
 ("Toughness",3,0,"+1 Armor",15,15,300,1.2,"",None,None,None,None,{"ARM":1}),
 ("Prospector",3,0,"+3% Coin Income",25,25,220,1.2,"",None,None,None,None,{"COIN":3}),
 ("Keen Eye",3,0,"+1% Accuracy",15,15,240,1.2,"",None,None,None,None,{"ACC":1}),
 ("Precision",3,0,"+1% Crit Chance",25,23,200,1.2,"",None,None,None,None,{"CC":1}),
 ("Elf Employees",4,6,"+0.5% Auto Mine",15,6,700,1.2,"",None,None,None,None,{"AUTO":0.5}),
 ("Shiny Decorations",4,6,"+0.5% Golden Chance",10,10,500,1.25,"",None,None,None,None,{"GOLDC":0.5}),
 ("Armor Shred",4,6,"-1 Enemy Armor",10,8,650,1.25,"",None,None,None,None,{"EARM":1}),
 ("Ferocity",4,6,"+0.05x Crit Damage",25,15,800,1.2,"",None,None,None,None,{"CD":0.05}),
 ("Footwork",5,9,"+1% Dodge",20,14,1100,1.2,"",None,None,None,None,{"DOD":1}),
 ("Miner's Grit",5,9,"+1 Tap Damage",15,0,1000,1.25,"",None,None,None,None,{"TAP":1}),
 ("Bloodlust",5,9,"+0.3% Lifesteal Chance",15,7,900,1.25,"",None,None,None,None,{"LSC":0.3}),
 ("Weary Enemies",5,9,"-1 Enemy Attack Damage",15,10,1100,1.25,"",None,None,None,None,{"EAD":1}),
 ("Juggernaut",6,13,"+80 Max Health",1,1,8000,1,"","Footwork",10,"Miner's Grit",10,{"HP":80}),
 ("Golden Touch",6,13,"1.20x Coin Income",1,0,10000,1,"Y","Footwork",10,"Miner's Grit",10,{"COINx":20}),
 ("Berserker",6,13,"-0.25s Attack Time",1,0,5000,1,"Y","Bloodlust",10,"Weary Enemies",10,{"AT":-0.25}),
 ("Executioner",6,13,"+0.5x Crit Damage",1,1,7000,1,"","Bloodlust",10,"Weary Enemies",10,{"CD":0.5}),
 ("Gingerbread Armor",7,15,"+3 Max Health, +1 Armor",15,4,4000,1.2,"",None,None,None,None,{"HP":3,"ARM":1}),
 ("Dowsing Bells",7,15,"+5% Coin Income, -0.2s Spawn",10,10,6000,1.25,"",None,None,None,None,{"COIN":5,"SPAWN":0.2}),
 ("Recovery",7,15,"+0.2/s Health Regen",20,10,1800,1.2,"",None,None,None,None,{"REG":0.2}),
 ("Ice Plating",7,15,"-0.05x Enemy Crit Damage",10,5,3000,1.25,"",None,None,None,None,{"ECD":0.05}),
 ("Quick Step",8,18,"+0.5% Dodge, +0.5% Accuracy",20,1,11000,1.2,"","Gingerbread Armor",5,"Dowsing Bells",5,{"DOD":0.5,"ACC":0.5}),
 ("Family Business",8,18,"+0.5% Auto Mine, +2% Refine Speed",20,0,9000,1.2,"","Gingerbread Armor",5,"Dowsing Bells",5,{"AUTO":0.5,"REFINE":2}),
 ("Lighter Blade",8,18,"-0.03s Attack Time, +1 Attack Damage",15,2,17000,1.2,"","Recovery",5,"Ice Plating",5,{"AT":-0.03,"AD":1}),
 ("Enemy of Christmas",8,18,"+2 Attack Damage, +1% Crit Chance",20,1,15000,1.2,"","Recovery",5,"Ice Plating",5,{"AD":2,"CC":1}),
 ("Bigger Body",9,22,"+8 Max Health",20,0,35000,1.2,"","Quick Step",5,None,None,{"HP":8}),
 ("Bauble Knuckles",9,22,"+1 Tap Damage, -0.1s Spawn",20,0,40000,1.2,"","Family Business",5,None,None,{"TAP":1,"SPAWN":0.1}),
 ("Power Sap",9,22,"-1 Enemy Attack Damage, -0.02x Enemy Crit Dmg",20,0,44000,1.2,"","Lighter Blade",5,None,None,{"EAD":1,"ECD":0.02}),
 ("Gingerbread Leech",9,22,"+0.5% Lifesteal Amount, +0.02s Enemy Atk Time",20,0,48000,1.2,"","Enemy of Christmas",5,None,None,{"LSA":0.5,"EAT":0.02}),
 ("Krampus Armor",10,0,"1.05x Max Health, +2 Armor",15,0,150000,1.2,"","Bigger Body",5,None,None,{"HPx":5,"ARM":2}),
 ("Twisted Tools",10,0,"1.05x Tap Damage, 1.03x Coin Income",15,0,120000,1.2,"","Bauble Knuckles",5,None,None,{"TAPx":5,"COINx":3}),
 ("Songbird's Melody",10,0,"+4 Attack Damage, -2 Enemy Attack Damage",20,0,160000,1.2,"","Power Sap",5,None,None,{"AD":4,"EAD":2}),
 ("Yule Power",10,0,"1.03x Attack Damage, +0.5/s Health Regen",20,0,140000,1.2,"","Gingerbread Leech",5,None,None,{"ADx":3,"REG":0.5}),
 ("Magic Hat",11,0,"1.10x Max Health, +0.5% Dodge",10,0,600000,1.2,"","Krampus Armor",5,None,None,{"HPx":10,"DOD":0.5}),
 ("Snowy Warehouse",11,0,"+5% Golden Resource Multi",15,0,500000,1.2,"","Twisted Tools",5,None,None,{"GOLDM":5}),
 ("Enchanted Coal",11,0,"+5 Attack Damage, +0.1x Crit Damage",15,0,575000,1.2,"","Songbird's Melody",5,None,None,{"AD":5,"CD":0.1}),
 ("Healing Cookies",11,0,"+1/s Health Regen, +0.1% Lifesteal Chance",20,0,525000,1.2,"","Yule Power",5,None,None,{"REG":1,"LSC":0.1}),
]
NT = len(TREE)

# boon, rarity, owned, max, effect, {stat: per level}
BOONS = [
 ("Lucky Coin","Common",3,5,"+15% Coin Income",{"COIN":15}),
 ("Whetstone Blessing","Common",0,5,"+4 Attack Damage",{"AD":4}),
 ("Quickstep Wraps","Rare",1,3,"-0.1s Attack Time",{"AT":-0.1}),
 ("Hawk Eye","Rare",2,5,"+3% Crit Chance",{"CC":3}),
 ("Frost Ward","Rare",3,3,"+4% Dodge",{"DOD":4}),
 ("Frostbite Rune","Epic",1,3,"-2 Enemy Armor, -1 Enemy Attack Damage",{"EARM":2,"EAD":1}),
 ("Giant's Might","Epic",2,3,"+5 Attack Damage, +25 Max Health",{"AD":5,"HP":25}),
 ("Executioner's Edge","Epic",2,3,"+0.5x Crit Damage",{"CD":0.5}),
 ("Evergreen Dew","Epic",1,3,"+1/s Health Regen",{"REG":1}),
 ("Dragon Heart","Legendary",1,2,"+60 Max Health, +1/s Health Regen",{"HP":60,"REG":1}),
 ("King's Ransom","Legendary",1,1,"1.20x Coin Income, +25% Refine Speed",{"COINx":20,"REFINE":25}),
 ("Snow King's Crown","Legendary",1,1,"+15 Attack Damage, +4 Armor, +5% Crit Chance",{"AD":15,"ARM":4,"CC":5}),
]
NB = len(BOONS)
NR = 30  # resource-tab rows

wb = Workbook()

def header(ws, row, labels, widths=None):
    for i, t in enumerate(labels, 1):
        c = ws.cell(row=row, column=i, value=t)
        c.font, c.fill, c.alignment = HDR, HFILL, Alignment(wrap_text=True, vertical="center", horizontal="center")
    ws.row_dimensions[row].height = 45
    if widths:
        for i, w in enumerate(widths, 1):
            ws.column_dimensions[CL(i)].width = w

def inp(c, v):
    c.value = v
    c.font = BLUE
    c.fill = YEL

def setfont(ws):
    for row in ws.iter_rows():
        for c in row:
            if c.font is None or c.font.name != F:
                c.font = Font(name=F, bold=c.font.bold, color=c.font.color, size=c.font.size)

# ---------------- How to use ----------------
ws = wb.active
ws.title = "How to use"
lines = [
 ("Obelisk Christmas upgrade planner", TITLE),
 ("", None),
 ("What each tab does", BOLD),
 ("Stats: your stat screen. Type in-game values (yellow). It shows how much of each stat comes from the tree, boons and Resources tab, and what is left over (base stats plus anything not recorded yet).", None),
 ("Tree: every training-tree skill. Type your level in Owned (yellow). It works out the next level's price, the next 5 levels, cost to max and coins spent so far.", None),
 ("Boons: boons you own (yellow Owned). They cost nothing, but they explain part of your stats.", None),
 ("Resources tab: empty rows for the Resources-tab upgrades. Add each one with its stat amounts per level and the price of its next level (in its own resource).", None),
 ("Model: turns stats into 'health left after a boss fight' for the boss wave you pick (cell E14). Its last column is the weight for each stat: health left gained per +1 of that stat.", None),
 ("Boss data: Snow King boss waves measured by the helper. Boss health and hit size for the Model come from here.", None),
 ("Cost per stat: for every skill you can buy now, the value of its next level, value per million coins, a rank, and the coin price of one unit of each stat it gives. A hybrid's price is split across its stats by how much each one is worth.", None),
 ("Level prices: the price of every level of every skill. Levels you own are shaded green.", None),
 ("Purchase log: optional record of what you bought and what it cost.", None),
 ("", None),
 ("Colours", BOLD),
 ("Yellow fill with blue text = type here. Black text = formula, leave it alone. Green text = pulled from another tab.", None),
 ("", None),
 ("How hybrids and partial stats are handled", BOLD),
 ("Every skill and boon has one column per stat holding the amount it gives per level, so +0.5% Dodge AND +0.5% Accuracy is simply 0.5 in two columns.", None),
 ("Value of a level = sum of (amount x weight) over its stats. Its price for one unit of stat S = next cost x (S's share of that value) / units of S given.", None),
 ("So 'coins per +1 Armor' compares Toughness, Gingerbread Armor, Krampus Armor and so on fairly, even though they cost different amounts and give other stats too.", None),
 ("", None),
 ("Assumptions to check", BOLD),
 ("Prices: round(base x growth^level). Growth rates marked 1.25 (Armor Shred, Miner's Grit, Bloodlust, Dowsing Bells, Ice Plating) are guesses, except Weary Enemies, which was checked in game.", None),
 ("Cost to max and coins spent use the exact geometric sum; real prices are rounded per level, so totals can be a few coins off.", None),
 ("Boon amounts are per level: the boon list shows the per-level value (Frost Ward 3/3 says +4%, and you have +12% from it).", None),
 ("Multipliers (1.05x Max Health and so on) are assumed to stack additively per level: 3 levels of 1.05x = 1.15x.", None),
 ("Lifesteal Amount is assumed to be a % of the damage dealt by a hit that lifesteals.", None),
 ("Economy stats (coins, tap damage, mining) have no effect on survival. Give them a weight on the Stats tab if you want them counted.", None),
]
for i, (t, f) in enumerate(lines, 1):
    c = ws.cell(row=i, column=1, value=t)
    c.font = f or BLACK
    c.alignment = Alignment(wrap_text=True, vertical="top")
ws.column_dimensions["A"].width = 130

# ---------------- Stats ----------------
st = wb.create_sheet("Stats")
st["A1"] = "Your stats"; st["A1"].font = TITLE
st["A2"] = "Best wave"; st["A2"].font = BOLD
inp(st["B2"], 36)
st["C2"] = "Tiers unlock by wave; corrupted tiers count as wave 0."
header(st, 4, ["Key", "Stat", "Unit", "In-game value", "From tree", "From boons", "From Resources tab",
               "Tracked total", "Base / not recorded yet", "Price unit (Cost per stat tab)", "Weight: health left per +1"],
       [8, 30, 28, 12, 11, 11, 12, 12, 14, 14, 14])
TREE_FIRST, BOON_FIRST, RES_FIRST = 5, 5, 6
T_STAT0 = 19   # Tree column S
B_STAT0 = 6    # Boons column F
R_STAT0 = 8    # Resources column H
STAT_ROW = {}
for i, (k, name, unit, du, ig, d) in enumerate(STATS):
    r = 5 + i
    STAT_ROW[k] = r
    st.cell(row=r, column=1, value=k)
    st.cell(row=r, column=2, value=name)
    st.cell(row=r, column=3, value=unit)
    c = st.cell(row=r, column=4)
    inp(c, ig)
    tc = CL(T_STAT0 + i); bc = CL(B_STAT0 + i); rc = CL(R_STAT0 + i)
    st.cell(row=r, column=5, value=f"=SUMPRODUCT(Tree!$F${TREE_FIRST}:$F${TREE_FIRST+NT-1},Tree!{tc}{TREE_FIRST}:{tc}{TREE_FIRST+NT-1})")
    st.cell(row=r, column=6, value=f"=SUMPRODUCT(Boons!$C${BOON_FIRST}:$C${BOON_FIRST+NB-1},Boons!{bc}{BOON_FIRST}:{bc}{BOON_FIRST+NB-1})")
    st.cell(row=r, column=7, value=f"=SUMPRODUCT('Resources tab'!$C${RES_FIRST}:$C${RES_FIRST+NR-1},'Resources tab'!{rc}{RES_FIRST}:{rc}{RES_FIRST+NR-1})")
    st.cell(row=r, column=8, value=f"=E{r}+F{r}+G{r}")
    st.cell(row=r, column=9, value=f'=IF(D{r}="","",D{r}-H{r})')
    c = st.cell(row=r, column=10); inp(c, du)
    if d is not None:
        c = st.cell(row=r, column=11, value=f"=INDEX(Model!$Z$22:$Z${21+len(COMBAT)},MATCH(A{r},Model!$A$22:$A${21+len(COMBAT)},0))")
        c.font = GREEN
    else:
        c = st.cell(row=r, column=11); inp(c, 0)
    for col in (5, 6, 7, 8, 9):
        st.cell(row=r, column=col).number_format = "0.00;-0.00;-"
    st.cell(row=r, column=11).number_format = "0.000;-0.000;-"
last_stat = 4 + NS
nr = last_stat + 2
notes = [
 "In-game value: copy from the Miner stat screen. Percent stats are typed as points (33 for 33%).",
 "Attack Time can't be split like the others (Swiftness adds speed, other skills take seconds off), so its 'Base' figure isn't meaningful.",
 "Base / not recorded yet = in-game minus everything tracked. It drops as you fill in the Resources tab, and what's left is the miner's base stats.",
 "Price unit: the amount the Cost per stat tab prices, e.g. 10 = coins per +10 Max Health, -0.01 = coins per 0.01s faster attacks.",
 "Weight: combat stats come from the Model tab. Economy stats are yours to set (0 = ignored).",
]
for j, t in enumerate(notes):
    st.cell(row=nr + j, column=1, value=t).font = Font(name=F, italic=True)

# ---------------- Tree ----------------
tr = wb.create_sheet("Tree")
tr["A1"] = "Training tree"; tr["A1"].font = TITLE
tr["A2"] = "Type your level in Owned (yellow). 'Y' in Locked out = you took the other half of a forced choice."
labels = ["Tier", "Unlocks at wave", "Skill", "Effect per level", "Max level", "Owned", "Locked out (Y)", "Level 1 cost",
          "Cost growth", "Needs skill", "at level", "or skill", "at level", "Status", "Next level cost",
          "Next 5 levels cost", "Cost to max", "Coins spent so far"] + KEYS
header(tr, 4, labels, [5, 8, 20, 34, 7, 7, 8, 10, 7, 17, 6, 14, 6, 15, 12, 13, 13, 13] + [7] * NS)
for i, (name, tier, wave, eff, mx, own, base, g, lo, r1, l1, r2, l2, stats) in enumerate(TREE):
    r = TREE_FIRST + i
    tr.cell(row=r, column=1, value=tier)
    tr.cell(row=r, column=2, value=wave)
    tr.cell(row=r, column=3, value=name)
    tr.cell(row=r, column=4, value=eff)
    tr.cell(row=r, column=5, value=mx)
    inp(tr.cell(row=r, column=6), own)
    inp(tr.cell(row=r, column=7), lo)
    tr.cell(row=r, column=8, value=base)
    tr.cell(row=r, column=9, value=g)
    tr.cell(row=r, column=10, value=r1)
    tr.cell(row=r, column=11, value=l1)
    tr.cell(row=r, column=12, value=r2)
    tr.cell(row=r, column=13, value=l2)
    rng = f"$F${TREE_FIRST}:$F${TREE_FIRST+NT-1}"; nm = f"$C${TREE_FIRST}:$C${TREE_FIRST+NT-1}"
    req1 = f'OR(J{r}="",IFERROR(INDEX({rng},MATCH(J{r},{nm},0)),0)>=K{r})'
    req2 = f'AND(L{r}<>"",IFERROR(INDEX({rng},MATCH(L{r},{nm},0)),0)>=M{r})'
    tr.cell(row=r, column=14, value=f'=IF(F{r}>=E{r},"Maxed",IF(G{r}="Y","Locked out",IF(Stats!$B$2<B{r},"Wave "&B{r}&" needed",IF(OR({req1},{req2}),"Can buy",IF(L{r}="",J{r}&" "&K{r}&" needed",J{r}&" or "&L{r}&" "&K{r}&" needed")))))')
    tr.cell(row=r, column=15, value=f'=IF(OR(F{r}>=E{r},G{r}="Y"),"",ROUND(H{r}*I{r}^F{r},0))')
    terms = "+".join(f"IF(F{r}+{n}<E{r},ROUND(H{r}*I{r}^(F{r}+{n}),0),0)" for n in range(5))
    tr.cell(row=r, column=16, value=f'=IF(O{r}="","",{terms})')
    tr.cell(row=r, column=17, value=f'=IF(G{r}="Y",0,IF(F{r}>=E{r},0,ROUND(IF(I{r}=1,H{r}*(E{r}-F{r}),H{r}*I{r}^F{r}*(I{r}^(E{r}-F{r})-1)/(I{r}-1)),0)))')
    tr.cell(row=r, column=18, value=f'=ROUND(IF(I{r}=1,H{r}*F{r},H{r}*(I{r}^F{r}-1)/(I{r}-1)),0)')
    for k, v in stats.items():
        tr.cell(row=r, column=T_STAT0 + KEYS.index(k), value=v)
    for col in (8, 15, 16, 17, 18):
        tr.cell(row=r, column=col).number_format = "#,##0;-#,##0;-"
tot = TREE_FIRST + NT
tr.cell(row=tot, column=3, value="Total").font = BOLD
for col in (16, 17, 18):
    L = CL(col)
    c = tr.cell(row=tot, column=col, value=f"=SUM({L}{TREE_FIRST}:{L}{tot-1})")
    c.font = BOLD; c.number_format = "#,##0"
tr.cell(row=tot + 2, column=1, value="Growth 1.25 for Armor Shred, Miner's Grit, Bloodlust, Dowsing Bells and Ice Plating is a guess (the wiki lists none); Weary Enemies' 1.25 was checked in game. Flat one-level skills use growth 1.").font = Font(name=F, italic=True)
tr.cell(row=tot + 3, column=1, value="Stat columns (S onward) hold the amount per level; keys are explained on the Stats tab.").font = Font(name=F, italic=True)
tr.freeze_panes = "D5"
dv = DataValidation(type="list", formula1='"Y"', allow_blank=True)
tr.add_data_validation(dv); dv.add(f"G{TREE_FIRST}:G{TREE_FIRST+NT-1}")
tr.conditional_formatting.add(f"A{TREE_FIRST}:R{TREE_FIRST+NT-1}",
    FormulaRule(formula=[f'$N{TREE_FIRST}="Can buy"'], fill=PatternFill("solid", fgColor="E2F0D9")))

# ---------------- Boons ----------------
bo = wb.create_sheet("Boons")
bo["A1"] = "Boons"; bo["A1"].font = TITLE
bo["A2"] = "Owned is yellow. Add new boons in the empty rows below, giving each stat's amount PER LEVEL."
header(bo, 4, ["Boon", "Rarity", "Owned", "Max", "Effect per level"] + KEYS, [20, 10, 7, 6, 40] + [7] * NS)
NB_ROWS = NB + 8
for i in range(NB_ROWS):
    r = BOON_FIRST + i
    if i < NB:
        name, rar, own, mx, eff, stats = BOONS[i]
        bo.cell(row=r, column=1, value=name); bo.cell(row=r, column=2, value=rar)
        inp(bo.cell(row=r, column=3), own)
        bo.cell(row=r, column=4, value=mx); bo.cell(row=r, column=5, value=eff)
        for k, v in stats.items():
            bo.cell(row=r, column=B_STAT0 + KEYS.index(k), value=v)
    else:
        inp(bo.cell(row=r, column=3), None)
NB = NB_ROWS  # Stats sums cover the blank rows too
bo.freeze_panes = "B5"

# ---------------- Resources tab ----------------
rs = wb.create_sheet("Resources tab")
rs["A1"] = "Resources-tab upgrades"; rs["A1"].font = TITLE
rs["A2"] = "Fill one row per upgrade: its resource, your level, the next level's price, and the stat amount it gives PER LEVEL. Row 6 is an example; overwrite it."
rs["A3"] = "Prices are in different resources, so they are ranked against each other here only by value per 1,000 of that resource."
header(rs, 5, ["Upgrade", "Resource it costs", "Owned level", "Next level price", "Value of next level", "Value per 1,000", "Notes"] + KEYS,
       [22, 14, 9, 12, 11, 11, 20] + [7] * NS)
for i in range(NR):
    r = RES_FIRST + i
    for col in range(1, 8 + NS):
        if col in (5, 6):
            continue
        c = rs.cell(row=r, column=col)
        c.fill = YEL; c.font = BLUE
    rs.cell(row=r, column=5, value=f'=IF(A{r}="","",SUMPRODUCT({CL(R_STAT0)}{r}:{CL(R_STAT0+NS-1)}{r},${CL(R_STAT0)}$4:${CL(R_STAT0+NS-1)}$4))')
    rs.cell(row=r, column=6, value=f'=IF(OR(A{r}="",D{r}=""),"",IFERROR(E{r}/D{r}*1000,""))')
    rs.cell(row=r, column=5).number_format = "0.00"; rs.cell(row=r, column=6).number_format = "0.000"
rs.cell(row=4, column=R_STAT0-1, value="Weights:").font = BOLD
for i, k in enumerate(KEYS):
    c = rs.cell(row=4, column=R_STAT0 + i, value=f"=Stats!K{STAT_ROW[k]}"); c.font = GREEN; c.number_format = "0.000"
# example row
ex = RES_FIRST
rs.cell(row=ex, column=1, value="Example: Snowflake Armor")
rs.cell(row=ex, column=2, value="snowflakes")
rs.cell(row=ex, column=3, value=0)
rs.cell(row=ex, column=4, value=2500)
rs.cell(row=ex, column=7, value="example only, owned 0 so it adds nothing")
rs.cell(row=ex, column=R_STAT0 + KEYS.index("ARM"), value=1)
rs.freeze_panes = "B6"

# ---------------- Model ----------------
mo = wb.create_sheet("Model")
mo["A1"] = "Boss-fight model: health left after one boss fight"; mo["A1"].font = TITLE
mo["A3"] = "Boss health and hit size are fitted from your recorded boss waves (Boss data tab). The other yellow boss numbers are assumptions."
mo["A2"] = "Health left = Max Health - (damage taken per second - healing per second) x time to kill the boss. Negative = you die."
mo["A4"] = "Your stats (from Stats tab)"; mo["A4"].font = BOLD
ours = [("HP", "Max Health"), ("AD", "Attack Damage"), ("ARM", "Armor"), ("ACC", "Accuracy %"), ("DOD", "Dodge %"),
        ("CC", "Crit Chance %"), ("CD", "Crit Damage x"), ("LSC", "Lifesteal Chance %"), ("LSA", "Lifesteal Amount %"),
        ("REG", "Health Regen /s"), ("AT", "Attack Time s")]
MCELL = {}
for i, (k, lab) in enumerate(ours):
    r = 5 + i
    mo.cell(row=r, column=1, value=lab)
    c = mo.cell(row=r, column=2, value=f"=Stats!D{STAT_ROW[k]}"); c.font = GREEN
    MCELL[k] = f"$B${r}"
mo["D4"] = "Enemy (boss)"; mo["D4"].font = BOLD
enemy = [("eHP", "Boss health (from Boss data tab)", None), ("eHit", "Boss hit before your armor and reductions (Boss data)", None),
         ("eCC", "Boss crit chance %", 15), ("eCD", "Boss crit damage x", 2.0), ("eAT", "Boss attack time s", 1.15),
         ("eARM", "Boss armor", 15), ("eACC", "Boss accuracy % (cancels your dodge)", 0), ("eDOD", "Boss dodge % (your accuracy cancels it)", 0)]
notes_e = {
 "eCC": "Assumption, not measured: 15% crits at 2x fits the measured damage, but so would other mixes.",
 "eCD": "Assumption, not measured.",
 "eAT": "Estimate: at wave 15, each extra armor point cut boss-wave damage by about 0.87 per second, i.e. about 0.87 hits per second (1.15 s per attack). Rough, because other stats changed at the same time.",
 "eARM": "Assumption, not measured. Only matters for Armor Shred and Frostbite Rune.",
 "eACC": "Assumption: 0.", "eDOD": "Assumption: 0.",
}
for i, (k, lab, v) in enumerate(enemy):
    r = 5 + i
    mo.cell(row=r, column=4, value=lab)
    c = mo.cell(row=r, column=5)
    if v is None:
        col = "H" if k == "eHP" else "G"
        c.value = f"=INDEX('Boss data'!${col}$8:${col}$11,MATCH($E$14,'Boss data'!$A$8:$A$11,0))"
        c.font = GREEN; c.number_format = "#,##0"
    else:
        inp(c, v)
        c.comment = Comment(notes_e[k], "Claude")
    MCELL[k] = f"$E${r}"
mo["D14"] = "Boss wave to plan for (30, 35, 40 or 45)"; mo["D14"].font = BOLD
inp(mo["E14"], 45)
mo["D15"] = "Predicted health lost to this boss"
mo["E15"] = "=X21*U21"; mo["E15"].number_format = "0"
mo["D16"] = "Measured median health lost (Boss data)"
mo["E16"] = "=INDEX('Boss data'!$C$8:$C$11,MATCH($E$14,'Boss data'!$A$8:$A$11,0))"; mo["E16"].font = GREEN
mo["G4"] = "Your enemy debuffs (tracked totals)"; mo["G4"].font = BOLD
deb = [("EARM", "Enemy armor reduction"), ("EAD", "Enemy attack damage reduction"), ("ECD", "Enemy crit damage reduction x"), ("EAT", "Enemy attack time increase s")]
for i, (k, lab) in enumerate(deb):
    r = 5 + i
    mo.cell(row=r, column=7, value=lab)
    c = mo.cell(row=r, column=8, value=f"=Stats!H{STAT_ROW[k]}"); c.font = GREEN
    MCELL[k] = f"$H${r}"

# scenario table
mo["A19"] = "Each row adds a small amount (Step) of one stat and recomputes. Weight = change in health left / Step = health left per +1 of that stat."
mo["A19"].font = Font(name=F, italic=True)
cols = ["Stat", "Step", "HP", "AD", "ARM", "ACC", "DOD", "CC", "CD", "LSC", "LSA", "REG", "AT", "EARM", "EAD", "ECD", "EAT",
        "Hit chance", "Avg damage per hit", "Your DPS", "Time to kill s", "Damage taken /s", "Healing /s", "Net loss /s", "Health left", "Weight"]
for i, t in enumerate(cols, 1):
    c = mo.cell(row=20, column=i, value=t)
    c.font, c.fill, c.alignment = HDR, HFILL, Alignment(wrap_text=True, horizontal="center")
mo.row_dimensions[20].height = 45
for i in range(1, 27):
    mo.column_dimensions[CL(i)].width = 10
mo.column_dimensions["A"].width = 26; mo.column_dimensions["D"].width = 12; mo.column_dimensions["G"].width = 12
rows = [("Current", 0)] + [(k, s[5]) for s in STATS for k in [s[0]] if s[5] is not None]
for j, (k, d) in enumerate(rows):
    r = 21 + j
    mo.cell(row=r, column=1, value=k)
    c = mo.cell(row=r, column=2); inp(c, d)
    def bump(key):
        return f'IF($A{r}="{key}",$B{r},0)'
    f = {}
    f["HP"] = f"={MCELL['HP']}+{bump('HP')}+IF($A{r}=\"HPx\",{MCELL['HP']}*$B{r}/100,0)"
    f["AD"] = f"={MCELL['AD']}+{bump('AD')}+IF($A{r}=\"ADx\",{MCELL['AD']}*$B{r}/100,0)"
    for key in ["ARM", "ACC", "DOD", "CC", "CD", "LSC", "LSA", "REG", "EARM", "EAD", "ECD", "EAT"]:
        f[key] = f"={MCELL[key]}+{bump(key)}"
    f["AT"] = f'=IF($A{r}="ASPD",1/(1/{MCELL["AT"]}+$B{r}),{MCELL["AT"]}+{bump("AT")})'
    order = ["HP", "AD", "ARM", "ACC", "DOD", "CC", "CD", "LSC", "LSA", "REG", "AT", "EARM", "EAD", "ECD", "EAT"]
    for ci, key in enumerate(order):
        mo.cell(row=r, column=3 + ci, value=f[key]).number_format = "0.00"
    # C HP D AD E ARM F ACC G DOD H CC I CD J LSC K LSA L REG M AT N EARM O EAD P ECD Q EAT
    E = MCELL
    mo.cell(row=r, column=18, value=f"=1-MAX(0,{E['eDOD']}-F{r})/100")
    ea = f"MAX(0,{E['eARM']}-N{r})"
    mo.cell(row=r, column=19, value=f"=(1-MIN(H{r},100)/100)*MAX(1,D{r}-{ea})+MIN(H{r},100)/100*MAX(1,D{r}*I{r}-{ea})")
    mo.cell(row=r, column=20, value=f"=S{r}*R{r}/M{r}")
    mo.cell(row=r, column=21, value=f"={E['eHP']}/T{r}")
    eh = f"MAX(0,{E['eHit']}-O{r})"
    mo.cell(row=r, column=22, value=f"=((1-{E['eCC']}/100)*MAX(1,{eh}-E{r})+{E['eCC']}/100*MAX(1,{eh}*MAX(1,{E['eCD']}-P{r})-E{r}))*(1-MIN(0.95,MAX(0,G{r}-{E['eACC']})/100))/({E['eAT']}+Q{r})")
    mo.cell(row=r, column=23, value=f"=L{r}+J{r}/100*K{r}/100*S{r}*R{r}/M{r}")
    mo.cell(row=r, column=24, value=f"=V{r}-W{r}")
    mo.cell(row=r, column=25, value=f"=C{r}-X{r}*U{r}")
    if j == 0:
        mo.cell(row=r, column=26, value="")
    else:
        mo.cell(row=r, column=26, value=f"=(Y{r}-$Y$21)/B{r}")
    for col in range(18, 27):
        mo.cell(row=r, column=col).number_format = "0.000"
mo.cell(row=21, column=1).font = BOLD
nrm = 22 + len(COMBAT) + 1
mnotes = [
 "Your hits: crit chance picks between a normal hit and a crit (Attack Damage x Crit Damage); the boss's armor (minus your reductions) comes off after the crit, minimum 1.",
 "Boss hits: (hit - your Enemy Attack Damage reduction), times (crit x - your reduction) on a crit, then minus your armor, minimum 1 (armor after crit, reduction before: confirmed on Discord).",
 "Dodge: your dodge minus the boss's accuracy, capped at 95%. Accuracy: the boss's dodge minus your accuracy is the chance to miss.",
 "Healing: regen plus lifesteal (chance x amount x your average hit x hits per second).",
 "Attack Speed step converts to attack time as 1 / (1/attack time + step); this ignores how flat attack-time cuts mix with speed.",
 "Boss health and hit come from the Boss data tab. Boss crit chance, crit damage, attack time and armor are assumptions; changing them changes the hit size the fit gives back.",
]
for j, t in enumerate(mnotes):
    mo.cell(row=nrm + j, column=1, value=t).font = Font(name=F, italic=True)
mo.freeze_panes = None


# ---------------- Boss data ----------------
import json as _json
BT = _json.load(open(BOSS_JSON))
bd = wb.create_sheet("Boss data")
bd["A1"] = "Snow King boss waves, measured by the helper"; bd["A1"].font = TITLE
bd["A2"] = "Your stats while these were recorded (builds 75 to 81):"; bd["A2"].font = BOLD
bd["A3"] = "Armor"; inp(bd["B3"], 45)
bd["A4"] = "Enemy attack damage reduction"; inp(bd["B4"], 11)
bd["A5"] = "Enemy crit damage reduction x"; inp(bd["B5"], 0.25)
bd["C3"] = "From the helper's builds.csv: 45 for builds 75 and 76, 46 from build 79."
bd["C4"] = "Assumed equal to today's total (Weary Enemies 10 + Frostbite Rune 1); not recorded per build."
bd["C5"] = "Assumed equal to today's total (Ice Plating 5); not recorded per build."
hdr = ["Wave", "Boss waves used", "Median health lost", "Median wave length s", "Median damage taken per s, before dodge",
       "Average boss hit after armor", "Boss hit before your armor and reductions", "Boss health (wave length x your DPS)"]
for i, t in enumerate(hdr, 1):
    c = bd.cell(row=7, column=i, value=t)
    c.font, c.fill, c.alignment = HDR, HFILL, Alignment(wrap_text=True, horizontal="center", vertical="center")
bd.row_dimensions[7].height = 60
bd.cell(row=7, column=1).comment = Comment("Source: ObeliskHelper data/waves.csv and data/builds.csv (the helper's own recordings), builds 75-81, boss waves that started above 90% health and lasted at least 6 s. Medians computed by Claude on 2026-12-09.", "Claude")
for j, (w, n, loss, dur, gross) in enumerate([r for r in BT if r[0] >= 30]):
    r = 8 + j
    for col, v in enumerate([w, n, loss, dur, gross], 1):
        bd.cell(row=r, column=col, value=v)
    bd.cell(row=r, column=6, value=f"=E{r}*Model!$E$9").number_format = "0.0"
    bd.cell(row=r, column=7, value=f"=(F{r}+$B$3)/(1-Model!$E$7/100+Model!$E$7/100*MAX(1,Model!$E$8-$B$5))+$B$4").number_format = "0.0"
    bd.cell(row=r, column=8, value=f"=D{r}*Model!$T$21").number_format = "#,##0"
for i, wdt in enumerate([30, 10, 11, 11, 14, 12, 14, 14], 1):
    bd.column_dimensions[CL(i)].width = wdt
bn = [
 "Damage taken per second = (health lost + regen x wave length) / wave length / (1 - dodge). It includes the small enemies that come with the boss.",
 "Average boss hit after armor = damage per second x boss attack time (Model tab).",
 "Boss hit before armor = (average hit + armor) / (1 - crit chance + crit chance x crit damage), plus your attack damage reduction at the time.",
 "Waves 10 to 25 are left out: you no longer lose health there, so they say nothing about the boss.",
 "Boss health assumes the whole wave is spent on the boss at today's damage, so it is a little high.",
]
for j, t in enumerate(bn):
    bd.cell(row=14 + j, column=1, value=t).font = Font(name=F, italic=True)


# ---------------- Cost per stat ----------------
cp = wb.create_sheet("Cost per stat")
cp["A1"] = "Coin price of each stat"; cp["A1"].font = TITLE
cp["A2"] = "Only skills with Status 'Can buy'. Value = health left after a boss fight gained by the next level (from the weights). Stat columns = coins per price unit (Stats tab), with hybrid prices split by value."
# best-price table
cp["A4"] = "Cheapest source of each stat right now"; cp["A4"].font = BOLD
for i, t in enumerate(["Stat", "Price unit", "Cheapest coins per unit", "From skill", "Weight (health left per +1)"]):
    c = cp.cell(row=5, column=1 + i, value=t)
    c.font, c.fill, c.alignment = HDR, HFILL, Alignment(wrap_text=True, horizontal="center")
cp.row_dimensions[5].height = 30
MAIN = 6 + NS + 3  # header row of the main table
FIRST = MAIN + 2   # first data row (MAIN+1 holds weights)
LASTR = FIRST + NT - 1
S0 = 6  # first stat column in main table (F)
for i, k in enumerate(KEYS):
    r = 6 + i
    cp.cell(row=r, column=1, value=STATS[i][1])
    c = cp.cell(row=r, column=2, value=f"=Stats!J{STAT_ROW[k]}"); c.font = GREEN
    colL = CL(S0 + i)
    rngc = f"{colL}{FIRST}:{colL}{LASTR}"
    cp.cell(row=r, column=3, value=f'=IF(COUNT({rngc})=0,"",MIN({rngc}))').number_format = "#,##0"
    cp.cell(row=r, column=4, value=f'=IF(C{r}="","",INDEX($A${FIRST}:$A${LASTR},MATCH(C{r},{rngc},0)))')
    c = cp.cell(row=r, column=5, value=f"=Stats!K{STAT_ROW[k]}"); c.font = GREEN; c.number_format = "0.000"
for i, t in enumerate(["Skill", "Status", "Next level cost", "Health left gained", "Gain per 1M coins"] + KEYS + ["Rank"]):
    c = cp.cell(row=MAIN, column=1 + i, value=t)
    c.font, c.fill, c.alignment = HDR, HFILL, Alignment(wrap_text=True, horizontal="center")
cp.row_dimensions[MAIN].height = 30
cp.cell(row=MAIN + 1, column=4, value="Weights:").font = BOLD
for i, k in enumerate(KEYS):
    c = cp.cell(row=MAIN + 1, column=S0 + i, value=f"=Stats!K{STAT_ROW[k]}"); c.font = GREEN; c.number_format = "0.000"
W = f"${CL(S0)}${MAIN+1}:${CL(S0+NS-1)}${MAIN+1}"
RANKC = S0 + NS
for i in range(NT):
    r = FIRST + i; tr_r = TREE_FIRST + i
    c = cp.cell(row=r, column=1, value=f"=Tree!C{tr_r}"); c.font = GREEN
    c = cp.cell(row=r, column=2, value=f"=Tree!N{tr_r}"); c.font = GREEN
    cp.cell(row=r, column=3, value=f'=IF(B{r}="Can buy",Tree!O{tr_r},"")').number_format = "#,##0"
    trow = f"Tree!${CL(T_STAT0)}{tr_r}:${CL(T_STAT0+NS-1)}{tr_r}"
    cp.cell(row=r, column=4, value=f'=IF(C{r}="","",SUMPRODUCT({trow},{W}))').number_format = "0.00"
    cp.cell(row=r, column=5, value=f'=IF(OR(C{r}="",D{r}<=0),"",D{r}/C{r}*1000000)').number_format = "0.00"
    for j, k in enumerate(KEYS):
        a = f"Tree!{CL(T_STAT0+j)}{tr_r}"
        w = f"{CL(S0+j)}${MAIN+1}"
        u = f"Stats!$J${STAT_ROW[k]}"
        cp.cell(row=r, column=S0 + j,
                value=f'=IF(OR($C{r}="",N($D{r})<=0,N({a})*{w}<=0),"",$C{r}*{w}*{u}/$D{r})').number_format = "#,##0"
    cp.cell(row=r, column=RANKC, value=f'=IF(E{r}="","",RANK(E{r},$E${FIRST}:$E${LASTR}))')
cp.column_dimensions["A"].width = 24; cp.column_dimensions["B"].width = 22
cp.column_dimensions["C"].width = 14; cp.column_dimensions["D"].width = 22; cp.column_dimensions["E"].width = 14
for i in range(NS):
    cp.column_dimensions[CL(S0 + i)].width = 9
cp.conditional_formatting.add(f"A{FIRST}:{CL(RANKC)}{LASTR}",
    FormulaRule(formula=[f'AND(ISNUMBER(${CL(RANKC)}{FIRST}),${CL(RANKC)}{FIRST}<=3)'], fill=PatternFill("solid", fgColor="E2F0D9")))
cp.freeze_panes = "B1"
cp.cell(row=LASTR + 2, column=1, value="Top 3 by health left per coin are shaded green. Blank stat cell = the skill doesn't give that stat, or the stat has no weight.").font = Font(name=F, italic=True)

# ---------------- Level prices ----------------
lp = wb.create_sheet("Level prices")
lp["A1"] = "Price of every level (green = owned)"; lp["A1"].font = TITLE
lp.cell(row=3, column=1, value="Level").font = BOLD
for i in range(NT):
    c = lp.cell(row=3, column=2 + i, value=f"=Tree!C{TREE_FIRST+i}")
    c.font = Font(name=F, bold=True, color="008000"); c.alignment = Alignment(wrap_text=True, horizontal="center")
    lp.column_dimensions[CL(2 + i)].width = 12
lp.row_dimensions[3].height = 45
for L in range(1, 100):
    r = 3 + L
    lp.cell(row=r, column=1, value=L)
    for i in range(NT):
        t = TREE_FIRST + i
        lp.cell(row=r, column=2 + i, value=f'=IF($A{r}>Tree!$E${t},"",ROUND(Tree!$H${t}*Tree!$I${t}^($A{r}-1),0))').number_format = "#,##0"
lp.conditional_formatting.add(f"B4:{CL(1+NT)}102",
    FormulaRule(formula=[f"$A4<=INDEX(Tree!$F${TREE_FIRST}:$F${TREE_FIRST+NT-1},COLUMN()-1)"], fill=PatternFill("solid", fgColor="C6EFCE")))
lp.freeze_panes = "B4"

# ---------------- Purchase log ----------------
pl = wb.create_sheet("Purchase log")
pl["A1"] = "Purchase log (optional)"; pl["A1"].font = TITLE
header(pl, 3, ["Date", "Skill / upgrade", "From level", "To level", "Coins / resource spent", "Best wave at the time", "Notes"], [12, 24, 10, 10, 14, 12, 40])
ex = [("2026-12-09", "Example: Footwork", 14, 15, 14123, 36, "example row - overwrite")]
for i in range(60):
    for col in range(1, 8):
        c = pl.cell(row=4 + i, column=col)
        c.fill = YEL; c.font = BLUE
for col, v in enumerate(ex[0], 1):
    pl.cell(row=4, column=col, value=v)

for s in wb.worksheets:
    setfont(s)
wb.save(OUT)
print("saved", OUT)
