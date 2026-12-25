"""Run the frozen spot check once. Never reuse the fresh period for selection."""

import json
import sys
from hashlib import sha256
from pathlib import Path

import spot
from select_rule import HERE, hashes, rank

from engine import GRID, evaluate, window

LOCK = "461500a6657adc4b045a821650a98da9215bbd42339f578af1be6127171eb677"
SEGMENTS = {
    "dev": ("2023-07-01", "2025-01-01"),
    "check": ("2025-01-01", "2026-04-01"),
    "all": ("2023-07-01", "2026-04-01"),
    "fresh": ("2026-07-01", "2026-12-24"),
}


def choice():
    lock = (HERE / "lock.json").read_bytes()
    config = json.loads(lock)
    if sha256(lock).hexdigest() != LOCK or hashes() != config["hashes"]:
        raise ValueError("Frozen settings changed")
    best = max(config["trials"], key=rank)["name"]
    if best != config["choice"]:
        raise ValueError("Invalid selection")
    return next(x for x in GRID if x.name == best)


def report(data, period, rule):
    bounds = window(data, *period)
    result = evaluate(data, bounds, rule, daily=True)
    base = spot.evaluate(data, bounds, spot.Plan(30, "momentum", 10, 6))[0]
    stats = result["stats"]
    stats["prior"] = base
    stats["checks"] = {
        "sample": stats["trades"] >= 30,
        "majority": 2 * stats["wins"] > stats["trades"],
        "net": stats["final"] > 80,
        "stress": stats["stress"] > 80,
        "risk": stats["dd"] <= 0.10,
        "passive": stats["final"] > stats["hold30"],
        "previous": stats["final"] > base["final"],
        "exits": max(stats["min_violations"], stats["double"]["min_violations"]) == 0,
    }
    return result


def main(old, fresh, dest):
    rule = choice()
    files = [Path(fresh) / f"{sym}hist.csv" for sym in spot.SYMBOLS]
    expected = [
        "59835481c12ebfd9bea61787decf13d24c0818ca8cae1f921231fd8bc013bfab",
        "f2e16ede2fbb7a5964dda75faefd40d1c683bedbce1a58b1360e5343d0eff3b5",
        "1ddcd9ff2c9f7b5cba085097cc6b99ea26d205e207ad7fb82d6ac69a3b18b3a6",
    ]
    if [sha256(p.read_bytes()).hexdigest() for p in files] != expected:
        raise ValueError("New data differ from the declared files")
    archive = spot.load(old)
    runs = {k: report(archive, v, rule) for k, v in SEGMENTS.items() if k != "fresh"}
    runs["fresh"] = report(spot.load(fresh), SEGMENTS["fresh"], rule)
    with Path(dest).open("x") as out:
        json.dump(runs, out, allow_nan=False, separators=(",", ":"))
    for k, r in runs.items():
        s = r["stats"]
        print(
            k,
            {
                a: round(s[a], 4)
                for a in (
                    "trades",
                    "wins",
                    "final",
                    "stress",
                    "dd",
                    "hold30",
                    "btc",
                    "hold80",
                    "fees",
                    "slippage",
                )
            },
            "prior",
            s["prior"]["final"],
        )
        print(s["checks"], s["by_asset"])


if __name__ == "__main__":
    main(*sys.argv[1:])
