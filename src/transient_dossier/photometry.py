"""Photometry unit conversions (Python-only; never by the LLM)."""

from __future__ import annotations

import math

from astropy.time import Time

# AB zero point: mag = -2.5 log10(f_Jy / 3631)
# In nanojansky: f_nJy = 3631e9 * 10^(-0.4 m)  <=>  m = 31.4 - 2.5 log10(f_nJy)
AB_JY_ZEROPOINT = 3631.0
NJY_PER_JY = 1.0e9


def ab_mag_to_njy(
    mag: float, mag_err: float, *, sign: float = 1.0
) -> tuple[float, float]:
    """Convert AB magnitude (+ optional sign) to flux in nanojansky."""
    flux = sign * AB_JY_ZEROPOINT * NJY_PER_JY * (10.0 ** (-0.4 * mag))
    # σ_f = |f| * (ln 10 / 2.5) * σ_m  == |f| * 0.4 * ln(10) * σ_m
    flux_err = abs(flux) * (math.log(10.0) / 2.5) * mag_err
    return flux, flux_err


def limiting_mag_to_njy(diffmaglim: float) -> float:
    """Convert a limiting magnitude to a positive upper-limit flux in nJy."""
    flux, _ = ab_mag_to_njy(diffmaglim, 0.0, sign=1.0)
    return flux


def mjd_tai_to_mjd_utc(mjd_tai: float) -> float:
    """Convert an MJD expressed on the TAI scale to MJD on the UTC scale."""
    return float(Time(mjd_tai, format="mjd", scale="tai").utc.mjd)
