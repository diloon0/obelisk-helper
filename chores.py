"""Finds the buttons the helper uses for its chores: the Store button, the Store's Freebie Pack row and its Claim button,
lootbugs in the mine and the lootbug popup's close (X) button.

Everything is found by picture (templates/nav/*.png, cut from a capture at layout scale
TPL_S) and must match well before the helper taps it. The Store and the lootbug popup have
buttons that spend gems or real money, so nothing there is ever tapped by position alone.
Boxes below are in the reference layout (see event_collector.Layout).
"""
import os
import threading
import numpy as np
import cv2

HERE = os.path.dirname(os.path.abspath(__file__))
TDIR = os.path.join(HERE, "templates", "nav")
TPL_S = 1.4698                         # layout scale the templates were cut at

STORE_AREA = (1555, 985, 1655, 1055)   # Store button, bottom right (matched on the shop artwork
                                       # only: a mask leaves out the red/green fill, which rises as freebies bank)
STORE_FILL = (1558, 1000, 1650, 1065)   # the Store button, whose green fill shows freebies banked
STORE_PANEL = (850, 90, 1685, 1000)    # the Store's scrolling list
MINE_AREA = (165, 150, 850, 885)       # the base game's mine, where lootbugs sit
CLAIM_OFFSET = (326.6, 30.6)           # Claim button's top-left, from the "Freebie Pack" label's top-left
CLAIM_SIZE = (80.3, 55.1)
POPUP_X_OFFSET = (268.7, 20.4)         # popup's X, from the "Lootbugs Looted:" label's top-left

_tpl = {}


_which = threading.local()          # .name: which variant this thread's latest find() matched best


def tpl(name, s):
    key = (name, round(s, 3))
    if key not in _tpl:
        f = os.path.join(TDIR, name + ".png")
        t = cv2.imread(f) if os.path.exists(f) else None
        if t is not None and abs(s / TPL_S - 1) > 0.01:
            t = cv2.resize(t, None, fx=s / TPL_S, fy=s / TPL_S, interpolation=cv2.INTER_AREA)
        _tpl[key] = t
    return _tpl[key]


def _variants(name):
    """'store_btn' plus any 'store_btn~home'-style variants: the same button as drawn on another
    screen (the game's pixels land a fraction of a pixel differently on different monitors)."""
    out = [name]
    if os.path.isdir(TDIR):
        out += sorted(f[:-4] for f in os.listdir(TDIR) if f.startswith(name + "~") and f.endswith(".png")
                      and not f.endswith("_mask.png"))
    return out


def find(img, L, name, area=None, px=None, coarse=None):
    """-> (score, (x, y) top-left in capture px) of the best match of template `name` (or any of
    its variants). `area` is in reference px; `px` instead gives the box in capture px. With `coarse`, the area is
    first searched in a copy shrunk to that scale, and only its best spots at full size (same scores, far quicker)."""
    x0, y0, x1, y1 = px if px else L.box(area) if area else (0, 0, img.shape[1], img.shape[0])
    x0, y0, x1, y1 = int(x0), int(y0), int(x1), int(y1)
    x0, y0 = max(0, x0), max(0, y0)
    reg = img[y0:y1, x0:x1]
    best = (0.0, None)
    _which.name = name
    small = cv2.resize(reg, None, fx=coarse / L.s, fy=coarse / L.s, interpolation=cv2.INTER_AREA) if coarse and reg.size else None
    for v in _variants(name):
        t = tpl(v, L.s)
        if t is None or reg.shape[0] < t.shape[0] or reg.shape[1] < t.shape[1]:
            continue
        m = tpl(v + "_mask", L.s)                 # optional: only the mask's white pixels count
        if coarse or L.s > FAST_S and reg.shape[0] * reg.shape[1] > 400000:
            sc, loc = _find_fast(reg, t, m, L.s, 3, 0.5, coarse / L.s, small) if coarse else _find_fast(reg, t, m, L.s)
            if sc > best[0]:
                best = (sc, (loc[0] + x0, loc[1] + y0))
                _which.name = v
            continue
        if m is not None:
            m = cv2.cvtColor(m, cv2.COLOR_BGR2GRAY)
            r = cv2.matchTemplate(reg, t, cv2.TM_CCOEFF_NORMED, mask=m)
            r = np.nan_to_num(r, nan=0.0, posinf=0.0, neginf=0.0)
        else:
            r = cv2.matchTemplate(reg, t, cv2.TM_CCOEFF_NORMED)
        _, mx, _, loc = cv2.minMaxLoc(r)
        if mx > best[0]:
            best = (float(mx), (loc[0] + x0, loc[1] + y0))
            _which.name = v
    return best



# Dec 22 (desktop at 4K): the game is drawn ~2x as big as on Augury, and a search over a big area
# costs ~4x the pixels times ~4x the template: the lootbug look alone took ~3.4 s, every 3 s, so the
# collector was blind to new stars most of the time while idle. Above this scale, big areas are
# first searched on a half-size copy, then each promising spot is re-checked at full size, so the
# score (and every threshold) is exactly what the full-size search gives. Augury and Parsec
# (scale ~1.4-1.5) never take this path.
FAST_S = 1.7


def _match(reg, t, m):
    if m is not None:
        m = cv2.cvtColor(m, cv2.COLOR_BGR2GRAY) if m.ndim == 3 else m
        r = cv2.matchTemplate(reg, t, cv2.TM_CCOEFF_NORMED, mask=m)
        return np.nan_to_num(r, nan=0.0, posinf=0.0, neginf=0.0)
    return cv2.matchTemplate(reg, t, cv2.TM_CCOEFF_NORMED)


def _find_fast(reg, t, m, s, peaks=4, floor=0.4, f=0.5, sreg=None):
    if sreg is None:
        sreg = cv2.resize(reg, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
    st = cv2.resize(t, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
    sm = cv2.resize(m, (st.shape[1], st.shape[0]), interpolation=cv2.INTER_NEAREST) if m is not None else None
    if sreg.shape[0] < st.shape[0] or sreg.shape[1] < st.shape[1]:
        return 0.0, None
    r = _match(sreg, st, sm)
    best = (0.0, None)
    pad = max(6, int(np.ceil(1 / f)) + 3)
    th, tw = t.shape[:2]
    for k in range(peaks):
        _, mx, _, (cx, cy) = cv2.minMaxLoc(r)
        if k and mx < floor:                 # the best spot is always re-checked, others if promising
            break
        r[max(0, cy - st.shape[0] // 2):cy + st.shape[0] // 2 + 1,
          max(0, cx - st.shape[1] // 2):cx + st.shape[1] // 2 + 1] = -1     # next peak elsewhere
        X, Y = int(cx / f), int(cy / f)
        x0, y0 = max(0, X - pad), max(0, Y - pad)
        x1, y1 = min(reg.shape[1], X + pad + tw), min(reg.shape[0], Y + pad + th)
        sub = reg[y0:y1, x0:x1]
        if sub.shape[0] < th or sub.shape[1] < tw:
            continue
        rr = _match(sub, t, m)
        _, mx2, _, loc = cv2.minMaxLoc(rr)
        if mx2 > best[0]:
            best = (float(mx2), (loc[0] + x0, loc[1] + y0))
    return best


def _centre(img, L, name, area, thresh, coarse=None):
    sc, loc = find(img, L, name, area, coarse=coarse)
    if sc < thresh:
        return None
    t = tpl(_which.name, L.s)      # centre of the variant that matched (they differ in size)
    return loc[0] + t.shape[1] // 2, loc[1] + t.shape[0] // 2


SHORTCUT_AREA = (900, 985, 1090, 1065)  # the three menu shortcut buttons, bottom middle
CONTRACT_UP_AREA = (1050, 290, 1125, 365)  # the Contracts menu's red up-arrow button (its number varies)


def contracts_button(img, L):
    """Centre of the Contracts button if it's in one of the three menu shortcut slots, else None."""
    return _centre(img, L, "contracts_btn", SHORTCUT_AREA, 0.85)


def contract_up(img, L):
    """Centre of the Contracts menu's up-arrow button (matched on its arrow only), else None.
    The mine's own up-floor arrow scores ~0.84 against it, hence the small area and high bar."""
    return _centre(img, L, "contract_up", CONTRACT_UP_AREA, 0.9)


def store_button(img, L):
    return _centre(img, L, "store_btn", STORE_AREA, 0.85)


def _green(bgr):
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    return (hsv[..., 0] >= 45) & (hsv[..., 0] <= 80) & (hsv[..., 1] > 120) & (hsv[..., 2] > 100)


def store_has_freebies(img, L):
    """The Store button fills up with green as freebies bank up (none right after claiming)."""
    x0, y0, x1, y1 = L.box(STORE_FILL)
    box = img[max(0, y0):y1, max(0, x0):x1]
    if box.size == 0:
        return False
    g = _green(box)
    return bool(g.size) and int((g.mean(axis=1) > 0.3).sum()) >= 2


STORE_PURPLE = (74, 24, 49)             # the Store panel's flat background (B, G, R): the same on every picture
STORE_STRIP = (1560, 200, 1680, 960)    # its empty right-hand edge


def store_open(img, L):
    """True while the Store is showing: its flat deep purple fills the empty strip right of the rows.
    (Until Dec 23 any purple counted, and a dimmed moment of the event's purple view passed for the
    Store: that was the "Store closed while I was looking" puzzle.)"""
    x0, y0, x1, y1 = L.box(STORE_STRIP)
    box = img[max(0, y0):y1, max(0, x0):x1]
    if box.size == 0:
        return False
    return float((np.abs(box.astype(np.int16) - STORE_PURPLE).max(axis=2) <= 6).mean()) > 0.8


def freebie(img, L):
    """-> (tap point, claimable) for the Freebie Pack's Claim button, or None if that row isn't
    fully in view. Claimable = the button is green (there are freebies to claim)."""
    # Other rows' labels ("Skill Surge Bundle!"...) look alike and score up to ~0.88, and their
    # buttons buy things: so the label must match closely AND the Claim button itself (green when
    # there's something to claim, dark when not) must be recognised where it belongs.
    sc, loc = find(img, L, "freebie_label", STORE_PANEL)
    if sc < 0.93:
        return None
    bx = loc[0] + int(round(CLAIM_OFFSET[0] * L.s))
    by = loc[1] + int(round(CLAIM_OFFSET[1] * L.s))
    bw, bh = int(round(CLAIM_SIZE[0] * L.s)), int(round(CLAIM_SIZE[1] * L.s))
    _, py0, _, py1 = L.box(STORE_PANEL)
    if by < py0 or by + bh > py1 - 10 * L.s:            # partly hidden behind the top or bottom bar
        return None
    m = int(10 * L.s)
    area = img[max(0, by - m):by + bh + m, max(0, bx - m):bx + bw + m]

    def looks_like(name):
        t = tpl(name, L.s)
        return (t is not None and area.shape[0] >= t.shape[0] and area.shape[1] >= t.shape[1]
                and cv2.matchTemplate(area, t, cv2.TM_CCOEFF_NORMED).max() >= 0.8)
    green = float(_green(img[by + bh // 4:by + 3 * bh // 4, bx + bw // 8:bx + 7 * bw // 8]).mean())
    if green > 0.4 and looks_like("claim_btn"):
        return (bx + bw // 2, by + bh // 2), True
    if green < 0.1 and looks_like("claim_btn_off"):
        return (bx + bw // 2, by + bh // 2), False
    return None


BANKED_BOX = (283, 0, 412, 21)          # the "Banked: 10/18" counter, from the Freebie Pack label's top-left
                                        # (reference px; measured Dec 22 on 4K Store pictures)


def freebie_banked(img, L):
    """Grey picture of the Freebie Pack row's "Banked: N/M" counter (fixed size), or None."""
    sc, loc = find(img, L, "freebie_label", STORE_PANEL)
    if sc < 0.93:
        return None
    x0 = loc[0] + int(round(BANKED_BOX[0] * L.s)); y0 = loc[1] + int(round(BANKED_BOX[1] * L.s))
    x1 = loc[0] + int(round(BANKED_BOX[2] * L.s)); y1 = loc[1] + int(round(BANKED_BOX[3] * L.s))
    if x0 < 0 or y0 < 0 or x1 > img.shape[1] or y1 > img.shape[0]:
        return None
    return cv2.resize(cv2.cvtColor(img[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY), (258, 42),
                      interpolation=cv2.INTER_AREA).astype(np.int16)


def banked_changed(a, b):
    """True if the Banked counter's number changed between two freebie_banked pictures taken with the
    Store still (between Claim taps). The middle of `b` is slid a few px over `a` and the best fit
    taken (TM_SQDIFF_NORMED: 0 = identical). Dec 22, 4K Store pictures: the same counter 0.000, one
    digit changed ("10/18" -> "00/18", "11/18", "10/10", "18/18") 0.037-0.18. Either mistake is
    harmless: one more tap on a re-checked free Claim button, or stopping early until next time."""
    if a is None or b is None:
        return False
    m, x0 = 4, int(a.shape[1] * 0.55)                  # only the number ("10/18"), not the word "Banked:"
    fa, fb = a[:, x0 - m:].astype(np.float32), b[m:-m, x0:-m].astype(np.float32)
    return float(cv2.matchTemplate(fa, fb, cv2.TM_SQDIFF_NORMED).min()) > 0.015


def freebie_row_y(img, L):
    """Reference-layout y of the Freebie Pack label if it's anywhere on screen, else None.
    (Only used to scroll the row fully into view - scrolling never presses anything.)"""
    sc, loc = find(img, L, "freebie_label", (STORE_PANEL[0], 0, STORE_PANEL[2], 1100))
    return (loc[1] - L.y0) / L.s + 63 if sc >= 0.93 else None


BUG_COARSE = 0.4          # scale of the first, rough look for lootbugs (a bug is ~11 x 29 px there)


def lootbug(img, L):
    """Centre of a lootbug in the mine, or None. Only the bug's solid middle (shell, face and the
    present it carries) is matched: the wings are see-through and floors behind them change.
    Variants: lootbug~santa (the Christmas one with a sack) and lootbug~santatop (just its hat, face
    and body, masked to the bug's own pixels - still found when a notice covers its lower half), and
    lootbug~top (the ordinary bug's shell, eyes and the top of its present: "You found the ... Card!"
    popups stack up right under where bugs sit and hide their lower half, so overnight bugs piled up
    unseen - the full template scored ~0.6 there, this one 0.89-0.96; on ~11,600 saved frames it
    matched nothing the full template didn't, except one such half-hidden bug)."""
    return _centre(img, L, "lootbug", MINE_AREA, 0.85, BUG_COARSE)


def lootbug_still(img, L, at):
    """The lootbug found at `at` a moment ago, if it's still there (within ~30 px): looks only around that spot."""
    t = [tpl(v, L.s) for v in _variants("lootbug")]
    w, h = (30 + max(x.shape[i] for x in t if x is not None) for i in (1, 0))
    sc, loc = find(img, L, "lootbug", px=(at[0] - w, at[1] - h, at[0] + w, at[1] + h))
    if sc < 0.85:
        return None
    t = tpl(_which.name, L.s)
    p = loc[0] + t.shape[1] // 2, loc[1] + t.shape[0] // 2
    return p if abs(p[0] - at[0]) < 30 and abs(p[1] - at[1]) < 30 else None


def lootbug_popup_x(img, L):
    """The lootbug popup's close button, or None if that popup isn't showing. (The popup also
    has gem-spending Buy buttons: only this X is ever tapped.)"""
    sc, loc = find(img, L, "lootbug_popup")
    if sc < 0.8:
        return None
    x = loc[0] + int(round(POPUP_X_OFFSET[0] * L.s))
    y = loc[1] + int(round(POPUP_X_OFFSET[1] * L.s))
    t = tpl("popup_x", L.s)
    m = int(8 * L.s)
    area = img[max(0, y - m):y + t.shape[0] + m, max(0, x - m):x + t.shape[1] + m]
    if area.shape[0] < t.shape[0] or area.shape[1] < t.shape[1]:
        return None
    if cv2.matchTemplate(area, t, cv2.TM_CCOEFF_NORMED).max() < 0.85:
        return None
    return x + t.shape[1] // 2, y + t.shape[0] // 2


# The lootbug popup's offers that the helper buys with Buy All (asked Dec 21: they earn back more
# gems than they cost). Nothing else in the popup is ever bought. Cut Dec 21 from saved lootbug
# pictures at TPL_S: on all 597 offer rows from Dec 4-20 each offer text matched exactly its own
# rows (1.00 there, at most 0.68 on any other offer), and the "Buy All" heading and the gem button
# matched in every picture. Offsets are reference px from the popup's "Lootbugs Looted:" label.
BUG_BUY = {"bug_offer_gamespeed": "Game Speed 2x", "bug_offer_bombrecharge": "Bomb Recharge 10x"}
BUG_OFFER_AREA = (-30, 330, 160, 820)     # where the offers' first lines can be
BUG_BUY_ALL_AREA = (224, 297, 325, 348)   # the "Buy All" column heading
BUY_ALL_FROM_TEXT = (296.6, 17.7)         # an offer's Buy All button centre, from its text's top-left
BUY_BTN_FROM_CENTRE = (-26.5, -12.9)      # the gem button picture's top-left, from the button centre


def lootbug_offers_to_buy(img, L):
    """-> [(offer name, (x, y) centre of its Buy All button)] for the offers in the open lootbug
    popup that the helper buys. Each is only returned when the popup is showing, the offer's own
    text matches, the "Buy All" heading sits right above that button, and the button looks like a
    gem Buy button."""
    sc, loc = find(img, L, "lootbug_popup")
    if sc < 0.8:
        return []
    s = L.s
    def px(b, ox=loc[0], oy=loc[1]):
        return (max(0, ox + b[0] * s), max(0, oy + b[1] * s), ox + b[2] * s, oy + b[3] * s)
    hs, hl = find(img, L, "bug_buy_all", px=px(BUG_BUY_ALL_AREA))
    if hs < 0.9:
        return []
    head_x = hl[0] + tpl("bug_buy_all", s).shape[1] / 2
    out = []
    for key, name in BUG_BUY.items():
        ts, tl = find(img, L, key, px=px(BUG_OFFER_AREA))
        if ts < 0.9:
            continue
        bx = int(round(tl[0] + BUY_ALL_FROM_TEXT[0] * s))
        by = int(round(tl[1] + BUY_ALL_FROM_TEXT[1] * s))
        if abs(bx - head_x) > 8 * s:
            continue
        b0 = (bx + BUY_BTN_FROM_CENTRE[0] * s, by + BUY_BTN_FROM_CENTRE[1] * s)
        bs, _ = find(img, L, "bug_buy_btn", px=(b0[0] - 8 * s, b0[1] - 8 * s, b0[0] + 36 * s, b0[1] + 34 * s))
        if bs >= 0.85:
            out.append((name, (bx, by)))
    return out


# ---------------------------------------------------------------- stargazing (star farming)
# Cut Dec 15 from live captures at TPL_S. The Stargazing menu has no mauve top bar, so the canvas
# can't be found there: callers keep the Layout from before they opened the menu.
MENU_X_AREA = (1290, 985, 1380, 1060)      # the red X under an open menu (closes it: the main menu shows)
MAIN_MENU_AREA = (900, 100, 1700, 1060)    # the main menu's buttons (Stargazing among them)
STAR_TAB_AREA = (1060, 910, 1170, 1000)    # Stargazing's "Stars" page tab (bright, or dimmed when open)
STAR_CARDS_AREA = (980, 150, 1520, 960)    # where the star cards scroll
STAR_BADGE_AREA = (150, 380, 260, 650)     # mining screen, left edge: telescope + symbol box (moves with HUD settings)
ARROW_FROM_NAME = (-198.5, 49.7)           # card's red up-arrow centre, from its name label's centre (ref px)
STAR_LIST_AREA = (980, 250, 1520, 960)     # the scrolling part of the card list (below the telescope header)
# the cards are listed in zodiac order (stars not discovered yet are left out)
STAR_ORDER = ["Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo", "Libra", "Scorpio",
              "Sagittarius", "Capricorn", "Aquarius", "Pisces"]
LABEL_OK, LABEL_MARGIN = 0.85, 0.15        # a name label: this good, and this much better than any other name


def star_names():
    """Star cards the helper can recognise by name (templates/nav/star_name_<Name>.png)."""
    if not os.path.isdir(TDIR):
        return []
    return sorted(f[10:-4] for f in os.listdir(TDIR) if f.startswith("star_name_") and f.endswith(".png")
                  and "~" not in f and not f.endswith("_mask.png"))


def menu_x(img, L):
    return _centre(img, L, "menu_x", MENU_X_AREA, 0.9)


def stargazing_button(img, L):
    return _centre(img, L, "stargazing_btn", MAIN_MENU_AREA, 0.9)


def star_tab(img, L):
    return _centre(img, L, "star_tab", STAR_TAB_AREA, 0.85)


def star_label(img, L, name):
    """Centre of star `name`'s card label, or None. A label scrolled to a fraction of a pixel looks a
    little blurred (Dec 21: 0.92 instead of 1.00), so the bar is 0.85, and the other stars' labels
    must all score clearly lower at that spot (an unrelated label reached 0.75)."""
    sc, loc = find(img, L, "star_name_" + name, STAR_CARDS_AREA)
    if sc < LABEL_OK or loc is None:
        return None
    t = tpl("star_name_" + name, L.s)
    cx, cy = loc[0] + t.shape[1] / 2, loc[1] + t.shape[0] / 2
    for other in star_names():
        if other == name:
            continue
        o = tpl("star_name_" + other, L.s)
        g = int(6 * L.s)
        x0, y0 = int(cx - o.shape[1] / 2) - g, int(cy - o.shape[0] / 2) - g
        reg = img[max(0, y0):y0 + o.shape[0] + 2 * g, max(0, x0):x0 + o.shape[1] + 2 * g]
        if reg.shape[0] >= o.shape[0] and reg.shape[1] >= o.shape[1]:
            if float(cv2.matchTemplate(reg, o, cv2.TM_CCOEFF_NORMED).max()) > sc - LABEL_MARGIN:
                return None
    return int(cx), int(cy)


def star_list_empty(img, L):
    """The card list shows no card at all: scrolled past its end into empty sky (the game lets it).
    Measured Dec 21: blue card panels cover ~6% of an empty view and ~22% with cards showing."""
    x0, y0, x1, y1 = L.box(STAR_LIST_AREA)
    hsv = cv2.cvtColor(img[max(0, y0):y1, max(0, x0):x1], cv2.COLOR_BGR2HSV)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    return float(((h > 100) & (h < 130) & (s > 120) & (v > 60)).mean()) < 0.12


def star_list_direction(img, L, name):
    """Which way to scroll for star `name`: +1 = it's further down the list, -1 = further up,
    0 = the list is empty (scrolled past an end), None = cards show but none the helper knows."""
    if name in STAR_ORDER:                     # a known label first: even a sliver of a card tells
        seen = [STAR_ORDER.index(n) for n in star_names() if n in STAR_ORDER and n != name
                and star_label(img, L, n)]
        if seen:
            return 1 if max(seen) < STAR_ORDER.index(name) else -1
    return 0 if star_list_empty(img, L) else None


def star_card_arrow(img, L, name):
    """The red up-arrow on star `name`'s card, if that card's name label and its arrow are both
    recognised where they belong. -> (x, y) or None."""
    c = star_label(img, L, name)
    if not c:
        return None
    ax, ay = c[0] + ARROW_FROM_NAME[0] * L.s, c[1] + ARROW_FROM_NAME[1] * L.s
    g = 25 * L.s
    t = tpl("star_card_arrow", L.s)
    x0, y0 = int(ax - t.shape[1] / 2 - g), int(ay - t.shape[0] / 2 - g)
    reg = img[max(0, y0):int(ay + t.shape[0] / 2 + g), max(0, x0):int(ax + t.shape[1] / 2 + g)]
    if reg.shape[0] < t.shape[0] or reg.shape[1] < t.shape[1]:
        return None
    r = cv2.matchTemplate(reg, t, cv2.TM_CCOEFF_NORMED)
    _, sc, _, (lx, ly) = cv2.minMaxLoc(r)
    if sc < 0.9:
        return None
    return max(0, x0) + lx + t.shape[1] // 2, max(0, y0) + ly + t.shape[0] // 2


def star_cards_view(img, L):
    """A small grey copy of the star card list, to tell whether a scroll moved it."""
    x0, y0, x1, y1 = L.box(STAR_CARDS_AREA)
    g = cv2.cvtColor(img[max(0, y0):y1, max(0, x0):x1], cv2.COLOR_BGR2GRAY)
    return cv2.resize(g, (g.shape[1] // 4, g.shape[0] // 4), interpolation=cv2.INTER_AREA)


def same_view(a, b):
    """The card list looks the same in both (it didn't scroll: that end of the list is reached)."""
    if a is None or b is None or a.shape != b.shape:
        return False
    return float(np.mean(cv2.absdiff(a, b))) < 3.0


def star_badge(img, L):
    """The telescope badge (only shown on a floor where a star is spawning right now).
    -> (symbol crop next to the telescope, for telling which star) or None."""
    sc, loc = find(img, L, "star_badge", STAR_BADGE_AREA)
    if sc < 0.85 or loc is None:
        return None
    k = L.s / TPL_S
    x, y = loc[0] + int(37 * k), loc[1] + int(2 * k)
    return img[y:y + int(26 * k), x:x + int(26 * k)].copy()


def same_symbol(a, b):
    """Two badge symbol crops show the same star?"""
    if a is None or b is None:
        return False
    if a.shape != b.shape:
        b = cv2.resize(b, (a.shape[1], a.shape[0]))
    return float(cv2.matchTemplate(a, b, cv2.TM_CCOEFF_NORMED).max()) >= 0.8
