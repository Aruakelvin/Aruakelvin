# Daily picks

Turns a pasted bookmaker day page into a list of picks. Each pick is based on team form from live FotMob league tables and checked against the bookmaker price.

## Use

```bash
pip install numpy scipy

# 1. Copy the whole day page from the bookmaker site into a text file, e.g. sunday.txt
# 2. Predict (downloads fresh FotMob tables, about 1 minute)
python3 predict.py sunday.txt --top 60 --tables sunday_tables.json

# 3. After the games, check how the picks did
python3 backtest.py picks_Sun_13_Dec_2026.csv
```

`predict.py` writes two files next to the page file:
- `picks_<date>.md`: the readable table.
- `picks_<date>.csv`: the input for `backtest.py`.

Passing `--tables` saves the downloaded tables. That lets you re-run the same day later without data from after kick-off leaking in.

## How a pick is made

1. **Form model.** Each team's attack and defence are rated against the league average:
   - home and away record (for the home and the away side respectively), plus the season overall;
   - xG, where FotMob has it;
   - the last 5 games.

   This gives each side's expected goals. A Poisson model turns those into chances for every market.
2. **Market check.** The bookmaker margin is removed from the 1X2 odds, giving the market's view. A pick needs the average of form and market to clear the threshold, and form may sit at most 8 points below the market.
3. **One pick per match**, in this order of preference:

| Market | Threshold | Extra rule |
|---|---|---|
| Win | 60% | Below 70% it is given as **Draw No Bet** |
| Over 2.5 | 60% | |
| Under 2.5 | 66% | Neither team may average more than 1.5 goals a game over its last 5 |
| Both teams to score (GG) | 60% | |
| Both teams NOT to score (NG) | 66% | Same last-5 rule as Under 2.5 |
| Double Chance | 74% | |
| Half-time Double Chance | 78% | |

4. **Skipped games:**
   - Women's, youth, playoff, cup and friendly games.
   - Games with fewer than 50 markets.
   - Games where the bookmaker margin is over 8.5%.
   - Leagues not listed in `leagues.py`.

To add a league, put its bookmaker name and FotMob ID in `leagues.py`. If a team name differs between the bookmaker and FotMob, add it to `ALIASES` in the same file.

## Track record

Tested on 12–13 December 2026, using the FotMob tables saved before those games:

| Market | Won |
|---|---|
| All picks | 88 of 115 (77%), plus 2 Draw No Bet refunds |
| Half-time Double Chance | 11 of 11 |
| Double Chance | 49 of 63 |
| Wins / Draw No Bet | 20 of 25 |
| Over 2.5 | 5 of 8 |
| Under 2.5 | 2 of 6, the weakest market |

Two days is a small sample. Keep running `backtest.py` each weekend before trusting any single market.

No pick is guaranteed. Bet only what you can afford to lose.
