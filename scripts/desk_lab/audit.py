"""Independently reconcile reported fills, costs and daily marks. No strategy search."""

import json
import sys
from collections import defaultdict
from datetime import datetime
from hashlib import sha256
from pathlib import Path

from spot import INITIAL, SYMBOLS, TICKET


def verify_run(run):
    s, days, log = run["stats"], run["days"], run["log"]
    quarters = defaultdict(list)
    exposed = set()
    last = {}
    for sym, a, b, _reason, net, entry, exit_fill, fee in log:
        opened, closed = (int(datetime.fromisoformat(x).timestamp() / 3600) for x in (a, b))
        assert opened <= closed and opened - last.get(sym, 0) >= 25
        last[sym] = closed
        exposed.update(range(opened, closed + 1))
        q = TICKET / entry / 1.001
        assert abs(q * (exit_fill - entry) - fee - net) < 1e-8
        assert abs(q * (entry + exit_fill) * 0.001 - fee) < 1e-8
        quarters[b[:4] + "Q" + str(1 + (int(b[5:7]) - 1) // 3)].append(net)
    assert len(log) == s["trades"] and sum(t[4] > 0 for t in log) == s["wins"]
    assert abs(INITIAL + sum(t[4] for t in log) - s["final"]) < 1e-8
    assert abs(sum(t[7] for t in log) - s["fees"]) < 1e-8
    for dt, nav, cash, _, ranks, _ in days:
        assert abs(nav - cash - sum(r[3] for r in ranks)) < 0.0002
        closed = sum(t[4] for t in log if t[2][:10] <= dt)
        assert abs(cash + TICKET * sum(r[3] > 0 for r in ranks) - INITIAL - closed) < 1e-8
    assert abs(days[-1][1] - s["final"]) < 1e-8
    assert abs(days[-1][3] - s["dd"]) < 1e-8
    signs = [t[4] for t in log]
    pos = sum(p for p in signs if p > 0)
    neg = -sum(p for p in signs if p < 0)
    slip = sum(TICKET / (t[5] * 1.001) * 0.0005 * (t[5] / 1.0005 + t[6] / 0.9995) for t in log)
    return dict(
        **s,
        slippage=slip,
        exposed_bar_fraction=len(exposed) / (24 * len(days)),
        annualized=(s["final"] / INITIAL) ** (365 / len(days)) - 1,
        expectancy=(pos - neg) / len(log),
        profit_factor=pos / neg,
        by_exit_quarter={k: [len(v), sum(x > 0 for x in v), sum(v)] for k, v in quarters.items()},
        by_asset={
            a: [
                sum(t[0] == i for t in log),
                sum(t[0] == i and t[4] > 0 for t in log),
                sum(t[4] for t in log if t[0] == i),
            ]
            for i, a in enumerate(SYMBOLS)
        },
    )


if __name__ == "__main__":
    directory = Path(sys.argv[1])
    runs = json.loads(Path(sys.argv[2]).read_text())
    digests = {s: sha256((directory / f"{s}hist.csv").read_bytes()).hexdigest() for s in SYMBOLS}
    print(
        json.dumps(
            {"inputs": digests, "runs": {k: verify_run(r) for k, r in runs.items()}}, indent=2
        )
    )
