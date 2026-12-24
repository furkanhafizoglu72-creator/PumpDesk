"""Paper-only contract for timestamped evidence. No RPC, wallet or order transport.

Trusted upstream checks must supply the measurements, links and qualitative flags.
This module cannot authenticate sources. Do not infer any input from OHLCV.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite

ROLES = ("Scout", "Guard", "Whale", "Pulse", "Skeptic", "Sniper", "Banker", "Boss")
MAX_AGE = 60
EXIT_INTERVAL = 15
TICKET = 20
STOP = 0.10
MAX_OPEN = 3


def number(value, low=0, high=float("inf")):
    return type(value) in (int, float) and isfinite(value) and low <= value <= high


def evidence(x):
    return isinstance(x, str) and bool(x.strip())


def valid_scans(scans, now):
    return (
        isinstance(scans, list)
        and len(scans) >= 3
        and all(number(t, now - 3 * MAX_AGE, now) for t in scans[-3:])
        and 0 <= now - scans[-1] < MAX_AGE
        and scans[-1] - scans[-2] == scans[-2] - scans[-3] == MAX_AGE
    )


def guard(d):
    return (
        d.get("mint_revoked") is True
        and d.get("freeze_revoked") is True
        and d.get("linked_wallets") is False
        and d.get("dev_history_clean") is True
        and number(d.get("lp_locked_pct"), 95, 100)
        and number(d.get("top10_pct"), 0, 30)
        and number(d.get("dev_pct"), 0, 3)
        and d["dev_pct"] <= d["top10_pct"]
    )


def liquidity(d):
    return (
        number(d.get("pool"), 40000)
        and number(d.get("fdv"), 1)
        and d["pool"] >= 0.08 * d["fdv"]
        and number(d.get("lp_change_1h_pct"), -100, 100)
        and -15 < d["lp_change_1h_pct"] < 20
        and number(d.get("tx_1h"), 150)
        and number(d.get("volume_1h"), 0, 3 * d["pool"])
        and d.get("inflated_volume") is False
    )


def narrative(d):
    return (
        d.get("organic") is True
        and d.get("phase") == "early"
        and d.get("bot_cluster") is False
        and d.get("event_48h") is False
        and evidence(d.get("post_ref"))
        and evidence(d.get("quote"))
    )


def planned(d):
    levels = d.get("targets")
    return (
        isinstance(levels, list)
        and len(levels) == 3
        and all(number(v) for v in levels)
        and 0 < levels[0] < levels[1] < levels[2]
        and d.get("stop_fraction") == STOP
        and d.get("watch_seconds") == EXIT_INTERVAL
        and d.get("watch_ready") is True
        and number(d.get("order_min"), 0, TICKET / 3)
    )


def portfolio(d):
    return (
        type(d.get("positions")) is int
        and 0 <= d["positions"] < MAX_OPEN
        and d.get("blocked") is False
        and d.get("already_held") is False
        and number(d.get("cash"), TICKET)
        and number(d.get("equity"), TICKET / 0.4)
        and d["cash"] <= d["equity"]
        and number(d.get("day_loss"), 0, 1)
        and d["day_loss"] < 0.05
        and d.get("risk_clear") is True
    )


def votes(d, now):
    """One snapshot for one mint. Unknown and stale cases never receive approvals."""
    if not (
        isinstance(d, dict)
        and evidence(d.get("mint"))
        and number(now)
        and number(d.get("as_of"), now - MAX_AGE, now)
        and evidence(d.get("source"))
    ):
        return dict.fromkeys(ROLES, False)
    checks = [
        valid_scans(d.get("scans"), now) and number(d.get("age_minutes"), 20),
        guard(d),
        d.get("smart_money_verified") is True
        and evidence(d.get("wallet_ref"))
        and number(d.get("early_pct"), 0, 10),
        narrative(d),
        evidence(d.get("threat_24h"))
        and d.get("visible") is False
        and d.get("shared_funder") is False,
        liquidity(d),
        planned(d),
        portfolio(d),
    ]
    return dict(zip(ROLES, checks, strict=True))


def verdict(snapshot, now):
    # Boss is a final independent risk check. No override, no order permission.
    checks = votes(snapshot, now)
    return {"votes": checks, "status": "REVIEW" if all(checks.values()) else "PASS"}


@dataclass(frozen=True)
class Tick:
    at: int
    price: float
    pool: float


def watch(entry, ticks, targets):
    """Replay 15-second observations. Indicate paper exits only, not achievable prices.

    A gap suspends the replay as UNKNOWN. A stop does not cap a gap loss.
    Output units are thirds of the original position. One position has one outcome.
    """
    if not (
        number(entry.at)
        and number(entry.price)
        and entry.price > 0
        and number(entry.pool)
        and entry.pool > 0
        and len(targets) == 3
        and all(number(t) for t in targets)
        and 0 < targets[0] < targets[1] < targets[2]
    ):
        raise ValueError("Invalid entry/exit plan")
    history = [entry.price]
    sold, events, high = 0, [], entry.price
    for index, tick in enumerate(ticks, 1):
        if (
            tick.at != entry.at + index * EXIT_INTERVAL
            or not number(tick.price)
            or not number(tick.pool)
        ):
            return "UNKNOWN", events
        high = max(high, tick.price)
        reason = exit_reason(entry, tick, history, high)
        if reason:
            events.append((tick.at, reason, 3 - sold))
            return "CLOSED", events
        while sold < 3 and tick.price >= entry.price * (1 + targets[sold]):
            events.append((tick.at, "TARGET", 1))
            sold += 1
        if sold == 3:
            return "CLOSED", events
        history.append(tick.price)
    return "OPEN", events


def exit_reason(entry, tick, history, high):
    if tick.pool <= 0.85 * entry.pool:
        return "LP"
    if len(history) >= 20 and tick.price <= 0.88 * history[-20]:
        return "FIVE_MIN"
    if tick.price <= (1 - STOP) * entry.price:
        return "STOP"
    if tick.at - entry.at >= 86400:
        return "TIME"
    if high >= 1.6 * entry.price and tick.price <= 0.75 * high:
        return "TRAIL"
    return None
