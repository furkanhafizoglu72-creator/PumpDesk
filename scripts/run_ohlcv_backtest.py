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
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pumpgrok.backtest.ohlcv_backtest import (  # noqa: E402
    OhlcvBacktestConfig,
    OhlcvBacktestResult,
    run_ohlcv_backtest,
    run_ohlcv_holdout_backtest,
)
from pumpgrok.backtest.ohlcv_csv import (  # noqa: E402
    OhlcvCandle,
    read_binance_klines_csv,
    read_ohlcv_csv,
)
from pumpgrok.backtest.research_metrics import calculate_risk_metrics  # noqa: E402


def trade_journal(run: OhlcvBacktestResult) -> list[dict]:
    """Classify losses by accounting contribution. Fill prices include slippage."""
    rows = []
    for trade in run.trades:
        gross = (trade.exit_price - trade.entry_price) * trade.quantity
        loss_type = None
        if trade.net_pnl < 0:
            loss_type = "negative_before_fees" if gross < 0 else "fees_tipped_negative"
        rows.append(
            {
                "entry_bar_ms": trade.entry_timestamp_ms,
                "exit_bar_ms": trade.exit_timestamp_ms,
                "quantity": str(trade.quantity),
                "entry_fill": str(trade.entry_price),
                "exit_fill": str(trade.exit_price),
                "pnl_before_fees_after_slippage": str(gross),
                "fees": str(trade.fees_paid),
                "net_pnl": str(trade.net_pnl),
                "loss_type": loss_type,
            }
        )
    return rows


def summarize(run: OhlcvBacktestResult, seconds: int) -> dict:
    periods = max(1, 31536000 // seconds)
    risk = calculate_risk_metrics(run, periods_per_year=periods)
    pnl = [trade.net_pnl for trade in run.trades]
    gains = sum(value for value in pnl if value > 0)
    losses = -sum(value for value in pnl if value < 0)
    return {
        "final_equity": str(run.final_equity),
        "net_return": str(run.net_return),
        "max_drawdown": str(run.max_drawdown),
        "trade_count": len(pnl),
        "commission": str(sum(t.fees_paid for t in run.trades)),
        "win_rate": str(Decimal(sum(value > 0 for value in pnl)) / len(pnl)) if pnl else None,
        "profit_factor": str(gains / losses) if losses else None,
        "periods_per_year": periods,
        "sharpe": str(risk.sharpe) if risk.sharpe is not None else None,
    }


def _persistent(history, bullish, rsi, volatility):
    if not bullish or rsi < Decimal(40):
        return False
    volumes = [c.volume for c in history[-21:-1]]
    volume_ok = (
        len(volumes) == 20 and sum(volumes) > 0 and history[-1].volume >= sum(volumes) / Decimal(20)
    )
    if Decimal(50) <= rsi <= Decimal(75) and volatility <= Decimal("0.03") and volume_ok:
        return True
    return None


def _trend(history, closes, strategy, fast_window, slow_window):
    if len(closes) < max(slow_window, 15):
        return False

    def ema(values: Sequence[Decimal], window: int) -> Decimal:
        alpha = Decimal(2) / Decimal(window + 1)
        result = values[0]
        for value in values[1:]:
            result += alpha * (value - result)
        return result

    changes = [b - a for a, b in zip(closes[-15:-1], closes[-14:], strict=True)]
    gains = sum(max(change, Decimal(0)) for change in changes)
    losses = sum(max(-change, Decimal(0)) for change in changes)
    if gains + losses == 0:
        return False
    rsi = Decimal(100) * gains / (gains + losses)
    volatility = sum(
        abs(b / a - 1) for a, b in zip(closes[-15:-1], closes[-14:], strict=True)
    ) / Decimal(14)
    bullish = ema(closes, fast_window) > ema(closes, slow_window)
    if strategy == "persistent-trend":
        return _persistent(history, bullish, rsi, volatility)
    return bullish and Decimal(50) <= rsi <= Decimal(75) and volatility <= Decimal("0.03")


def _validate_parameters(fast_window, slow_window, threshold_bps):
    if fast_window < 2 or slow_window <= fast_window:
        raise ValueError("windows must satisfy 2 <= fast-window < slow-window")
    if not 0 <= threshold_bps <= 10_000:
        raise ValueError("threshold-bps must be between 0 and 10000")


def build_signal(strategy: str, fast_window: int, slow_window: int, threshold_bps: int):
    """Return a train-only fitted signal factory with fixed, explicit rules."""
    _validate_parameters(fast_window, slow_window, threshold_bps)

    def fit(train: Sequence[OhlcvCandle]):
        # The rule and parameters are frozen before holdout; train is available
        # for validation/warm-up only and no holdout data is used to tune it.
        _ = train

        def signal(history: Sequence[OhlcvCandle]) -> bool | None:
            closes = [c.close for c in history[-max(slow_window, 15) :]]
            if strategy in ("filtered-trend", "persistent-trend"):
                return _trend(history, closes, strategy, fast_window, slow_window)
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
    parser.add_argument(
        "--strategy",
        choices=("sma", "mean-reversion", "filtered-trend", "persistent-trend"),
        default="sma",
    )
    parser.add_argument("--fast-window", type=int, default=12)
    parser.add_argument("--slow-window", type=int, default=48)
    parser.add_argument("--threshold-bps", type=int, default=150)
    parser.add_argument("--initial-cash", type=Decimal, default=Decimal("10000"))
    parser.add_argument("--fee-bps", type=Decimal, default=Decimal("10"))
    parser.add_argument("--slippage-bps", type=Decimal, default=Decimal("5"))
    parser.add_argument("--daily-loss-limit", type=Decimal, default=None)
    parser.add_argument("--allocation-fraction", type=Decimal, default=Decimal(1))
    parser.add_argument("--max-drawdown-entry-limit", type=Decimal, default=None)
    parser.add_argument("--output", type=Path, default=Path("ohlcv-holdout-report.json"))
    args = parser.parse_args()

    loader = read_binance_klines_csv if args.format == "binance" else read_ohlcv_csv
    dataset = loader(args.csv, interval_seconds=args.interval_seconds)
    if dataset.missing_intervals:
        raise SystemExit(
            f"Refusing gapped dataset: {len(dataset.missing_intervals)} missing intervals"
        )
    factory = build_signal(args.strategy, args.fast_window, args.slow_window, args.threshold_bps)
    settings = OhlcvBacktestConfig(
        args.initial_cash,
        args.fee_bps,
        args.slippage_bps,
        args.max_drawdown_entry_limit,
        args.daily_loss_limit,
        args.allocation_fraction,
    )
    stress_settings = OhlcvBacktestConfig(
        args.initial_cash,
        2 * args.fee_bps,
        2 * args.slippage_bps,
        args.max_drawdown_entry_limit,
        args.daily_loss_limit,
        args.allocation_fraction,
    )
    result = run_ohlcv_holdout_backtest(
        dataset.candles, factory, config=settings, interval_ms=dataset.interval_ms
    )
    split = result.split
    baseline = run_ohlcv_backtest(
        split.holdout,
        lambda history: True,
        config=OhlcvBacktestConfig(args.initial_cash, args.fee_bps, args.slippage_bps),
        initial_history=split.train,
        interval_ms=dataset.interval_ms,
    )
    stress = run_ohlcv_backtest(
        split.holdout,
        factory(split.train),
        config=stress_settings,
        initial_history=split.train,
        interval_ms=dataset.interval_ms,
    )
    report = {
        "mode": "offline_holdout_research_only",
        "strategy": args.strategy,
        "trade_journal": trade_journal(result.backtest),
        "parameters": {
            "fast_window": args.fast_window,
            "slow_window": args.slow_window,
            "threshold_bps": args.threshold_bps,
            "daily_loss_limit": str(args.daily_loss_limit)
            if args.daily_loss_limit is not None
            else None,
            "allocation_fraction": str(args.allocation_fraction),
            "max_drawdown_entry_limit": str(args.max_drawdown_entry_limit)
            if args.max_drawdown_entry_limit is not None
            else None,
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
            **summarize(result.backtest, args.interval_seconds),
            "fee_bps": str(args.fee_bps),
            "slippage_bps": str(args.slippage_bps),
            "fill_rule": "signal_on_completed_close_next_candle_open",
        },
        "buy_and_hold": summarize(baseline, args.interval_seconds),
        "doubled_costs": summarize(stress, args.interval_seconds),
        "warning": (
            "Historical simulation only; not a profitability claim or financial advice. "
            "This standalone OHLCV baseline is not the PumpDesk Solana execution runtime."
        ),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    print(f"Report written: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
