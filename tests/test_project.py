from zulip_cli.project import paging_hint, project_message, project_messages

# Field names taken from a real response from zulip.clarisights.com.
CHANNEL_MESSAGE = {
    "id": 4242,
    "timestamp": 1755840000,
    "sender_full_name": "Ada Lovelace",
    "sender_email": "ada@example.com",
    "sender_id": 7,
    "display_recipient": "eng",
    "stream_id": 12,
    "subject": "deploys",
    "content": "shipped **v2**",
    "content_type": "text/x-markdown",
    "type": "stream",
    "reactions": [],
    "flags": ["read"],
    "avatar_url": "https://example.com/a.png",
    "client": "website",
    "topic_links": [],
    "submessages": [],
    "is_me_message": False,
    "recipient_id": 99,
    "sender_realm_str": "example",
}

DM_MESSAGE = {
    **CHANNEL_MESSAGE,
    "id": 4243,
    "type": "private",
    "subject": "",
    "stream_id": None,
    "display_recipient": [
        {"id": 7, "full_name": "Ada Lovelace", "email": "ada@example.com"},
        {"id": 12, "full_name": "Me", "email": "me@example.com"},
    ],
}


def test_lean_projection_has_exactly_the_agreed_keys():
    # Why: the key set is the token budget. Adding a field silently inflates
    # every single read the MCP server performs.
    assert set(project_message(CHANNEL_MESSAGE)) == {
        "id",
        "timestamp",
        "sender",
        "channel",
        "topic",
        "content",
    }


def test_lean_projection_keeps_the_id():
    # Why: the id is the anchor for the next page. Dropping it makes paging
    # impossible, which is the one thing the lean form must never break.
    assert project_message(CHANNEL_MESSAGE)["id"] == 4242


def test_lean_projection_uses_raw_markdown_body():
    assert project_message(CHANNEL_MESSAGE)["content"] == "shipped **v2**"


def test_timestamp_is_rendered_as_iso_utc():
    assert project_message(CHANNEL_MESSAGE)["timestamp"].startswith("2025-")


def test_channel_and_topic_come_from_display_recipient_and_subject():
    projected = project_message(CHANNEL_MESSAGE)
    assert projected["channel"] == "eng"
    assert projected["topic"] == "deploys"


def test_dm_channel_is_the_participant_list():
    # Why: 'display_recipient' is a string for channels and a list of user
    # objects for DMs. Rendering the raw list would be unreadable.
    projected = project_message(DM_MESSAGE)
    assert projected["channel"] == "DM: Ada Lovelace, Me"
    assert projected["topic"] == ""


def test_full_projection_returns_the_untouched_payload():
    # Why: 'full' is the escape hatch. If it drops anything, there is no way to
    # recover a field the lean form omitted.
    assert project_message(CHANNEL_MESSAGE, full=True) == CHANNEL_MESSAGE


def test_project_messages_maps_over_the_list():
    assert [m["id"] for m in project_messages([CHANNEL_MESSAGE, DM_MESSAGE])] == [4242, 4243]


def test_paging_hint_reports_oldest_message_id_as_next_anchor():
    # Why: paging is deliberate, so the caller needs the exact anchor to pass
    # back rather than guessing.
    response = {"found_oldest": False, "found_newest": True}
    hint = paging_hint(response, [CHANNEL_MESSAGE, DM_MESSAGE])
    assert hint == {"found_oldest": False, "found_newest": True, "next_anchor": 4242}


def test_paging_hint_has_no_next_anchor_when_history_is_exhausted():
    hint = paging_hint({"found_oldest": True, "found_newest": True}, [CHANNEL_MESSAGE])
    assert hint["next_anchor"] is None


def test_paging_hint_handles_empty_results():
    hint = paging_hint({"found_oldest": True, "found_newest": True}, [])
    assert hint["next_anchor"] is None
