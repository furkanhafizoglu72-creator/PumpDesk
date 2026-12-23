from __future__ import annotations

import json
import sys
from decimal import Decimal
from pathlib import Path

import pytest
from run_ohlcv_backtest import build_signal, main

from pumpgrok.backtest.ohlcv_csv import OhlcvCandle


def candles(values: list[str]) -> tuple[OhlcvCandle, ...]:
    rows = []
    for index, value in enumerate(values):
        price = Decimal(value)
        rows.append(
            OhlcvCandle(
                timestamp_ms=1_735_689_600_000 + index * 60_000,
                open=price,
                high=price,
                low=price,
                close=price,
                volume=Decimal("1"),
            )
        )
    return tuple(rows)


def test_sma_signal_waits_for_slow_window_and_uses_completed_history() -> None:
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


def test_cli_writes_holdout_report(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    source = tmp_path / "sample.csv"
    output = tmp_path / "report.json"
    rows = ["timestamp,open,high,low,close,volume"]
    base = 1_735_689_600
    for index in range(20):
        price = Decimal("100") + Decimal(index)
        rows.append(f"{base + index * 60},{price},{price},{price},{price},1")
    source.write_text("\n".join(rows) + "\n", encoding="utf-8")
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "run_ohlcv_backtest.py",
            str(source),
            "--interval-seconds",
            "60",
            "--format",
            "standard",
            "--strategy",
            "sma",
            "--fast-window",
            "2",
            "--slow-window",
            "3",
            "--output",
            str(output),
        ],
    )

    assert main() == 0
    report = json.loads(output.read_text(encoding="utf-8"))
    assert report["mode"] == "offline_holdout_research_only"
    assert report["data"]["candles"] == 20
    assert report["data"]["train_candles"] > 0
    assert report["data"]["holdout_candles"] > 0
    assert report["execution"]["fill_rule"] == "signal_on_completed_close_next_candle_open"
