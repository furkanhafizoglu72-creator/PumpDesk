# PumpDesk offline desk lab

One closed spot position makes one tile. The sign of net PnL after both fills
determines its color. Zero is neutral. The 8-vote token evidence demo is
separate and has no effect on those results. No order API is present.

## Reproduce the research run

Use Python 3.12 and the branch's validated OHLCV loader. Put unmodified headerless
Binance Spot BTCUSDT, ETHUSDT and SOLUSDT 1h rows in BTChist.csv, ETHhist.csv
and SOLhist.csv, in that order by time within each symbol. Original inputs start
2023-03-24 14:00 UTC (after the archive gap) and end 2026-03-31 23:00 UTC.
The hashes in results.json identify the exact inputs. Do not fill gaps.
Run from the repository root, with DATA set to the directory containing those files.
The shell examples below assume a new output path.

```sh
export PYTHONPATH=src
python -m unittest discover -s scripts/desk_lab
python scripts/desk_lab/develop.py "$DATA" /tmp/trials-check.json
cmp /tmp/trials-check.json scripts/desk_lab/trials.json
python scripts/desk_lab/replay.py "$DATA" scripts/desk_lab/trials.json /tmp/replay-check.json
python scripts/desk_lab/audit.py "$DATA" /tmp/replay-check.json
python scripts/desk_lab/examples.py
```

Development used trimmed input ending on December 31, 2024. The development
window starts July 1, 2023. The earlier rows supply indicators. The grid has
two rolling hourly average lengths in days, three price triggers and three
stop/target pairs. The rank function favors at least 30 trades, over half
profitable, positive base and stress returns, and drawdown at most 10%.
For ties it uses stress gain divided by drawdown floored at 5%.
All 18 development results are recorded. Only the frozen winner was evaluated
on January 2025 through March 2026. These markets and dates had already been
used in other strategy research. This is a retrospective check, with no fresh
locked test or walk-forward refit. No changes followed inspection of this check.

The 30-day momentum rule checks BTC and asset price above their rising means,
nonzero hourly volume and a positive trailing 24h return every four hours.
Only closed candles set the signals. Entry is at the next open. Each spot
ticket is 10.50 USDT including fees, with at most one per symbol and three in
total. Entry minimum is 10 USDT. Open positions take priority over new entries.
A 5% daily equity drop blocks new positions for that UTC day. A 24h cooldown
starts at the end of the exit bar. Barrier prices are 6% above and 10% below
the reference opening price. Open gaps through the stop fill at the worse open.
Ambiguous intrabar hits favor the stop. Time exit is at the open after 14 days.
A final liquidation is charged at the last close. Timestamps identify bars,
not exact intrabar fill times. Fees are 10 bp and slippage 5 bp each way,
doubled together for stress. Tick and lot precision, exit minimum, order book,
market impact, partial fills and outages are not simulated.

## Evidence and decision

With 80 USDT, control won 46 of 79 but finished at 76.43, versus 73.96 under
stress, 67.95 with 30 invested equally and 50 cash, 58.20 in BTC and 47.86
in equal buy-and-hold. Max hourly close drawdown reached 13.76%.
The full uninterrupted path won 149 of 230 but trailed restricted buy-and-hold.
It includes the development dates. Period restarts flatten inventory and reset
cash and cooldowns, so statistics do not simply add. No live promotion.
Asset and calendar breakdowns with fewer than 30 trades are insufficient evidence.

In results.json, by_asset and by_exit_quarter rows are [closed, wins, net USDT].
Quarters attribute full PnL to the exit date. Exposed bars include both fill bars.
Annualization uses 365 days. Attempts count the first failed check in filter
order followed by position/cooldown, spending limits and admissions. The log
rows in replay output are [symbol index, entry bar, exit bar, reason, net,
entry fill, exit fill, total fees]. Symbol indices follow BTC, ETH, SOL.

## Token veto demo

Veto inputs are trusted, timestamped records for one token. Source checks,
wallet tracing, authenticity, threat identification and narrative analysis
must be supplied upstream. No such feeds are connected. All scenarios in
examples.py are fictitious. PASS means skip. REVIEW requires eight checks
and does not authorize execution. This is rule evaluation, not eight AI workers.

The model combines the two supplied examples. The earlier 10% price stop wins
over 18%. A 20 USDT paper ticket uses three planned targets supplied by the
caller, only if order size permits. The 15-second replay tests declines in
liquidity since entry, price over five minutes, the stop, a time limit and a
trailing rule after a 60% advance. Missing ticks mean UNKNOWN, never a fictitious
sale. Partial exits are units of one position. No real-time monitoring runs.
