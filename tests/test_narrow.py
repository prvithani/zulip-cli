from datetime import datetime, timedelta, timezone

import pytest

from zulip_cli.narrow import (
    build_anchor,
    build_narrow,
    clamp_limit,
    parse_date,
    trim_to_range,
)


def test_empty_filters_give_empty_narrow():
    assert build_narrow() == []


def test_channel_and_topic_become_operators():
    assert build_narrow(channel="eng", topic="deploys") == [
        {"operator": "channel", "operand": "eng"},
        {"operator": "topic", "operand": "deploys"},
    ]


def test_search_and_sender_and_flags():
    assert build_narrow(sender="a@b.com", search="pgcdc", is_="unread") == [
        {"operator": "sender", "operand": "a@b.com"},
        {"operator": "search", "operand": "pgcdc"},
        {"operator": "is", "operand": "unread"},
    ]


def test_dm_operand_is_passed_through():
    assert build_narrow(dm=[9, 10]) == [{"operator": "dm", "operand": [9, 10]}]


def test_excluded_channels_are_negated():
    # Why: negation is the only way to say "everything except the noisy alert
    # channels", which is the main thing that makes catch_up usable.
    assert build_narrow(channel="eng", exclude_channels=["alerts"]) == [
        {"operator": "channel", "operand": "eng"},
        {"operator": "channel", "operand": "alerts", "negated": True},
    ]


def test_no_bounds_anchors_at_newest_going_backward():
    assert build_anchor(None, None, 50) == {
        "anchor": "newest",
        "num_before": 50,
        "num_after": 0,
    }


def test_since_only_anchors_at_date_going_forward():
    # Why: "what happened since Monday" must read forward from Monday, not
    # backward from now, or a busy realm buries the window entirely.
    assert build_anchor("2026-08-20", None, 50) == {
        "anchor": "date",
        "anchor_date": "2026-08-20T00:00:00+00:00",
        "num_before": 0,
        "num_after": 50,
    }


def test_until_anchors_at_that_date_going_backward():
    assert build_anchor("2026-08-01", "2026-08-20", 50) == {
        "anchor": "date",
        "anchor_date": "2026-08-20T00:00:00+00:00",
        "num_before": 50,
        "num_after": 0,
    }


def test_parse_date_accepts_relative_days_and_hours():
    now = datetime.now(timezone.utc)
    assert abs((now - parse_date("2d")) - timedelta(days=2)) < timedelta(seconds=5)
    assert abs((now - parse_date("6h")) - timedelta(hours=6)) < timedelta(seconds=5)


def test_parse_date_rejects_garbage():
    with pytest.raises(ValueError):
        parse_date("last tuesday-ish")


def test_trim_drops_messages_outside_the_window():
    # Why: the server cannot filter by date at all, so this client-side trim is
    # the only thing enforcing the upper bound the user asked for.
    msgs = [
        {"id": 1, "timestamp": int(datetime(2026, 8, 19, tzinfo=timezone.utc).timestamp())},
        {"id": 2, "timestamp": int(datetime(2026, 8, 21, tzinfo=timezone.utc).timestamp())},
        {"id": 3, "timestamp": int(datetime(2026, 8, 25, tzinfo=timezone.utc).timestamp())},
    ]
    kept = trim_to_range(msgs, since="2026-08-20", until="2026-08-22")
    assert [m["id"] for m in kept] == [2]


def test_trim_is_a_noop_without_bounds():
    msgs = [{"id": 1, "timestamp": 100}]
    assert trim_to_range(msgs, None, None) == msgs


def test_clamp_limit_applies_default_and_cap():
    # Why: the cap is the only thing standing between one tool call and a
    # five-thousand-message context dump.
    assert clamp_limit(None) == 50
    assert clamp_limit(10) == 10
    assert clamp_limit(9999) == 200
    assert clamp_limit(0) == 1
