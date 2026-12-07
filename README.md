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

## Development checks

```bash
uv run ruff check .
uv run mypy src
uv run pytest
```

## Design notes

See [docs/adr/0001-scope.md](docs/adr/0001-scope.md) for what v0.1 includes and excludes. Project invariants live in [AGENTS.md](AGENTS.md). Contribution basics are in [CONTRIBUTING.md](CONTRIBUTING.md).

## AI-assisted development

Parts of this repository, including the initial project skeleton, were developed with assistance from AI coding tools. Humans remain responsible for scientific correctness, security (especially secrets and data handling), and release decisions. Review AI-generated changes before merging.
