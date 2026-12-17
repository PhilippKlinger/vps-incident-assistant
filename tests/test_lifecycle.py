from datetime import UTC, datetime, timedelta

from assistant.lifecycle import (
    INCIDENT,
    RESOLVED,
    Action,
    Issue,
    decide,
    monitor_label,
    project_label,
)
from assistant.models import KumaEvent

NOW = datetime(2026, 11, 10, 12, 0, tzinfo=UTC)
WINDOW = timedelta(minutes=10)
API = "monitor:videoflix-api"
WEB = "monitor:videoflix-web"


def _event(status):
    return KumaEvent(monitor_name="Videoflix · API", url=None, status=status, msg="", time=NOW)


def _issue(*labels, created=timedelta(hours=1)):
    return Issue(
        number=7,
        labels=frozenset((INCIDENT, project_label("videoflix"), *labels)),
        created_at=NOW - created,
    )


def _decide(status, issue, age=timedelta(minutes=1)):
    # age: how long ago the assistant last wrote to the issue; None if it has no record.
    last_write = None if age is None else NOW - age
    return decide(_event(status), issue, API, NOW, WINDOW, last_write)


def test_down_without_issue_creates():
    assert _decide("down", None) is Action.CREATE


def test_duplicate_down_is_ignored():
    assert _decide("down", _issue(API)) is Action.IGNORE


def test_duplicate_down_at_window_edge_is_ignored():
    assert _decide("down", _issue(API), age=WINDOW) is Action.IGNORE


def test_same_monitor_down_after_window_appends():
    # A lost "up" must not silence the monitor for good.
    age = WINDOW + timedelta(seconds=1)
    assert _decide("down", _issue(API), age=age) is Action.APPEND


def test_down_for_new_monitor_appends():
    assert _decide("down", _issue(WEB)) is Action.APPEND


def test_down_on_resolved_issue_within_window_reopens():
    assert _decide("down", _issue(RESOLVED), age=WINDOW) is Action.REOPEN_FLAP


def test_down_on_resolved_issue_after_window_creates():
    age = WINDOW + timedelta(seconds=1)
    assert _decide("down", _issue(RESOLVED), age=age) is Action.CREATE


def test_without_an_own_write_the_window_counts_from_the_creation():
    # After a restart the assistant has no record of its writes.
    fresh = timedelta(minutes=1)
    assert _decide("down", _issue(API, created=fresh), age=None) is Action.IGNORE
    assert _decide("down", _issue(RESOLVED, created=fresh), age=None) is Action.REOPEN_FLAP
    assert _decide("down", _issue(API), age=None) is Action.APPEND
    assert _decide("down", _issue(RESOLVED), age=None) is Action.CREATE


def test_up_without_issue_is_ignored():
    assert _decide("up", None) is Action.IGNORE


def test_up_without_monitor_label_is_ignored():
    assert _decide("up", _issue(WEB)) is Action.IGNORE


def test_up_on_resolved_issue_is_ignored():
    assert _decide("up", _issue(RESOLVED)) is Action.IGNORE


def test_up_with_other_monitors_down_marks_monitor_up():
    assert _decide("up", _issue(API, WEB)) is Action.MONITOR_UP


def test_up_for_last_monitor_resolves():
    assert _decide("up", _issue(API)) is Action.RESOLVE


def test_monitor_label_slug():
    assert monitor_label("Videoflix · API") == "monitor:videoflix-api"
    assert monitor_label("Neuro Check-in · Web") == "monitor:neuro-check-in-web"
    assert monitor_label("Statusseite") == "monitor:statusseite"


def test_monitor_label_is_capped():
    assert len(monitor_label("x" * 200)) == 50


def test_project_label():
    assert project_label("videoflix") == "project:videoflix"
