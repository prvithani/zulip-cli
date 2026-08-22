"""Message projection. Generic mechanism: no use-case knowledge."""

from __future__ import annotations

from datetime import datetime, timezone

LEAN_KEYS = ("id", "timestamp", "sender", "channel", "topic", "content")


def _channel_name(message: dict) -> str:
    recipient = message.get("display_recipient")
    if isinstance(recipient, list):
        names = ", ".join(p.get("full_name", "?") for p in recipient)
        return f"DM: {names}"
    return recipient or ""


def project_message(message: dict, full: bool = False) -> dict:
    if full:
        return message
    return {
        "id": message["id"],
        "timestamp": datetime.fromtimestamp(
            message["timestamp"], tz=timezone.utc
        ).isoformat(),
        "sender": message.get("sender_full_name", ""),
        "channel": _channel_name(message),
        "topic": message.get("subject", "") or "",
        "content": message.get("content", ""),
    }


def project_messages(messages: list[dict], full: bool = False) -> list[dict]:
    return [project_message(m, full=full) for m in messages]


def paging_hint(response: dict, messages: list[dict]) -> dict:
    found_oldest = bool(response.get("found_oldest", False))
    next_anchor = None
    if messages and not found_oldest:
        next_anchor = min(m["id"] for m in messages)
    return {
        "found_oldest": found_oldest,
        "found_newest": bool(response.get("found_newest", False)),
        "next_anchor": next_anchor,
    }
