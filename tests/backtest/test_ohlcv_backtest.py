from decimal import Decimal

import pytest

from pumpgrok.backtest.ohlcv_backtest import (
    OhlcvBacktestConfig,
    run_ohlcv_backtest,
    run_ohlcv_dataset_backtest,
    run_ohlcv_holdout_backtest,
    split_ohlcv_holdout,
)
from pumpgrok.backtest.ohlcv_csv import OhlcvCandle, OhlcvDataset


def candles(closes: list[str]) -> list[OhlcvCandle]:
    result = []
    for i, close in enumerate(closes):
        price = Decimal(close)
        result.append(
            OhlcvCandle(i * 60_000 + 1_735_689_600_000, price, price, price, price, Decimal("1"))
        )
    return result


def test_signal_executes_at_next_open_and_final_position_is_closed() -> None:
    data = candles(["100", "100", "110"])
    result = run_ohlcv_backtest(
        data,
        lambda history: len(history) >= 1,
        config=OhlcvBacktestConfig(fee_bps=Decimal("0"), slippage_bps=Decimal("0")),
    )
    assert len(result.trades) == 1
    assert result.trades[0].entry_timestamp_ms == data[1].timestamp_ms
    assert result.trades[0].exit_timestamp_ms == data[2].timestamp_ms
    assert result.final_equity == Decimal("11000")


def test_fees_and_slippage_reduce_return() -> None:
    data = candles(["100", "100", "110"])
    free = run_ohlcv_backtest(
        data,
        lambda history: True,
        config=OhlcvBacktestConfig(fee_bps=Decimal("0"), slippage_bps=Decimal("0")),
    )
    costly = run_ohlcv_backtest(
        data,
        lambda history: True,
        config=OhlcvBacktestConfig(fee_bps=Decimal("10"), slippage_bps=Decimal("5")),
    )
    assert costly.final_equity < free.final_equity
    assert costly.trades[0].fees_paid > 0


def test_no_signal_keeps_initial_cash() -> None:
    result = run_ohlcv_backtest(candles(["100", "90"]), lambda history: False)
    assert result.final_equity == Decimal("10000")
    assert result.trades == ()


def test_requires_chronological_candles() -> None:
    data = candles(["100", "101"])
    with pytest.raises(ValueError, match="chronological"):
        run_ohlcv_backtest([data[1], data[0]], lambda history: False)


def test_rejects_invalid_cost_configuration() -> None:
    with pytest.raises(ValueError, match="fee_bps"):
        OhlcvBacktestConfig(fee_bps=Decimal("10000"))


def test_holdout_split_is_chronological_and_uses_timestamp_span() -> None:
    data = candles(["100", "101", "102", "103", "104", "105"])
    split = split_ohlcv_holdout(data)
    assert split.train and split.holdout
    assert split.train[-1].timestamp_ms < split.cutoff_timestamp_ms
    assert split.holdout[0].timestamp_ms >= split.cutoff_timestamp_ms
    assert split.train + split.holdout == tuple(data)


def test_rejects_invalid_candle_values_even_without_csv_loader() -> None:
    data = candles(["100", "101"])
    bad = OhlcvCandle(
        data[0].timestamp_ms,
        Decimal("100"),
        Decimal("99"),
        Decimal("98"),
        Decimal("101"),
        Decimal("1"),
    )
    with pytest.raises(ValueError, match="high is below"):
        run_ohlcv_backtest([bad, data[1]], lambda history: False)


def test_signal_only_receives_completed_history_before_next_open() -> None:
    data = candles(["100", "105", "110"])
    seen_lengths: list[int] = []

    def signal(history):
        seen_lengths.append(len(history))
        return True

    run_ohlcv_backtest(
        data,
        signal,
        config=OhlcvBacktestConfig(fee_bps=Decimal("0"), slippage_bps=Decimal("0")),
    )
    assert seen_lengths == [1, 2]


def test_rejects_missing_intervals_when_interval_is_declared() -> None:
    data = candles(["100", "101", "102"])
    data[2] = OhlcvCandle(
        data[2].timestamp_ms + 60_000,
        data[2].open,
        data[2].high,
        data[2].low,
        data[2].close,
        data[2].volume,
    )
    with pytest.raises(ValueError, match="missing intervals"):
        run_ohlcv_backtest(data, lambda history: False, interval_ms=60_000)


def test_dataset_runner_refuses_reported_gaps() -> None:
    data = candles(["100", "101"])
    dataset = OhlcvDataset(
        tuple(data), 60_000, ((data[0].timestamp_ms + 60_000, data[1].timestamp_ms + 60_000),)
    )
    with pytest.raises(ValueError, match="missing intervals"):
        run_ohlcv_dataset_backtest(dataset, lambda history: False)


def test_holdout_fits_only_train_and_keeps_train_as_indicator_warmup() -> None:

    data = candles(["100", "101", "102", "103", "104", "110"])
    fit_lengths: list[int] = []
    signal_history_lengths: list[int] = []

    def fit(train):
        fit_lengths.append(len(train))
        assert train[-1].timestamp_ms < data[4].timestamp_ms

        def frozen_signal(history):
            signal_history_lengths.append(len(history))
            assert history[0].timestamp_ms == data[0].timestamp_ms
            assert history[-1].timestamp_ms <= data[-1].timestamp_ms
            return True

        return frozen_signal

    result = run_ohlcv_holdout_backtest(
        data,
        fit,
        config=OhlcvBacktestConfig(fee_bps=Decimal("0"), slippage_bps=Decimal("0")),
        interval_ms=60_000,
    )
    assert fit_lengths == [4]
    assert result.split.train == tuple(data[:4])
    assert result.split.holdout == tuple(data[4:])
    assert signal_history_lengths == [4, 5]
    assert len(result.backtest.trades) == 1
    assert result.backtest.trades[0].entry_timestamp_ms == result.split.holdout[0].timestamp_ms


def test_holdout_rejects_gaps_before_fitting() -> None:
    data = candles(["100", "101", "102", "103", "104", "105"])
    data[3:] = [
        OhlcvCandle(c.timestamp_ms + 60_000, c.open, c.high, c.low, c.close, c.volume)
        for c in data[3:]
    ]
    fitted = False

    def fit(train):
        nonlocal fitted
        fitted = True
        return lambda history: False

    with pytest.raises(ValueError, match="missing intervals"):
        run_ohlcv_holdout_backtest(data, fit, interval_ms=60_000)
    assert not fitted


def test_rejects_invalid_initial_warmup_candle() -> None:
    data = candles(["100", "101"])
    invalid = OhlcvCandle(
        data[0].timestamp_ms - 60_000,
        Decimal("100"),
        Decimal("99"),
        Decimal("98"),
        Decimal("101"),
        Decimal("1"),
    )
    with pytest.raises(ValueError, match="initial_history candle 0: high is below"):
        run_ohlcv_backtest(
            data,
            lambda history: False,
            initial_history=[invalid],
            interval_ms=60_000,
        )


def test_rejects_non_contiguous_initial_warmup_history() -> None:
    data = candles(["100", "101"])
    warmup = OhlcvCandle(
        data[0].timestamp_ms - 120_000,
        Decimal("99"),
        Decimal("99"),
        Decimal("99"),
        Decimal("99"),
        Decimal("1"),
    )
    with pytest.raises(ValueError, match="not contiguous"):
        run_ohlcv_backtest(
            data,
            lambda history: False,
            initial_history=[warmup],
            interval_ms=60_000,
        )


def test_rejects_gaps_inside_initial_warmup_history() -> None:
    data = candles(["100", "101"])
    warmup = [
        OhlcvCandle(
            data[0].timestamp_ms - 180_000,
            Decimal("98"),
            Decimal("98"),
            Decimal("98"),
            Decimal("98"),
            Decimal("1"),
        ),
        OhlcvCandle(
            data[0].timestamp_ms - 60_000,
            Decimal("99"),
            Decimal("99"),
            Decimal("99"),
            Decimal("99"),
            Decimal("1"),
        ),
    ]
    with pytest.raises(ValueError, match="initial_history contains missing intervals"):
        run_ohlcv_backtest(
            data,
            lambda history: False,
            initial_history=warmup,
            interval_ms=60_000,
        )


def test_last_open_exit_precedes_final_close_liquidation() -> None:
    data = candles(["100", "100", "120"])
    data[-1] = OhlcvCandle(
        data[-1].timestamp_ms, Decimal(120), Decimal(120), Decimal(60), Decimal(60), Decimal(1)
    )
    result = run_ohlcv_backtest(
        data,
        lambda history: len(history) == 1,
        config=OhlcvBacktestConfig(fee_bps=Decimal(0), slippage_bps=Decimal(0)),
    )
    assert len(result.trades) == 1
    assert result.final_equity == Decimal(12000)
    assert result.max_drawdown == 0
