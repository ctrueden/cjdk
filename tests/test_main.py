# This file is part of cjdk.
# Copyright 2022-25 Board of Regents of the University of Wisconsin System
# SPDX-License-Identifier: MIT

from click.testing import CliRunner

from cjdk import list_jdks
from cjdk.__main__ import _cli


def _common_args(common):
    return [
        "--cache-dir",
        str(common["cache_dir"]),
        "--os",
        common["os"],
        "--arch",
        common["arch"],
    ]


def test_prune_dry_run(jdk_cache):
    args = _common_args(jdk_cache) + ["prune", "--dry-run"]
    result = CliRunner().invoke(_cli, args)
    assert result.exit_code == 0, result.output
    assert "zulu:25.0.0 (installed " in result.output
    assert len(list_jdks(**jdk_cache)) == 4


def test_prune_requires_yes_when_not_interactive(jdk_cache):
    args = _common_args(jdk_cache) + ["prune"]
    result = CliRunner().invoke(_cli, args)
    assert result.exit_code == 2
    assert "without --yes" in result.output
    assert len(list_jdks(**jdk_cache)) == 4


def test_prune_yes(jdk_cache):
    args = _common_args(jdk_cache) + [
        "-j",
        "zulu",
        "prune",
        "--keep",
        "0",
        "-y",
    ]
    result = CliRunner().invoke(_cli, args)
    assert result.exit_code == 0, result.output
    assert "Removed 3 JDK(s)." in result.output
    assert list_jdks(**jdk_cache) == ["adoptium:17.0.3"]


def test_prune_confirm(jdk_cache, monkeypatch):
    monkeypatch.setattr("cjdk.__main__._stdin_is_interactive", lambda: True)
    args = _common_args(jdk_cache) + ["prune"]

    result = CliRunner().invoke(_cli, args, input="n\n")
    assert result.exit_code == 1
    assert len(list_jdks(**jdk_cache)) == 4

    result = CliRunner().invoke(_cli, args, input="y\n")
    assert result.exit_code == 0, result.output
    assert "Removed 1 JDK(s)." in result.output
    assert len(list_jdks(**jdk_cache)) == 3


def test_prune_nothing(jdk_cache):
    args = _common_args(jdk_cache) + ["-j", "corretto", "prune"]
    result = CliRunner().invoke(_cli, args)
    assert result.exit_code == 0, result.output
    assert "Nothing to prune." in result.output


def test_prune_invalid_keep(jdk_cache):
    args = _common_args(jdk_cache) + ["prune", "--keep", "-1"]
    result = CliRunner().invoke(_cli, args)
    assert result.exit_code == 2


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
