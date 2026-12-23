from __future__ import annotations

import sys
from pathlib import Path
from decimal import Decimal

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from run_ohlcv_backtest import build_signal  # noqa: E402
from pumpgrok.backtest.ohlcv_csv import OhlcvCandle


def candles(values: list[str]) -> tuple[OhlcvCandle, ...]:
    rows = []
    for index, value in enumerate(values):
        price = Decimal(value)
        rows.append(OhlcvCandle(
            timestamp_ms=1_735_689_600_000 + index * 60_000,
            open=price, high=price, low=price, close=price, volume=Decimal("1"),
        ))
    return tuple(rows)


def test_sma_signal_waits_for_slow_window_and_uses_completed_history() -> None:
    signal = build_signal("sma", fast_window=2, slow_window=3, threshold_bps=100). __call__ if False else None
    fitted = build_signal("sma", 2, 3, 100)(candles(["100", "100", "100"]))
    assert fitted(candles(["100", "100"])) is False
    assert fitted(candles(["100", "100", "110"])) is True


def test_mean_reversion_signal_uses_prior_reference() -> None:
    fitted = build_signal("mean-reversion", 2, 3, 500)(candles(["100", "100", "100"]))
    assert fitted(candles(["100", "100", "90"])) is True
    assert fitted(candles(["100", "100", "99"])) is False


@pytest.mark.parametrize(
    ("fast", "slow"),
    [(1, 3), (3, 3), (4, 3)],
)
def test_rejects_invalid_sma_windows(fast: int, slow: int) -> None:
    with pytest.raises(ValueError, match="windows"):
        build_signal("sma", fast, slow, 100)


def test_rejects_invalid_threshold() -> None:
    with pytest.raises(ValueError, match="threshold"):
        build_signal("mean-reversion", 2, 3, 10_001)
