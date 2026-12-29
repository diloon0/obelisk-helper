"""The names on the Stargazing cards at Augury's window size (Dec 29: known cards were reported as new).
python tests/test_star_names.py"""
import os, sys
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.argv = ["x", "--no-lock"]
sys.path.insert(0, HERE)
import numpy as np      # noqa: E402
import stargaze as g, tools_cards      # noqa: E402

rows = tools_cards.small()
assert set(rows) == set(g.TAB) == set(g.names()) and all(len(v) == 2 for v in g.names().values())
for n, v in rows.items():
    for i, cs in enumerate(v):                                 # (the odd rows weren't learned from)
        assert g.which(cs) == n, (n, i, g.which(cs))
        a = np.array(cs, np.int16)
        assert i % 2 == 0 or min(np.abs(a - k).mean() for k in g.names()[n]) / 255 < .09, (n, i)
# a star nobody has learned yet, with as many letters as others, is still unknown
real = dict(g.names())
for n in ("Gemini", "Virgo", "Libra", "Aries", "Super Star Spawn Rate"):
    g._names[0] = {k: v for k, v in real.items() if k != n}
    assert [g.which(cs) for cs in rows[n]] == [None] * len(rows[n]), n
g._names[0] = real
print("star names in a small window: all right,", sum(map(len, rows.values())), "pictures of", len(rows), "names")
