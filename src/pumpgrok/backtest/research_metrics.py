"""Cost-aware baselines and risk metrics for offline OHLCV research."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from collections.abc import Sequence

from pumpgrok.backtest.ohlcv_backtest import (
    OhlcvBacktestConfig,
    OhlcvBacktestResult,
    Signal,
    run_ohlcv_backtest,
)
from pumpgrok.backtest.ohlcv_csv import OhlcvCandle

_ZERO = Decimal("0")
_ONE = Decimal("1")


@dataclass(frozen=True, slots=True)
class RiskMetrics:
    """Per-candle risk statistics with explicit annualization assumptions."""

    observations: int
    periods_per_year: int
    sharpe: Decimal | None
    sortino: Decimal | None


@dataclass(frozen=True, slots=True)
class ComparativeResearchResult:
    """Strategy, matched buy-and-hold baseline, and doubled-cost stress result."""

    strategy: OhlcvBacktestResult
    buy_and_hold: OhlcvBacktestResult
    doubled_costs: OhlcvBacktestResult
    strategy_risk: RiskMetrics
    buy_and_hold_risk: RiskMetrics


def _returns(result: OhlcvBacktestResult) -> tuple[Decimal, ...]:
    values = [equity for _, equity in result.equity_curve]
    if len(values) < 2:
        return ()
    previous = result.initial_cash
    changes: list[Decimal] = []
    for value in values:
        if previous <= 0:
            return ()
        changes.append(value / previous - _ONE)
        previous = value
    return tuple(changes)


def calculate_risk_metrics(
    result: OhlcvBacktestResult, *, periods_per_year: int
) -> RiskMetrics:
    """Calculate Sharpe/Sortino from marked-to-market per-candle returns.

    The risk-free rate and Sortino minimum acceptable return are zero.
    Annualization uses the caller-supplied number of candle periods per year.
    Population standard deviation is used; fewer than two observations or a
    zero denominator yields None rather than a misleading infinite statistic.
    """
    if type(periods_per_year) is not int or periods_per_year <= 0:
        raise ValueError("periods_per_year must be a positive integer")
    values = _returns(result)
    if len(values) < 2:
        return RiskMetrics(len(values), periods_per_year, None, None)

    mean = sum(values, _ZERO) / Decimal(len(values))
    variance = sum(((value - mean) ** 2 for value in values), _ZERO) / Decimal(len(values))
    deviation = variance.sqrt()
    sharpe = None if deviation == 0 else mean / deviation * Decimal(periods_per_year).sqrt()

    downside = tuple(min(value, _ZERO) for value in values)
    downside_deviation = (
        sum((value ** 2 for value in downside), _ZERO) / Decimal(len(downside))
    ).sqrt()
    sortino = (
        None
        if downside_deviation == 0
        else mean / downside_deviation * Decimal(periods_per_year).sqrt()
    )
    return RiskMetrics(len(values), periods_per_year, sharpe, sortino)


def compare_with_baselines(
    candles: Sequence[OhlcvCandle],
    signal: Signal,
    *,
    config: OhlcvBacktestConfig | None = None,
    interval_ms: int,
    periods_per_year: int,
) -> ComparativeResearchResult:
    """Run strategy, matched buy-and-hold, and 2x fee/slippage stress.

    All runs use the same candle range, next-open fill convention, and
    interval validation. The always-long baseline enters at the first
    eligible next-bar open, matching the engine's signal availability.
    """
    settings = config or OhlcvBacktestConfig()
    def baseline_signal(history: Sequence[OhlcvCandle]) -> bool:
        return True
    strategy_result = run_ohlcv_backtest(
        candles, signal, config=settings, interval_ms=interval_ms
    )
    baseline_result = run_ohlcv_backtest(
        candles, baseline_signal, config=settings, interval_ms=interval_ms
    )
    stress_config = OhlcvBacktestConfig(
        initial_cash=settings.initial_cash,
        fee_bps=settings.fee_bps * 2,
        slippage_bps=settings.slippage_bps * 2,
    )
    stress_result = run_ohlcv_backtest(
        candles, signal, config=stress_config, interval_ms=interval_ms
    )
    return ComparativeResearchResult(
        strategy=strategy_result,
        buy_and_hold=baseline_result,
        doubled_costs=stress_result,
        strategy_risk=calculate_risk_metrics(
            strategy_result, periods_per_year=periods_per_year
        ),
        buy_and_hold_risk=calculate_risk_metrics(
            baseline_result, periods_per_year=periods_per_year
        ),
    )
