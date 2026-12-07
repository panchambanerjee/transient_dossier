"""Tests for the tdx CLI."""

from __future__ import annotations

import pytest

from transient_dossier import __version__
from transient_dossier.cli import main


def test_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(["--version"])
    assert exc_info.value.code == 0
    captured = capsys.readouterr()
    assert __version__ in captured.out
    assert "tdx" in captured.out
