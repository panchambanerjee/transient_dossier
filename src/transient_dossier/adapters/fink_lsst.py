"""Fink LSST light-curve adapter (/api/v1/sources and /api/v1/fp)."""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Literal, Protocol

import httpx

from transient_dossier.adapters.raw_cache import read_raw_json, write_raw_json
from transient_dossier.models.lightcurve import LightCurvePoint
from transient_dossier.photometry import mjd_tai_to_mjd_utc

PointKind = Literal["detection", "forced"]

FINK_BASE_URL = "https://api.lsst.fink-portal.org"
SOURCES_PATH = "/api/v1/sources"
FP_PATH = "/api/v1/fp"
SCHEMA_PATH = "/api/v1/schema"
MAX_429_RETRIES = 3
DEFAULT_429_WAIT_SECONDS = 60.0

# Minimal light-curve columns (confirmed against /api/v1/schema during probe).
LIGHTCURVE_COLUMNS = (
    "r:diaSourceId",
    "r:midpointMjdTai",
    "r:psfFlux",
    "r:psfFluxErr",
    "r:band",
)


class RateLimitExceededError(RuntimeError):
    """Raised when Fink HTTP 429 retries are exhausted."""


class DownloadError(RuntimeError):
    """Raised for non-retryable Fink HTTP failures."""


class FinkHttpClient(Protocol):
    def post(
        self, url: str, *, json: dict[str, Any] | None = None
    ) -> httpx.Response: ...


def fetch_schema(
    endpoint: str,
    *,
    client: FinkHttpClient | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> Any:
    """POST /api/v1/schema for an endpoint; used before choosing columns."""
    owned = client is None
    http = client or httpx.Client(timeout=120.0)
    try:
        response = _request_with_retries(
            http,
            f"{FINK_BASE_URL}{SCHEMA_PATH}",
            payload={"endpoint": endpoint},
            sleep=sleep,
        )
        return response.json()
    finally:
        if owned and isinstance(http, httpx.Client):
            http.close()


def fetch_lightcurve(
    dia_object_id: str,
    *,
    data_dir: Path,
    client: FinkHttpClient | None = None,
    sleep: Callable[[float], None] = time.sleep,
    use_cache: bool = True,
    columns: Sequence[str] = LIGHTCURVE_COLUMNS,
) -> list[LightCurvePoint]:
    """Fetch Fink sources + forced photometry and normalize to LightCurvePoint."""
    owned = client is None
    http = client or httpx.Client(timeout=120.0)
    raw_dir = data_dir / "raw" / "fink"
    oid = str(dia_object_id)
    sources_path = raw_dir / f"{oid}_sources.json"
    fp_path = raw_dir / f"{oid}_fp.json"
    columns_csv = ",".join(columns)

    try:
        sources = _load_or_fetch(
            path=sources_path,
            use_cache=use_cache,
            url=f"{FINK_BASE_URL}{SOURCES_PATH}",
            payload={
                "diaObjectId": oid,
                "columns": columns_csv,
                "output-format": "json",
            },
            client=http,
            sleep=sleep,
        )
        forced = _load_or_fetch(
            path=fp_path,
            use_cache=use_cache,
            url=f"{FINK_BASE_URL}{FP_PATH}",
            payload={
                "diaObjectId": oid,
                "columns": columns_csv,
                "output-format": "json",
            },
            client=http,
            sleep=sleep,
        )
    finally:
        if owned and isinstance(http, httpx.Client):
            http.close()

    return normalize_fink_payloads(
        dia_object_id=oid, sources=sources, forced=forced
    )


def normalize_fink_payloads(
    *,
    dia_object_id: str,
    sources: Any,
    forced: Any,
) -> list[LightCurvePoint]:
    """Normalize Fink JSON payloads into LightCurvePoint rows."""
    points: list[LightCurvePoint] = []
    for row in _as_rows(sources):
        point = _row_to_point(dia_object_id, row, kind="detection")
        if point is not None:
            points.append(point)
    for row in _as_rows(forced):
        point = _row_to_point(dia_object_id, row, kind="forced")
        if point is not None:
            points.append(point)
    points.sort(key=lambda p: (p.mjd_utc, p.band, p.kind))
    return points


def _load_or_fetch(
    *,
    path: Path,
    use_cache: bool,
    url: str,
    payload: dict[str, Any],
    client: FinkHttpClient,
    sleep: Callable[[float], None],
) -> Any:
    if use_cache and path.exists():
        return read_raw_json(path)
    response = _request_with_retries(client, url, payload=payload, sleep=sleep)
    body: Any = response.json()
    write_raw_json(path, body, url=url, http_status=response.status_code)
    return body


def _request_with_retries(
    client: FinkHttpClient,
    url: str,
    *,
    payload: dict[str, Any],
    sleep: Callable[[float], None],
    max_retries: int = MAX_429_RETRIES,
    default_wait: float = DEFAULT_429_WAIT_SECONDS,
) -> httpx.Response:
    waits = 0
    while True:
        response = client.post(url, json=payload)
        if response.status_code == 429:
            if waits >= max_retries:
                raise RateLimitExceededError(
                    f"HTTP 429 after {max_retries} waits for {url}"
                )
            wait = _retry_after_seconds(response, default=default_wait)
            sleep(wait)
            waits += 1
            continue
        if response.status_code >= 400:
            raise DownloadError(
                f"HTTP {response.status_code} for {url}: {response.text[:200]}"
            )
        return response


def _retry_after_seconds(response: httpx.Response, *, default: float) -> float:
    raw = response.headers.get("Retry-After")
    if raw is None:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _as_rows(payload: Any) -> list[dict[str, Any]]:
    if payload is None:
        return []
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]
    if isinstance(payload, dict):
        if payload and all(isinstance(v, list) for v in payload.values()):
            keys = list(payload.keys())
            n = len(next(iter(payload.values())))
            return [{k: payload[k][i] for k in keys} for i in range(n)]
    return []


def _get(row: Mapping[str, Any], *keys: str) -> Any:
    for key in keys:
        if key in row and row[key] is not None:
            return row[key]
        # Fink sometimes returns unprefixed keys in JSON.
        short = key.split(":", 1)[-1]
        if short in row and row[short] is not None:
            return row[short]
    return None


def _row_to_point(
    dia_object_id: str,
    row: Mapping[str, Any],
    *,
    kind: PointKind,
) -> LightCurvePoint | None:
    mjd_tai = _get(row, "r:midpointMjdTai", "midpointMjdTai")
    flux = _get(row, "r:psfFlux", "psfFlux")
    flux_err = _get(row, "r:psfFluxErr", "psfFluxErr")
    band = _get(row, "r:band", "band")
    if mjd_tai is None or flux is None or flux_err is None or band is None:
        return None
    return LightCurvePoint(
        object_id=str(dia_object_id),
        survey="lsst",
        band=str(band),
        mjd_utc=mjd_tai_to_mjd_utc(float(mjd_tai)),
        flux=float(flux),
        flux_err=float(flux_err),
        kind=kind,
        available_at=None,
    )
