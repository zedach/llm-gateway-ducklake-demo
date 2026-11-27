"""The notebook's doors (ADBC over Flight SQL, ADBC over Quack) return the rows QoD allows."""
import pytest

from notebooks.same_policy_every_door import doors, teams


def sorted_rows(frame):
    return frame.sort(frame.columns)


def test_support_lead_same_rows_every_door(stack):
    available = doors()
    if "Quack (ADBC)" not in available:
        pytest.skip("adbc-driver-quack has no wheel for this platform (macOS on Intel)")

    def same():
        frames = [sorted_rows(door("support_lead")) for door in available.values()]
        return len(frames[0]) > 0 and all(f.equals(frames[0]) for f in frames[1:]) and frames
    # a Starflow refresh (TRUNCATE, then INSERT) between two reads is retried
    frames = stack.eventually(same, timeout=60)
    assert all(teams(f) == ["support"] for f in frames)


def test_analyst_sees_more_teams(stack):
    for name, door in doors().items():
        found = stack.eventually(lambda: teams(door("analyst")), timeout=60)
        assert {"data", "product", "support"} <= set(found), name


def test_grants_apply_at_every_door():
    for name, door in doors().items():
        with pytest.raises(Exception, match="lacks grants"):
            door("support_lead", "SELECT count(*) FROM acme_gateway.analytics.people")
