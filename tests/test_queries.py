import pytest

from zulip_cli import queries
from zulip_cli.client import ZulipClient
from zulip_cli.config import Config

CONFIG = Config(site="https://z.example.com", email="me@example.com", api_key="k")


def msg(id_, channel="eng", topic="deploys", ts=1755840000, sender="Ada"):
    return {
        "id": id_,
        "timestamp": ts,
        "sender_full_name": sender,
        "display_recipient": channel,
        "subject": topic,
        "content": f"body {id_}",
        "type": "stream",
    }


class RecordingTransport:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def call_endpoint(self, url=None, method="POST", request=None, **kwargs):
        self.calls.append({"url": url, "method": method, "request": request})
        return self.responses.pop(0)


def client_with(*responses):
    transport = RecordingTransport(*responses)
    return ZulipClient(CONFIG, transport=transport, sleep=lambda _: None), transport


def messages_response(*messages, oldest=True, newest=True):
    return {
        "result": "success",
        "messages": list(messages),
        "found_oldest": oldest,
        "found_newest": newest,
    }


def test_search_builds_narrow_and_projects_results():
    client, transport = client_with(messages_response(msg(1), msg(2)))
    out = queries.search(client, channel="eng", text="pgcdc", limit=10)
    request = transport.calls[0]["request"]
    assert request["narrow"] == [
        {"operator": "channel", "operand": "eng"},
        {"operator": "search", "operand": "pgcdc"},
    ]
    assert request["apply_markdown"] is False
    assert request["num_before"] == 10
    assert [m["id"] for m in out["messages"]] == [1, 2]


def test_search_always_disables_markdown_rendering():
    # Why: rendered HTML both wastes tokens and is harder for a model to quote
    # back accurately than the markdown the author actually typed.
    client, transport = client_with(messages_response(msg(1)))
    queries.search(client, channel="eng")
    assert transport.calls[0]["request"]["apply_markdown"] is False


def test_search_clamps_limit_to_the_cap():
    # Why: without the clamp, one call can pull thousands of messages into
    # context.
    client, transport = client_with(messages_response())
    queries.search(client, limit=100000)
    assert transport.calls[0]["request"]["num_before"] == 200


def test_search_trims_results_outside_the_requested_window():
    # Why: the server cannot filter on dates, so an untrimmed result silently
    # answers a different question than the one asked.
    old = msg(1, ts=1_600_000_000)
    new = msg(2, ts=4_000_000_000)
    client, _ = client_with(messages_response(old, new))
    out = queries.search(client, since="2030-01-01")
    assert [m["id"] for m in out["messages"]] == [2]


def test_read_topic_returns_oldest_first():
    # Why: a thread read newest-first is incoherent to summarize.
    client, _ = client_with(messages_response(msg(3), msg(1), msg(2)))
    out = queries.read_topic(client, channel="eng", topic="deploys")
    assert [m["id"] for m in out["messages"]] == [1, 2, 3]


def test_read_topic_narrows_on_channel_and_topic():
    client, transport = client_with(messages_response(msg(1)))
    queries.read_topic(client, channel="eng", topic="deploys")
    assert transport.calls[0]["request"]["narrow"] == [
        {"operator": "channel", "operand": "eng"},
        {"operator": "topic", "operand": "deploys"},
    ]


def test_catch_up_uses_the_unread_narrow():
    # Why: this is what lets us skip a long-lived event queue entirely.
    client, transport = client_with(messages_response(msg(1)))
    queries.catch_up(client)
    assert {"operator": "is", "operand": "unread"} in transport.calls[0]["request"]["narrow"]


def test_catch_up_groups_by_channel_then_topic():
    client, _ = client_with(
        messages_response(
            msg(1, channel="eng", topic="deploys"),
            msg(2, channel="eng", topic="deploys"),
            msg(3, channel="eng", topic="incidents"),
            msg(4, channel="labs", topic="ideas"),
        )
    )
    out = queries.catch_up(client)
    assert out["total"] == 4
    summary = [(g["channel"], g["topic"], g["count"]) for g in out["groups"]]
    assert summary == [
        ("eng", "deploys", 2),
        ("eng", "incidents", 1),
        ("labs", "ideas", 1),
    ]


def test_catch_up_can_exclude_noisy_channels():
    client, transport = client_with(messages_response(msg(1)))
    queries.catch_up(client, exclude_channels=["Data Observability Alerts"])
    assert {
        "operator": "channel",
        "operand": "Data Observability Alerts",
        "negated": True,
    } in transport.calls[0]["request"]["narrow"]


def test_list_channels_returns_subscriptions():
    client, transport = client_with(
        {"result": "success", "subscriptions": [{"name": "eng", "stream_id": 12}]}
    )
    out = queries.list_channels(client)
    assert out["channels"] == [{"name": "eng", "stream_id": 12}]
    assert transport.calls[0]["url"] == "users/me/subscriptions"


def test_list_channels_returns_topics_for_one_channel():
    client, transport = client_with(
        {"result": "success", "stream_id": 12},
        {"result": "success", "topics": [{"name": "deploys", "max_id": 99}]},
    )
    out = queries.list_channels(client, channel="eng")
    assert out["topics"] == [{"name": "deploys", "max_id": 99}]
    assert transport.calls[1]["url"] == "users/me/12/topics"


@pytest.mark.parametrize(
    "url,expected",
    [
        (
            "https://zulip.clarisights.com/#narrow/channel/12-eng/topic/deploys/near/4242",
            {"channel": "eng", "topic": "deploys", "message_id": 4242},
        ),
        (
            "https://zulip.clarisights.com/#narrow/stream/12-eng/topic/deploys",
            {"channel": "eng", "topic": "deploys", "message_id": None},
        ),
    ],
)
def test_parse_narrow_url_extracts_channel_topic_and_id(url, expected):
    assert queries.parse_narrow_url(url) == expected


def test_parse_narrow_url_rejects_a_non_narrow_url():
    with pytest.raises(ValueError):
        queries.parse_narrow_url("https://zulip.clarisights.com/help/")


def test_resolve_link_anchors_on_the_message_id_and_uses_with():
    # Why: 'near' has no server-side effect; 'with' is what actually resolves a
    # permalink to its conversation.
    client, transport = client_with(messages_response(msg(4242)))
    queries.resolve_link(
        client,
        url="https://zulip.clarisights.com/#narrow/channel/12-eng/topic/deploys/near/4242",
    )
    request = transport.calls[0]["request"]
    assert {"operator": "with", "operand": 4242} in request["narrow"]
    assert request["anchor"] == 4242


def test_raw_query_passes_the_narrow_through_untouched():
    # Why: the escape hatch exists precisely for narrows we did not anticipate.
    narrow = [{"operator": "has", "operand": "reaction"}]
    client, transport = client_with(messages_response(msg(1)))
    queries.raw_query(client, narrow=narrow, limit=5)
    assert transport.calls[0]["request"]["narrow"] == narrow


def test_reads_include_paging_hints():
    client, _ = client_with(messages_response(msg(1), msg(2), oldest=False))
    out = queries.search(client)
    assert out["paging"]["next_anchor"] == 1
    assert out["paging"]["found_oldest"] is False


# --- Limit enforcement -------------------------------------------------------
# Zulip counts num_before/num_after *in addition to* the anchor message, so a
# request for N can come back with N+1. Live smoke testing caught --limit 3
# returning 4. These tests pin the contract that a limit is a hard ceiling.


def test_search_never_returns_more_than_the_limit_reading_forward():
    client, _ = client_with(messages_response(msg(1), msg(2), msg(3), msg(4)))
    out = queries.search(client, since="2020-01-01", limit=3)
    assert [m["id"] for m in out["messages"]] == [1, 2, 3]


def test_search_reading_backward_keeps_the_newest_within_the_limit():
    # Why: reading backward from 'newest', the extra anchor message must be
    # dropped from the old end, not the new one, or "latest 3" silently omits
    # the latest message.
    client, _ = client_with(messages_response(msg(1), msg(2), msg(3), msg(4)))
    out = queries.search(client, limit=3)
    assert [m["id"] for m in out["messages"]] == [2, 3, 4]


def test_search_respects_the_hard_cap_even_when_the_server_overshoots():
    client, _ = client_with(messages_response(*[msg(i) for i in range(1, 205)]))
    out = queries.search(client, limit=100000)
    assert len(out["messages"]) == 200


def test_read_topic_never_exceeds_the_limit():
    client, _ = client_with(messages_response(msg(1), msg(2), msg(3)))
    out = queries.read_topic(client, channel="eng", topic="deploys", limit=2)
    assert [m["id"] for m in out["messages"]] == [2, 3]


def test_catch_up_total_matches_the_messages_actually_returned():
    # Why: a total that counts messages the caller never received makes the
    # digest lie about how much it covered.
    client, _ = client_with(
        messages_response(*[msg(i, topic=f"t{i}") for i in range(1, 6)])
    )
    out = queries.catch_up(client, limit=3)
    assert out["total"] == 3
    assert sum(g["count"] for g in out["groups"]) == 3


def test_resolve_link_splits_its_window_so_the_total_respects_the_limit():
    # Why: asking for context around a message must not return 2x the limit.
    client, transport = client_with(messages_response(*[msg(i) for i in range(1, 12)]))
    out = queries.resolve_link(
        client,
        url="https://zulip.clarisights.com/#narrow/channel/12-eng/topic/deploys/near/4242",
        limit=4,
    )
    request = transport.calls[0]["request"]
    assert request["num_before"] == 2 and request["num_after"] == 2
    assert len(out["messages"]) == 4


def test_raw_query_never_exceeds_the_limit():
    client, _ = client_with(messages_response(msg(1), msg(2), msg(3)))
    out = queries.raw_query(client, narrow=[], limit=2)
    assert len(out["messages"]) == 2
