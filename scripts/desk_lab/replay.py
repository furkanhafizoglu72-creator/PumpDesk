"""Apply only the frozen winner. A rerun is an audit, not a new holdout."""

import json
import sys
from hashlib import sha256
from pathlib import Path

from spot import END, PLANS, SPLIT, START, evaluate, load, rank

FROZEN = "30d-momentum-10-6"
ENGINE = "bfef78cd75e16ef89e47c4c6c5db1877d90e4cc794cfe7d00b2a7086186adbae"
TRIALS = "319ae805f03820c5a2086a6cbd8726831ed6f534b342a886c83f3c30d0c67e79"


def verify(trial_path):
    content = Path(trial_path).read_bytes()
    if sha256(content).hexdigest() != TRIALS:
        raise ValueError("Trial list differs from frozen run")
    if sha256(Path(__file__).with_name("spot.py").read_bytes()).hexdigest() != ENGINE:
        raise ValueError("Spot rules have changed")
    report = json.loads(content)
    winner = max(report["trials"], key=rank)["name"]
    if winner != report["choice"] or winner != FROZEN:
        raise ValueError("Unexpected combination")
    return next(p for p in PLANS if p.name == winner)


def replay(directory, trial_path, output):
    plan = verify(trial_path)
    feed = load(directory)
    runs = {}
    for name, start, end in (("check", SPLIT, END), ("dev", START, SPLIT), ("all", START, END)):
        stats, days, trades = evaluate(feed, feed.window(start, end), plan, daily=True)
        print(name, stats)
        runs[name] = {"stats": stats, "days": days, "log": trades}
    with Path(output).open("x") as f:
        json.dump(runs, f, separators=(",", ":"), allow_nan=False)


if __name__ == "__main__":
    replay(*sys.argv[1:])
