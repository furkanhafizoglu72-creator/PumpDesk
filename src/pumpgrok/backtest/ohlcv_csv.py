"""Strict, offline OHLCV CSV ingestion for historical candle backtests.

The loader deliberately performs no network access, resampling, forward-filling,
or gap repair. Input timestamps are Unix seconds or milliseconds; callers must
supply the expected candle interval so missing bars can be reported explicitly.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from io import StringIO
from pathlib import Path
from typing import TextIO

_REQUIRED_COLUMNS = ("timestamp", "open", "high", "low", "close", "volume")


@dataclass(frozen=True, slots=True)
class OhlcvCandle:
    timestamp_ms: int
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal


@dataclass(frozen=True, slots=True)
class OhlcvDataset:
    candles: tuple[OhlcvCandle, ...]
    interval_ms: int
    missing_intervals: tuple[tuple[int, int], ...]


def _decimal(value: str, *, row: int, column: str) -> Decimal:
    try:
        number = Decimal(value)
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"row {row}: invalid {column}={value!r}") from exc
    if not number.is_finite():
        raise ValueError(f"row {row}: {column} must be finite")
    return number


def _timestamp_ms(value: str, *, row: int) -> int:
    try:
        raw = Decimal(value)
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"row {row}: invalid timestamp={value!r}") from exc
    if not raw.is_finite() or raw != raw.to_integral_value() or raw <= 0:
        raise ValueError(f"row {row}: timestamp must be a positive integer epoch")
    stamp = int(raw)
    if stamp < 100_000_000_000:
        stamp *= 1000
    elif stamp >= 100_000_000_000_000:
        if stamp >= 100_000_000_000_000_000 or stamp % 1000:
            raise ValueError(f"row {row}: unsupported timestamp precision")
        stamp //= 1000
    return stamp


def read_ohlcv_csv(source: Path | str | TextIO, *, interval_seconds: int) -> OhlcvDataset:
    """Read and validate chronological candles; report gaps without repairing them."""
    if type(interval_seconds) is not int or interval_seconds <= 0:
        raise ValueError("interval_seconds must be a positive integer")
    interval_ms = interval_seconds * 1000
    close_source = not hasattr(source, "read")
    if close_source:
        with Path(source).open("r", encoding="utf-8-sig", newline="") as handle:
            return _read_ohlcv_handle(handle, interval_ms)
    return _read_ohlcv_handle(source, interval_ms)  # type: ignore[arg-type]\n\n\ndef _read_ohlcv_handle(handle: TextIO, interval_ms: int) -> OhlcvDataset:\n    try:\n        reader = csv.DictReader(handle)  # type: ignore[arg-type]
        if reader.fieldnames is None:
            raise ValueError("CSV is empty or has no header")
        names = tuple(name.strip().lower() for name in reader.fieldnames)
        if len(set(names)) != len(names):
            raise ValueError("CSV contains duplicate column names")
        missing = sorted(set(_REQUIRED_COLUMNS) - set(names))
        if missing:
            raise ValueError(f"CSV missing required columns: {', '.join(missing)}")
        candles: list[OhlcvCandle] = []
        previous_ts: int | None = None
        for row_number, raw in enumerate(reader, start=2):
            row = {str(key).strip().lower(): (value or "").strip() for key, value in raw.items() if key}
            if None in raw:
                raise ValueError(f"row {row_number}: too many CSV fields")
            ts = _timestamp_ms(row.get("timestamp", ""), row=row_number)
            if previous_ts is not None and ts <= previous_ts:
                reason = "duplicate" if ts == previous_ts else "out of order"
                raise ValueError(f"row {row_number}: timestamp is {reason}")
            values = {
                key: _decimal(row.get(key, ""), row=row_number, column=key)
                for key in ("open", "high", "low", "close", "volume")
            }
            if any(values[key] <= 0 for key in ("open", "high", "low", "close")):
                raise ValueError(f"row {row_number}: OHLC prices must be positive")
            if values["volume"] < 0:
                raise ValueError(f"row {row_number}: volume must be non-negative")
            if values["high"] < max(values["open"], values["close"], values["low"]):
                raise ValueError(f"row {row_number}: high is below another OHLC value")
            if values["low"] > min(values["open"], values["close"], values["high"]):
                raise ValueError(f"row {row_number}: low is above another OHLC value")
            if ts % interval_ms:
                raise ValueError(f"row {row_number}: timestamp is not aligned to interval")
            candles.append(OhlcvCandle(timestamp_ms=ts, **values))
            previous_ts = ts
        if not candles:
            raise ValueError("CSV contains no candle rows")
        gaps = tuple(
            (left.timestamp_ms + interval_ms, right.timestamp_ms)
            for left, right in zip(candles, candles[1:])
            if right.timestamp_ms - left.timestamp_ms > interval_ms
        )
        return OhlcvDataset(tuple(candles), interval_ms, gaps)



def read_binance_klines_csv(
    source: Path | str | TextIO, *, interval_seconds: int
) -> OhlcvDataset:
    """Read Binance's headerless 12-column kline CSV, including 2025+ µs timestamps."""
    close_source = not hasattr(source, "read")
    if close_source:
        with Path(source).open("r", encoding="utf-8-sig", newline="") as handle:
            return _read_binance_handle(handle, interval_seconds)\n    return _read_binance_handle(source, interval_seconds)  # type: ignore[arg-type]\n\n\ndef _read_binance_handle(handle: TextIO, interval_seconds: int) -> OhlcvDataset:\n    try:\n        reader = csv.reader(handle)  # type: ignore[arg-type]
        normalized = StringIO()
        writer = csv.writer(normalized, lineterminator="\n")
        writer.writerow(_REQUIRED_COLUMNS)
        found = False
        for row_number, row in enumerate(reader, start=1):
            if not row:
                continue
            if len(row) != 12:
                raise ValueError(
                    f"row {row_number}: Binance kline row must have exactly 12 fields, got {len(row)}"
                )
            writer.writerow(row[:6])
            found = True
        if not found:
            raise ValueError("Binance kline CSV contains no candle rows")
        normalized.seek(0)
        return read_ohlcv_csv(normalized, interval_seconds=interval_seconds)
