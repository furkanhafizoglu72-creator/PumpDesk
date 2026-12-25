"""P2 hourly simulation. No network or external trading capability."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import product
from math import floor

from spot import INITIAL, SYMBOLS

STEPS = (.00001, .0001, .001)
ENTRY_MIN = 10.
MAX_HOURS = 336
IDLE = 24


@dataclass(frozen=True)
class Rule:
    days: int
    signal: str
    exit: str

    @property
    def name(self):
        return f"{self.days}d-{self.signal}-{self.exit}"


GRID = [Rule(*args) for args in product(
    (10, 30), ("momentum", "breakout", "recapture"), ("balanced", "lock", "fixed")
)]


def window(data, start, until):
    a = data.dates.index(datetime.fromisoformat(start).replace(tzinfo=UTC))
    b = a + (datetime.fromisoformat(until) - datetime.fromisoformat(start)).days * 24
    if not 744 <= a < b <= len(data.dates):
        raise ValueError("Need at least 31 days before the evaluation window")
    return a, b


def up(s, i, k):
    return s.cl[i-1] > s.avg(i,k) > s.avg(i-24,k)


def trigger(s, i, rule):
    if rule.signal == "momentum":
        return s.cl[i-1] > s.cl[i-25]
    if rule.signal == "breakout":
        return s.cl[i-1] > max(s.hi[i-73:i-1])
    if rule.signal == "recapture":
        return s.cl[i-5] <= s.avg(i-4,24) and s.cl[i-1] > s.avg(i,24)
    raise ValueError(rule.signal)


def distance(s, i, rule):
    if rule.exit == "fixed":
        return .05
    daily = []
    for end in range(i-13*24, i+1, 24):
        previous = s.cl[end-25]
        upper = max(previous, max(s.hi[end-24:end]))
        lower = min(previous, min(s.lo[end-24:end]))
        daily.append(upper - lower)
    return min(.065, max(.025, sum(daily) / (14 * s.cl[i-1])))


def opportunities(data, i, rule):
    k = rule.days * 24
    if not up(data.assets[0], i, k):
        return []
    options = []
    for sym, s in enumerate(data.assets):
        if not up(s,i,k) or not trigger(s,i,rule):
            continue
        if min(s.vol[i-24:i]) <= 0:
            continue
        options.append((s.cl[i-1]/s.cl[i-25], sym, distance(s,i,rule)))
    return sorted(options, reverse=True)


@dataclass
class Position:
    sym: int
    start: int
    ref: float
    qty: float
    cost: float
    stop: float
    target: float
    unit: float
    locked: bool = False

    def tighten(self, closed):
        if closed >= self.ref + .8*self.unit:
            self.stop = max(self.stop, self.ref+.3*self.unit, closed-self.unit)
            self.locked = True


def sell_signal(lot, bar, i, end):
    """Use the stop if ordering of two intrabar touches is ambiguous."""
    opening = bar.op[i]
    if opening <= lot.stop:
        return opening, "gap"
    if opening >= lot.target:
        return lot.target, "target"
    if i - lot.start >= MAX_HOURS:
        return opening, "timeout"
    if bar.lo[i] <= lot.stop:
        return lot.stop, "trail" if lot.locked else "stop"
    if bar.hi[i] >= lot.target:
        return lot.target, "target"
    if i == end - 1:
        return bar.cl[i], "end"
    return None


def ticket(sym, bar, index, dist, nav, cash, remaining, book):
    ref = bar.op[index]
    stop = ref * (1 - dist)
    max_loss = min(.009 * nav, remaining)
    risk_per_coin = ref * book.buy - stop * book.sell
    # Previous hour's base volume, limited to 1 bp of observed turnover.
    limit = min(min(cash, nav*.25) / (ref*book.buy), max_loss / risk_per_coin,
                bar.vol[index-1] * .0001)
    qty = floor(limit / STEPS[sym]) * STEPS[sym]
    if qty <= 0 or qty * stop * (1-book.slip) < ENTRY_MIN:
        return None
    multiple = 2 if book.rule.exit == "lock" else 1.2
    return Position(sym,index,ref,qty,ref*qty*book.buy,stop,ref*(1+multiple*dist),ref*dist)


class Portfolio:
    def __init__(self, rule, scale):
        self.rule = rule
        self.slip = .0005 * scale
        self.fee = .001 * scale
        self.buy = (1+self.slip)*(1+self.fee)
        self.sell = (1-self.slip)*(1-self.fee)
        self.cash = self.nav = self.peak = self.start_day = INITIAL
        self.dd = self.hours = self.friction = self.min_violations = 0
        self.positions = {}
        self.allowed = [0,0,0]
        self.halted = False
        self.log = []
        self.days = []
        self.rejects = {"size":0, "cooldown":0, "risk":0}

    def scan(self, data, i):
        nav = self.cash + sum(p.qty*data.assets[s].op[i] for s,p in self.positions.items())
        self.halted |= nav <= self.start_day * .95
        if self.halted or self.dd >= .10 or len(self.positions) >= 3:
            self.rejects["risk"] += 1
            return
        risk = sum(max(0,p.cost-p.stop*p.qty*self.sell) for p in self.positions.values())
        for _, s, dist in opportunities(data,i,self.rule):
            if s in self.positions or self.allowed[s] > i:
                self.rejects["cooldown"] += 1
                continue
            p = ticket(s,data.assets[s],i,dist,nav,self.cash,.018*nav-risk,self)
            if p is None:
                self.rejects["size"] += 1
                continue
            self.cash -= p.cost
            self.positions[s] = p
            break

    def settle(self, data, i, end):
        self.hours += bool(self.positions)
        for s,p in list(self.positions.items()):
            bar = data.assets[s]
            decision = sell_signal(p,bar,i,end)
            if decision is None:
                if self.rule.exit == "lock":
                    p.tighten(bar.cl[i])
                continue
            ref, reason = decision
            a = p.ref * (1+self.slip)
            b = ref * (1-self.slip)
            proceeds = ref*p.qty*self.sell
            net = proceeds-p.cost
            fees = self.fee*p.qty*(a+b)
            self.min_violations += int(b*p.qty < ENTRY_MIN)
            self.cash += proceeds
            self.friction += (p.ref+ref)*self.slip*p.qty
            self.log.append([s, data.dates[p.start].isoformat(), data.dates[i].isoformat(),
                             reason, net, a, b, fees, p.qty, p.cost])
            self.allowed[s] = i+IDLE+1
            del self.positions[s]
        self.nav = self.cash + sum(p.qty*data.assets[s].cl[i] for s,p in self.positions.items())
        self.halted |= self.nav <= self.start_day * .95
        self.peak = max(self.peak,self.nav)
        self.dd = max(self.dd, 1-self.nav/self.peak)

    def snapshot(self, data, i):
        ranks = []
        for s,bar in enumerate(data.assets):
            c = bar.cl[i]
            position = c*self.positions[s].qty if s in self.positions else 0
            ranks.append([s, 100*(c/bar.cl[i-720]-1), c, position])
        ranks.sort(key=lambda row: -row[1])
        self.days.append([str(data.dates[i].date()),self.nav,self.cash,self.dd,ranks,
                          int(up(data.assets[0],i+1,self.rule.days*24))])

    def statistics(self, data, a, b):
        pnl = [t[4] for t in self.log]
        assert not self.positions and abs(self.nav - INITIAL - sum(pnl)) < 1e-8
        assert self.cash >= 0
        ratios = [s.cl[b-1]*self.sell/(s.op[a]*self.buy) for s in data.assets]
        gains = sum(p for p in pnl if p > 0)
        losses = -sum(p for p in pnl if p < 0)
        return dict(name=self.rule.name, final=self.nav, trades=len(pnl), wins=sum(x>0 for x in pnl),
                    dd=self.dd, fees=sum(t[7] for t in self.log), slippage=self.friction,
                    btc=INITIAL*ratios[0], hold30=50+10*sum(ratios), hold80=INITIAL*sum(ratios)/3,
                    exposure=self.hours/(b-a), min_violations=self.min_violations,
                    profit_factor=gains/losses if losses else None,
                    expectancy=sum(pnl)/len(pnl) if pnl else None,
                    by_asset={name:[sum(t[0]==j for t in self.log),
                                    sum(t[0]==j and t[4]>0 for t in self.log),
                                    sum(t[4] for t in self.log if t[0]==j)]
                              for j,name in enumerate(SYMBOLS)}, rejects=self.rejects)


def simulate(data, bounds, rule, scale=1, daily=False):
    a,b = bounds
    port = Portfolio(rule,scale)
    for i in range(a,b):
        hour = data.dates[i].hour
        if hour == 0:
            port.start_day,port.halted = port.nav,False
        if hour % 4 == 0:
            port.scan(data,i)
        port.settle(data,i,b)
        if daily and hour == 23:
            port.snapshot(data,i)
    return port.statistics(data,a,b),port.days,port.log


def evaluate(data, bounds, rule, daily=False):
    stats,days,log = simulate(data,bounds,rule,daily=daily)
    stress,_,_ = simulate(data,bounds,rule,scale=2)
    stats["stress"] = stress["final"]
    stats["double"] = stress
    return dict(stats=stats,days=days,log=log)
