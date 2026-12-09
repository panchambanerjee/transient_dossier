"""DuckDB warehouse for versioned TNS public-object rows."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import duckdb

DELTA_RETENTION_DAYS = 14

TNS_COLUMNS: tuple[str, ...] = (
    "objid",
    "name_prefix",
    "name",
    "ra",
    "declination",
    "redshift",
    "typeid",
    "type",
    "reporting_groupid",
    "reporting_group",
    "source_groupid",
    "source_group",
    "discoverydate",
    "discoverymag",
    "discmagfilter",
    "filter",
    "reporters",
    "time_received",
    "internal_names",
    "Discovery_ADS_bibcode",
    "Class_ADS_bibcodes",
    "creationdate",
    "lastmodified",
)


@dataclass(frozen=True)
class MissingDaysReport:
    """Expected delta days that are absent from the ingest ledger."""

    missing: list[date]
    unrecoverable: list[date]


class TnsStore:
    """Persist TNS object versions and ingest ledger entries in DuckDB."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = duckdb.connect(str(self.db_path))
        self._ensure_schema()

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> TnsStore:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def _ensure_schema(self) -> None:
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS tns_ingest_files (
                filename TEXT PRIMARY KEY,
                sha256 TEXT NOT NULL,
                file_as_of TIMESTAMP NOT NULL,
                fetched_at TIMESTAMP NOT NULL,
                ingested_at TIMESTAMP NOT NULL,
                kind TEXT NOT NULL
            )
            """
        )
        column_defs = ",\n                ".join(
            f'"{col}" VARCHAR' for col in TNS_COLUMNS
        )
        self._conn.execute(
            f"""
            CREATE TABLE IF NOT EXISTS tns_object_versions (
                {column_defs},
                source_file TEXT NOT NULL,
                PRIMARY KEY (objid, lastmodified, source_file)
            )
            """
        )

    def has_ingested(self, filename: str) -> bool:
        row = self._conn.execute(
            "SELECT 1 FROM tns_ingest_files WHERE filename = ?",
            [filename],
        ).fetchone()
        return row is not None

    def full_file_as_of(self) -> datetime | None:
        row = self._conn.execute(
            """
            SELECT file_as_of
            FROM tns_ingest_files
            WHERE kind = 'full'
            ORDER BY file_as_of DESC
            LIMIT 1
            """
        ).fetchone()
        if row is None:
            return None
        value = row[0]
        if isinstance(value, datetime):
            return value.replace(tzinfo=None)
        return datetime.fromisoformat(str(value))

    def ingested_delta_dates(self) -> set[date]:
        rows = self._conn.execute(
            """
            SELECT filename
            FROM tns_ingest_files
            WHERE kind = 'delta'
            """
        ).fetchall()
        dates: set[date] = set()
        for (filename,) in rows:
            dates.add(_delta_date_from_filename(str(filename)))
        return dates

    def ingest_rows(
        self,
        *,
        filename: str,
        sha256: str,
        file_as_of: datetime,
        fetched_at: datetime,
        kind: str,
        rows: list[dict[str, str]],
    ) -> int:
        """Insert object versions for a file. Returns rows inserted (0 if duplicate)."""
        if self.has_ingested(filename):
            return 0

        before = self.count_versions()
        for row in rows:
            values = [_nullable(row.get(col, "")) for col in TNS_COLUMNS]
            self._conn.execute(
                f"""
                INSERT OR IGNORE INTO tns_object_versions (
                    {", ".join(f'"{c}"' for c in TNS_COLUMNS)},
                    source_file
                ) VALUES ({", ".join("?" for _ in TNS_COLUMNS)}, ?)
                """,
                [*values, filename],
            )
        inserted = self.count_versions() - before

        self._conn.execute(
            """
            INSERT INTO tns_ingest_files (
                filename, sha256, file_as_of, fetched_at, ingested_at, kind
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            [
                filename,
                sha256,
                file_as_of,
                fetched_at,
                datetime.now(timezone.utc).replace(tzinfo=None),
                kind,
            ],
        )
        return inserted

    def object_as_of(
        self, objid: str, as_of: datetime
    ) -> dict[str, Any] | None:
        """Return the latest object version with lastmodified <= as_of."""
        as_of_naive = as_of.replace(tzinfo=None) if as_of.tzinfo else as_of
        result = self._conn.execute(
            """
            SELECT *
            FROM tns_object_versions
            WHERE objid = ?
              AND CAST(lastmodified AS TIMESTAMP) <= CAST(? AS TIMESTAMP)
            QUALIFY ROW_NUMBER() OVER (
                PARTITION BY objid
                ORDER BY CAST(lastmodified AS TIMESTAMP) DESC
            ) = 1
            """,
            [objid, as_of_naive.isoformat(sep=" ")],
        )
        columns = [desc[0] for desc in result.description]
        row = result.fetchone()
        if row is None:
            return None
        return dict(zip(columns, row, strict=True))

    def count_versions(self) -> int:
        row = self._conn.execute(
            "SELECT COUNT(*) FROM tns_object_versions"
        ).fetchone()
        return int(row[0]) if row else 0

    def missing_days(
        self,
        *,
        today: date | None = None,
    ) -> MissingDaysReport:
        """Report expected delta days absent from the ledger."""
        today_utc = today or datetime.now(timezone.utc).date()
        full_as_of = self.full_file_as_of()
        if full_as_of is None:
            return MissingDaysReport(missing=[], unrecoverable=[])

        start = full_as_of.date() + timedelta(days=1)
        end = today_utc - timedelta(days=1)
        if start > end:
            return MissingDaysReport(missing=[], unrecoverable=[])

        present = self.ingested_delta_dates()
        expected: list[date] = []
        cursor = start
        while cursor <= end:
            expected.append(cursor)
            cursor += timedelta(days=1)

        missing = [d for d in expected if d not in present]
        retention_cutoff = today_utc - timedelta(days=DELTA_RETENTION_DAYS)
        unrecoverable = [d for d in missing if d < retention_cutoff]
        return MissingDaysReport(missing=missing, unrecoverable=unrecoverable)


def _delta_date_from_filename(filename: str) -> date:
    # tns_public_objects_YYYYMMDD.csv.zip
    stem = filename.removesuffix(".csv.zip")
    ymd = stem.rsplit("_", 1)[-1]
    return datetime.strptime(ymd, "%Y%m%d").date()


def _nullable(value: str) -> str | None:
    return value if value != "" else None


def delta_filename_for(day: date) -> str:
    return f"tns_public_objects_{day.strftime('%Y%m%d')}.csv.zip"
