# ADR 0003: Light-curve points, flux units, and available_at

## Status

Accepted

## Context

Observer-aware follow-up needs photometric time series from ALeRCE (ZTF/LSST) and Fink (Rubin/LSST) in one shape. Snapshot filtering depends on when a datum was *available*, not only when it was observed. The ALeRCE Python client also warns that the default ZTF backend will move from `legacy` to `multisurvey`.

## Decision

### Normalized model

All adapters emit `LightCurvePoint` with fields: `object_id`, `survey`, `band`, `mjd_utc`, `flux`, `flux_err`, `kind` (`detection` / `non-detection` / `forced`), and `available_at`.

### Flux unit: nanojansky (nJy)

Fink/Rubin `psfFlux` is already in nJy. ZTF magnitudes from ALeRCE are converted with the AB relation:

\[
f_{\mathrm{nJy}} = s \cdot 3631 \times 10^{9} \times 10^{-0.4 m},\quad
\sigma_f = |f| \cdot \frac{\ln 10}{2.5}\,\sigma_m
\]

where \(s\) is `isdiffpos` (\(+1\) / \(-1\)). Non-detections use `diffmaglim` as a positive 5σ limiting flux with \(\sigma_f = f/5\).

Fink `midpointMjdTai` is converted from the TAI scale to UTC MJD via Astropy before storage in `mjd_utc`.

### ALeRCE backend: `ztf_backend="multisurvey"`

Construct `Alerce(ztf_backend="multisurvey")` and always pass `survey="ztf"` or `survey="lsst"`. Multisurvey is the upcoming default; pinning it avoids the legacy `FutureWarning` and matches the fixtures recorded for tests. Do not call object summaries, magstats, or classifier probabilities—only light-curve and forced-photometry endpoints.

### `available_at`

Set `available_at` only when a source provides an explicit per-point release/publish timestamp.

- ALeRCE light-curve / forced responses expose observation `mjd`, not a broker release time.
- Fink `/api/v1/sources` and `/api/v1/fp` schemas (probed via `/api/v1/schema`) expose `midpointMjdTai` and fluxes/bands, not a per-point broker release field.

Therefore both adapters leave `available_at` empty (`None`). Do **not** invent a value from fetch time or observation MJD.

## Consequences

As-of filtering that depends on broker release time cannot yet use these points until a real release timestamp is available from a source. Observation-time analyses use `mjd_utc`. Raw JSON caches under `data/raw/alerce/` and `data/raw/fink/` remain the audit trail for when we fetched payloads.
