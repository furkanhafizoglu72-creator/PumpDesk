"""Research protocol helpers for chronological train/validation/test evaluation.

The final test partition is deliberately returned separately. Callers must
freeze strategy parameters before evaluating it and record that inspection in
an experiment manifest. This module never submits exchange orders.
"""

from __future__ import annotations

import csv
import itertools
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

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
class ResearchPartitions:
    train: tuple[OhlcvCandle, ...]
    validation: tuple[OhlcvCandle, ...]
    locked_test: tuple[OhlcvCandle, ...]


def split_train_validation_locked_test(
    candles: Sequence[OhlcvCandle],
    *,
    train_fraction: Decimal = Decimal("0.60"),
    validation_fraction: Decimal = Decimal("0.20"),
) -> ResearchPartitions:
    """Split ordered candles 60/20/20 by row count, preserving chronology."""
    if len(candles) < 10:
        raise ValueError("at least 10 candles are required for three-way partitioning")
    if not _ZERO < train_fraction < _ONE:
        raise ValueError("train_fraction must be between 0 and 1")
    if not _ZERO < validation_fraction < _ONE:
        raise ValueError("validation_fraction must be between 0 and 1")
    if train_fraction + validation_fraction >= _ONE:
        raise ValueError("train_fraction + validation_fraction must be below 1")
    if any(b.timestamp_ms <= a.timestamp_ms for a, b in itertools.pairwise(candles)):
        raise ValueError("candles must be strictly chronological")

    train_end = int(Decimal(len(candles)) * train_fraction)
    validation_end = int(Decimal(len(candles)) * (train_fraction + validation_fraction))
    if train_end < 2 or validation_end - train_end < 2 or len(candles) - validation_end < 2:
        raise ValueError("each partition must contain at least two candles")
    return ResearchPartitions(
        train=tuple(candles[:train_end]),
        validation=tuple(candles[train_end:validation_end]),
        locked_test=tuple(candles[validation_end:]),
    )


@dataclass(frozen=True, slots=True)
class CostStressResult:
    base: OhlcvBacktestResult
    doubled_cost: OhlcvBacktestResult


def run_cost_stress(
    candles: Sequence[OhlcvCandle],
    signal: Signal,
    *,
    config: OhlcvBacktestConfig,
    interval_ms: int | None = None,
) -> CostStressResult:
    """Run identical rules with base and doubled fee/slippage assumptions."""
    base = run_ohlcv_backtest(candles, signal, config=config, interval_ms=interval_ms)
    stressed = OhlcvBacktestConfig(
        initial_cash=config.initial_cash,
        fee_bps=config.fee_bps * 2,
        slippage_bps=config.slippage_bps * 2,
    )
    doubled = run_ohlcv_backtest(candles, signal, config=stressed, interval_ms=interval_ms)
    return CostStressResult(base=base, doubled_cost=doubled)


def run_buy_and_hold(
    candles: Sequence[OhlcvCandle],
    *,
    config: OhlcvBacktestConfig,
    interval_ms: int | None = None,
) -> OhlcvBacktestResult:
    """Buy at the first executable next-bar open and hold through the segment."""
    return run_ohlcv_backtest(candles, lambda history: True, config=config, interval_ms=interval_ms)


def append_experiment_record(
    path: Path,
    *,
    experiment_id: str,
    symbol: str,
    timeframe: str,
    strategy: str,
    parameters: str,
    dataset_hash: str,
    partition: str,
    fee_bps: str,
    slippage_bps: str,
    configuration_count: int,
    result_label: str,
) -> None:
    """Append one immutable-by-convention trial row; includes failed trials."""
    if not experiment_id.strip() or not dataset_hash.strip():
        raise ValueError("experiment_id and dataset_hash are required")
    if configuration_count < 1:
        raise ValueError("configuration_count must be at least 1")
    fields = (
        "experiment_id",
        "symbol",
        "timeframe",
        "strategy",
        "parameters",
        "dataset_hash",
        "partition",
        "fee_bps",
        "slippage_bps",
        "configuration_count",
        "result_label",
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    needs_header = not path.exists() or path.stat().st_size == 0
    with path.open("a", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        if needs_header:
            writer.writeheader()
        writer.writerow(
            {
                "experiment_id": experiment_id,
                "symbol": symbol,
                "timeframe": timeframe,
                "strategy": strategy,
                "parameters": parameters,
                "dataset_hash": dataset_hash,
                "partition": partition,
                "fee_bps": fee_bps,
                "slippage_bps": slippage_bps,
                "configuration_count": configuration_count,
                "result_label": result_label,
            }
        )
