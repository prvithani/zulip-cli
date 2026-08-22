"""Live tests. Skipped unless -m live is passed and ~/.zuliprc exists.

These are the only tests that prove auth, narrow syntax, and the real payload
shape actually work. Everything else runs against fakes.
"""

from pathlib import Path

import pytest

from zulip_cli import queries
from zulip_cli.client import ZulipClient
from zulip_cli.config import load_config

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(not (Path.home() / ".zuliprc").is_file(), reason="no ~/.zuliprc"),
]


@pytest.fixture(scope="module")
def client():
    return ZulipClient(load_config())


def test_credentials_authenticate(client):
    assert client.get("users/me", {})["email"]


def test_list_channels_returns_subscriptions(client):
    channels = queries.list_channels(client)["channels"]
    assert len(channels) > 0
    assert "name" in channels[0]


def test_search_returns_lean_projection_with_expected_keys(client):
    # Why: this is the only check that our projection keys match what the real
    # server sends. A renamed field would otherwise fail silently as empty.
    out = queries.search(client, limit=3)
    assert out["messages"], "expected at least one message in the realm"
    assert set(out["messages"][0]) == {
        "id",
        "timestamp",
        "sender",
        "channel",
        "topic",
        "content",
    }


def test_catch_up_runs_against_the_real_unread_narrow(client):
    out = queries.catch_up(client, limit=5)
    assert "groups" in out and "total" in out


def test_paging_hint_is_populated(client):
    out = queries.search(client, limit=2)
    assert set(out["paging"]) == {"found_oldest", "found_newest", "next_anchor"}
