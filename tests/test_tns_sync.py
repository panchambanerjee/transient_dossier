"""Fixture-only tests for the TNS sync adapter (no live network)."""

from __future__ import annotations

import io
import zipfile
from datetime import date, datetime
from pathlib import Path

import httpx
import pytest

from transient_dossier.adapters.tns import (
    FULL_FILENAME,
    RateLimitExceededError,
    TnsHttpDownloader,
    parse_metadata_line,
    parse_tns_csv_text,
    parse_tns_zip,
    sync_tns,
)
from transient_dossier.config import TnsCredentials
from transient_dossier.store.tns import TnsStore, delta_filename_for

FIXTURES = Path(__file__).parent / "fixtures" / "tns"


def _credentials() -> TnsCredentials:
    return TnsCredentials(bot_id=1, bot_name="test_bot", api_key="test-key")


def _zip_bytes(csv_text: str, member_name: str = "objects.csv") -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        zf.writestr(member_name, csv_text)
    return buffer.getvalue()


@pytest.fixture
def full_csv() -> str:
    return (FIXTURES / "sample_full.csv").read_text(encoding="utf-8")


@pytest.fixture
def delta_csv() -> str:
    return (FIXTURES / "sample_delta.csv").read_text(encoding="utf-8")


def test_parse_metadata_full_and_delta() -> None:
    assert parse_metadata_line("2025-01-10 00:00:00") == datetime(
        2025, 1, 10, 0, 0, 0
    )
    assert parse_metadata_line(
        "2025-01-11 00:00:00 - 23:59:59"
    ) == datetime(2025, 1, 11, 23, 59, 59)


def test_parse_csv_skips_metadata_line(full_csv: str, delta_csv: str) -> None:
    full = parse_tns_csv_text(full_csv, kind="full")
    assert full.kind == "full"
    assert full.file_as_of == datetime(2025, 1, 10, 0, 0, 0)
    assert len(full.rows) == 2
    assert full.rows[0]["objid"] == "1001"
    assert full.rows[0]["name"] == "2099zz"

    delta = parse_tns_csv_text(delta_csv, kind="delta")
    assert delta.kind == "delta"
    assert delta.file_as_of == datetime(2025, 1, 11, 23, 59, 59)
    assert len(delta.rows) == 1
    assert delta.rows[0]["name_prefix"] == "SN"


def test_as_of_after_delta_update(
    tmp_path: Path, full_csv: str, delta_csv: str
) -> None:
    store = TnsStore(tmp_path / "tns.duckdb")
    full = parse_tns_csv_text(full_csv, kind="full")
    delta = parse_tns_csv_text(delta_csv, kind="delta")

    store.ingest_rows(
        filename=FULL_FILENAME,
        sha256="a" * 64,
        file_as_of=full.file_as_of,
        fetched_at=datetime(2025, 1, 10, 1, 0, 0),
        kind="full",
        rows=full.rows,
    )
    store.ingest_rows(
        filename=delta_filename_for(date(2025, 1, 11)),
        sha256="b" * 64,
        file_as_of=delta.file_as_of,
        fetched_at=datetime(2025, 1, 12, 1, 0, 0),
        kind="delta",
        rows=delta.rows,
    )

    before = store.object_as_of("1001", datetime(2025, 1, 10, 12, 0, 0))
    assert before is not None
    assert before["name_prefix"] == "AT"
    assert before["ra"] == "10.0"

    after = store.object_as_of("1001", datetime(2025, 1, 11, 16, 0, 0))
    assert after is not None
    assert after["name_prefix"] == "SN"
    assert after["ra"] == "10.1"
    store.close()


def test_ingest_idempotent(tmp_path: Path, full_csv: str) -> None:
    store = TnsStore(tmp_path / "tns.duckdb")
    parsed = parse_tns_csv_text(full_csv, kind="full")
    first = store.ingest_rows(
        filename=FULL_FILENAME,
        sha256="a" * 64,
        file_as_of=parsed.file_as_of,
        fetched_at=datetime(2025, 1, 10, 1, 0, 0),
        kind="full",
        rows=parsed.rows,
    )
    second = store.ingest_rows(
        filename=FULL_FILENAME,
        sha256="a" * 64,
        file_as_of=parsed.file_as_of,
        fetched_at=datetime(2025, 1, 10, 2, 0, 0),
        kind="full",
        rows=parsed.rows,
    )
    assert first == 2
    assert second == 0
    assert store.count_versions() == 2
    store.close()


def test_missing_days_report(tmp_path: Path, full_csv: str) -> None:
    store = TnsStore(tmp_path / "tns.duckdb")
    parsed = parse_tns_csv_text(full_csv, kind="full")
    store.ingest_rows(
        filename=FULL_FILENAME,
        sha256="a" * 64,
        file_as_of=parsed.file_as_of,
        fetched_at=datetime(2025, 1, 10, 1, 0, 0),
        kind="full",
        rows=parsed.rows,
    )
    report = store.missing_days(today=date(2025, 1, 14))
    assert report.missing == [
        date(2025, 1, 11),
        date(2025, 1, 12),
        date(2025, 1, 13),
    ]
    assert report.unrecoverable == []
    store.close()


def test_missing_days_unrecoverable(tmp_path: Path, full_csv: str) -> None:
    store = TnsStore(tmp_path / "tns.duckdb")
    # Backdate full dump so expected deltas include a day older than 14d.
    parsed = parse_tns_csv_text(full_csv, kind="full")
    store.ingest_rows(
        filename=FULL_FILENAME,
        sha256="a" * 64,
        file_as_of=datetime(2025, 1, 1, 0, 0, 0),
        fetched_at=datetime(2025, 1, 1, 1, 0, 0),
        kind="full",
        rows=parsed.rows,
    )
    report = store.missing_days(today=date(2025, 1, 20))
    assert date(2025, 1, 2) in report.missing
    assert date(2025, 1, 2) in report.unrecoverable
    assert date(2025, 1, 19) in report.missing
    assert date(2025, 1, 19) not in report.unrecoverable
    store.close()


def _scripted_transport(
    statuses: list[int], body: bytes
) -> tuple[httpx.MockTransport, list[int]]:
    calls = [0]
    remaining = list(statuses)

    def handler(request: httpx.Request) -> httpx.Response:
        calls[0] += 1
        status = remaining.pop(0) if remaining else 200
        if status == 429:
            return httpx.Response(
                429, headers={"Retry-After": "0"}, request=request
            )
        if status == 200:
            return httpx.Response(200, content=body, request=request)
        return httpx.Response(status, request=request)

    return httpx.MockTransport(handler), calls


def test_429_retries_then_succeeds(full_csv: str) -> None:
    body = _zip_bytes(full_csv)
    transport, calls = _scripted_transport([429, 429, 200], body)
    sleeps: list[float] = []
    client = httpx.Client(transport=transport)
    downloader = TnsHttpDownloader(
        _credentials(),
        client=client,
        sleep=sleeps.append,
        default_wait_seconds=0.0,
    )
    data, status = downloader.download("https://example.test/full.zip")
    assert status == 200
    assert data == body
    assert len(sleeps) == 2
    assert calls[0] == 3
    client.close()


def test_429_exhausted_raises(full_csv: str) -> None:
    body = _zip_bytes(full_csv)
    transport, calls = _scripted_transport([429, 429, 429, 429], body)
    sleeps: list[float] = []
    client = httpx.Client(transport=transport)
    downloader = TnsHttpDownloader(
        _credentials(),
        client=client,
        sleep=sleeps.append,
        max_429_retries=3,
        default_wait_seconds=0.0,
    )
    with pytest.raises(RateLimitExceededError):
        downloader.download("https://example.test/full.zip")
    assert len(sleeps) == 3
    assert calls[0] == 4
    client.close()


class _MapDownloader:
    def __init__(self, mapping: dict[str, bytes]) -> None:
        self.mapping = mapping
        self.calls: list[str] = []

    def download(self, url: str) -> tuple[bytes, int]:
        self.calls.append(url)
        filename = url.rsplit("/", 1)[-1]
        if filename not in self.mapping:
            from transient_dossier.adapters.tns import DownloadError

            raise DownloadError(f"HTTP 404 for {url}")
        return self.mapping[filename], 200


def test_sync_twice_no_duplicate_rows(
    tmp_path: Path, full_csv: str, delta_csv: str
) -> None:
    data_dir = tmp_path / "data"
    mapping = {
        FULL_FILENAME: _zip_bytes(full_csv),
        delta_filename_for(date(2025, 1, 11)): _zip_bytes(delta_csv),
    }
    downloader = _MapDownloader(mapping)
    first = sync_tns(
        credentials=_credentials(),
        data_dir=data_dir,
        downloader=downloader,
        today=date(2025, 1, 12),
    )
    assert FULL_FILENAME in first.files_fetched
    assert first.rows_inserted == 3  # 2 full + 1 delta

    second = sync_tns(
        credentials=_credentials(),
        data_dir=data_dir,
        downloader=downloader,
        today=date(2025, 1, 12),
    )
    assert second.files_fetched == []
    assert second.rows_inserted == 0

    with TnsStore(data_dir / "warehouse" / "tns.duckdb") as store:
        assert store.count_versions() == 3
        assert store.missing_days(today=date(2025, 1, 12)).missing == []


def test_sync_reports_missing_day(
    tmp_path: Path, full_csv: str, delta_csv: str
) -> None:
    data_dir = tmp_path / "data"
    mapping = {
        FULL_FILENAME: _zip_bytes(full_csv),
        # deliberately omit 2025-01-12
        delta_filename_for(date(2025, 1, 11)): _zip_bytes(delta_csv),
    }
    summary = sync_tns(
        credentials=_credentials(),
        data_dir=data_dir,
        downloader=_MapDownloader(mapping),
        today=date(2025, 1, 13),
    )
    assert date(2025, 1, 12) in summary.missing_days


def test_parse_tns_zip(full_csv: str) -> None:
    parsed = parse_tns_zip(_zip_bytes(full_csv), kind="full")
    assert len(parsed.rows) == 2
