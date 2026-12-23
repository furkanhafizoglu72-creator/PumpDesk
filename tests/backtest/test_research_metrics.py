from decimal import Decimal

import pytest

from pumpgrok.backtest.ohlcv_backtest import OhlcvBacktestConfig, run_ohlcv_backtest
from pumpgrok.backtest.ohlcv_csv import OhlcvCandle
from pumpgrok.backtest.research_metrics import (
    calculate_risk_metrics,
    compare_with_baselines,
)


def candles(values: list[str]) -> list[OhlcvCandle]:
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
    return rows


def test_risk_metrics_report_assumptions_and_finite_values() -> None:
    result = run_ohlcv_backtest(
        candles(["100", "101", "99", "102"]),
        lambda history: True,
        config=OhlcvBacktestConfig(fee_bps=Decimal("0"), slippage_bps=Decimal("0")),
    )
    metrics = calculate_risk_metrics(result, periods_per_year=24 * 365)
    assert metrics.periods_per_year == 24 * 365
    assert metrics.observations == 4
    assert metrics.sharpe is not None
    assert metrics.sortino is not None


def test_risk_metrics_return_none_when_denominator_is_zero() -> None:
    result = run_ohlcv_backtest(
        candles(["100", "100", "100"]),
        lambda history: False,
    )
    metrics = calculate_risk_metrics(result, periods_per_year=365)
    assert metrics.sharpe is None
    assert metrics.sortino is None


def test_risk_metrics_require_explicit_positive_annualization() -> None:
    result = run_ohlcv_backtest(candles(["100", "101"]), lambda history: False)
    with pytest.raises(ValueError, match="periods_per_year"):
        calculate_risk_metrics(result, periods_per_year=0)


def test_comparison_uses_same_range_and_doubles_costs() -> None:
    data = candles(["100", "101", "102", "103"])
    config = OhlcvBacktestConfig(
        fee_bps=Decimal("10"), slippage_bps=Decimal("5")
    )
    comparison = compare_with_baselines(
        data,
        lambda history: True,
        config=config,
        interval_ms=60_000,
        periods_per_year=24 * 365,
    )
    assert comparison.strategy.final_equity == comparison.buy_and_hold.final_equity
    assert comparison.doubled_costs.final_equity < comparison.strategy.final_equity
    assert comparison.strategy_risk.periods_per_year == 24 * 365
