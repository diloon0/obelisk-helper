"""Makes the fingerprints of the Stats page and its Export button in menus_fp.json. Developer tool.

    python tools_stats.py <folder with pictures>

home*.png: the plain mining screen; stats*.png: the Stats page scrolled to its end; page*.png: anywhere else on it;
asks*.png: at its end, with the Export button orange (it waits for a second tap);
offline*.png: the Offline Gains window, gained*.png: its second page, for offline.py; the rest: other
screens, which mustn't match. The page's own header and the row of buttons at its foot don't scroll. The miner
beside them isn't used (skins change it), nor the name.
"""
import glob, json, os, sys
import cv2
import tools_fingerprints as tf          # (sets --no-lock)
import event_collector as ec
import offline

FILE = os.path.join(tf.HERE, "menus_fp.json")
PAGE = [(1120, 165, 1420, 188), (921, 926, 1016, 959), (1038, 926, 1133, 959), (1154, 926, 1249, 959), (1271, 926, 1366, 959)]
HOME = (958.0, 856.3)                    # the Stats button of the Main menu: beside Cloud
EXPORT = (1064.0, 724.3)                 # "Export Stats To JSON", when the page is scrolled to its end


GAINS = [(285, 992, 731, 1030), (428, 536, 588, 562), (394, 626, 620, 644)]      # Confirm; "Offline Gains"; "Offline Gains Options"
GAINED = [(480, 992, 540, 1014), (441, 93, 573, 114), (394, 883, 740, 904), (283, 947, 740, 968)]     # Close; the title; the names of its tabs
CONFIRM = (507.5, 1011.0)                # Close is in the same place


def main(folder):
    P = {}
    for f in sorted(glob.glob(os.path.join(folder, "*.png"))):
        im = cv2.imread(f)
        n = os.path.basename(f)
        cv = ec._find_mauve(im)
        if n.startswith(("offline", "gained")):
            L = offline.layout(im)
            cv = L.x0, L.y0, L.s
        if cv:
            P.setdefault(next((k for k in ("home", "stats", "page", "asks", "offline", "gained") if n.startswith(k)), "other"), []).append((im, ec.Layout(cv)))
    print({k: len(v) for k, v in P.items()})
    rest = [i for i, _ in P["other"]]
    new = {"screens": {}, "buttons": {}}
    new["screens"]["stats"], near = tf.pick(P["stats"] + P["asks"] + P.get("page", []), PAGE, rest + [i for i, _ in P["home"]])
    print(f"stats: closest other screen matches {near:.0%}")
    for name, pics, (x, y), w, h, rivals in (("stats", P["home"], HOME, 21, 21, rest + [i for i, _ in P["stats"] + P.get("page", [])]),
                                             ("stats_export", P["stats"], EXPORT, 50, 20, rest + [i for i, _ in P["home"] + P["asks"] + P.get("page", [])]),
                                             ("stats_confirm", P["asks"], EXPORT, 50, 20, rest + [i for i, _ in P["home"] + P["stats"] + P.get("page", [])])):
        fp, near = tf.pick(pics, [(x - w, y - h, x + w, y + h)], rivals, 16)
        print(f"{name}: closest other picture matches {near:.0%}")
        new["buttons"][name] = {"tap": [x, y], "pts": fp}
    for group, name, zones in (("offline", "offline_confirm", GAINS), ("gained", "offline_close", GAINED)):
        if group in P:
            fp, near = tf.pick(P[group], zones, [i for k, v in P.items() if k != group for i, _ in v], 24)
            print(f"{name}: closest other picture matches {near:.0%}")
            new["buttons"][name] = {"tap": CONFIRM, "pts": fp}
    with open(FILE, encoding="utf-8") as f:
        d = json.load(f)
    for part in d:
        d[part].update(new[part])
    with open(FILE, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(d).replace(']], "', ']],\n"').replace(']]}, "', ']]},\n"') + "\n")


if __name__ == "__main__":
    main(tf.ARGS[0])
