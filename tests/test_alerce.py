"""Fixture-only tests for the ALeRCE light-curve adapter."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, cast

import pytest

from transient_dossier.adapters.alerce import (
    fetch_lightcurve,
    normalize_alerce_payloads,
)
from transient_dossier.photometry import ab_mag_to_njy

FIXTURES = Path(__file__).parent / "fixtures" / "alerce"
OID = "ZTF18abbuksn"


@pytest.fixture
def lightcurve() -> dict[str, Any]:
    return cast(
        dict[str, Any],
        json.loads((FIXTURES / f"{OID}_lightcurve.json").read_text(encoding="utf-8")),
    )


@pytest.fixture
def forced() -> list[dict[str, Any]]:
    return cast(
        list[dict[str, Any]],
        json.loads((FIXTURES / f"{OID}_forced.json").read_text(encoding="utf-8")),
    )


def test_normalize_kinds_and_available_at(
    lightcurve: dict[str, Any], forced: list[dict[str, Any]]
) -> None:
    points = normalize_alerce_payloads(
        oid=OID, survey="ztf", lightcurve=lightcurve, forced=forced
    )
    kinds = {p.kind for p in points}
    assert kinds == {"detection", "non-detection", "forced"}
    assert all(p.available_at is None for p in points)
    assert all(p.survey == "ztf" for p in points)
    assert all(p.object_id == OID for p in points)
    assert any(p.band == "r" for p in points)

    nondets = [p for p in points if p.kind == "non-detection"]
    assert nondets
    assert all(p.flux is None and p.flux_err is None for p in nondets)
    assert all(
        p.upper_limit_flux_njy is not None and p.upper_limit_flux_njy > 0
        for p in nondets
    )

    measured = [p for p in points if p.kind != "non-detection"]
    assert measured
    assert all(p.flux is not None and p.flux_err is not None for p in measured)
    assert all(p.upper_limit_flux_njy is None for p in measured)


def test_detection_flux_matches_ab_conversion(lightcurve: dict[str, Any]) -> None:
    det = lightcurve["detections"][0]
    points = normalize_alerce_payloads(
        oid=OID, survey="ztf", lightcurve={"detections": [det]}, forced=[]
    )
    assert len(points) == 1
    expected, expected_err = ab_mag_to_njy(
        float(det["magpsf"]),
        float(det["sigmapsf"]),
        sign=-1.0 if float(det["isdiffpos"]) < 0 else 1.0,
    )
    assert points[0].flux == pytest.approx(expected)
    assert points[0].flux_err == pytest.approx(expected_err)


def test_fetch_uses_cache_without_network(
    tmp_path: Path,
    lightcurve: dict[str, Any],
    forced: list[dict[str, Any]],
) -> None:
    raw = tmp_path / "raw" / "alerce" / "ztf"
    raw.mkdir(parents=True)
    (raw / f"{OID}_lightcurve.json").write_text(
        json.dumps(lightcurve), encoding="utf-8"
    )
    (raw / f"{OID}_forced.json").write_text(json.dumps(forced), encoding="utf-8")

    class _Boom:
        def query_lightcurve(self, *args: Any, **kwargs: Any) -> Any:
            raise AssertionError("network should not be used when cache exists")

        def query_forced_photometry(self, *args: Any, **kwargs: Any) -> Any:
            raise AssertionError("network should not be used when cache exists")

    points = fetch_lightcurve(
        OID, "ztf", data_dir=tmp_path, client=_Boom(), use_cache=True
    )
    assert len(points) >= 3


def test_survey_required() -> None:
    with pytest.raises(ValueError, match="survey"):
        fetch_lightcurve(OID, "atlas", data_dir=Path("/tmp"))  # type: ignore[arg-type]
