from decimal import Decimal

import pytest

from pumpgrok.backtest.ohlcv_backtest import OhlcvBacktestConfig
from pumpgrok.backtest.ohlcv_csv import OhlcvCandle
from pumpgrok.backtest.research_protocol import (
    append_experiment_record,
    run_buy_and_hold,
    run_cost_stress,
    split_train_validation_locked_test,
)


def make_candles(count: int = 20) -> list[OhlcvCandle]:
    start = 1_735_689_600_000
    return [
        OhlcvCandle(
            start + index * 60_000,
            Decimal(100 + index),
            Decimal(100 + index),
            Decimal(100 + index),
            Decimal(100 + index),
            Decimal("1"),
        )
        for index in range(count)
    ]


def test_three_way_split_is_chronological_and_disjoint() -> None:
    data = make_candles()
    parts = split_train_validation_locked_test(data)
    assert len(parts.train) == 12
    assert len(parts.validation) == 4
    assert len(parts.locked_test) == 4
    assert parts.train[-1].timestamp_ms < parts.validation[0].timestamp_ms
    assert parts.validation[-1].timestamp_ms < parts.locked_test[0].timestamp_ms
    assert parts.train + parts.validation + parts.locked_test == tuple(data)


def test_three_way_split_rejects_bad_inputs() -> None:
    with pytest.raises(ValueError, match="at least 10"):
        split_train_validation_locked_test(make_candles(9))
    with pytest.raises(ValueError, match="below 1"):
        split_train_validation_locked_test(
            make_candles(),
            train_fraction=Decimal("0.8"),
            validation_fraction=Decimal("0.2"),
        )


def test_buy_and_hold_uses_same_backtest_cost_model() -> None:
    data = make_candles(3)
    result = run_buy_and_hold(
        data,
        config=OhlcvBacktestConfig(fee_bps=Decimal("0"), slippage_bps=Decimal("0")),
        interval_ms=60_000,
    )
    assert len(result.trades) == 1
    assert result.trades[0].entry_timestamp_ms == data[1].timestamp_ms
    assert result.final_equity == Decimal("10000") * Decimal("102") / Decimal("101")


def test_doubled_cost_stress_is_not_better_than_base() -> None:
    data = make_candles(4)
    result = run_cost_stress(
        data,
        lambda history: True,
        config=OhlcvBacktestConfig(fee_bps=Decimal("10"), slippage_bps=Decimal("5")),
        interval_ms=60_000,
    )
    assert result.doubled_cost.final_equity < result.base.final_equity


def test_experiment_registry_appends_header_once_and_keeps_trials(tmp_path) -> None:
    path = tmp_path / "reports" / "trials.csv"
    fields = {
        "experiment_id": "run-001",
        "symbol": "BTCUSDT",
        "timeframe": "1h",
        "strategy": "sma",
        "parameters": "fast=12,slow=48",
        "dataset_hash": "abc123",
        "partition": "validation",
        "fee_bps": "10",
        "slippage_bps": "5",
        "configuration_count": 3,
        "result_label": "failed",
    }
    append_experiment_record(path, **fields)
    append_experiment_record(path, **{**fields, "experiment_id": "run-002"})
    rows = path.read_text(encoding="utf-8").splitlines()
    assert len(rows) == 3
    assert rows[0].startswith("experiment_id,symbol,timeframe")
    assert "run-001" in rows[1]
    assert "run-002" in rows[2]
