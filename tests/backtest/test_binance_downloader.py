from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from download_binance_klines import archive_url, expected_sha256, month_range  # noqa: E402


def test_month_range_is_inclusive_across_year_boundary() -> None:
    assert month_range("2020-11", "2021-02") == (
        "2020-11", "2020-12", "2021-01", "2021-02"
    )


def test_month_range_rejects_reverse_range() -> None:
    with pytest.raises(ValueError, match="after"):
        month_range("2021-02", "2021-01")


def test_archive_url_is_canonical() -> None:
    assert archive_url("btcusdt", "1h", "2024-03").endswith(
        "/BTCUSDT/1h/BTCUSDT-1h-2024-03.zip"
    )


def test_archive_url_rejects_path_injection() -> None:
    with pytest.raises(ValueError):
        archive_url("../BTCUSDT", "1h", "2024-03")


def test_checksum_parser_accepts_binance_sidecar_format() -> None:
    digest = hashlib.sha256(b"archive").hexdigest()
    assert expected_sha256(f"{digest}  BTCUSDT-1h-2024-03.zip", "BTCUSDT-1h-2024-03.zip") == digest


def test_checksum_parser_rejects_missing_filename() -> None:
    with pytest.raises(ValueError, match="no valid"):
        expected_sha256("0" * 64 + "  OTHER.zip", "BTCUSDT.zip")
