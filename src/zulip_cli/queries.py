"""Use-case layer. Sets policy by composing the generic modules below it."""

from __future__ import annotations

import os
import re
from itertools import groupby
from typing import Any

from zulip_cli.client import ZulipClient
from zulip_cli.narrow import build_anchor, build_narrow, clamp_limit, trim_to_range
from zulip_cli.project import paging_hint, project_messages

MESSAGES = "messages"

_NARROW_URL = re.compile(
    r"#narrow/(?:channel|stream)/(?P<channel>[^/]+)"
    r"(?:/topic/(?P<topic>[^/]+))?"
    r"(?:/(?:near|with)/(?P<message_id>\d+))?"
)


def _fetch(
    client: ZulipClient, narrow: list[dict], anchor_params: dict, full: bool
) -> tuple[list[dict], dict]:
    request: dict[str, Any] = {
        "narrow": narrow,
        "apply_markdown": False,
        **anchor_params,
    }
    response = client.get(MESSAGES, request)
    raw = response.get("messages", [])
    return raw, response


def _truncate(messages: list[dict], count: int, forward: bool) -> list[dict]:
    """Enforce the caller's limit.

    Zulip includes the anchor message in addition to num_before/num_after, so a
    request for N can return N+1. Reading forward we keep the earliest N;
    reading backward we keep the newest N.
    """
    if len(messages) <= count:
        return messages
    return messages[:count] if forward else messages[-count:]


def _result(raw: list[dict], response: dict, full: bool) -> dict:
    return {
        "messages": project_messages(raw, full=full),
        "paging": paging_hint(response, raw),
    }


def search(
    client: ZulipClient,
    *,
    channel: str | None = None,
    topic: str | None = None,
    sender: str | None = None,
    text: str | None = None,
    since: str | None = None,
    until: str | None = None,
    limit: int | None = None,
    full: bool = False,
) -> dict:
    count = clamp_limit(limit)
    narrow = build_narrow(channel=channel, topic=topic, sender=sender, search=text)
    anchor_params = build_anchor(since, until, count)
    raw, response = _fetch(client, narrow, anchor_params, full)
    kept = trim_to_range(raw, since, until)
    kept = sorted(kept, key=lambda m: m["id"])
    forward = anchor_params.get("num_after", 0) > 0
    return _result(_truncate(kept, count, forward), response, full)


def read_topic(
    client: ZulipClient,
    *,
    channel: str,
    topic: str,
    limit: int | None = None,
    anchor: int | str | None = None,
    full: bool = False,
) -> dict:
    count = clamp_limit(limit)
    narrow = build_narrow(channel=channel, topic=topic)
    anchor_params = {
        "anchor": anchor if anchor is not None else "newest",
        "num_before": count,
        "num_after": 0,
    }
    raw, response = _fetch(client, narrow, anchor_params, full)
    raw = _truncate(sorted(raw, key=lambda m: m["id"]), count, forward=False)
    return _result(raw, response, full)


def catch_up(
    client: ZulipClient,
    *,
    limit: int | None = None,
    exclude_channels: list[str] | None = None,
    full: bool = False,
) -> dict:
    count = clamp_limit(limit)
    narrow = build_narrow(is_="unread", exclude_channels=exclude_channels)
    raw, response = _fetch(
        client, narrow, {"anchor": "newest", "num_before": count, "num_after": 0}, full
    )

    def key(message: dict) -> tuple:
        return (str(message.get("display_recipient")), message.get("subject", ""), message["id"])

    ordered = _truncate(sorted(raw, key=lambda m: m["id"]), count, forward=False)
    ordered = sorted(ordered, key=key)

    groups = []
    for (channel, topic), items in groupby(ordered, key=lambda m: (key(m)[0], key(m)[1])):
        bucket = list(items)
        groups.append(
            {
                "channel": channel,
                "topic": topic,
                "count": len(bucket),
                "messages": project_messages(bucket, full=full),
            }
        )

    return {
        "groups": groups,
        "total": len(ordered),
        "paging": paging_hint(response, ordered),
    }


def list_channels(client: ZulipClient, *, channel: str | None = None) -> dict:
    if channel is None:
        response = client.get("users/me/subscriptions", {})
        return {"channels": response.get("subscriptions", [])}
    resolved = client.get("get_stream_id", {"stream": channel})
    stream_id = resolved["stream_id"]
    response = client.get(f"users/me/{stream_id}/topics", {})
    return {"channel": channel, "stream_id": stream_id, "topics": response.get("topics", [])}


def parse_narrow_url(url: str) -> dict:
    match = _NARROW_URL.search(url)
    if not match:
        raise ValueError(f"Not a Zulip narrow permalink: {url}")
    channel = match.group("channel")
    if channel and "-" in channel and channel.split("-", 1)[0].isdigit():
        channel = channel.split("-", 1)[1]
    topic = match.group("topic")
    message_id = match.group("message_id")
    return {
        "channel": channel,
        "topic": topic,
        "message_id": int(message_id) if message_id else None,
    }


def resolve_link(
    client: ZulipClient, *, url: str, limit: int | None = None, full: bool = False
) -> dict:
    parsed = parse_narrow_url(url)
    count = clamp_limit(limit)
    narrow = build_narrow(channel=parsed["channel"], topic=parsed["topic"])
    if parsed["message_id"] is not None:
        narrow.append({"operator": "with", "operand": parsed["message_id"]})
        anchor: int | str = parsed["message_id"]
    else:
        anchor = "newest"
    half = max(1, count // 2)
    anchor_params = {"anchor": anchor, "num_before": half, "num_after": half}
    raw, response = _fetch(client, narrow, anchor_params, full)
    kept = _truncate(sorted(raw, key=lambda m: m["id"]), count, forward=True)
    return _result(kept, response, full)


def raw_query(
    client: ZulipClient,
    *,
    narrow: list[dict],
    anchor: int | str = "newest",
    limit: int | None = None,
    full: bool = False,
) -> dict:
    count = clamp_limit(limit)
    anchor_params = {"anchor": anchor, "num_before": count, "num_after": 0}
    raw, response = _fetch(client, narrow, anchor_params, full)
    return _result(_truncate(raw, count, forward=False), response, full)


class WriteNotEnabled(Exception):
    """A write was attempted while the tool is in read-only mode."""


_TRUTHY = {"1", "true", "yes", "on"}


def writes_enabled(env: Any = None, flag: bool = False) -> bool:
    """Fail closed: only an explicit flag or an explicitly truthy env var."""
    env = os.environ if env is None else env
    if flag:
        return True
    return str(env.get("ZULIP_ALLOW_WRITE", "")).strip().lower() in _TRUTHY


def send_message(
    client: ZulipClient,
    *,
    channel: str | None = None,
    topic: str | None = None,
    to: list[int] | None = None,
    content: str,
) -> dict:
    if not content or not content.strip():
        raise ValueError("content is empty; refusing to send")
    if channel and to:
        raise ValueError("specify either channel or to, not both")

    if channel:
        if not topic:
            raise ValueError("a channel message requires a topic")
        request = {"type": "stream", "to": channel, "topic": topic, "content": content}
        destination = f"{channel} > {topic}"
    elif to:
        request = {"type": "direct", "to": to, "content": content}
        destination = "DM: " + ", ".join(str(u) for u in to)
    else:
        raise ValueError("specify a channel (with topic) or a list of user ids in 'to'")

    response = client.post(MESSAGES, request)
    return {"id": response["id"], "destination": destination}
