"""Narrow, anchor, and date-window construction.

Generic mechanism. Zulip narrows have no date operators, so date filtering is
expressed as an anchor plus a client-side trim.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any

DEFAULT_LIMIT = 50
MAX_LIMIT = 200

_RELATIVE = re.compile(r"^(\d+)([dh])$")


def parse_date(value: str) -> datetime:
    """Accept 'YYYY-MM-DD', an ISO datetime, or a relative '7d' / '6h'."""
    match = _RELATIVE.match(value.strip())
    if match:
        amount, unit = int(match.group(1)), match.group(2)
        delta = timedelta(days=amount) if unit == "d" else timedelta(hours=amount)
        return datetime.now(timezone.utc) - delta
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def clamp_limit(limit: int | None, default: int = DEFAULT_LIMIT, cap: int = MAX_LIMIT) -> int:
    if limit is None:
        return default
    return max(1, min(int(limit), cap))


def build_narrow(
    channel: str | None = None,
    topic: str | None = None,
    sender: str | None = None,
    search: str | None = None,
    is_: str | None = None,
    has: str | None = None,
    dm: Any = None,
    exclude_channels: list[str] | None = None,
) -> list[dict]:
    narrow: list[dict] = []
    for operator, operand in (
        ("channel", channel),
        ("topic", topic),
        ("sender", sender),
        ("search", search),
        ("is", is_),
        ("has", has),
        ("dm", dm),
    ):
        if operand is not None:
            narrow.append({"operator": operator, "operand": operand})
    for name in exclude_channels or []:
        narrow.append({"operator": "channel", "operand": name, "negated": True})
    return narrow


def build_anchor(since: str | None, until: str | None, limit: int) -> dict:
    """Turn a date window into Zulip anchor parameters."""
    if until is not None:
        return {
            "anchor": "date",
            "anchor_date": parse_date(until).isoformat(),
            "num_before": limit,
            "num_after": 0,
        }
    if since is not None:
        return {
            "anchor": "date",
            "anchor_date": parse_date(since).isoformat(),
            "num_before": 0,
            "num_after": limit,
        }
    return {"anchor": "newest", "num_before": limit, "num_after": 0}


def trim_to_range(
    messages: list[dict], since: str | None, until: str | None
) -> list[dict]:
    """Enforce the window the server could not filter on."""
    if since is None and until is None:
        return messages
    lower = parse_date(since).timestamp() if since else float("-inf")
    upper = parse_date(until).timestamp() if until else float("inf")
    return [m for m in messages if lower <= m["timestamp"] <= upper]
