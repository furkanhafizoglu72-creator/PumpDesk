"""Reconcile the frozen pair, including entry/exit arithmetic and dates."""

import json
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import spot
from evaluate_locked import SEGMENTS

from engine import window


def hour(iso):
    return int(datetime.fromisoformat(iso).timestamp() / 3600)


def verify(result):
    s, days, trades = result["stats"], result["days"], result["log"]
    net = sum(t[4] for t in trades)
    assert abs(s["final"] - 80 - net) < 1e-8
    assert sum(t[4] > 0 for t in trades) == s["wins"] and len(trades) == s["trades"]
    assert abs(s["fees"] - sum(t[7] for t in trades)) < 1e-8
    assert abs(days[-1][3] - s["dd"]) < 1e-8
    assert abs(days[-1][1] - s["final"]) < 1e-8
    by_month = defaultdict(float)
    busy, small, slippage = set(), [], 0.0
    for t in trades:
        sym, a, b, _, p, entry, ex, fee = t[:8]
        qty = t[8] if len(t) > 8 else spot.TICKET / (entry * 1.001)
        assert hour(b) >= hour(a) and hour(a) % 4 == 0
        assert abs((ex - entry) * qty - fee - p) < 1e-8
        assert abs(0.001 * (ex + entry) * qty - fee) < 1e-8
        busy.update(range(hour(a), hour(b) + 1))
        slippage += qty * 0.0005 * (entry / 1.0005 + ex / 0.9995)
        if qty * ex < 10:
            small.append([spot.SYMBOLS[sym], b, qty * ex])
        by_month[b[:7]] += p
    for _dt, nav, cash, _, ranks, _ in days:
        assert len(ranks) == 3 and cash >= 0
        # Prior snapshot rounds each holding to 4 decimals.
        tol = 3 * 0.00005 + 1e-9 if s["name"] == "30d-momentum-10-6" else 1e-8
        assert abs(cash + sum(r[3] for r in ranks) - nav) < tol
    losses = -sum(t[4] for t in trades if t[4] < 0)
    return {
        "slippage_paid": slippage,
        "exposed_bars": len(busy) / (len(days) * 24),
        "annualized": (s["final"] / 80) ** (365 / len(days)) - 1,
        "by_exit_month": dict(by_month),
        "exits_under_10": small,
        "win_loss_ratio": (net + losses) / losses if losses else None,
        "mean": net / len(trades) if trades else None,
    }


def check_entries(feed, log):
    """Recompute rolling averages directly from the original closes, without prefix sums."""
    for t in log:
        i = feed.dates.index(datetime.fromisoformat(t[1]))
        coin = feed.assets[t[0]]
        for s in (feed.assets[0], coin):
            ma = sum(s.cl[i - 720 : i]) / 720
            assert s.cl[i - 1] > ma > sum(s.cl[i - 744 : i - 24]) / 720
        assert coin.cl[i - 1] > coin.cl[i - 25] and min(coin.vol[i - 24 : i]) > 0
        assert abs(coin.op[i] * 1.0005 - t[5]) < 1e-8


def main(fresh, replay, out):
    runs = json.loads(Path(replay).read_text())
    feed = spot.load(fresh)
    bounds = window(feed, *SEGMENTS["fresh"])
    stats, days, log = spot.evaluate(feed, bounds, spot.Plan(30, "momentum", 10, 6), daily=True)
    assert stats == runs["fresh"]["stats"]["prior"]
    check_entries(feed, log)
    prior = {"stats": stats, "days": days, "log": log}
    stressed = spot.simulate(feed, bounds, spot.Plan(30, "momentum", 10, 6), multiplier=2)[0]
    assert stressed["final"] == stats["stress"]
    report = {k: dict(**v["stats"], audit=verify(v)) for k, v in runs.items()}
    report["fresh"]["prior_audit"] = verify(prior)
    report["fresh"]["prior_double_drawdown"] = stressed["dd"]
    report["fresh"]["prior_by_asset"] = {
        n: [
            sum(t[0] == i for t in log),
            sum(t[0] == i and t[4] > 0 for t in log),
            sum(t[4] for t in log if t[0] == i),
        ]
        for i, n in enumerate(spot.SYMBOLS)
    }
    with Path(out).open("x") as f:
        json.dump(report, f, indent=2, allow_nan=False)
    print(report["fresh"]["prior_audit"], report["fresh"]["prior_by_asset"])


if __name__ == "__main__":
    main(*sys.argv[1:])
