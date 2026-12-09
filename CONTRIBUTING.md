# Contributing

## Setup

Requires Python 3.12 and [uv](https://docs.astral.sh/uv/).

```bash
uv sync --group dev
```

## Checks

Run these before opening a pull request:

```bash
uv run ruff check .
uv run mypy src
uv run pytest
```

## Design decisions

Record non-trivial design choices under `docs/adr/`. Keep changes small and add tests with each change.

## Project invariants

Read [AGENTS.md](AGENTS.md) before contributing. In particular:

- Do not commit API keys, TNS dumps, `.env`, `data/`, or `observer.yaml`.
- Network calls belong in `adapters/` only; tests must use fixtures (no live TNS calls).
