# ADR 0003: Light-curve points, flux units, and available_at

## Status

Accepted

## Context

Observer-aware follow-up needs photometric time series from ALeRCE (ZTF/LSST) and Fink (Rubin/LSST) in one shape. Snapshot filtering depends on when a datum was *available*, not only when it was observed. The ALeRCE Python client also warns that the default ZTF backend will move from `legacy` to `multisurvey`.

## Decision

### Normalized model

All adapters emit `LightCurvePoint` with fields: `object_id`, `survey`, `band`, `mjd_utc`, `flux`, `flux_err`, `upper_limit_flux_njy`, `kind` (`detection` / `non-detection` / `forced`), and `available_at`.

`flux` / `flux_err` are **difference-image flux** in nanojansky (nJy) for both ZTF and Rubin: flux relative to the reference/template image, not total source flux. Negative values are valid (ZTF `isdiffpos` < 0, or negative Rubin `psfFlux`).

For `kind="non-detection"`, `flux` and `flux_err` must be `None` and `upper_limit_flux_njy` holds the positive limiting flux. For other kinds, `flux` / `flux_err` are required and `upper_limit_flux_njy` is `None`. A Pydantic model validator enforces this.

### Flux unit: nanojansky (nJy)

Fink/Rubin difference-image `psfFlux` is already in nJy. ZTF magnitudes from ALeRCE are converted with the AB relation:

\[
f_{\mathrm{nJy}} = s \cdot 3631 \times 10^{9} \times 10^{-0.4 m},\quad
\sigma_f = |f| \cdot \frac{\ln 10}{2.5}\,\sigma_m
= |f| \cdot 0.4 \ln 10 \cdot \sigma_m
\]

where \(s\) is `isdiffpos` (\(+1\) / \(-1\)).

Non-detections convert ALeRCE `diffmaglim` to `upper_limit_flux_njy` (no `flux` / `flux_err`). ALeRCE documents `diffmaglim` as a **5-sigma** limiting magnitude in the difference image ([Non Detection Response](https://alerce.readthedocs.io/en/latest/models/non_detection.html); also [Detection Response](https://alerce.readthedocs.io/en/latest/models/detection.html) for the same field on detections).

Fink `midpointMjdTai` is converted from the TAI scale to UTC MJD via Astropy before storage in `mjd_utc`.

### ALeRCE backend: `ztf_backend="multisurvey"`

Construct `Alerce(ztf_backend="multisurvey")` and always pass `survey="ztf"` or `survey="lsst"`. Multisurvey is the upcoming default; pinning it avoids the legacy `FutureWarning` and matches the fixtures recorded for tests. Do not call object summaries, magstats, or classifier probabilities—only light-curve and forced-photometry endpoints.

### `available_at`

Set `available_at` only when a source provides an explicit per-point release/publish timestamp.

- ALeRCE light-curve / forced responses expose observation `mjd`, not a broker release time.
- Fink `/api/v1/sources` and `/api/v1/fp` schemas (probed via `/api/v1/schema`) expose `midpointMjdTai` and fluxes/bands, not a per-point broker release field.

Therefore both adapters leave `available_at` empty (`None`). Do **not** invent a value from fetch time or observation MJD.

## Consequences

As-of filtering that depends on broker release time cannot yet use these points until a real release timestamp is available from a source. Observation-time analyses use `mjd_utc`. Callers must treat `kind="non-detection"` via `upper_limit_flux_njy`, not as a flux with an error bar. Raw JSON caches under `data/raw/alerce/` and `data/raw/fink/` remain the audit trail for when we fetched payloads.
