"""SeaweedFS's file browser lists the lake's files, and refuses unsigned writes and pages from another origin."""
import os

import httpx
import pytest

FILER = os.environ.get("SEAWEEDFS_FILER_URL", f"http://127.0.0.1:{os.environ.get('SEAWEEDFS_FILER_PORT', '8888')}")
PROBE = "/buckets/ducklake/unsigned-write-probe.txt"


def test_filer_lists_the_lake(stack):
    r = httpx.get(f"{FILER}/buckets/ducklake/", headers={"Accept": "application/json"})
    assert r.status_code == 200, r.text


@pytest.mark.parametrize("method,path", [("PUT", PROBE), ("POST", "/buckets/ducklake/unsigned-dir-probe/"),
                                         ("DELETE", PROBE)])
def test_filer_refuses_unsigned_writes(stack, method, path):
    try:
        r = httpx.request(method, f"{FILER}{path}", content=b"probe")
        assert r.status_code == 401, f"unsigned {method} {path}: {r.status_code} {r.text}"
    finally:
        for leftover in (PROBE, "/buckets/ducklake/unsigned-dir-probe/?recursive=true"):
            httpx.delete(f"{FILER}{leftover}")


def test_filer_refuses_other_origins(stack):
    r = httpx.get(f"{FILER}/buckets/ducklake/", headers={"Origin": "http://other.example"})
    assert r.status_code == 403 and "access-control-allow-origin" not in r.headers, r.headers
