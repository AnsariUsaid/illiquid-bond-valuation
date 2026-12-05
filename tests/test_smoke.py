"""Smoke test: checks the package installs and imports. Real tests come with each module."""

import illiquid
from illiquid.cli import main


def test_package_has_version():
    assert illiquid.__version__ == "0.1.0"


def test_cli_runs(capsys):
    main()
    assert "skeleton is working" in capsys.readouterr().out
