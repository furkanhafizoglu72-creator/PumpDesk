"""Standalone paper loop checks using synthetic hourly bars only."""

import json
import runpy
from pathlib import Path
from types import SimpleNamespace

import pytest

bot = SimpleNamespace(
    **runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts/paper_spot.py"))
)
T = 12000


def market(t):
    bars = []
    for i in range(t - 799, t + 1):
        price = i / 100
        bars.append([i * bot.HOUR, price, price + 1, price - 1, price, 1, (i + 1) * bot.HOUR - 1])
    info = {
        "status": "TRADING",
        "isSpotTradingAllowed": True,
        "filters": [
            {"filterType": "LOT_SIZE", "stepSize": "0.00001", "minQty": "0.00001", "maxQty": "100"},
            {"filterType": "NOTIONAL", "minNotional": "5"},
        ],
    }
    return dict.fromkeys(bot.COINS, bars), dict.fromkeys(bot.COINS, info)


def test_restart_and_stop():
    state = bot.fresh()
    bot.advance(state, T * bot.HOUR, *market(T))
    assert len(state["lots"]) == 3
    assert all(x[5] > 0 for x in state["log"])
    saved = json.loads(json.dumps(state))
    bot.advance(saved, T * bot.HOUR, *market(T))
    assert saved == state
    bars, info = market(T + 2)
    bars["BTC"][-2][2:4] = [160, 80]
    bot.advance(saved, (T + 2) * bot.HOUR, bars, info)
    assert not saved["lots"]
    assert saved["log"][-1][2] == "Stop"
    assert saved["cash"] == pytest.approx(80 + sum(x[-1] for x in saved["log"][3:]))
    assert saved["cash"] < 77
    assert saved["next"]["BTC"] == T + 26


def test_limits():
    bars, info = market(T)
    state = bot.fresh()
    state["cash"] = 75
    bot.advance(state, T * bot.HOUR, bars, info)
    assert state["halt"] and not state["lots"]
    info["BTC"]["filters"][1]["minNotional"] = "11"
    state = bot.fresh()
    bot.advance(state, T * bot.HOUR, bars, info)
    assert not state["lots"]


def test_stale_and_late():
    state = bot.fresh()
    bot.advance(state, T * bot.HOUR + 300000, *market(T))
    assert not state["lots"]
    with pytest.raises(ValueError):
        bot.advance(state, (T + 1) * bot.HOUR, *market(T))
    assert state["last"] == T


def test_exit_at_target():
    s = bot.fresh()
    bot.advance(s, T * bot.HOUR, *market(T))
    bars, info = market(T + 2)
    bars["SOL"][-2][2] = 140
    bot.advance(s, (T + 2) * bot.HOUR, bars, info)
    assert s["log"][-1][2] == "Hedef"
    assert 80 < s["cash"] < 82


def test_entry_hour_range_cannot_trigger_exit():
    state = bot.fresh()
    bot.advance(state, T * bot.HOUR + 60000, *market(T))
    bars, info = market(T + 1)
    bars["BTC"][-2][2:4] = [160, 80]
    bot.advance(state, (T + 1) * bot.HOUR, bars, info)
    assert len(state["lots"]) == 3
    assert len(state["log"]) == 3
