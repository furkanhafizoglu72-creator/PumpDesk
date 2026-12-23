from __future__ import annotations

import hashlib
import io
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import download_binance_klines as downloader  # noqa: E402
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


def _zip_bytes(member_name: str, payload: bytes) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(member_name, payload)
    return buffer.getvalue()


def test_download_archive_verifies_and_atomically_extracts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    filename = "BTCUSDT-1h-2024-03.zip"
    payload = b"1735689600000,100,105,99,103,1,1735693199999,1,1,1,1,0\\n"
    archive = _zip_bytes(filename.removesuffix(".zip") + ".csv", payload)
    digest = hashlib.sha256(archive).hexdigest()
    monkeypatch.setattr(downloader, "fetch_bytes", lambda url: archive if url.endswith(".zip") else f"{digest}  {filename}\\n".encode())

    extracted = downloader.download_archive("BTCUSDT", "1h", "2024-03", tmp_path)

    assert extracted.read_bytes() == payload
    assert (extracted.parent / filename).read_bytes() == archive
    assert not list(tmp_path.rglob("*.tmp"))


def test_download_archive_rejects_unsafe_zip_before_persisting(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    filename = "BTCUSDT-1h-2024-03.zip"
    archive = _zip_bytes("../escape.csv", b"bad")
    digest = hashlib.sha256(archive).hexdigest()
    monkeypatch.setattr(downloader, "fetch_bytes", lambda url: archive if url.endswith(".zip") else f"{digest}  {filename}\\n".encode())

    with pytest.raises(ValueError, match="unsafe ZIP member"):
        downloader.download_archive("BTCUSDT", "1h", "2024-03", tmp_path)

    assert not list(tmp_path.rglob("*.zip"))
    assert not list(tmp_path.rglob("*.csv"))
    assert not list(tmp_path.rglob("*.tmp"))
