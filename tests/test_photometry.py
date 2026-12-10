"""Unit tests for photometry conversions (no network)."""

from __future__ import annotations

import math

import pytest

from transient_dossier.photometry import (
    ab_mag_to_njy,
    limiting_mag_to_njy,
    mjd_tai_to_mjd_utc,
)


def test_ab_mag_to_njy_matches_fink_zeropoint() -> None:
    # Fink docs use m = 31.4 - 2.5 log10(f_nJy); 31.4 ≈ 2.5 log10(3631e9).
    flux, _flux_err = ab_mag_to_njy(31.4, 0.0)
    assert flux == pytest.approx(1.0, rel=1e-4)
    flux20, err20 = ab_mag_to_njy(20.0, 0.1)
    assert flux20 > 0
    assert err20 == pytest.approx(abs(flux20) * (math.log(10.0) / 2.5) * 0.1)


def test_ab_mag_sign_from_isdiffpos() -> None:
    pos, _ = ab_mag_to_njy(18.0, 0.05, sign=1.0)
    neg, _ = ab_mag_to_njy(18.0, 0.05, sign=-1.0)
    assert pos == -neg


def test_limiting_mag_to_njy() -> None:
    flux, flux_err = limiting_mag_to_njy(20.0)
    assert flux > 0
    assert flux_err == flux / 5.0


def test_mjd_tai_to_mjd_utc_shifts() -> None:
    mjd_tai = 60000.0
    mjd_utc = mjd_tai_to_mjd_utc(mjd_tai)
    # UTC lags TAI by leap seconds (~37s in current era) => slightly smaller MJD.
    assert mjd_utc < mjd_tai
    assert abs((mjd_tai - mjd_utc) * 86400.0 - 37.0) < 1.0
