"""A dataset whose setup stopped half way is set up again by the next run, and only a missing
branch (404) makes superset-init create one."""
import contextlib

import pytest

from bootstrap import superset as bootstrap
from gateway_demo.qod_rest import QoDError
from tests.unit.test_dashboard_rolling_window import FakeSuperset

SPEC = {"sql": "SELECT 1 AS request_day", "temporal": "request_day"}


class FailingRefresh(FakeSuperset):
    """Fails the next refresh, as Superset does when it cannot read the database."""

    def __init__(self):
        super().__init__()
        self.failures = 0
        self.refreshed = []

    def call(self, method, path, **kw):
        if path.endswith("/refresh"):
            if self.failures:
                self.failures -= 1
                raise RuntimeError("PUT refresh -> 500")
            self.refreshed.append(path)
        return super().call(method, path, **kw)


@pytest.mark.parametrize("already_there", [False, True], ids=["create", "update"])
def test_a_failed_refresh_is_retried_by_the_next_run(already_there):
    ss = FailingRefresh()
    if already_there:
        bootstrap.ensure_dataset(ss, 1, "d", {"sql": "SELECT 0", "temporal": "request_day"})
    ss.refreshed.clear()
    ss.failures = 1
    with pytest.raises(RuntimeError, match="refresh"):
        bootstrap.ensure_dataset(ss, 1, "d", SPEC)
    assert bootstrap.datasets_need_setup(ss, {"database_id": 1, "datasets": {"d": SPEC}})

    bootstrap.ensure_dataset(ss, 1, "d", SPEC)

    assert len(ss.refreshed) == 1
    assert not bootstrap.datasets_need_setup(ss, {"database_id": 1, "datasets": {"d": SPEC}})
    assert len(ss.objects["dataset"]) == 1


def test_the_setup_mark_keeps_what_extra_already_holds():
    ss = FailingRefresh()
    bootstrap.ensure_dataset(ss, 1, "d", SPEC)
    row = next(iter(ss.objects["dataset"].values()))
    row.update(extra='{"certification": {"certified_by": "me"}}', sql="SELECT 0")

    bootstrap.ensure_dataset(ss, 1, "d", SPEC)

    assert "certification" in next(iter(ss.objects["dataset"].values()))["extra"]
    assert not bootstrap.datasets_need_setup(ss, {"database_id": 1, "datasets": {"d": SPEC}})


def test_a_chart_moved_to_another_dataset_is_told_so():
    ss = FakeSuperset()
    spec = {"key": "k", "slice_name": "c", "viz_type": "table", "metrics": [["SUM(x)", "x"]]}
    bootstrap.ensure_chart(ss, spec, 1, 9)
    ss.writes.clear()

    bootstrap.ensure_chart(ss, spec, 2, 9)

    body = ss.writes[0][2]
    assert (body["datasource_id"], body["datasource_type"]) == (2, "table")


class FakeRest:
    status = 404
    posts: list[str] = []

    def login(self, *a, **kw):
        pass

    def get(self, path):
        raise QoDError(self.status, "nope")

    def post(self, path, body=None):
        FakeRest.posts.append(path)


@pytest.fixture
def rest(monkeypatch):
    FakeRest.posts = []
    monkeypatch.setattr(bootstrap, "QoDRest", FakeRest)
    monkeypatch.setattr(bootstrap.flight, "connect", lambda *a, **kw: contextlib.nullcontext())
    monkeypatch.setattr(bootstrap.flight, "query", lambda *a, **kw: [])
    return monkeypatch


def test_a_missing_branch_is_created_then_discarded(rest):
    with bootstrap.branch_for_setup():
        pass
    assert FakeRest.posts == ["/api/branch/create", "/api/branch/discard"]


@pytest.mark.parametrize("status", [401, 403, 500])
def test_any_other_qod_error_is_not_read_as_no_branch(rest, status):
    rest.setattr(FakeRest, "status", status)
    with pytest.raises(QoDError):
        with bootstrap.branch_for_setup():
            pass
    assert FakeRest.posts == []


def test_restoring_hand_edited_sql_drops_the_mark_until_the_setup_ends():
    ss = FailingRefresh()
    bootstrap.ensure_dataset(ss, 1, "d", SPEC)
    next(iter(ss.objects["dataset"].values()))["sql"] = "SELECT 0"  # edited in the Superset UI
    ss.failures = 1
    with pytest.raises(RuntimeError, match="refresh"):
        bootstrap.ensure_dataset(ss, 1, "d", SPEC)

    assert bootstrap.datasets_need_setup(ss, {"database_id": 1, "datasets": {"d": SPEC}})
