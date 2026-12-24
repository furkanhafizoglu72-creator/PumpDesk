"""Static eighteen-rule grid. No reads from the fresh evaluation files."""
import json
import sys
from hashlib import sha256
from pathlib import Path
from statistics import median

from engine import GRID, evaluate, window
from spot import load

HALVES = ["2023-07-01","2024-01-01","2024-07-01","2025-01-01"]
HERE = Path(__file__).parent


def hashes():
    files = [HERE/p for p in ("engine.py","PROTOCOL.md","select_rule.py","data_manifest.json")]
    files.append(HERE.parent/"spot.py")
    return {p.name:sha256(p.read_bytes()).hexdigest() for p in files}


def row(data, rule, periods):
    bounds = window(data, HALVES[0],HALVES[periods])
    stats = evaluate(data,bounds,rule)["stats"]
    parts = []
    for j in range(periods):
        s = evaluate(data,window(data,HALVES[j],HALVES[j+1]),rule)["stats"]
        parts.append({k:s[k] for k in ("trades","wins","final","dd","stress")})
    out = {k:stats[k] for k in ("name","trades","wins","final","dd","stress")}
    out["halves"] = parts
    return out


def rank(x):
    halves = x["halves"]
    stress = [t["stress"]-80 for t in halves]
    passed = (x["wins"]*2>x["trades"] and min(x["final"], x["stress"])>80
              and x["dd"]<=.10 and sum(t["final"]>80 for t in halves)>=2)
    return x["trades"]>=30, passed, median(stress), min(stress), x["stress"]


def run(data_dir, path):
    data = load(data_dir)
    early = [row(data,r,2) for r in GRID]
    early_best = max(early,key=rank)["name"]
    trials = [row(data,r,3) for r in GRID]
    best = max(trials,key=rank)["name"]
    step = next(t["halves"][-1] for t in trials if t["name"]==early_best)
    lock = dict(hashes=hashes(),early=early,early_best=early_best,early_check=step,
                trials=trials,choice=best)
    with Path(path).open("x") as out:
        json.dump(lock,out,indent=2,allow_nan=False)
    print(early_best,step,best)


if __name__ == "__main__":
    run(*sys.argv[1:])
