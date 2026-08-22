from zulip_cli.render import render_catch_up, render_channels, render_messages

RESULT = {
    "messages": [
        {
            "id": 1,
            "timestamp": "2026-08-20T09:00:00+00:00",
            "sender": "Ada Lovelace",
            "channel": "eng",
            "topic": "deploys",
            "content": "shipped v2",
        }
    ],
    "paging": {"found_oldest": False, "found_newest": True, "next_anchor": 1},
}


def test_render_messages_includes_sender_topic_and_body():
    out = render_messages(RESULT)
    assert "Ada Lovelace" in out
    assert "deploys" in out
    assert "shipped v2" in out


def test_render_messages_shows_how_to_get_the_next_page():
    # Why: a truncated result that does not say it is truncated reads as
    # complete, which is the bug this line prevents.
    assert "--anchor 1" in render_messages(RESULT)


def test_render_messages_says_nothing_found_on_empty():
    out = render_messages(
        {"messages": [], "paging": {"found_oldest": True, "found_newest": True, "next_anchor": None}}
    )
    assert "No messages" in out


def test_render_catch_up_shows_counts_per_topic():
    out = render_catch_up(
        {
            "total": 3,
            "groups": [
                {"channel": "eng", "topic": "deploys", "count": 3, "messages": RESULT["messages"]}
            ],
            "paging": {"found_oldest": True, "found_newest": True, "next_anchor": None},
        }
    )
    assert "eng" in out and "deploys" in out and "3" in out


def test_render_channels_lists_names():
    assert "eng" in render_channels({"channels": [{"name": "eng", "stream_id": 12}]})
