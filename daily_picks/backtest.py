"""Check a picks CSV from predict.py against the real results on FotMob.

    python3 backtest.py picks_Sun_13_Dec_2026.csv [more.csv ...]

Draw No Bet picks count as void (stake back) on a draw and are left out of the hit rate.
"""
import csv
import sys
from collections import defaultdict

from common import fixtures, halftime_score, norm


def grade(p, hg, ag, ht):
    pick, cat = p["pick"], p["cat"]
    if cat == "HT":
        if not ht:
            return None
        hg, ag = ht
        return ag >= hg if pick == f"HT {p['away']} or Draw" else hg >= ag
    if cat == "W":
        home = pick.startswith(p["home"] + " ")
        if "Draw No Bet" in pick and hg == ag:
            return "void"
        return hg > ag if home else ag > hg
    if cat == "O":
        return hg + ag > 2
    if cat == "U":
        return hg + ag < 3
    if cat == "GG":
        return hg > 0 and ag > 0
    if cat == "NG":
        return hg == 0 or ag == 0
    if cat == "DC":
        return hg >= ag if pick == f"{p['home']} or Draw" else ag >= hg


def main():
    picks = [r for f in sys.argv[1:] for r in csv.DictReader(open(f))]
    cache = {}
    stats = defaultdict(lambda: [0, 0])
    lines = []
    for p in picks:
        lid = p["league_id"]
        if lid not in cache:
            cache[lid] = fixtures(lid)
        match = next((m for m in cache[lid]
                      if norm(m["home"]["name"]) == norm(p["fm_home"]) and norm(m["away"]["name"]) == norm(p["fm_away"])
                      and m["status"].get("finished")), None)
        if not match:
            lines.append(f"  ?  {p['home']} v {p['away']}: no finished result found")
            continue
        hg, ag = map(int, match["status"]["scoreStr"].split(" - "))
        ht = halftime_score(match["pageUrl"]) if p["cat"] == "HT" else None
        res = grade(p, hg, ag, ht)
        score = f"{hg}-{ag}" + (f" (HT {ht[0]}-{ht[1]})" if ht else "")
        if res is None or res == "void":
            lines.append(f"  -  {p['home']} v {p['away']} {score}: {p['pick']} -> {'void' if res else 'no HT score'}")
            continue
        for k in ("ALL", p["cat"]):
            stats[k][0] += res
            stats[k][1] += 1
        lines.append(f"  {'✅' if res else '❌'} {p['home']} v {p['away']} {score}: {p['pick']} ({float(p['chance']):.0%})")
    print("\n".join(lines))
    print()
    for k, (w, n) in sorted(stats.items(), key=lambda x: x[0] != "ALL"):
        print(f"{k:4} {w}/{n} = {w / n:.0%}")


if __name__ == "__main__":
    main()
