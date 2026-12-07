# ADR 0001: v0.1 scope

## Status

Accepted

## Context

`transient-dossier` is an empty repository intended to become a benchmark and reference agent for observer-aware transient follow-up. Before adding domain logic, the project needs a minimal, reproducible skeleton: packaging, CLI entry point, tooling, CI, and documentation conventions.

## Decision

**v0.1 will** include:

- A src-layout Python 3.12 package `transient_dossier` managed with uv
- Ruff, mypy, and pytest configured in `pyproject.toml`
- A CLI entry point `tdx` with `--version`
- A GitHub Actions workflow running ruff, mypy, and pytest
- Project meta: BSD-3 LICENSE, README, CITATION.cff, CONTRIBUTING.md, `.gitignore`, `.env.example`
- This ADR recording scope

**v0.1 will not** include:

- Data adapters or live network clients
- Snapshot / evidence pipeline code
- Agent or LLM dependencies and code
- Observer config loading (`observer.yaml` remains local-only and gitignored)
- Sample or production data under `data/`

## Consequences

Contributors can install, lint, type-check, and test the repo immediately. Domain features land in later ADRs without reinventing packaging or CI. Secrets and observer locations stay out of git from day one.
