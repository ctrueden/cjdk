# This file is part of cjdk.
# Copyright 2022-25 Board of Regents of the University of Wisconsin System
# SPDX-License-Identifier: MIT

from click.testing import CliRunner

from cjdk.__main__ import _cli


def test_clear_cache(tmp_path):
    cache_dir = tmp_path / "cache"
    (cache_dir / "v0").mkdir(parents=True)
    args = ["--cache-dir", str(cache_dir), "clear-cache"]

    result = CliRunner().invoke(_cli, args + ["--dry-run"])
    assert result.exit_code == 0, result.output
    assert cache_dir.exists()

    result = CliRunner().invoke(_cli, args)
    assert result.exit_code == 2
    assert "without --yes" in result.output
    assert cache_dir.exists()

    result = CliRunner().invoke(_cli, args + ["--yes"])
    assert result.exit_code == 0, result.output
    assert not cache_dir.exists()


def test_clear_cache_confirm(tmp_path, monkeypatch):
    monkeypatch.setattr("cjdk.__main__._stdin_is_interactive", lambda: True)
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    args = ["--cache-dir", str(cache_dir), "clear-cache"]

    result = CliRunner().invoke(_cli, args, input="n\n")
    assert result.exit_code == 1
    assert cache_dir.exists()

    result = CliRunner().invoke(_cli, args, input="y\n")
    assert result.exit_code == 0, result.output
    assert not cache_dir.exists()
