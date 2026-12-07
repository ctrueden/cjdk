# This file is part of cjdk.
# Copyright 2022-25 Board of Regents of the University of Wisconsin System
# SPDX-License-Identifier: MIT

from pathlib import Path

import pytest

from cjdk import _cache
from cjdk._exceptions import CjdkError

_URL = "tgz+https://example.com/jdk.tar.gz"


def _populate(cache_dir):
    keydir = cache_dir / "v1" / "jdks" / _cache._key_for_url(_URL)
    (keydir / "sub").mkdir(parents=True)
    (keydir / "sub" / "file.txt").touch()
    (keydir.parent / (keydir.name + ".url")).write_text(_URL)
    (keydir.parent / (keydir.name + ".json")).write_text("{}")
    return keydir


def test_remove(tmp_path):
    keydir = _populate(tmp_path)
    assert _cache.is_cached("jdks", _URL, cache_dir=tmp_path)

    _cache.remove(keydir, cache_dir=tmp_path)

    assert not _cache.is_cached("jdks", _URL, cache_dir=tmp_path)
    assert list(keydir.parent.iterdir()) == []
    assert list((tmp_path / "v1" / "trash" / "jdks").iterdir()) == []


def test_remove_nonexistent(tmp_path):
    keydir = tmp_path / "v1" / "jdks" / _cache._key_for_url(_URL)
    _cache.remove(keydir, cache_dir=tmp_path)  # No error


def test_remove_in_use(tmp_path, monkeypatch):
    keydir = _populate(tmp_path)

    def fail_replace(self, target):
        raise PermissionError("in use")

    monkeypatch.setattr(Path, "replace", fail_replace)
    with pytest.raises(CjdkError, match="in use"):
        _cache.remove(keydir, cache_dir=tmp_path)

    # Nothing was removed, so the cached content is still intact.
    assert (keydir / "sub" / "file.txt").is_file()
    assert (keydir.parent / (keydir.name + ".url")).is_file()
    assert (keydir.parent / (keydir.name + ".json")).is_file()


def test_remove_delete_fails(tmp_path, monkeypatch):
    keydir = _populate(tmp_path)

    def fail_rmtree(path, timeout=2.5):
        raise _cache.InstallError("cannot delete")

    monkeypatch.setattr(_cache._utils, "rmtree_tempdir", fail_rmtree)
    with pytest.raises(CjdkError, match="could not delete its contents"):
        _cache.remove(keydir, cache_dir=tmp_path)

    # The leftovers are in the trash, not where the cached content was.
    assert not _cache.is_cached("jdks", _URL, cache_dir=tmp_path)
    assert list(keydir.parent.iterdir()) == []
