"""Unit tests for photometry conversions (no network)."""

from __future__ import annotations

import math

import pytest
from pydantic import ValidationError

from transient_dossier.models.lightcurve import LightCurvePoint
from transient_dossier.photometry import (
    ab_mag_to_njy,
    limiting_mag_to_njy,
    mjd_tai_to_mjd_utc,
)


def test_ab_mag_to_njy_matches_fink_zeropoint() -> None:
    # Fink docs use m = 31.4 - 2.5 log10(f_nJy); 31.4 ≈ 2.5 log10(3631e9).
    flux, _flux_err = ab_mag_to_njy(31.4, 0.0)
    assert flux == pytest.approx(1.0, rel=1e-4)


def test_ab_mag_23_9_is_1000_njy() -> None:
    flux, _ = ab_mag_to_njy(23.9, 0.0)
    assert flux == pytest.approx(1000.0, rel=1e-4)


def test_flux_err_fraction_for_0_1_mag() -> None:
    flux, flux_err = ab_mag_to_njy(20.0, 0.1)
    # σ_f / |f| = 0.4 * ln(10) * mag_err ≈ 0.0921 for mag_err=0.1
    expected_frac = 0.4 * math.log(10.0) * 0.1
    assert flux_err / abs(flux) == pytest.approx(expected_frac, rel=1e-6)
    assert expected_frac == pytest.approx(0.0921034037, rel=1e-4)


def test_ab_mag_sign_from_isdiffpos() -> None:
    pos, _ = ab_mag_to_njy(18.0, 0.05, sign=1.0)
    neg, _ = ab_mag_to_njy(18.0, 0.05, sign=-1.0)
    assert pos == -neg


def test_limiting_mag_to_njy() -> None:
    limit = limiting_mag_to_njy(20.0)
    assert limit > 0
    expected, _ = ab_mag_to_njy(20.0, 0.0)
    assert limit == pytest.approx(expected)


def test_non_detection_with_flux_rejected_by_validator() -> None:
    with pytest.raises(ValidationError, match="non-detection"):
        LightCurvePoint(
            object_id="ZTF18abbuksn",
            survey="ztf",
            band="r",
            mjd_utc=60000.0,
            flux=1000.0,
            flux_err=100.0,
            upper_limit_flux_njy=None,
            kind="non-detection",
        )


def test_mjd_tai_to_mjd_utc_shifts() -> None:
    mjd_tai = 60000.0
    mjd_utc = mjd_tai_to_mjd_utc(mjd_tai)
    # UTC lags TAI by leap seconds (~37s in current era) => slightly smaller MJD.
    assert mjd_utc < mjd_tai
    assert abs((mjd_tai - mjd_utc) * 86400.0 - 37.0) < 1.0
