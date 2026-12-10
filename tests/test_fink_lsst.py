"""Fixture-only tests for the Fink LSST light-curve adapter."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, cast

import httpx
import pytest

from transient_dossier.adapters.fink_lsst import (
    LIGHTCURVE_COLUMNS,
    RateLimitExceededError,
    fetch_lightcurve,
    normalize_fink_payloads,
)
from transient_dossier.photometry import mjd_tai_to_mjd_utc

FIXTURES = Path(__file__).parent / "fixtures" / "fink"
OID = "313761043604045880"


@pytest.fixture
def sources() -> list[dict[str, Any]]:
    return cast(
        list[dict[str, Any]],
        json.loads((FIXTURES / f"{OID}_sources.json").read_text(encoding="utf-8")),
    )


@pytest.fixture
def forced() -> list[dict[str, Any]]:
    return cast(
        list[dict[str, Any]],
        json.loads((FIXTURES / f"{OID}_fp.json").read_text(encoding="utf-8")),
    )


def test_schema_fixtures_include_lightcurve_fields() -> None:
    sources_schema = (FIXTURES / "schema_api_v1_sources.json").read_text(
        encoding="utf-8"
    )
    fp_schema = (FIXTURES / "schema_api_v1_fp.json").read_text(encoding="utf-8")
    for needle in ("midpointMjdTai", "psfFlux", "psfFluxErr", "band"):
        assert needle in sources_schema
        assert needle in fp_schema
    # No broker release timestamp for per-point available_at.
    assert "brokerStart" not in sources_schema
    assert "brokerStart" not in fp_schema


def test_normalize_tai_to_utc_and_kinds(
    sources: list[dict[str, Any]], forced: list[dict[str, Any]]
) -> None:
    points = normalize_fink_payloads(
        dia_object_id=OID, sources=sources, forced=forced
    )
    assert {p.kind for p in points} == {"detection", "forced"}
    assert all(p.survey == "lsst" for p in points)
    assert all(p.available_at is None for p in points)
    assert all(p.object_id == OID for p in points)

    first_src = sources[0]
    expected_mjd = mjd_tai_to_mjd_utc(float(first_src["r:midpointMjdTai"]))
    expected_flux = float(first_src["r:psfFlux"])
    match = next(
        p
        for p in points
        if p.kind == "detection"
        and p.flux is not None
        and abs(p.flux - expected_flux) < 1e-6
    )
    assert match.band == first_src["r:band"]
    assert match.mjd_utc == pytest.approx(expected_mjd)
    assert match.flux_err == pytest.approx(float(first_src["r:psfFluxErr"]))
    assert all(p.upper_limit_flux_njy is None for p in points)


def test_fetch_uses_cache_without_network(
    tmp_path: Path,
    sources: list[dict[str, Any]],
    forced: list[dict[str, Any]],
) -> None:
    raw = tmp_path / "raw" / "fink"
    raw.mkdir(parents=True)
    (raw / f"{OID}_sources.json").write_text(json.dumps(sources), encoding="utf-8")
    (raw / f"{OID}_fp.json").write_text(json.dumps(forced), encoding="utf-8")

    class _Boom:
        def post(
            self, url: str, *, json: dict[str, Any] | None = None
        ) -> httpx.Response:
            raise AssertionError("network should not be used when cache exists")

    points = fetch_lightcurve(
        OID, data_dir=tmp_path, client=_Boom(), use_cache=True
    )
    assert len(points) == len(sources) + len(forced)


def test_429_retries_then_fails() -> None:
    calls = {"n": 0}

    class _Always429:
        def post(
            self, url: str, *, json: dict[str, Any] | None = None
        ) -> httpx.Response:
            calls["n"] += 1
            request = httpx.Request("POST", url)
            return httpx.Response(
                429, headers={"Retry-After": "0"}, request=request
            )

    with pytest.raises(RateLimitExceededError):
        fetch_lightcurve(
            OID,
            data_dir=Path("/tmp/unused"),
            client=_Always429(),
            use_cache=False,
            sleep=lambda _s: None,
            columns=LIGHTCURVE_COLUMNS,
        )
    assert calls["n"] == 4  # initial + 3 waits
