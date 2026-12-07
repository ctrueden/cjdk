# This file is part of cjdk.
# Copyright 2022-25 Board of Regents of the University of Wisconsin System
# SPDX-License-Identifier: MIT

import io
import zipfile

import mock_server
import pytest

from cjdk import _api

# JDKs to install into the cache for the jdk_cache fixture, per OS.
CACHED_JDKS = {
    "linux": {
        "zulu": ["21.0.9", "25.0.0", "25.0.1"],
        "adoptium": ["17.0.3"],
    },
    # Same vendor and version as on Linux, to check that JDKs for other
    # platforms are distinguished.
    "darwin": {
        "zulu": ["25.0.0"],
    },
}


def _jdk_zip_data():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("bin/java", "")
    return buf.getvalue()


@pytest.fixture
def jdk_cache(tmp_path):
    """
    Install the CACHED_JDKS into a fresh cache.

    Yields the configuration kwargs (for linux-amd64) to pass to the API. The
    mock server is shut down before the test body runs, so that the test also
    verifies that no network access is needed.
    """
    port = mock_server.port()
    index = {
        os_name: {
            "amd64": {
                f"jdk@{vendor}": {
                    version: f"zip+http://127.0.0.1:{port}/jdks/"
                    f"{os_name}-{vendor}-{version}.zip"
                    for version in versions
                }
                for vendor, versions in vendors.items()
            }
        }
        for os_name, vendors in CACHED_JDKS.items()
    }
    common = dict(
        arch="amd64",
        cache_dir=tmp_path / "cache",
        index_url=f"http://127.0.0.1:{port}/index.json",
        progress=False,
        _allow_insecure_for_testing=True,
    )
    with mock_server.start(
        endpoint="/index.json",
        data=index,
        file_endpoint="/jdks/<name>",
        file_data=_jdk_zip_data(),
    ):
        for os_name, vendors in CACHED_JDKS.items():
            for vendor, versions in vendors.items():
                for version in versions:
                    _api.cache_jdk(
                        vendor=vendor, version=version, os=os_name, **common
                    )
    yield dict(os="linux", **common)
