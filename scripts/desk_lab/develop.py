"""Run first, on history strictly before the split. No validation results here."""

import json
import sys
from pathlib import Path

from spot import PLANS, SPLIT, START, evaluate, load, rank


def train(directory, out):
    data = load(directory)
    bounds = data.window(START, SPLIT)
    trials = [evaluate(data, bounds, p)[0] for p in PLANS]
    choice = max(trials, key=rank)["name"]
    with Path(out).open("x") as f:
        json.dump(
            {"from_date": START, "until": SPLIT, "choice": choice, "trials": trials}, f, indent=2
        )
    return choice


if __name__ == "__main__":
    print(train(*sys.argv[1:]))
