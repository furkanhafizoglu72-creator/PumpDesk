"""Long-only spot replay. The eight observable checks are not on-chain evidence."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import accumulate, product
from pathlib import Path

from pumpgrok.backtest.ohlcv_csv import read_binance_klines_csv

SYMBOLS = ("BTC", "ETH", "SOL")
INITIAL = 80.0
TICKET = 10.50
MAX_POSITIONS = 3
DAY_LIMIT = .05
MAX_WEIGHT = .40
MIN_ENTRY = 10.0
HORIZON = 14 * 24
COOLDOWN = 24
START = "2023-07-01"
SPLIT = "2025-01-01"
END = "2026-04-01"  # exclusive
MIN_TRADES = 30


@dataclass(frozen=True)
class Plan:
    days: int
    trigger: str
    stop: int
    target: int

    @property
    def name(self):
        return f"{self.days}d-{self.trigger}-{self.stop}-{self.target}"


PLANS = tuple(Plan(d, t, s, p) for d, t, (s, p) in product(
    (30, 90), ("dip", "breakout", "momentum"), ((6, 4), (10, 6), (10, 10))
))


@dataclass
class Series:
    op: list[float]
    hi: list[float]
    lo: list[float]
    cl: list[float]
    vol: list[float]
    sums: list[float]

    def avg(self, end, hours):
        if end < hours:
            raise ValueError("Insufficient prior bars")
        return (self.sums[end] - self.sums[end - hours]) / hours


@dataclass
class Feed:
    dates: list[datetime]
    assets: list[Series]

    def window(self, start, end):
        a = self.dates.index(datetime.fromisoformat(start).replace(tzinfo=UTC))
        b = a + (datetime.fromisoformat(end) - datetime.fromisoformat(start)).days * 24
        if a < 91 * 24 or b > len(self.dates) or b <= a:
            raise ValueError("Require 91 warmup days and complete evaluation window")
        return a, b


def load(directory):
    times = []
    assets = []
    for symbol in SYMBOLS:
        data = read_binance_klines_csv(Path(directory) / f"{symbol}hist.csv", interval_seconds=3600)
        stamps = [c.timestamp_ms for c in data.candles]
        if data.missing_intervals or (times and stamps != times):
            raise ValueError("Misaligned or missing hourly prices")
        times = stamps
        values = [[float(getattr(c, field)) for c in data.candles]
                  for field in ("open", "high", "low", "close", "volume")]
        assets.append(Series(*values, list(accumulate(values[3], initial=0.0))))
    return Feed([datetime.fromtimestamp(t / 1000, UTC) for t in times], assets)


def setup(asset, i, trigger):
    """Only bars strictly before the proposed execution at i are visible here."""
    c = asset.cl
    if trigger == "dip":
        return c[i-1] < asset.avg(i, 72) and c[i-1] > c[i-5]
    if trigger == "breakout":
        return c[i-1] > max(asset.hi[i-73:i-1])
    if trigger == "momentum":
        return c[i-1] > c[i-25]
    raise ValueError(trigger)


def filters(feed, i, s, plan):
    btc, coin = feed.assets[0], feed.assets[s]
    k = plan.days * 24
    return (
        btc.cl[i-1] > btc.avg(i, k),
        btc.avg(i, k) > btc.avg(i-24, k),
        coin.cl[i-1] > coin.avg(i, k),
        coin.avg(i, k) > coin.avg(i-24, k),
        min(coin.vol[i-24:i]) > 0,
        setup(coin, i, plan.trigger),
    )


@dataclass(frozen=True)
class Lot:
    start: int
    qty: float
    stop: float
    take: float
    price: float


def resolve(lot, asset, i, last):
    """Orders use the next open. If both barriers touch, charge the stop first."""
    if asset.op[i] <= lot.stop:
        return asset.op[i], "gap"
    if asset.op[i] >= lot.take:
        return lot.take, "target"
    if i - lot.start >= HORIZON:
        return asset.op[i], "timeout"
    if asset.lo[i] <= lot.stop:
        return lot.stop, "stop"
    if asset.hi[i] >= lot.take:
        return lot.take, "target"
    if last:
        return asset.cl[i], "end"
    return None


def budget(cash, nav, base, halted, n, fee):
    return (not halted and nav > base * (1 - DAY_LIMIT) and n < MAX_POSITIONS
            and cash >= TICKET and TICKET <= MAX_WEIGHT * nav
            and TICKET / (1 + fee) >= MIN_ENTRY)


class Book:
    def __init__(self, plan, multiplier):
        self.plan = plan
        self.fee = .001 * multiplier
        self.slip = .0005 * multiplier
        self.buy = (1 + self.fee) * (1 + self.slip)
        self.sell = (1 - self.fee) * (1 - self.slip)
        self.cash = self.peak = self.nav = self.base = INITIAL
        self.halted = False
        self.dd = 0.
        self.lots = {}
        self.next_ok = [0] * len(SYMBOLS)
        self.closed = []
        self.attempts = [0] * 9

    def enter(self, feed, i):
        nav = self.cash + sum(l.qty * feed.assets[s].op[i] for s, l in self.lots.items())
        self.halted |= nav <= self.base * (1 - DAY_LIMIT)
        for s, asset in enumerate(feed.assets):
            votes = (*filters(feed, i, s, self.plan), s not in self.lots and i >= self.next_ok[s],
                     budget(self.cash, nav, self.base, self.halted, len(self.lots), self.fee))
            self.attempts[next((k for k, yes in enumerate(votes) if not yes), 8)] += 1
            if all(votes):
                ref = asset.op[i]
                qty = TICKET / (ref * self.buy)
                self.lots[s] = Lot(i, qty, ref * (1 - self.plan.stop / 100),
                                   ref * (1 + self.plan.target / 100), ref * (1 + self.slip))
                self.cash -= TICKET

    def settle(self, feed, i, last):
        for s, lot in list(self.lots.items()):
            result = resolve(lot, feed.assets[s], i, last)
            if result is None:
                continue
            price, reason = result
            proceeds = lot.qty * price * self.sell
            self.cash += proceeds
            fee = self.fee * lot.qty * (lot.price + price * (1 - self.slip))
            self.closed.append([s, feed.dates[lot.start].isoformat(), feed.dates[i].isoformat(),
                                reason, proceeds - TICKET, lot.price, price * (1-self.slip), fee])
            self.next_ok[s] = i + COOLDOWN + 1
            del self.lots[s]
        self.nav = self.cash + sum(l.qty * feed.assets[s].cl[i] for s, l in self.lots.items())
        self.halted |= self.nav <= self.base * (1 - DAY_LIMIT)
        self.peak = max(self.peak, self.nav)
        self.dd = max(self.dd, 1 - self.nav / self.peak)

    def snapshot(self, feed, i):
        ranks = []
        for s, asset in enumerate(feed.assets):
            price = asset.cl[i]
            value = price * self.lots[s].qty if s in self.lots else 0
            ranks.append([s, round(100 * (price/asset.cl[i-720]-1), 3), price, round(value, 4)])
        ranks.sort(key=lambda row: -row[1])
        btc = feed.assets[0]
        above = btc.cl[i] > btc.avg(i+1, 24 * self.plan.days)
        return [str(feed.dates[i].date()), self.nav, self.cash, self.dd, ranks, int(above)]


def simulate(feed, bounds, plan, multiplier=1, daily=False):
    a, b = bounds
    book = Book(plan, multiplier)
    history = []
    for i in range(a, b):
        hour = feed.dates[i].hour
        if hour == 0:
            book.base, book.halted = book.nav, False
        if hour % 4 == 0:
            book.enter(feed, i)
        book.settle(feed, i, i == b - 1)
        if daily and hour == 23:
            history.append(book.snapshot(feed, i))
    assert not book.lots and abs(book.cash - INITIAL - sum(t[4] for t in book.closed)) < 1e-8
    assert len(book.closed) == book.attempts[-1]
    ratios = [s.cl[b-1] * book.sell / (s.op[a] * book.buy) for s in feed.assets]
    wins = sum(t[4] > 0 for t in book.closed)
    stats = dict(name=plan.name, final=book.cash, trades=len(book.closed), wins=wins, dd=book.dd,
                 hold30=50+10*sum(ratios), btc=80*ratios[0], hold80=80*sum(ratios)/3,
                 fees=sum(t[7] for t in book.closed), attempts=book.attempts)
    return stats, history, book.closed


def evaluate(feed, bounds, plan, daily=False):
    stats, dates, trades = simulate(feed, bounds, plan, daily=daily)
    stress, _, _ = simulate(feed, bounds, plan, multiplier=2)
    stats["stress"] = stress["final"]
    stats["stress_wins"] = stress["wins"]
    stats["stress_trades"] = stress["trades"]
    return stats, dates, trades


def rank(stats):
    """Rank only during development. Penalize drawdown and costly churn."""
    enough = stats["trades"] >= MIN_TRADES
    green = stats["wins"] * 2 > stats["trades"]
    profitable = min(stats["stress"], stats["final"]) > INITIAL
    limited = stats["dd"] <= .10
    gain = (stats["stress"] - INITIAL) / max(.05, stats["dd"])
    return enough, green and profitable and limited, green and profitable, green, gain
