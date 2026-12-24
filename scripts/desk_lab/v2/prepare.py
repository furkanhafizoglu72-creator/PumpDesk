"""Convert a pinned third-party Binance spot snapshot. pandas and pyarrow only here."""

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

ROOT = Path(__file__).parent
FIRST = 1779984000000
UNTIL = 1798070400000


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_part(path, symbol, minutes):
    cfg = json.loads((ROOT / "data_manifest.json").read_text())
    name = path.name
    if digest(path) != cfg["sha256"][name]:
        raise ValueError(f"Unexpected input file: {name}")
    frame = pq.ParquetFile(path).read().to_pandas()
    frame = frame[(frame.open_time >= FIRST) & (frame.open_time < UNTIL)]
    delta = minutes * 60000
    if not np.array_equal(frame.open_time, np.arange(FIRST, UNTIL, delta)):
        raise ValueError("Missing, duplicate or misaligned timestamp")
    if not (frame.close_time == frame.open_time + delta - 1).all():
        raise ValueError("Partial bar")
    if not (frame.symbol == symbol + "USDT").all():
        raise ValueError("Symbol mismatch")
    if not (frame.interval == ("1h" if minutes == 60 else "30m")).all():
        raise ValueError("Interval mismatch")
    if frame.isna().any().any() or not (frame.volume > 0).all():
        raise ValueError("Missing or empty observations")
    return frame


def convert(src, dst):
    src, dst = Path(src), Path(dst)
    dst.mkdir(parents=True, exist_ok=True)
    for sym in ("BTC", "ETH", "SOL"):
        one = read_part(src / f"m{sym}2026.parquet", sym, 60)
        half = read_part(src / f"m{sym}202630m.parquet", sym, 30)
        pair = half.groupby(half.open_time // 3600000).agg(
            {
                "open": "first",
                "high": "max",
                "low": "min",
                "close": "last",
                "volume": "sum",
                "number_of_trades": "sum",
            }
        )
        for key in pair.columns:
            if not np.allclose(pair[key], one[key], rtol=1e-8, atol=1e-10):
                raise ValueError(f"30m cross-check failed: {sym} {key}")
        cols = [
            "open_time",
            "open",
            "high",
            "low",
            "close",
            "volume",
            "close_time",
            "quote_asset_volume",
            "number_of_trades",
            "taker_buy_base_asset_volume",
            "taker_buy_quote_asset_volume",
            "ignore",
        ]
        path = dst / f"{sym}hist.csv"
        one.assign(ignore=0)[cols].to_csv(path, index=False, header=False)
        print(sym, len(one), digest(path))


if __name__ == "__main__":
    convert(*sys.argv[1:])
