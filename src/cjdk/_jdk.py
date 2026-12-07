# This file is part of cjdk.
# Copyright 2022-25 Board of Regents of the University of Wisconsin System
# SPDX-License-Identifier: MIT

"""
JDK-specific logic.

Integrates _index, _cache, and _install for JDK operations.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from . import _cache, _index, _install
from ._conf import Configuration
from ._exceptions import InstallError, JdkNotFoundError, UnsupportedFormatError

__all__ = [
    "CachedJdk",
    "available_vendors",
    "cached_jdks",
    "find_home",
    "install_jdk",
    "jdks_to_prune",
    "matching_jdks",
    "remove_cached_jdks",
]


_JDK_KEY_PREFIX = "jdks"


@dataclass(frozen=True)
class CachedJdk:
    """
    A JDK in the cache, as described by the metadata recorded at install time.

    The vendor, version, os, and arch are None if the metadata is missing or
    invalid (which should not happen unless the cache was tampered with).
    """

    path: Path
    vendor: str | None = None
    version: str | None = None
    os: str | None = None
    arch: str | None = None
    installed: str = ""  # ISO 8601 timestamp

    @property
    def identified(self) -> bool:
        return None not in (self.vendor, self.version, self.os, self.arch)

    def __str__(self) -> str:
        if self.identified:
            return f"{self.vendor}:{self.version}"
        return f"<unknown JDK at {self.path}>"


def available_vendors(conf: Configuration) -> set[str]:
    """
    Return the set of available JDK vendor names for the configured OS and arch.

    Arguments:
    conf -- Configuration (uses os and arch for filtering)
    """
    index = _index.jdk_index(conf)
    try:
        vendors = index[conf.os][conf.arch]
    except KeyError:
        return set()
    return {
        vendor.removeprefix("jdk@")
        for vendor in vendors
        if vendor.startswith("jdk@")
    }


def matching_jdks(conf: Configuration, cached_only: bool = True) -> list[str]:
    """
    Return JDKs matching the configuration, optionally filtered to cached only.
    """
    if cached_only:
        # Note: The same vendor:version may be cached more than once, if the
        # index started pointing to a different build of the same version.
        jdks = (str(j) for j in cached_jdks(conf) if j.identified)
        return list(dict.fromkeys(jdks))

    index = _index.jdk_index(conf)
    versions = _index.matching_jdk_versions(index, conf)
    return [f"{conf.vendor}:{v}" for v in versions]


def cached_jdks(
    conf: Configuration, *, any_vendor: bool = False
) -> list[CachedJdk]:
    """
    Return the cached JDKs matching the configuration.

    Only the cache itself is consulted (not the index), so this works offline
    and also finds JDKs that the index no longer lists.

    Arguments:
    conf -- Configuration (uses cache_dir, os, arch, vendor, and version)
    any_vendor -- If True, ignore conf.vendor and match JDKs of every vendor.
                  In that case, unless conf.version is set, the result also
                  includes any JDKs whose metadata is unknown.

    The JDKs are sorted by vendor, then from oldest to newest.
    """
    jdks = []
    for keydir in _cache.cached_directories(
        _JDK_KEY_PREFIX, cache_dir=conf.cache_dir
    ):
        jdk = _read_cached_jdk(keydir)
        if not jdk.identified:
            if any_vendor and not conf.version:
                jdks.append(jdk)
            continue
        assert jdk.vendor is not None and jdk.version is not None
        if (jdk.os, jdk.arch) != (conf.os, conf.arch):
            continue
        if not any_vendor and jdk.vendor != conf.vendor:
            continue
        if conf.version and not _index.version_matches(
            jdk.vendor, jdk.version, conf.version
        ):
            continue
        jdks.append(jdk)
    return sorted(jdks, key=_jdk_sort_key)


def jdks_to_prune(
    jdks: list[CachedJdk], *, keep: int = 1, per_major: bool = True
) -> list[CachedJdk]:
    """
    Select obsolete JDKs to prune, keeping the newest of each group.

    Arguments:
    jdks -- The cached JDKs to consider.
    keep -- How many of the newest JDKs to keep in each group (0 to prune all).
    per_major -- If True, group JDKs by vendor and major version; if False,
                 group by vendor only.

    JDKs whose metadata is unknown cannot be ranked, so they are always pruned.
    Within a group, the same version installed more than once is ranked by
    installation time. The returned list preserves the order of the input.
    """
    if keep < 0:
        raise ValueError(f"keep must not be negative, got {keep}")

    groups: dict[tuple[object, ...], list[CachedJdk]] = {}
    for jdk in jdks:
        if not jdk.identified:
            continue
        group_key: tuple[object, ...] = (jdk.os, jdk.arch, jdk.vendor)
        if per_major:
            version_key = _jdk_sort_key(jdk)[1]
            group_key += (version_key[0] if version_key else None,)
        groups.setdefault(group_key, []).append(jdk)

    kept = {
        id(jdk)
        for members in groups.values()
        for jdk in sorted(members, key=_jdk_sort_key, reverse=True)[:keep]
    }
    return [jdk for jdk in jdks if id(jdk) not in kept]


def remove_cached_jdks(
    conf: Configuration, jdks: list[CachedJdk]
) -> list[str]:
    """
    Remove the given cached JDKs.

    Returns the descriptions of the removed JDKs.
    """
    removed = []
    for jdk in jdks:
        _cache.remove(jdk.path, cache_dir=conf.cache_dir)
        removed.append(str(jdk))
    return removed


def _read_cached_jdk(keydir: Path) -> CachedJdk:
    metadata = _cache.read_metadata(keydir) or {}
    fields = {}
    for name in ("vendor", "version", "os", "arch", "installed"):
        value = metadata.get(name)
        if isinstance(value, str):
            fields[name] = value
    return CachedJdk(path=keydir, **fields)


def _jdk_sort_key(
    jdk: CachedJdk,
) -> tuple[str, tuple[int | str, ...], str]:
    if not jdk.identified:
        # Sort unknown JDKs last; they have no version to compare.
        return ("\uffff", (), str(jdk.path))
    assert jdk.vendor is not None and jdk.version is not None
    version_key = _index.version_sort_key(jdk.vendor, jdk.version)
    return (jdk.vendor, version_key, jdk.installed)


def install_jdk(conf: Configuration) -> Path:
    """
    Install a JDK if it is not already installed.
    """
    index = _index.jdk_index(conf)
    conf.version = _index.resolve_jdk_version(index, conf)
    name = f"JDK {conf.vendor}:{conf.version}"
    url = _index.jdk_url(index, conf)

    metadata = {
        "vendor": conf.vendor,
        "version": conf.version,
        "os": conf.os,
        "arch": conf.arch,
        "installed": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    try:
        return _install.install_dir(
            _JDK_KEY_PREFIX, name, url, conf, metadata=metadata
        )
    except UnsupportedFormatError as e:
        raise JdkNotFoundError(
            f"Unsupported archive format for {name}: {e}"
        ) from e


def find_home(path: Path, _recursion_depth: int = 2) -> Path:
    """
    Find the Java home directory within path.

    The path may point to the Java home, or a directory containing it, or (for
    macOS) a directory containing Contents/Home.
    """

    if _looks_like_java_home(path):
        return path
    macos_extra = Path("Contents", "Home")
    if _looks_like_java_home(path / macos_extra):
        return path / macos_extra
    if _recursion_depth > 0:
        subdir = _contains_single_subdir(path)
        if subdir:
            return find_home(subdir, _recursion_depth=_recursion_depth - 1)
    raise InstallError(f"{path} does not look like it contains a JDK or JRE")


def _looks_like_java_home(path: Path) -> bool:
    return (path / "bin").is_dir() and (
        (path / "bin" / "java").is_file()
        or (path / "bin" / "java.exe").is_file()
    )


def _contains_single_subdir(path: Path) -> Path | None:
    try:
        items = list(i for i in path.iterdir() if i.is_dir())
    except OSError as e:
        raise InstallError(f"Cannot read directory {path}: {e}") from e
    if len(items) == 1:
        return items[0]
    return None
