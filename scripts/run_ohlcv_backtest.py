#!/usr/bin/env python3
"""Run a reproducible offline holdout backtest on a Binance kline CSV.

This is a standalone OHLCV research baseline. It does not submit orders and
is not wired to PumpDesk's Solana live/paper execution runtime.

Example:
  python scripts/run_ohlcv_backtest.py data.csv --interval-seconds 3600 \
      --strategy sma --fast-window 12 --slow-window 48 --fee-bps 10 --slippage-bps 5
"""
from __future__ import annotations

import argparse
import json
import sys
from decimal import Decimal
from pathlib import Path
from typing import Sequence

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pumpgrok.backtest.ohlcv_backtest import (  # noqa: E402
    OhlcvBacktestConfig,
    run_ohlcv_holdout_backtest,
)
from pumpgrok.backtest.ohlcv_csv import (  # noqa: E402
    OhlcvCandle,
    read_binance_klines_csv,
    read_ohlcv_csv,
)


def build_signal(strategy: str, fast_window: int, slow_window: int, threshold_bps: int):
    """Return a train-only fitted signal factory with fixed, explicit rules."""
    if fast_window < 2 or slow_window <= fast_window:
        raise ValueError("windows must satisfy 2 <= fast-window < slow-window")
    if not 0 <= threshold_bps <= 10_000:
        raise ValueError("threshold-bps must be between 0 and 10000")

    def fit(train: Sequence[OhlcvCandle]):
        # The rule and parameters are frozen before holdout; train is available
        # for validation/warm-up only and no holdout data is used to tune it.
        _ = train

        def signal(history: Sequence[OhlcvCandle]) -> bool:
            closes = [c.close for c in history]
            if strategy == "sma":
                if len(closes) < slow_window:
                    return False
                fast = sum(closes[-fast_window:]) / Decimal(fast_window)
                slow = sum(closes[-slow_window:]) / Decimal(slow_window)
                return fast > slow
            if strategy == "mean-reversion":
                if len(closes) < slow_window:
                    return False
                reference = sum(closes[-slow_window:-1]) / Decimal(slow_window - 1)
                if reference <= 0:
                    return False
                drawdown_bps = (reference - closes[-1]) * Decimal(10_000) / reference
                return drawdown_bps >= threshold_bps
            raise ValueError(f"unknown strategy: {strategy}")

        return signal

    return fit


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("--interval-seconds", type=int, required=True)
    parser.add_argument("--format", choices=("standard", "binance"), default="binance")
    parser.add_argument("--strategy", choices=("sma", "mean-reversion"), default="sma")
    parser.add_argument("--fast-window", type=int, default=12)
    parser.add_argument("--slow-window", type=int, default=48)
    parser.add_argument("--threshold-bps", type=int, default=150)
    parser.add_argument("--initial-cash", type=Decimal, default=Decimal("10000"))
    parser.add_argument("--fee-bps", type=Decimal, default=Decimal("10"))
    parser.add_argument("--slippage-bps", type=Decimal, default=Decimal("5"))
    parser.add_argument("--output", type=Path, default=Path("ohlcv-holdout-report.json"))
    args = parser.parse_args()

    loader = read_binance_klines_csv if args.format == "binance" else read_ohlcv_csv
    dataset = loader(args.csv, interval_seconds=args.interval_seconds)
    if dataset.missing_intervals:
        raise SystemExit(
            f"Refusing gapped dataset: {len(dataset.missing_intervals)} missing intervals"
        )
    result = run_ohlcv_holdout_backtest(
        dataset.candles,
        build_signal(args.strategy, args.fast_window, args.slow_window, args.threshold_bps),
        config=OhlcvBacktestConfig(
            initial_cash=args.initial_cash,
            fee_bps=args.fee_bps,
            slippage_bps=args.slippage_bps,
        ),
        interval_ms=dataset.interval_ms,
    )
    report = {
        "mode": "offline_holdout_research_only",
        "strategy": args.strategy,
        "parameters": {
            "fast_window": args.fast_window,
            "slow_window": args.slow_window,
            "threshold_bps": args.threshold_bps,
        },
        "data": {
            "file": str(args.csv),
            "candles": len(dataset.candles),
            "train_candles": len(result.split.train),
            "holdout_candles": len(result.split.holdout),
            "cutoff_timestamp_ms": result.split.cutoff_timestamp_ms,
            "interval_ms": dataset.interval_ms,
        },
        "execution": {
            "initial_cash": str(result.backtest.initial_cash),
            "final_equity": str(result.backtest.final_equity),
            "net_return": str(result.backtest.net_return),
            "max_drawdown": str(result.backtest.max_drawdown),
            "trade_count": len(result.backtest.trades),
            "fee_bps": str(args.fee_bps),
            "slippage_bps": str(args.slippage_bps),
            "fill_rule": "signal_on_completed_close_next_candle_open",
        },
        "warning": (
            "Historical simulation only; not a profitability claim or financial advice. "
            "This standalone OHLCV baseline is not the PumpDesk Solana execution runtime."
        ),
    }
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    print(f"Report written: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
