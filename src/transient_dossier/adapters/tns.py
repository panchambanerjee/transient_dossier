"""TNS staged public-objects CSV adapter (network I/O)."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import time
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Protocol

import httpx

from transient_dossier.config import TnsCredentials, tns_marker
from transient_dossier.store.tns import (
    DELTA_RETENTION_DAYS,
    TnsStore,
    delta_filename_for,
)

TNS_CSV_BASE_URL = (
    "https://www.wis-tns.org/sites/default/files/tns_public_objects/"
)
FULL_FILENAME = "tns_public_objects.csv.zip"
MAX_429_RETRIES = 3
DEFAULT_429_WAIT_SECONDS = 60.0

_FULL_AS_OF_RE = re.compile(
    r"^\"?(?P<ts>\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\"?\s*$"
)
# TNS delta metadata is typically "YYYY-MM-DD HH:MM:SS - HH:MM:SS".
_DELTA_AS_OF_RE = re.compile(
    r"^\"?(?P<start_date>\d{4}-\d{2}-\d{2})\s+"
    r"(?P<start_time>\d{2}:\d{2}:\d{2})\s*-\s*"
    r"(?:(?P<end_date>\d{4}-\d{2}-\d{2})\s+)?"
    r"(?P<end_time>\d{2}:\d{2}:\d{2})\"?\s*$"
)


class RateLimitExceededError(RuntimeError):
    """Raised when HTTP 429 retries are exhausted."""


class DownloadError(RuntimeError):
    """Raised for non-retryable download failures."""


@dataclass(frozen=True)
class ParsedTnsCsv:
    """Parsed staged TNS CSV contents."""

    file_as_of: datetime
    rows: list[dict[str, str]]
    kind: str  # "full" | "delta"


@dataclass
class SyncSummary:
    """Result of a sync run."""

    files_fetched: list[str] = field(default_factory=list)
    rows_inserted: int = 0
    missing_days: list[date] = field(default_factory=list)
    unrecoverable_days: list[date] = field(default_factory=list)


class HttpDownloader(Protocol):
    def download(self, url: str) -> tuple[bytes, int]:
        """Return response body and HTTP status for a successful download."""


class TnsHttpDownloader:
    """Download TNS staged CSV zips with bot marker + API key."""

    def __init__(
        self,
        credentials: TnsCredentials,
        *,
        client: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
        max_429_retries: int = MAX_429_RETRIES,
        default_wait_seconds: float = DEFAULT_429_WAIT_SECONDS,
    ) -> None:
        self._credentials = credentials
        self._client = client
        self._owns_client = client is None
        self._sleep = sleep
        self._max_429_retries = max_429_retries
        self._default_wait_seconds = default_wait_seconds

    def close(self) -> None:
        if self._owns_client and self._client is not None:
            self._client.close()

    def _get_client(self) -> httpx.Client:
        if self._client is None:
            self._client = httpx.Client(timeout=120.0)
        return self._client

    def download(self, url: str) -> tuple[bytes, int]:
        headers = {"User-Agent": tns_marker(self._credentials)}
        data = {"api_key": self._credentials.api_key}
        waits = 0
        while True:
            response = self._get_client().post(url, headers=headers, data=data)
            if response.status_code == 429:
                if waits >= self._max_429_retries:
                    raise RateLimitExceededError(
                        f"HTTP 429 after {self._max_429_retries} waits for {url}"
                    )
                wait_seconds = _retry_after_seconds(
                    response, default=self._default_wait_seconds
                )
                self._sleep(wait_seconds)
                waits += 1
                continue
            if response.status_code == 404:
                raise DownloadError(f"HTTP 404 for {url}")
            if response.status_code >= 400:
                raise DownloadError(
                    f"HTTP {response.status_code} for {url}: {response.text[:200]}"
                )
            return response.content, response.status_code


def _retry_after_seconds(
    response: httpx.Response, *, default: float
) -> float:
    raw = response.headers.get("Retry-After")
    if raw is None:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def parse_tns_csv_text(text: str, *, kind: str | None = None) -> ParsedTnsCsv:
    """Parse a staged TNS CSV where line 1 is metadata, line 2 is the header."""
    lines = text.splitlines()
    if len(lines) < 2:
        raise ValueError("TNS CSV must include a metadata line and a header line")

    file_as_of = parse_metadata_line(lines[0])
    reader = csv.DictReader(io.StringIO("\n".join(lines[1:])))
    rows = [{k: (v if v is not None else "") for k, v in row.items()} for row in reader]
    resolved_kind = kind or ("delta" if " - " in lines[0] else "full")
    return ParsedTnsCsv(file_as_of=file_as_of, rows=rows, kind=resolved_kind)


def parse_metadata_line(line: str) -> datetime:
    """Parse the non-header first line of a staged TNS CSV."""
    stripped = line.strip().strip(",")
    full_match = _FULL_AS_OF_RE.match(stripped)
    if full_match:
        return datetime.strptime(full_match.group("ts"), "%Y-%m-%d %H:%M:%S")
    delta_match = _DELTA_AS_OF_RE.match(stripped)
    if delta_match:
        end_date = delta_match.group("end_date") or delta_match.group("start_date")
        end = f"{end_date} {delta_match.group('end_time')}"
        return datetime.strptime(end, "%Y-%m-%d %H:%M:%S")
    raise ValueError(f"Unrecognized TNS CSV metadata line: {line!r}")


def parse_tns_zip(data: bytes, *, kind: str | None = None) -> ParsedTnsCsv:
    """Parse the single CSV member inside a staged TNS zip."""
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        names = [n for n in zf.namelist() if n.lower().endswith(".csv")]
        if not names:
            raise ValueError("TNS zip contains no CSV member")
        with zf.open(names[0]) as handle:
            text = handle.read().decode("utf-8")
    return parse_tns_csv_text(text, kind=kind)


def write_raw_zip(
    raw_dir: Path,
    filename: str,
    data: bytes,
    *,
    url: str,
    http_status: int,
    fetched_at: datetime | None = None,
) -> tuple[Path, str, datetime]:
    """Write an immutable raw zip and fetch sidecar; never overwrite different bytes."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    zip_path = raw_dir / filename
    fetched = fetched_at or datetime.now(timezone.utc)
    digest = hashlib.sha256(data).hexdigest()
    if zip_path.exists():
        existing = zip_path.read_bytes()
        if existing != data:
            raise FileExistsError(
                "Refusing to overwrite existing raw zip with different bytes: "
                f"{zip_path}"
            )
    else:
        zip_path.write_bytes(data)

    sidecar = {
        "fetched_at": fetched.astimezone(timezone.utc).isoformat(),
        "url": url,
        "sha256": digest,
        "http_status": http_status,
    }
    sidecar_path = Path(str(zip_path) + ".fetch.json")
    if not sidecar_path.exists():
        sidecar_path.write_text(json.dumps(sidecar, indent=2) + "\n", encoding="utf-8")
    return zip_path, digest, fetched.replace(tzinfo=None)


def sync_tns(
    *,
    credentials: TnsCredentials,
    data_dir: Path,
    downloader: HttpDownloader | None = None,
    today: date | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> SyncSummary:
    """Download full (once) then daily deltas; ingest into DuckDB; report gaps."""
    raw_dir = data_dir / "raw" / "tns"
    db_path = data_dir / "warehouse" / "tns.duckdb"
    today_utc = today or datetime.now(timezone.utc).date()
    summary = SyncSummary()

    owned_downloader: TnsHttpDownloader | None = None
    if downloader is None:
        owned_downloader = TnsHttpDownloader(credentials, sleep=sleep)
        downloader = owned_downloader

    try:
        with TnsStore(db_path) as store:
            if not store.has_ingested(FULL_FILENAME):
                url = TNS_CSV_BASE_URL + FULL_FILENAME
                local_zip = raw_dir / FULL_FILENAME
                if local_zip.exists():
                    data = local_zip.read_bytes()
                    status = 200
                    digest = hashlib.sha256(data).hexdigest()
                    fetched_at = _read_fetched_at(local_zip) or datetime.now(
                        timezone.utc
                    ).replace(tzinfo=None)
                else:
                    data, status = downloader.download(url)
                    _, digest, fetched_at = write_raw_zip(
                        raw_dir,
                        FULL_FILENAME,
                        data,
                        url=url,
                        http_status=status,
                    )
                    summary.files_fetched.append(FULL_FILENAME)
                parsed = parse_tns_zip(data, kind="full")
                summary.rows_inserted += store.ingest_rows(
                    filename=FULL_FILENAME,
                    sha256=digest,
                    file_as_of=parsed.file_as_of,
                    fetched_at=fetched_at,
                    kind="full",
                    rows=parsed.rows,
                )

            full_as_of = store.full_file_as_of()
            if full_as_of is None:
                return summary

            start = full_as_of.date() + timedelta(days=1)
            end = today_utc - timedelta(days=1)
            day = start
            while day <= end:
                filename = delta_filename_for(day)
                if store.has_ingested(filename):
                    day += timedelta(days=1)
                    continue

                url = TNS_CSV_BASE_URL + filename
                local_zip = raw_dir / filename
                try:
                    if local_zip.exists():
                        data = local_zip.read_bytes()
                        status = 200
                        digest = hashlib.sha256(data).hexdigest()
                        fetched_at = _read_fetched_at(local_zip) or datetime.now(
                            timezone.utc
                        ).replace(tzinfo=None)
                    else:
                        data, status = downloader.download(url)
                        _, digest, fetched_at = write_raw_zip(
                            raw_dir,
                            filename,
                            data,
                            url=url,
                            http_status=status,
                        )
                        summary.files_fetched.append(filename)
                    parsed = parse_tns_zip(data, kind="delta")
                    summary.rows_inserted += store.ingest_rows(
                        filename=filename,
                        sha256=digest,
                        file_as_of=parsed.file_as_of,
                        fetched_at=fetched_at,
                        kind="delta",
                        rows=parsed.rows,
                    )
                except DownloadError:
                    # Missing on server (e.g. 404) — continue and report later.
                    pass
                day += timedelta(days=1)

            report = store.missing_days(today=today_utc)
            summary.missing_days = report.missing
            summary.unrecoverable_days = report.unrecoverable
    finally:
        if owned_downloader is not None:
            owned_downloader.close()

    return summary


def format_sync_summary(summary: SyncSummary) -> str:
    """Human-readable sync summary for CLI output."""
    lines = [
        f"files_fetched: {len(summary.files_fetched)}",
        f"rows_inserted: {summary.rows_inserted}",
        "missing_days: "
        + (", ".join(d.isoformat() for d in summary.missing_days) or "(none)"),
    ]
    if summary.unrecoverable_days:
        lines.append(
            "unrecoverable_days (older than "
            f"{DELTA_RETENTION_DAYS}d retention): "
            + ", ".join(d.isoformat() for d in summary.unrecoverable_days)
        )
        lines.append(
            "A new full public-objects dump is required to recover those gaps."
        )
    if summary.files_fetched:
        lines.append("fetched: " + ", ".join(summary.files_fetched))
    return "\n".join(lines)


def _read_fetched_at(zip_path: Path) -> datetime | None:
    sidecar = Path(str(zip_path) + ".fetch.json")
    if not sidecar.exists():
        return None
    payload = json.loads(sidecar.read_text(encoding="utf-8"))
    raw = payload.get("fetched_at")
    if not raw:
        return None
    return datetime.fromisoformat(raw).replace(tzinfo=None)
