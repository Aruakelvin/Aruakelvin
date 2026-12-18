"""Daily picks from a pasted bookmaker page.

    python3 predict.py page.txt                 # download fresh FotMob tables, print the picks
    python3 predict.py page.txt --top 60        # at most 60 picks
    python3 predict.py page.txt --tables t.json # reuse saved tables (no download)

Writes picks_<date>.csv (for backtest.py) and picks_<date>.md next to the page file.
"""
import argparse
import csv
import json
import os
import re

from common import parse_page, league_table, find_team, form_goals, market_goals, markets, last5_scoring
from leagues import LEAGUES

# ------------------------------------------------------------------ rules
EXCLUDE_LEAGUE = re.compile(r"Women|W-League|U1\d|U2\d|Youth|Primavera|SRL|Playoff|Grand Final|Relegation|"
                            r"Promotion|Cup|Copa|Pokal|Friendly|Trophy", re.I)
MIN_MARKETS = 50
MAX_MARGIN = 0.085          # bookmaker margin above this makes the price check unreliable
AGREE = 0.08                # form may sit at most 8 points below the market
THRESHOLD = {"W": .60, "O": .60, "U": .66, "GG": .60, "NG": .66, "DC": .74, "HT": .78}
DNB_BELOW = .70             # wins rated under 70% are given as Draw No Bet
UNDER_MAX_LAST5 = 1.5       # no Under 2.5 / NG if either team scores more than this per game over its last 5
PRIORITY = ["W", "O", "U", "GG", "NG", "DC", "HT"]
SECTION = {"W": "Wins / Draw No Bet", "O": "Over 2.5", "U": "Under 2.5", "GG": "Both teams to score",
           "NG": "Both teams NOT to score", "DC": "Double Chance", "HT": "Half-time Double Chance"}


def options(g, f, m, info):
    h, a = g["home"], g["away"]
    out = []
    for side, name in (("1", h), ("2", a)):
        avg = (f[side] + m[side]) / 2
        if avg >= THRESHOLD["W"] and f[side] >= m[side] - AGREE:
            if avg >= DNB_BELOW:
                out.append(("W", f"{name} win", f[side], m[side]))
            else:
                out.append(("W", f"{name} Draw No Bet", f["DNB" + side], m["DNB" + side]))
    out.append(("O", "Over 2.5", f["O25"], m["O25"]))
    if all(x is not None and x <= UNDER_MAX_LAST5 for x in info["last5"]):
        out += [("U", "Under 2.5", f["U25"], m["U25"]), ("NG", "Both teams NOT to score (NG)", f["NG"], m["NG"])]
    out += [("GG", "Both teams to score (GG)", f["GG"], m["GG"]),
            ("DC", f"{h} or Draw", f["1X"], m["1X"]), ("DC", f"{a} or Draw", f["X2"], m["X2"]),
            ("HT", f"HT {h} or Draw", f["HT1X"], m["HT1X"]), ("HT", f"HT {a} or Draw", f["HTX2"], m["HTX2"])]
    return out


def choose(opts):
    best = None
    for cat, label, fp, mp in opts:
        avg = (fp + mp) / 2
        if avg < THRESHOLD[cat] or fp < mp - AGREE:
            continue
        key = (PRIORITY.index(cat), -avg)
        if best is None or key < best[0]:
            best = (key, cat, label, fp, mp, avg)
    return best


def team_line(name, t, venue):
    a, v, f = t["all"], t[venue], t.get("form")
    return (f"{name} #{a['pos']} {a['pts']}pts/{a['p']}, {venue} {v['pts']}/{v['p']}"
            + (f", last5 {f['pts']}/15" if f else ""))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("page")
    ap.add_argument("--top", type=int, default=60)
    ap.add_argument("--tables", help="JSON file of saved FotMob tables (league id -> teams)")
    args = ap.parse_args()

    games = parse_page(open(args.page, encoding="utf-8").read())
    print(f"{len(games)} games on the page")
    needed = sorted({LEAGUES[g["league"]] for g in games if g["league"] in LEAGUES})
    if args.tables and os.path.exists(args.tables):
        saved = json.load(open(args.tables))
        tables = {lid: (saved[lid]["teams"] if "teams" in saved.get(lid, {}) else saved.get(lid)) for lid in needed}
    else:
        tables = {}
        for lid in needed:
            tables[lid] = league_table(lid)
            print(f"  FotMob league {lid}: {len(tables[lid] or {})} teams")
        if args.tables:
            json.dump(tables, open(args.tables, "w"))

    picks, skipped = [], 0
    for g in games:
        lid = LEAGUES.get(g["league"])
        margin = sum(1 / o for o in g["odds"]) - 1
        if (not lid or not tables.get(lid) or EXCLUDE_LEAGUE.search(g["league"])
                or g["markets"] < MIN_MARKETS or margin > MAX_MARGIN):
            skipped += 1
            continue
        t = tables[lid]
        H, A = find_team(g["home"], t), find_team(g["away"], t)
        if not H or not A or H == A or "home" not in t[H] or "away" not in t[A]:
            skipped += 1
            continue
        f = markets(*form_goals(t, H, A))
        m = markets(*market_goals(g["odds"]))
        info = dict(last5=[last5_scoring(t[H]), last5_scoring(t[A])])
        best = choose(options(g, f, m, info))
        if best:
            _, cat, label, fp, mp, avg = best
            picks.append(dict(day=g["day"], time=g["time"], league=g["league"], league_id=lid,
                              home=g["home"], away=g["away"], fm_home=H, fm_away=A, cat=cat, pick=label,
                              form=round(fp, 3), market=round(mp, 3), chance=round(avg, 3),
                              why=team_line(H, t[H], "home") + " | " + team_line(A, t[A], "away")))

    # keep the strongest picks per section, in priority order, up to --top
    picks.sort(key=lambda p: -p["chance"])
    picks = picks[:args.top]
    picks.sort(key=lambda p: (PRIORITY.index(p["cat"]), -p["chance"]))

    day = picks[0]["day"] if picks else "unknown"
    stem = os.path.join(os.path.dirname(os.path.abspath(args.page)),
                        "picks_" + re.sub(r"\W+", "_", day).strip("_"))
    with open(stem + ".csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(picks[0].keys()) if picks else ["day"])
        w.writeheader()
        w.writerows(picks)

    md = [f"# Picks for {day}", "",
          f"{len(games)} games read, {len(picks)} picks, {skipped} games skipped "
          "(no FotMob data, excluded competition, under 50 markets, or margin over 8.5%).", ""]
    n = 0
    for cat in PRIORITY:
        rows = [p for p in picks if p["cat"] == cat]
        if not rows:
            continue
        md += [f"## {SECTION[cat]} ({len(rows)})", "",
               "| No. | Time | League | Match | Pick | Form | Market | Why |", "|---|---|---|---|---|---|---|---|"]
        for p in rows:
            n += 1
            md.append(f"| {n} | {p['time']} | {p['league']} | {p['home']} v {p['away']} | **{p['pick']}** | "
                      f"{p['form']:.0%} | {p['market']:.0%} | {p['why']} |")
        md.append("")
    losers = sum(1 - p["chance"] for p in picks)
    safe = sorted([p for p in picks if p["cat"] in ("DC", "HT")], key=lambda p: -p["chance"])[:3]
    prob = 1
    for p in safe:
        prob *= p["chance"]
    md += [f"Expected losers: about {losers:.0f} of {len(picks)}. No pick is guaranteed.", ""]
    if len(safe) == 3:
        md.append("Safest 3-leg slip: " + " + ".join(p["pick"] for p in safe) + f" (about {prob:.0%} to land).")
    open(stem + ".md", "w").write("\n".join(md) + "\n")
    print("\n".join(md))
    print(f"\nSaved {stem}.csv and {stem}.md")


if __name__ == "__main__":
    main()
