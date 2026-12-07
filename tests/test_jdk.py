# This file is part of cjdk.
# Copyright 2022-25 Board of Regents of the University of Wisconsin System
# SPDX-License-Identifier: MIT

import json
from pathlib import Path

import pytest

from cjdk import _jdk
from cjdk._conf import configure


def test_find_home(tmp_path):
    f = _jdk.find_home
    p = tmp_path
    with pytest.raises(Exception):
        f(p)
    (p / "bin").mkdir()
    with pytest.raises(Exception):
        f(p)
    (p / "bin" / "java").touch()
    assert f(p) == p
    (p / "jdk").mkdir()
    (p / "bin").rename(p / "jdk" / "bin")
    assert f(p) == p / "jdk"

    p = tmp_path / "macjdk"
    (p / "Contents" / "Home").mkdir(parents=True)
    with pytest.raises(Exception):
        f(p)
    (p / "Contents" / "Home" / "bin").mkdir()
    with pytest.raises(Exception):
        f(p)
    (p / "Contents" / "Home" / "bin" / "java").touch()
    assert f(p) == p / "Contents" / "Home"


def test_looks_like_java_home(tmp_path):
    f = _jdk._looks_like_java_home
    assert not f(tmp_path)
    (tmp_path / "bin").mkdir()
    assert not f(tmp_path)
    (tmp_path / "bin" / "java").touch()
    assert f(tmp_path)
    (tmp_path / "bin" / "java").unlink()
    (tmp_path / "bin" / "java.exe").touch()
    assert f(tmp_path)


def test_contains_single_subdir(tmp_path):
    f = _jdk._contains_single_subdir
    assert not f(tmp_path)
    (tmp_path / "testfile").touch()
    assert not f(tmp_path)
    (tmp_path / "testdir").mkdir()
    assert f(tmp_path)
    (tmp_path / "testdir2").mkdir()
    assert not f(tmp_path)


def _cached(vendor, version, os="linux", arch="amd64", installed=""):
    return _jdk.CachedJdk(
        path=Path(f"/cache/{vendor}-{version}-{os}-{arch}-{installed}"),
        vendor=vendor,
        version=version,
        os=os,
        arch=arch,
        installed=installed,
    )


def _labels(jdks):
    return [str(j) for j in jdks]


def test_jdks_to_prune_keeps_newest_per_vendor_major():
    jdks = [
        _cached("zulu", "25.0.0"),
        _cached("zulu", "25.0.1"),
        _cached("corretto", "25.0.2"),
    ]
    assert _labels(_jdk.jdks_to_prune(jdks)) == ["zulu:25.0.0"]


def test_jdks_to_prune_keeps_each_major():
    jdks = [
        _cached("zulu", "21.0.8"),
        _cached("zulu", "21.0.9"),
        _cached("zulu", "26.0.0"),
        _cached("zulu", "26.0.1"),
    ]
    assert _labels(_jdk.jdks_to_prune(jdks)) == ["zulu:21.0.8", "zulu:26.0.0"]
    assert _labels(_jdk.jdks_to_prune(jdks, per_major=False)) == [
        "zulu:21.0.8",
        "zulu:21.0.9",
        "zulu:26.0.0",
    ]


def test_jdks_to_prune_keep_count():
    jdks = [
        _cached("zulu", "25.0.2"),
        _cached("zulu", "25.0.0"),
        _cached("zulu", "25.0.1"),
    ]
    # The input order is preserved in the output.
    assert _labels(_jdk.jdks_to_prune(jdks, keep=0)) == [
        "zulu:25.0.2",
        "zulu:25.0.0",
        "zulu:25.0.1",
    ]
    assert _labels(_jdk.jdks_to_prune(jdks, keep=2)) == ["zulu:25.0.0"]
    assert _jdk.jdks_to_prune(jdks, keep=3) == []
    with pytest.raises(ValueError):
        _jdk.jdks_to_prune(jdks, keep=-1)


def test_jdks_to_prune_separates_platforms():
    jdks = [_cached("zulu", "25.0.0", os="darwin"), _cached("zulu", "25.0.1")]
    assert _jdk.jdks_to_prune(jdks) == []


def test_jdks_to_prune_same_version_ranked_by_install_time():
    # E.g., the index started pointing to a rebuilt 25.0.0.
    old = _cached("zulu", "25.0.0", installed="2026-01-01T00:00:00+00:00")
    new = _cached("zulu", "25.0.0", installed="2026-02-01T00:00:00+00:00")
    assert _jdk.jdks_to_prune([new, old]) == [old]


def test_jdks_to_prune_unknown_always_pruned():
    unknown = _jdk.CachedJdk(path=Path("/cache/x"))
    assert not unknown.identified
    jdks = [unknown, _cached("zulu", "25.0.0")]
    assert _jdk.jdks_to_prune(jdks, keep=5) == [unknown]


def test_jdks_to_prune_handles_jdk_1_x_prefix():
    # JDK 1.8 normalizes to major 8, the same as 8.0.
    jdks = [_cached("adoptium", "1.8.0-292"), _cached("adoptium", "8.0.302")]
    assert _labels(_jdk.jdks_to_prune(jdks)) == ["adoptium:1.8.0-292"]


def test_jdks_to_prune_empty():
    assert _jdk.jdks_to_prune([]) == []


def _write_entry(cache_dir, name, metadata):
    keydir = cache_dir / "v1" / "jdks" / name
    keydir.mkdir(parents=True)
    if metadata is not None:
        (keydir.parent / f"{name}.json").write_text(json.dumps(metadata))
    return keydir


def test_cached_jdks(tmp_path):
    def md(vendor, version, os="linux"):
        return dict(vendor=vendor, version=version, os=os, arch="amd64")

    cache_dir = tmp_path / "cache"
    _write_entry(cache_dir, "a", md("zulu", "25.0.1"))
    _write_entry(cache_dir, "b", md("zulu", "21.0.9"))
    _write_entry(cache_dir, "c", md("adoptium", "17.0.3"))
    _write_entry(cache_dir, "d", md("zulu", "25.0.0", os="darwin"))
    unknown = _write_entry(cache_dir, "e", None)
    (cache_dir / "v1" / "jdks" / "stray.url").write_text("not a dir")

    def cached(any_vendor=False, **kwargs):
        conf = configure(
            os="linux", arch="amd64", cache_dir=cache_dir, **kwargs
        )
        return _labels(_jdk.cached_jdks(conf, any_vendor=any_vendor))

    assert cached(vendor="zulu") == ["zulu:21.0.9", "zulu:25.0.1"]
    assert cached(vendor="zulu", version="25") == ["zulu:25.0.1"]
    assert cached(vendor="corretto") == []
    assert cached(any_vendor=True) == [
        "adoptium:17.0.3",
        "zulu:21.0.9",
        "zulu:25.0.1",
        str(_jdk.CachedJdk(path=unknown)),
    ]
    # Unknown JDKs cannot match a version.
    assert cached(any_vendor=True, version="17+") == [
        "adoptium:17.0.3",
        "zulu:21.0.9",
        "zulu:25.0.1",
    ]


def test_cached_jdks_empty(tmp_path):
    conf = configure(cache_dir=tmp_path / "nonexistent")
    assert _jdk.cached_jdks(conf, any_vendor=True) == []
