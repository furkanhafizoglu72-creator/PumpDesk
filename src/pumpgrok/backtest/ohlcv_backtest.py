"""Deterministic long-only candle backtest with next-bar execution.

Signals are evaluated using candles available through the current close and
are executed at the following candle's open. This prevents same-bar lookahead.
The engine is deliberately offline and has no exchange or account side effects.
"""

from __future__ import annotations

import itertools
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from decimal import Decimal

from pumpgrok.backtest.ohlcv_csv import OhlcvCandle, OhlcvDataset

Signal = Callable[[Sequence[OhlcvCandle]], bool | None]
_ZERO = Decimal("0")
_BPS = Decimal("10000")


@dataclass(frozen=True, slots=True)
class OhlcvBacktestConfig:
    initial_cash: Decimal = Decimal("10000")
    fee_bps: Decimal = Decimal("10")
    slippage_bps: Decimal = Decimal("5")
    max_drawdown_entry_limit: Decimal | None = None
    daily_loss_limit: Decimal | None = None
    allocation_fraction: Decimal = Decimal(1)

    def __post_init__(self) -> None:
        for name in ("initial_cash", "fee_bps", "slippage_bps"):
            value = getattr(self, name)
            if not value.is_finite():
                raise ValueError(f"{name} must be finite")
        for name in ("daily_loss_limit", "allocation_fraction"):
            value = getattr(self, name)
            if value is not None and (not value.is_finite() or not _ZERO < value <= Decimal(1)):
                raise ValueError(f"{name} must be in (0, 1]")
        limit = self.max_drawdown_entry_limit
        if limit is not None and (not limit.is_finite() or not _ZERO < limit <= Decimal(1)):
            raise ValueError("max_drawdown_entry_limit must be in (0, 1]")
        if self.initial_cash <= 0:
            raise ValueError("initial_cash must be positive")
        if not _ZERO <= self.fee_bps < _BPS:
            raise ValueError("fee_bps must be in [0, 10000)")
        if not _ZERO <= self.slippage_bps < _BPS:
            raise ValueError("slippage_bps must be in [0, 10000)")


@dataclass(frozen=True, slots=True)
class OhlcvTrade:
    entry_timestamp_ms: int
    exit_timestamp_ms: int
    quantity: Decimal
    entry_price: Decimal
    exit_price: Decimal
    fees_paid: Decimal
    net_pnl: Decimal


@dataclass(frozen=True, slots=True)
class OhlcvHoldoutSplit:
    """Chronological train/holdout partition; holdout is the final 20% of time."""

    train: tuple[OhlcvCandle, ...]
    holdout: tuple[OhlcvCandle, ...]
    cutoff_timestamp_ms: int


@dataclass(frozen=True, slots=True)
class OhlcvBacktestResult:
    initial_cash: Decimal
    final_equity: Decimal
    net_return: Decimal
    max_drawdown: Decimal
    trades: tuple[OhlcvTrade, ...]
    equity_curve: tuple[tuple[int, Decimal], ...]


def split_ohlcv_holdout(candles: Sequence[OhlcvCandle]) -> OhlcvHoldoutSplit:
    """Split by timestamp span, not row count, keeping the final fifth untouched."""
    if len(candles) < 2:
        raise ValueError("at least two candles are required for a holdout split")
    if any(right.timestamp_ms <= left.timestamp_ms for left, right in itertools.pairwise(candles)):
        raise ValueError("candles must be strictly chronological")
    first, last = candles[0].timestamp_ms, candles[-1].timestamp_ms
    cutoff = first + ((last - first) * 4 // 5)
    train = tuple(candle for candle in candles if candle.timestamp_ms < cutoff)
    holdout = tuple(candle for candle in candles if candle.timestamp_ms >= cutoff)
    if not train or not holdout:
        raise ValueError("timestamp span does not produce non-empty train and holdout sets")
    return OhlcvHoldoutSplit(train, holdout, cutoff)


@dataclass(frozen=True, slots=True)
class OhlcvHoldoutResult:
    """Out-of-sample result plus the exact chronological split boundary."""

    split: OhlcvHoldoutSplit
    backtest: OhlcvBacktestResult


SignalFactory = Callable[[Sequence[OhlcvCandle]], Signal]


def run_ohlcv_holdout_backtest(
    candles: Sequence[OhlcvCandle],
    fit_signal: SignalFactory,
    *,
    config: OhlcvBacktestConfig | None = None,
    interval_ms: int | None = None,
) -> OhlcvHoldoutResult:
    """Fit once on train only, then evaluate the frozen signal on untouched holdout.

    The signal factory receives only the training candles. During holdout,
    its returned callable receives the complete observable prefix (training
    warm-up plus completed holdout candles), but is never refit. This allows
    rolling indicators to warm up without exposing future holdout data.
    """
    split = split_ohlcv_holdout(candles)
    if interval_ms is not None:
        if type(interval_ms) is not int or interval_ms <= 0:
            raise ValueError("interval_ms must be a positive integer")
        if any(
            right.timestamp_ms - left.timestamp_ms != interval_ms
            for left, right in itertools.pairwise(candles)
        ):
            raise ValueError("candles contain missing intervals; refusing holdout backtest")
    frozen_signal = fit_signal(split.train)
    if not callable(frozen_signal):
        raise TypeError("fit_signal must return a callable signal")
    train_prefix = split.train

    def warmed_signal(observed_history: Sequence[OhlcvCandle]) -> bool | None:
        return frozen_signal(observed_history)

    result = run_ohlcv_backtest(
        split.holdout,
        warmed_signal,
        config=config,
        interval_ms=interval_ms,
        initial_history=train_prefix,
    )
    return OhlcvHoldoutResult(split=split, backtest=result)


def _validate_prices(candles: Sequence[OhlcvCandle], prefix: str = "") -> None:
    for index, candle in enumerate(candles):
        if candle.timestamp_ms <= 0:
            raise ValueError(f"{prefix}candle {index}: timestamp must be positive")
        prices = (candle.open, candle.high, candle.low, candle.close)
        if any(not value.is_finite() or value <= 0 for value in prices):
            raise ValueError(f"{prefix}candle {index}: OHLC prices must be finite and positive")
        if not candle.volume.is_finite() or candle.volume < 0:
            raise ValueError(f"{prefix}candle {index}: volume must be finite and non-negative")
        if candle.high < max(candle.open, candle.close, candle.low):
            raise ValueError(f"{prefix}candle {index}: high is below another OHLC value")
        if candle.low > min(candle.open, candle.close, candle.high):
            raise ValueError(f"{prefix}candle {index}: low is above another OHLC value")


def _validate_window(
    candles: Sequence[OhlcvCandle], initial_history: Sequence[OhlcvCandle], interval_ms: int | None
) -> None:
    if len(candles) < 2:
        raise ValueError("at least two candles are required")
    _validate_prices(candles)
    _validate_prices(initial_history, "initial_history ")
    if any(right.timestamp_ms <= left.timestamp_ms for left, right in itertools.pairwise(candles)):
        raise ValueError("candles must be strictly chronological")
    if interval_ms is not None:
        if type(interval_ms) is not int or interval_ms <= 0:
            raise ValueError("interval_ms must be a positive integer")
        if any(
            right.timestamp_ms - left.timestamp_ms != interval_ms
            for left, right in itertools.pairwise(candles)
        ):
            raise ValueError("candles contain missing intervals; refusing to backtest across gaps")

    _validate_history(candles, initial_history, interval_ms)


def _validate_history(
    candles: Sequence[OhlcvCandle], initial_history: Sequence[OhlcvCandle], interval_ms: int | None
) -> None:
    if initial_history and initial_history[-1].timestamp_ms >= candles[0].timestamp_ms:
        raise ValueError("initial_history must end before the first execution candle")
    if any(
        right.timestamp_ms <= left.timestamp_ms
        for left, right in itertools.pairwise(initial_history)
    ):
        raise ValueError("initial_history must be strictly chronological")
    if interval_ms is not None:
        if any(
            right.timestamp_ms - left.timestamp_ms != interval_ms
            for left, right in itertools.pairwise(initial_history)
        ):
            raise ValueError("initial_history contains missing intervals")
        if initial_history and (
            candles[0].timestamp_ms - initial_history[-1].timestamp_ms != interval_ms
        ):
            raise ValueError("initial_history is not contiguous with execution candles")


def _close_trade(
    candle: OhlcvCandle,
    *,
    desired_long: bool,
    slip_rate: Decimal,
    fee_rate: Decimal,
    quantity: Decimal,
    entry_ts: int,
    entry_price: Decimal,
    entry_cash: Decimal,
    entry_fees: Decimal,
) -> tuple[Decimal, OhlcvTrade]:
    # A normal exit fills at the open. Liquidate a remaining long at final close.
    price = candle.close if desired_long else candle.open
    fill_price = price * (Decimal(1) - slip_rate)
    gross = quantity * fill_price
    fees = gross * fee_rate
    proceeds = gross - fees
    return proceeds, (
        OhlcvTrade(
            entry_timestamp_ms=entry_ts,
            exit_timestamp_ms=candle.timestamp_ms,
            quantity=quantity,
            entry_price=entry_price,
            exit_price=fill_price,
            fees_paid=entry_fees + fees,
            net_pnl=proceeds - entry_cash,
        )
    )


def _desired_long(
    decision: bool | None,
    quantity: Decimal,
    settings: OhlcvBacktestConfig,
    max_drawdown: Decimal,
    daily_block: bool,
) -> bool:
    # None means retain the current position, not exit.
    desired_long = quantity > 0 if decision is None else bool(decision)
    # Historical equity only; a breached limit blocks new entries, never exits.
    if (
        quantity == 0
        and settings.max_drawdown_entry_limit is not None
        and max_drawdown >= settings.max_drawdown_entry_limit
    ):
        desired_long = False
    if quantity == 0 and daily_block:
        desired_long = False
    return desired_long


def run_ohlcv_backtest(
    candles: Sequence[OhlcvCandle],
    signal: Signal,
    *,
    config: OhlcvBacktestConfig | None = None,
    interval_ms: int | None = None,
    initial_history: Sequence[OhlcvCandle] = (),
) -> OhlcvBacktestResult:
    """Run a flat/long strategy; optional prior history can signal at first open."""
    settings = config or OhlcvBacktestConfig()
    _validate_window(candles, initial_history, interval_ms)
    cash = settings.initial_cash
    quantity = _ZERO
    entry_cash = _ZERO
    entry_price = _ZERO
    entry_ts = 0
    entry_fees = _ZERO
    trades: list[OhlcvTrade] = []
    curve: list[tuple[int, Decimal]] = []
    peak = settings.initial_cash
    max_drawdown = _ZERO
    fee_rate = settings.fee_bps / _BPS
    slip_rate = settings.slippage_bps / _BPS

    day = None
    day_start_equity = settings.initial_cash
    daily_block = False
    previous_equity = settings.initial_cash
    for index, candle in enumerate(candles):
        utc_day = candle.timestamp_ms // 86400000
        if utc_day != day:
            day = utc_day
            day_start_equity = previous_equity
            daily_block = False
        if index > 0 or initial_history:
            visible_history = (*initial_history, *candles[:index])
            desired_long = _desired_long(
                signal(visible_history), quantity, settings, max_drawdown, daily_block
            )
            if desired_long and quantity == 0:
                fill_price = candle.open * (Decimal(1) + slip_rate)
                entry_cash = cash * settings.allocation_fraction
                quantity = entry_cash / (fill_price * (Decimal(1) + fee_rate))
                entry_fees = quantity * fill_price * fee_rate
                cash -= entry_cash
                entry_price = fill_price
                entry_ts = candle.timestamp_ms
        else:
            desired_long = False

        last = index == len(candles) - 1
        if quantity > 0 and (not desired_long or last):
            proceeds, trade = _close_trade(
                candle,
                desired_long=desired_long,
                slip_rate=slip_rate,
                fee_rate=fee_rate,
                quantity=quantity,
                entry_ts=entry_ts,
                entry_price=entry_price,
                entry_cash=entry_cash,
                entry_fees=entry_fees,
            )
            cash += proceeds
            trades.append(trade)
            quantity = _ZERO

        equity = cash + quantity * candle.close
        previous_equity = equity
        if (
            settings.daily_loss_limit is not None
            and day_start_equity > 0
            and equity <= day_start_equity * (Decimal(1) - settings.daily_loss_limit)
        ):
            daily_block = True
        curve.append((candle.timestamp_ms, equity))
        peak = max(peak, equity)
        max_drawdown = max(max_drawdown, (peak - equity) / peak)

    return OhlcvBacktestResult(
        initial_cash=settings.initial_cash,
        final_equity=cash,
        net_return=(cash - settings.initial_cash) / settings.initial_cash,
        max_drawdown=max_drawdown,
        trades=tuple(trades),
        equity_curve=tuple(curve),
    )


def run_ohlcv_dataset_backtest(
    dataset: OhlcvDataset,
    signal: Signal,
    *,
    config: OhlcvBacktestConfig | None = None,
) -> OhlcvBacktestResult:
    """Run a validated dataset; gaps are rejected rather than silently bridged."""
    if dataset.missing_intervals:
        raise ValueError(
            f"dataset contains {len(dataset.missing_intervals)} missing intervals; "
            "repair or explicitly segment the data before backtesting"
        )
    return run_ohlcv_backtest(
        dataset.candles, signal, config=config, interval_ms=dataset.interval_ms
    )
