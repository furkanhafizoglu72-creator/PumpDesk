"""Offline only. Pass BTC ETH SOL hourly Binance CSV paths, in order, UTC.
Use continuous data starting by 2023-04-01 and ending 2026-03-31 23:00 UTC.
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pumpgrok.backtest.ohlcv_csv import read_binance_klines_csv


def load(paths):
    if len(paths) != 3:
        raise ValueError("Expected BTC ETH SOL")
    series = [read_binance_klines_csv(p, interval_seconds=3600) for p in paths]
    times = [c.timestamp_ms for c in series[0].candles]
    for ds in series:
        if ds.missing_intervals or times != [c.timestamp_ms for c in ds.candles]:
            raise ValueError("Gaps or misaligned bars")
    if times[0] % 3600000:
        raise ValueError("Unaligned UTC hours")
    dates = [datetime.fromtimestamp(t / 1000, timezone.utc) for t in times]
    def field(name):
        return [[float(getattr(c, name)) for c in ds.candles] for ds in series]
    return dates, field("open"), field("low"), field("close")


def simulate(data, start, end, multiplier, trailing=.03):
    dates, opens, lows, closes = data
    if start < 90 * 24 + 1 or end > len(dates) or start >= end:
        raise ValueError("Invalid window or insufficient warmup")
    fee, slip = .001 * multiplier, .0005 * multiplier
    buy, sell = (1 + fee) * (1 + slip), (1 - fee) * (1 - slip)
    cash = peak = prior = day_base = 80.
    dd = 0.
    positions = {}
    trades = []
    blocked = False
    def exit_trade(s, price, reason):
        nonlocal cash
        qty, stop, cost, entered = positions.pop(s)
        proceeds = qty * price * sell
        cash += proceeds
        trades.append([s, entered, i, reason, proceeds - cost])

    for i in range(start, end):
        dt = dates[i]
        if dt.hour == 0:
            day_base, blocked = prior, False
        # Flatten oversized holdings on the next open after a close above 40%.
        trimmed = set()
        for s, pos in list(positions.items()):
            if pos[0] * closes[s][i-1] > .40 * prior:
                exit_trade(s, opens[s][i], "weight")
                trimmed.add(s)
        # Weekly ranking uses only completed hourly closes sampled every day.
        if dt.weekday() == 0 and dt.hour == 0:
            def trend(s):
                return closes[s][i-1] > sum(closes[s][i-2137:i:24]) / 90
            def momentum(s):
                return closes[s][i-1] / closes[s][i-721] - 1
            candidates = [s for s in range(3) if trend(s) and momentum(s) > 0]
            picks = sorted(candidates, key=momentum, reverse=True)[:2] if trend(0) else []
            for s in list(positions):
                if s not in picks:
                    exit_trade(s, opens[s][i], "weekly")
            equity = cash + sum(p[0]*opens[s][i] for s,p in positions.items())
            for s in picks:
                cost = min(cash, equity * .1875)
                if s not in trimmed and s not in positions and cost / (1 + fee) >= 10 and equity > .95 * day_base and not blocked:
                    price = opens[s][i]
                    positions[s] = (cost / (price * buy), price * .97, cost, i)
                    cash -= cost
        for s, (qty, stop, cost, entered) in list(positions.items()):
            if lows[s][i] <= stop:
                exit_trade(s, min(stop, opens[s][i]), "stop")
            elif i == end - 1:
                exit_trade(s, closes[s][i], "end")
            else:
                positions[s] = (qty, max(stop, closes[s][i]*(1-trailing)) if trailing else stop, cost, entered)
        prior = cash + sum(p[0]*closes[s][i] for s,p in positions.items())
        blocked |= prior <= .95 * day_base
        peak = max(peak, prior)
        dd = max(dd, 1 - prior/peak)
    assert abs(cash - 80 - sum(t[-1] for t in trades)) < 1e-8
    ratios = [closes[s][end-1]*sell/(opens[s][start]*buy) for s in range(3)]
    return dict(final=cash, drawdown=dd, trades=len(trades), wins=sum(t[-1]>0 for t in trades),
                hold30=50+10*sum(ratios), btc80=80*ratios[0], hold80=80*sum(ratios)/3)


if __name__ == "__main__":
    data = load(sys.argv[1:])
    dates = data[0]
    boundaries = [dates.index(datetime(y,m,1,tzinfo=timezone.utc))
                  for y in range(2023,2027) for m in (1,4,7,10)
                  if (2023,7) <= (y,m) <= (2026,1)]
    if dates[-1] != datetime(2026,3,31,23,tzinfo=timezone.utc):
        raise ValueError("Unexpected end")
    boundaries.append(len(dates))
    for trailing in (.03, None, .12):
        for a,b in [(boundaries[0],len(dates)), *zip(boundaries,boundaries[1:])]:
            base = simulate(data,a,b,1,trailing)
            stress = simulate(data,a,b,2,trailing)
            print(json.dumps(dict(trailing=trailing,start=str(dates[a]), end=str(dates[b-1]), **base, stress=stress["final"])))
