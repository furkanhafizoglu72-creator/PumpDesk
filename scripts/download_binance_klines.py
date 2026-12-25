#!/usr/bin/env python3
"""Download verified monthly Binance Spot kline archives for selected symbols.

Example:
  python scripts/download_binance_klines.py --symbols BTCUSDT ETHUSDT SOLUSDT \
      --interval 1h --start-month 2020-01 --end-month 2026-11 --output data/ohlcv

Archives and SHA-256 checksum sidecars are fetched from Binance's public data
host. ZIP members are extracted only after checksum and path validation.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import re
import ssl
import zipfile
from pathlib import Path, PurePosixPath
from urllib.request import getproxies, proxy_bypass

import httpx

BASE_URL = "https://data.binance.vision/data/spot/monthly/klines"
_SYMBOL = re.compile(r"^[A-Z0-9]{5,20}$")
_INTERVAL = re.compile(r"^(1s|1m|3m|5m|15m|30m|1h|2h|4h|6h|8h|12h|1d|3d|1w|1mo)$")
_MONTH = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def month_range(start: str, end: str) -> tuple[str, ...]:
    if not _MONTH.fullmatch(start) or not _MONTH.fullmatch(end):
        raise ValueError("months must use YYYY-MM format")
    sy, sm = map(int, start.split("-"))
    ey, em = map(int, end.split("-"))
    if (sy, sm) > (ey, em):
        raise ValueError("start month must not be after end month")
    result: list[str] = []
    year, month = sy, sm
    while (year, month) <= (ey, em):
        result.append(f"{year:04d}-{month:02d}")
        month += 1
        if month == 13:
            year, month = year + 1, 1
    return tuple(result)


def archive_url(symbol: str, interval: str, month: str) -> str:
    symbol, interval = symbol.upper(), interval.lower()
    if not _SYMBOL.fullmatch(symbol):
        raise ValueError(f"invalid symbol: {symbol!r}")
    if not _INTERVAL.fullmatch(interval):
        raise ValueError(f"unsupported interval: {interval!r}")
    if not _MONTH.fullmatch(month):
        raise ValueError("month must use YYYY-MM format")
    filename = f"{symbol}-{interval}-{month}.zip"
    return f"{BASE_URL}/{symbol}/{interval}/{filename}"


def expected_sha256(checksum_text: str, filename: str) -> str:
    for line in checksum_text.splitlines():
        parts = line.strip().split()
        if len(parts) >= 2 and parts[-1].lstrip("*") == filename:
            digest = parts[0]
        else:
            continue
        if re.fullmatch(r"[0-9a-fA-F]{64}", digest):
            return digest.lower()
    raise ValueError(f"no valid SHA-256 checksum found for {filename}")


def fetch_bytes(url: str, *, timeout: int = 60) -> bytes:
    if not url.startswith(BASE_URL + "/"):
        raise ValueError("only Binance Spot archives are supported")
    response = httpx.get(
        url,
        timeout=timeout,
        proxy=None if proxy_bypass("data.binance.vision") else getproxies().get("https"),
        follow_redirects=False,
        verify=ssl.create_default_context(),
        headers={"User-Agent": "PumpDesk-historical-data/1.0"},
    )
    response.raise_for_status()
    return response.content


def download_archive(symbol: str, interval: str, month: str, output: Path) -> Path:
    url = archive_url(symbol, interval, month)
    filename = url.rsplit("/", 1)[-1]
    output.mkdir(parents=True, exist_ok=True)
    archive = fetch_bytes(url)
    checksum_text = fetch_bytes(url + ".CHECKSUM").decode("ascii")
    expected = expected_sha256(checksum_text, filename)
    actual = hashlib.sha256(archive).hexdigest()
    if actual != expected:
        raise ValueError(f"checksum mismatch for {filename}: expected {expected}, got {actual}")
    destination = output / symbol.upper() / interval.lower() / month
    destination.mkdir(parents=True, exist_ok=True)
    zip_path = destination / filename
    extracted = destination / f"{symbol.upper()}-{interval.lower()}-{month}.csv"
    temporary_zip = zip_path.with_suffix(zip_path.suffix + ".tmp")
    temporary_csv = extracted.with_suffix(extracted.suffix + ".tmp")
    try:
        # Validate the archive in memory before replacing any previously good files.
        with zipfile.ZipFile(io.BytesIO(archive)) as zf:
            members = [m for m in zf.infolist() if not m.is_dir()]
            if not members:
                raise ValueError(f"archive {filename} is empty")
            for member in members:
                path = PurePosixPath(member.filename)
                if path.is_absolute() or ".." in path.parts:
                    raise ValueError(f"unsafe ZIP member path: {member.filename!r}")
            csv_members = [m for m in members if m.filename.lower().endswith(".csv")]
            if len(csv_members) != 1:
                raise ValueError(
                    f"expected exactly one CSV in {filename}, found {len(csv_members)}"
                )
            with zf.open(csv_members[0]) as source, temporary_csv.open("wb") as target:
                while chunk := source.read(1024 * 1024):
                    target.write(chunk)
        temporary_zip.write_bytes(archive)
        temporary_zip.replace(zip_path)
        temporary_csv.replace(extracted)
    finally:
        temporary_zip.unlink(missing_ok=True)
        temporary_csv.unlink(missing_ok=True)
    return extracted


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbols", nargs="+", required=True, help="e.g. BTCUSDT ETHUSDT SOLUSDT")
    parser.add_argument("--interval", default="1h", help="Binance kline interval; default: 1h")
    parser.add_argument("--start-month", required=True, help="inclusive YYYY-MM")
    parser.add_argument("--end-month", required=True, help="inclusive YYYY-MM")
    parser.add_argument("--output", type=Path, default=Path("data/ohlcv"))
    args = parser.parse_args()
    months = month_range(args.start_month, args.end_month)
    for symbol in args.symbols:
        for month in months:
            try:
                path = download_archive(symbol, args.interval, month, args.output)
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code == 404:
                    print(f"SKIP (archive unavailable): {symbol} {args.interval} {month}")
                    continue
                raise
            print(f"OK {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
