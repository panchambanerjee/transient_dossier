# transient-dossier

Benchmark and reference agent for observer-aware transient follow-up.

## Invariants (never break these)
- All evidence goes through snapshot(object_id, as_of). Nothing available after as_of may appear.
- The agent never sees TNS names, types, classification redshifts or labels.
- Every factual claim in a dossier cites an evidence_id.
- Numbers (magnitudes, rates, altitude) are computed in Python, never by the LLM.
- No automatic submission to TNS, AAVSO or MPC.
- No API keys, TNS dumps or user locations in git.

## Code
- Python 3.12, uv, ruff, mypy, pytest, Pydantic v2, DuckDB + Parquet.
- Network calls only in adapters/. Tests use recorded fixtures, no live calls.
- Do not guess an external API. Read its docs or probe it, then save a fixture.

## Working style
- Plan first. Keep changes small. Add tests with each change.
- Record each design decision in docs/adr/.
