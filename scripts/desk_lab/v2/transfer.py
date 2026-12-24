"""Post-test transfer diagnostic on each of six additional assets in isolation."""

import json
import sys
from itertools import accumulate
from pathlib import Path

import spot
from evaluate_locked import SEGMENTS
from prepare import FIRST, UNTIL, digest, pq

from engine import window

SYMBOLS = ("ADA", "BNB", "DOGE", "TRX", "XLM", "XRP")


def single(feed, symbol, src):
    path = Path(src) / f"m{symbol}2026.parquet"
    bars = pq.ParquetFile(path).read().to_pandas()
    bars = bars[(bars.open_time >= FIRST) & (bars.open_time < UNTIL)]
    assert (bars.symbol == symbol + "USDT").all() and (bars.interval == "1h").all()
    assert (bars.close_time - bars.open_time == 3599999).all()
    assert bars.open_time.tolist() == list(range(FIRST, UNTIL, 3600000))
    assert (bars.high >= bars[["close", "open"]].max(axis=1)).all()
    assert (bars.low <= bars[["close", "open"]].min(axis=1)).all()
    assert (bars.low > 0).all() and (bars.volume >= 0).all()
    values = [bars[key].tolist() for key in ("open", "high", "low", "close", "volume")]
    series = spot.Series(*values, list(accumulate(values[3], initial=0.0)))
    data = spot.Feed(feed.dates, [feed.assets[0], series])
    a, b = window(data, *SEGMENTS["fresh"])
    result = {"file_sha256": digest(path)}
    for multiplier in (1, 2):
        book = spot.Book(spot.Plan(30, "momentum", 10, 6), multiplier)
        book.next_ok[0] = b + 1  # BTC is a market filter only
        for i in range(a, b):
            if data.dates[i].hour == 0:
                book.base, book.halted = book.nav, False
            if data.dates[i].hour % 4 == 0:
                book.enter(data, i)
            book.settle(data, i, i == b - 1)
        assert all(t[0] == 1 for t in book.closed)
        result[str(multiplier)] = {
            "trades": len(book.closed),
            "wins": sum(t[4] > 0 for t in book.closed),
            "dd": book.dd,
            "final": book.cash,
        }
    return result


if __name__ == "__main__":
    btc = spot.load(sys.argv[1])
    print(json.dumps({s: single(btc, s, sys.argv[2]) for s in SYMBOLS}, indent=2))
