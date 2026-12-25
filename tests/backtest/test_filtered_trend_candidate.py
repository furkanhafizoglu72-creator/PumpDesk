"""Offline regression tests for the fixed research candidate."""

import importlib.util
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "run_ohlcv_backtest.py"
SPEC = importlib.util.spec_from_file_location("ohlcv_cli", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
CLI = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CLI)


def candles(prices):
    return [SimpleNamespace(close=Decimal(str(price))) for price in prices]


def test_insufficient_history():
    signal = CLI.build_signal("filtered-trend", 12, 48, 150)([])
    assert not signal(candles([100] * 47))


def test_flat_and_falling_market():
    signal = CLI.build_signal("filtered-trend", 12, 48, 150)([])
    assert not signal(candles([100] * 48))
    assert not signal(candles(range(150, 102, -1)))


def test_overbought_market():
    signal = CLI.build_signal("filtered-trend", 12, 48, 150)([])
    assert not signal(candles(range(100, 148)))


def test_moderate_uptrend():
    signal = CLI.build_signal("filtered-trend", 12, 48, 150)([])
    prices = [100 + (i // 2) + (2 if i % 2 else 0) for i in range(48)]
    assert signal(candles(prices))
