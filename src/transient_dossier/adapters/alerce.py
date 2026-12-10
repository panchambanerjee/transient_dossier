"""ALeRCE light-curve adapter (ZTF / LSST via alerce client)."""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, Literal, Protocol

from alerce.core import Alerce

from transient_dossier.adapters.raw_cache import read_raw_json, write_raw_json
from transient_dossier.models.lightcurve import LightCurvePoint
from transient_dossier.photometry import ab_mag_to_njy, limiting_mag_to_njy

SurveyName = Literal["ztf", "lsst"]
FID_TO_BAND = {1: "g", 2: "r", 3: "i"}
MAX_429_RETRIES = 3
DEFAULT_429_WAIT_SECONDS = 60.0


class RateLimitExceededError(RuntimeError):
    """Raised when ALeRCE retries on rate limiting are exhausted."""


class AlerceClient(Protocol):
    def query_lightcurve(
        self, oid: str, *, format: str, survey: str
    ) -> Any: ...

    def query_forced_photometry(
        self, oid: str, *, format: str, survey: str
    ) -> Any: ...


def make_alerce_client() -> Alerce:
    """Build an ALeRCE client pinned to the multisurvey ZTF backend."""
    return Alerce(ztf_backend="multisurvey")


def fetch_lightcurve(
    oid: str,
    survey: SurveyName,
    *,
    data_dir: Path,
    client: AlerceClient | None = None,
    sleep: Callable[[float], None] = time.sleep,
    use_cache: bool = True,
) -> list[LightCurvePoint]:
    """Fetch and normalize ALeRCE light-curve + forced points for one object."""
    if survey not in ("ztf", "lsst"):
        raise ValueError(f"survey must be 'ztf' or 'lsst', got {survey!r}")

    owned = client is None
    alerce = client or make_alerce_client()
    raw_dir = data_dir / "raw" / "alerce" / survey
    lc_path = raw_dir / f"{oid}_lightcurve.json"
    fp_path = raw_dir / f"{oid}_forced.json"

    try:
        lightcurve = _load_or_query(
            path=lc_path,
            use_cache=use_cache,
            url=f"alerce://query_lightcurve/{survey}/{oid}",
            query=lambda: _call_with_retries(
                lambda: alerce.query_lightcurve(oid, format="json", survey=survey),
                sleep=sleep,
            ),
            extra_meta={"ztf_backend": "multisurvey", "endpoint": "query_lightcurve"},
        )
        forced = _load_or_query(
            path=fp_path,
            use_cache=use_cache,
            url=f"alerce://query_forced_photometry/{survey}/{oid}",
            query=lambda: _call_with_retries(
                lambda: alerce.query_forced_photometry(
                    oid, format="json", survey=survey
                ),
                sleep=sleep,
            ),
            extra_meta={
                "ztf_backend": "multisurvey",
                "endpoint": "query_forced_photometry",
            },
        )
    finally:
        # Alerce client has no close(); owned flag kept for API symmetry.
        _ = owned

    return normalize_alerce_payloads(
        oid=oid,
        survey=survey,
        lightcurve=lightcurve,
        forced=forced,
    )


def normalize_alerce_payloads(
    *,
    oid: str,
    survey: SurveyName,
    lightcurve: Mapping[str, Any] | list[Any],
    forced: Mapping[str, Any] | list[Any],
) -> list[LightCurvePoint]:
    """Normalize cached/raw ALeRCE JSON into LightCurvePoint rows."""
    points: list[LightCurvePoint] = []
    detections, non_detections = _split_lightcurve(lightcurve)
    for row in detections:
        point = _detection_point(oid, survey, row)
        if point is not None:
            points.append(point)
    for row in non_detections:
        point = _non_detection_point(oid, survey, row)
        if point is not None:
            points.append(point)
    for row in _as_row_list(forced):
        point = _forced_point(oid, survey, row)
        if point is not None:
            points.append(point)
    points.sort(key=lambda p: (p.mjd_utc, p.band, p.kind))
    return points


def _load_or_query(
    *,
    path: Path,
    use_cache: bool,
    url: str,
    query: Callable[[], Any],
    extra_meta: dict[str, Any],
) -> Any:
    if use_cache and path.exists():
        return read_raw_json(path)
    payload = query()
    write_raw_json(
        path,
        payload,
        url=url,
        http_status=200,
        extra_meta=extra_meta,
    )
    return payload


def _call_with_retries(
    fn: Callable[[], Any],
    *,
    sleep: Callable[[float], None],
    max_retries: int = MAX_429_RETRIES,
    default_wait: float = DEFAULT_429_WAIT_SECONDS,
) -> Any:
    waits = 0
    while True:
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001 - broker clients raise varied types
            if not _is_rate_limit_error(exc):
                raise
            if waits >= max_retries:
                raise RateLimitExceededError(
                    f"ALeRCE rate limited after {max_retries} waits"
                ) from exc
            sleep(default_wait)
            waits += 1


def _is_rate_limit_error(exc: BaseException) -> bool:
    text = str(exc).lower()
    if "429" in text or "too many requests" in text or "rate limit" in text:
        return True
    status = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    return status == 429


def _split_lightcurve(
    lightcurve: Mapping[str, Any] | list[Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if isinstance(lightcurve, list):
        return _as_row_list(lightcurve), []
    detections = _as_row_list(
        lightcurve.get("detections")
        or lightcurve.get("detection")
        or []
    )
    non_detections = _as_row_list(
        lightcurve.get("non_detections")
        or lightcurve.get("non_detection")
        or []
    )
    return detections, non_detections


def _as_row_list(payload: Any) -> list[dict[str, Any]]:
    if payload is None:
        return []
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]
    if isinstance(payload, dict):
        # Some clients wrap rows under a single key.
        for key in ("detections", "non_detections", "forced_photometry", "items"):
            if key in payload and isinstance(payload[key], list):
                return _as_row_list(payload[key])
        # Or a column-oriented mapping.
        if payload and all(isinstance(v, list) for v in payload.values()):
            keys = list(payload.keys())
            n = len(next(iter(payload.values())))
            return [{k: payload[k][i] for k in keys} for i in range(n)]
    return []


def _band_from_row(row: Mapping[str, Any]) -> str | None:
    band_name = row.get("band_name")
    if isinstance(band_name, str) and band_name:
        return band_name
    if "band" in row and row["band"] is not None:
        band = row["band"]
        if isinstance(band, str) and not band.isdigit():
            return band
        if isinstance(band, (int, float)) or (isinstance(band, str) and band.isdigit()):
            return FID_TO_BAND.get(int(band))
    fid = row.get("fid")
    if fid is not None:
        return FID_TO_BAND.get(int(fid))
    return None


def _mjd_from_row(row: Mapping[str, Any]) -> float | None:
    for key in ("mjd", "mjd_utc"):
        if row.get(key) is not None:
            return float(row[key])
    return None


def _isdiffpos_sign(row: Mapping[str, Any]) -> float:
    raw = row.get("isdiffpos")
    if raw is None:
        return 1.0
    if isinstance(raw, str):
        lowered = raw.strip().lower()
        if lowered in {"t", "true", "1", "+"}:
            return 1.0
        if lowered in {"f", "false", "-1", "-"}:
            return -1.0
    value = float(raw)
    return -1.0 if value < 0 else 1.0


def _detection_point(
    oid: str, survey: SurveyName, row: Mapping[str, Any]
) -> LightCurvePoint | None:
    band = _band_from_row(row)
    mjd = _mjd_from_row(row)
    mag = row.get("magpsf", row.get("mag"))
    mag_err = row.get("sigmapsf", row.get("e_mag", row.get("magerr")))
    if band is None or mjd is None or mag is None or mag_err is None:
        return None
    flux, flux_err = ab_mag_to_njy(
        float(mag), float(mag_err), sign=_isdiffpos_sign(row)
    )
    return LightCurvePoint(
        object_id=str(oid),
        survey=survey,
        band=band,
        mjd_utc=mjd,
        flux=flux,
        flux_err=flux_err,
        kind="detection",
        available_at=None,
    )


def _non_detection_point(
    oid: str, survey: SurveyName, row: Mapping[str, Any]
) -> LightCurvePoint | None:
    band = _band_from_row(row)
    mjd = _mjd_from_row(row)
    lim = row.get("diffmaglim")
    if band is None or mjd is None or lim is None:
        return None
    return LightCurvePoint(
        object_id=str(oid),
        survey=survey,
        band=band,
        mjd_utc=mjd,
        flux=None,
        flux_err=None,
        upper_limit_flux_njy=limiting_mag_to_njy(float(lim)),
        kind="non-detection",
        available_at=None,
    )


def _forced_point(
    oid: str, survey: SurveyName, row: Mapping[str, Any]
) -> LightCurvePoint | None:
    band = _band_from_row(row)
    mjd = _mjd_from_row(row)
    mag = row.get("mag", row.get("magpsf"))
    mag_err = row.get("e_mag", row.get("sigmapsf", row.get("magerr")))
    if band is None or mjd is None or mag is None or mag_err is None:
        return None
    flux, flux_err = ab_mag_to_njy(
        float(mag), float(mag_err), sign=_isdiffpos_sign(row)
    )
    return LightCurvePoint(
        object_id=str(oid),
        survey=survey,
        band=band,
        mjd_utc=mjd,
        flux=flux,
        flux_err=flux_err,
        kind="forced",
        available_at=None,
    )
