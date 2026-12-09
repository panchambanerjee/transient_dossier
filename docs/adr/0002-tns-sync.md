# ADR 0002: TNS staged CSV sync

## Status

Accepted

## Context

TNS publishes a full public-objects CSV daily and daily delta zips retained for about two weeks. Downloads require a `tns_marker` User-Agent; bot downloads also submit an API key. The project needs a local, time-aware copy so later snapshot/as-of queries never depend on live TNS calls in tests or agent runs.

## Decision

- Implement `tdx tns sync` using bot credentials from `.env` (`TNS_BOT_ID`, `TNS_BOT_NAME`, `TNS_API_KEY`).
- Download `tns_public_objects.csv.zip` once, then daily `tns_public_objects_YYYYMMDD.csv.zip` files only (no hourly deltas).
- Keep each raw zip byte-for-byte under `data/raw/tns/`, with a `.fetch.json` sidecar recording fetch time, URL, sha256, and HTTP status. Never overwrite an existing zip with different bytes.
- Treat CSV line 1 as file metadata (creation time or day range), line 2 as the header.
- Load rows into DuckDB (`data/warehouse/tns.duckdb`) as versioned rows in `tns_object_versions`, keyed by `(objid, lastmodified, source_file)`, with an ingest ledger `tns_ingest_files` so re-running sync does not duplicate work or rows.
- As-of lookup selects the latest `lastmodified <= as_of` per `objid`.
- On HTTP 429, wait (`Retry-After` or 60s) at most three times, then fail; do not loop forever.
- Report missing expected delta days, marking those older than 14 days as unrecoverable via delta retention.

## Consequences

Local TNS history is reproducible from immutable raw files. Gaps older than two weeks require an operator-driven new full dump (not auto-downloaded on every sync). Agent code must still avoid exposing TNS names, types, and labels even though the warehouse stores the raw staged columns.
