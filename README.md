# transient_dossier

Benchmark and reference agent for observer-aware transient follow-up.

## Requirements

- Python 3.12+
- [uv](https://docs.astral.sh/uv/)

## Setup

```bash
uv sync --group dev
```

## CLI

```bash
uv run tdx --version
```

### TNS sync

Copy [`.env.example`](.env.example) to `.env` and fill in your TNS bot credentials (`TNS_BOT_ID`, `TNS_BOT_NAME`, `TNS_API_KEY`). Do not commit `.env`.

```bash
uv run tdx tns sync --data-dir data
```

First run downloads the full public-objects CSV zip, stores it under `data/raw/tns/`, and loads versioned rows into `data/warehouse/tns.duckdb`. Later runs fetch daily deltas only. `data/` is gitignored.

## Development checks

```bash
uv run ruff check .
uv run mypy src
uv run pytest
```

## Design notes

See [docs/adr/0001-scope.md](docs/adr/0001-scope.md) and [docs/adr/0002-tns-sync.md](docs/adr/0002-tns-sync.md). Project invariants live in [AGENTS.md](AGENTS.md). Contribution basics are in [CONTRIBUTING.md](CONTRIBUTING.md).

## AI-assisted development

Parts of this repository, including the initial project skeleton, were developed with assistance from AI coding tools. Humans remain responsible for scientific correctness, security (especially secrets and data handling), and release decisions. Review AI-generated changes before merging.
