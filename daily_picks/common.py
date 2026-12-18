"""Shared helpers: read a bookmaker page, download FotMob data, match team names,
and turn team form into goal expectations and market probabilities."""
import difflib
import json
import re
import subprocess
import unicodedata

import numpy as np
from scipy.optimize import minimize
from scipy.stats import poisson

from leagues import ALIASES

UA = "Mozilla/5.0"
GOALS = np.arange(11)
TOTAL = np.add.outer(GOALS, GOALS)
HALF_SHARE = 0.45  # share of goals scored before half-time


# ---------------------------------------------------------------- bookmaker page
TIME_LINE = re.compile(r"^(\d\d:\d\d) ● (\d+) Markets$")
DATE_LINE = re.compile(r"^((Mon|Tue|Wed|Thu|Fri|Sat|Sun) \d\d \w{3}, \d{4}|\d{1,2} (January|February|March|April|May|June|July|August|September|October|November|December) \d{4})$")


def parse_page(text):
    """Find every game block: league, home, away, 'HH:MM ● N Markets', odds 1, X, 2."""
    lines = [x.strip() for x in text.splitlines()]
    day, games = "", []
    for i, line in enumerate(lines):
        if DATE_LINE.match(line) and not day:
            day = line
        m = TIME_LINE.match(line)
        if not m or i < 3 or i + 3 >= len(lines):
            continue
        try:
            odds = [float(lines[i + k]) for k in (1, 2, 3)]
        except ValueError:
            continue
        games.append(dict(day=day, league=lines[i - 3], home=lines[i - 2], away=lines[i - 1],
                          time=m[1], markets=int(m[2]), odds=odds))
    return games


# ---------------------------------------------------------------- FotMob
def fetch(url):
    r = subprocess.run(["curl", "-sL", "-m", "40", "-A", UA, url], capture_output=True, text=True)
    return r.stdout


def next_data(html):
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    return json.loads(m.group(1))["props"]["pageProps"] if m else None


def league_table(league_id):
    """Return {team: {all, home, away, form, xg}} with played, points, goals for/against."""
    pp = next_data(fetch(f"https://www.fotmob.com/leagues/{league_id}/table/x"))
    if not pp:
        return None
    tables = []

    def walk(o):
        if isinstance(o, dict):
            if isinstance(o.get("all"), list) and o["all"] and isinstance(o["all"][0], dict) and "pts" in o["all"][0]:
                tables.append(o)
                return
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    walk(pp.get("table") or pp)
    teams = {}
    for t in tables:  # leagues split into groups are merged
        for part in ("all", "home", "away", "form", "xg"):
            for r in t.get(part) or []:
                gf, ga = (r.get("scoresStr") or "0-0").split("-")[:2]
                teams.setdefault(r["name"], {})[part] = dict(
                    p=r.get("played"), pts=r.get("pts"), gf=int(gf), ga=int(ga), pos=r.get("idx"),
                    xg=r.get("xg"), xga=r.get("xgConceded"))
    return teams or None


def fixtures(league_id):
    pp = next_data(fetch(f"https://www.fotmob.com/leagues/{league_id}/fixtures/x"))
    return (pp or {}).get("fixtures", {}).get("allMatches", [])


def halftime_score(page_url):
    html = fetch("https://www.fotmob.com" + page_url.split("#")[0])
    m = re.search(r'"homeScore":(\d+),"awayScore":(\d+),"halfStrShort":"HT"', html)
    return (int(m[1]), int(m[2])) if m else None


# ---------------------------------------------------------------- names
def norm(s):
    s = s.replace("Utd", "United")
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\b(fc|afc|cf|sc|fk|ac|cd|ss|us|ud|sv|club|cs|csm|acs|csc|scm|sk|rks|wks|lkp|ks|mks|cdt|ca|gv"
               r"|1920|1599|1948|98|07|bern)\b", " ", s)
    return re.sub(r"[^a-z ]", "", s).strip()


def find_team(name, teams):
    n = norm(ALIASES.get(name, name))
    keys = {norm(t): t for t in teams}
    if n in keys:
        return keys[n]
    for k, t in keys.items():
        if n and (n in k or k in n) and min(len(n), len(k)) >= 4:
            return t
    m = difflib.get_close_matches(n, list(keys), n=1, cutoff=0.6)
    return keys[m[0]] if m else None


# ---------------------------------------------------------------- probabilities
def score_grid(lh, la):
    m = np.outer(poisson.pmf(GOALS, lh), poisson.pmf(GOALS, la))
    return np.array([np.tril(m, -1).sum(), np.trace(m), np.triu(m, 1).sum()]), m


def markets(lh, la):
    """All market chances from expected goals (home lh, away la)."""
    p, m = score_grid(lh, la)
    ht, _ = score_grid(lh * HALF_SHARE, la * HALF_SHARE)
    gg = m[1:, 1:].sum()
    o25 = m[TOTAL > 2.5].sum()
    return {"1": p[0], "X": p[1], "2": p[2], "1X": p[0] + p[1], "X2": p[1] + p[2],
            "DNB1": p[0] / (p[0] + p[2]), "DNB2": p[2] / (p[0] + p[2]),
            "O25": o25, "U25": 1 - o25, "GG": gg, "NG": 1 - gg,
            "HT1X": ht[0] + ht[1], "HTX2": ht[1] + ht[2], "HTX": ht[1]}


def market_goals(odds):
    """Remove the bookmaker margin from 1X2 odds and back out expected goals."""
    inv = 1 / np.asarray(odds)
    p = inv / inv.sum()
    f = lambda x: ((score_grid(np.exp(x[0]), np.exp(x[1]))[0] - p) ** 2).sum()
    r = minimize(f, [np.log(1.4), np.log(1.1)], method="Nelder-Mead", options={"xatol": 1e-6, "fatol": 1e-10})
    return np.exp(r.x)


def form_goals(table, home, away):
    """Expected goals from league form: attack x defence vs league average, venue-specific,
    blended with xG where FotMob has it, adjusted by the last 5 games."""
    t = table
    played = sum(x["home"]["p"] for x in t.values())
    avg_h = sum(x["home"]["gf"] for x in t.values()) / played
    avg_a = sum(x["away"]["gf"] for x in t.values()) / played
    avg_t = (avg_h + avg_a) / 2
    K = 4  # shrink small samples towards the league average

    def rate(goals, games, avg):
        return (goals + K * avg) / (games + K) / avg

    h, a = t[home], t[away]
    att_h = 0.5 * rate(h["home"]["gf"], h["home"]["p"], avg_h) + 0.5 * rate(h["all"]["gf"], h["all"]["p"], avg_t)
    def_h = 0.5 * rate(h["home"]["ga"], h["home"]["p"], avg_a) + 0.5 * rate(h["all"]["ga"], h["all"]["p"], avg_t)
    att_a = 0.5 * rate(a["away"]["gf"], a["away"]["p"], avg_a) + 0.5 * rate(a["all"]["gf"], a["all"]["p"], avg_t)
    def_a = 0.5 * rate(a["away"]["ga"], a["away"]["p"], avg_h) + 0.5 * rate(a["all"]["ga"], a["all"]["p"], avg_t)
    if (h.get("xg") or {}).get("xg") and (a.get("xg") or {}).get("xg"):
        xa = lambda r: (r["xg"] + K * avg_t) / (r["p"] + K) / avg_t
        xd = lambda r: (r["xga"] + K * avg_t) / (r["p"] + K) / avg_t
        att_h, def_h = 0.6 * att_h + 0.4 * xa(h["xg"]), 0.6 * def_h + 0.4 * xd(h["xg"])
        att_a, def_a = 0.6 * att_a + 0.4 * xa(a["xg"]), 0.6 * def_a + 0.4 * xd(a["xg"])

    def recent(x):
        f = x.get("form")
        if not f or not f["p"]:
            return 1, 1
        sgf, sga = x["all"]["gf"] / x["all"]["p"], x["all"]["ga"] / x["all"]["p"]
        fa = ((f["gf"] + 2 * sgf) / (f["p"] + 2)) / max(sgf, .3)
        fd = ((f["ga"] + 2 * sga) / (f["p"] + 2)) / max(sga, .3)
        return fa ** 0.3, fd ** 0.3

    fa_h, fd_h = recent(h)
    fa_a, fd_a = recent(a)
    return avg_h * att_h * def_a * fa_h * fd_a, avg_a * att_a * def_h * fa_a * fd_h


def last5_scoring(team):
    """Goals scored per game over the last 5, or None if FotMob has no form table."""
    f = team.get("form")
    return f["gf"] / f["p"] if f and f["p"] else None
