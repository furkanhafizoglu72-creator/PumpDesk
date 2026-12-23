"""Contracts for strict historical OHLCV CSV ingestion."""
from __future__ import annotations

from io import StringIO

import pytest

from pumpgrok.backtest.ohlcv_csv import read_ohlcv_csv

HEADER = "timestamp,open,high,low,close,volume\n"


def test_reads_epoch_seconds_and_reports_missing_intervals() -> None:
    source = StringIO(HEADER + "1735689600,100,105,99,103,12.5\n" + "1735689720,103,108,102,107,8\n")
    dataset = read_ohlcv_csv(source, interval_seconds=60)
    assert len(dataset.candles) == 2
    assert dataset.candles[0].timestamp_ms == 1_735_689_600_000
    assert str(dataset.candles[0].open) == "100"
    assert dataset.missing_intervals == ((1_735_689_660_000, 1_735_689_720_000),)


def test_accepts_epoch_milliseconds_and_optional_column_order() -> None:
    source = StringIO("volume,close,timestamp,low,open,high\n2,101,1735689600000,99,100,102\n")
    dataset = read_ohlcv_csv(source, interval_seconds=60)
    assert dataset.candles[0].timestamp_ms == 1_735_689_600_000


@pytest.mark.parametrize(
    ("rows", "message"),
    [
        ("1735689600,100,99,98,101,1\n", "high is below"),
        ("1735689600,100,105,101,102,1\n", "low is above"),
        ("1735689600,0,105,99,101,1\n", "prices must be positive"),
        ("1735689600,100,105,99,101,-1\n", "volume must be non-negative"),
        ("1735689600,100,105,99,101,NaN\n", "volume must be finite"),
    ],
)
def test_rejects_invalid_market_data(rows: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        read_ohlcv_csv(StringIO(HEADER + rows), interval_seconds=60)


def test_rejects_duplicate_and_out_of_order_timestamps() -> None:
    duplicate = HEADER + "1735689600,100,105,99,101,1\n1735689600,100,105,99,101,1\n"
    out_of_order = HEADER + "1735689660,100,105,99,101,1\n1735689600,100,105,99,101,1\n"
    with pytest.raises(ValueError, match="duplicate"):
        read_ohlcv_csv(StringIO(duplicate), interval_seconds=60)
    with pytest.raises(ValueError, match="out of order"):
        read_ohlcv_csv(StringIO(out_of_order), interval_seconds=60)


def test_rejects_missing_columns_empty_data_and_bad_interval() -> None:
    with pytest.raises(ValueError, match="missing required columns"):
        read_ohlcv_csv(StringIO("timestamp,open,close\n"), interval_seconds=60)
    with pytest.raises(ValueError, match="no candle rows"):
        read_ohlcv_csv(StringIO(HEADER), interval_seconds=60)
    with pytest.raises(ValueError, match="positive integer"):
        read_ohlcv_csv(StringIO(HEADER), interval_seconds=0)


def test_rejects_unaligned_timestamp() -> None:
    with pytest.raises(ValueError, match="not aligned"):
        read_ohlcv_csv(StringIO(HEADER + "1735689601,100,105,99,101,1\n"), interval_seconds=60)


def test_reads_binance_archive_microsecond_timestamps() -> None:
    from pumpgrok.backtest.ohlcv_csv import read_binance_klines_csv
    row = "1735689600000000,100,105,99,103,12.5,1735693199999999,1250,42,6,600,0\n"
    dataset = read_binance_klines_csv(StringIO(row), interval_seconds=3600)
    assert dataset.candles[0].timestamp_ms == 1_735_689_600_000
    assert str(dataset.candles[0].volume) == "12.5"


@pytest.mark.parametrize("field_count", [5, 6, 11, 13])
def test_rejects_binance_rows_with_wrong_field_count(field_count: int) -> None:
    from pumpgrok.backtest.ohlcv_csv import read_binance_klines_csv

    fields = ["1735689600000", "100", "105", "99", "103", "12.5"]
    fields.extend(["0"] * max(0, field_count - len(fields)))
    with pytest.raises(ValueError, match="exactly 12 fields"):
        read_binance_klines_csv(StringIO(",".join(fields[:field_count]) + "\\n"), interval_seconds=60)
