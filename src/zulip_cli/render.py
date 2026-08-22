"""Human-readable rendering. Used only by the CLI frontend."""

from __future__ import annotations


def _message_block(message: dict) -> str:
    header = f"[{message['timestamp']}] {message['sender']}"
    location = f"{message['channel']}"
    if message.get("topic"):
        location += f" > {message['topic']}"
    return f"{header}\n  {location}  (id {message['id']})\n  {message['content']}"


def _paging_line(paging: dict) -> str:
    anchor = paging.get("next_anchor")
    if anchor is None:
        return "-- end of history --"
    return f"-- more available; continue with --anchor {anchor} --"


def render_messages(result: dict) -> str:
    messages = result.get("messages", [])
    if not messages:
        return "No messages matched."
    body = "\n\n".join(_message_block(m) for m in messages)
    return f"{body}\n\n{_paging_line(result.get('paging', {}))}"


def render_catch_up(result: dict) -> str:
    groups = result.get("groups", [])
    if not groups:
        return "Nothing unread."
    lines = [f"{result.get('total', 0)} unread message(s):", ""]
    for group in groups:
        lines.append(f"{group['channel']} > {group['topic']}  ({group['count']})")
        for message in group["messages"]:
            first_line = message["content"].splitlines()[0] if message["content"] else ""
            lines.append(f"    {message['sender']}: {first_line[:100]}")
        lines.append("")
    lines.append(_paging_line(result.get("paging", {})))
    return "\n".join(lines)


def render_channels(result: dict) -> str:
    if "topics" in result:
        header = f"Topics in {result.get('channel', '')}:"
        rows = [f"  {t['name']}  (last id {t['max_id']})" for t in result["topics"]]
        return "\n".join([header, *rows]) if rows else f"{header}\n  (none)"
    rows = sorted(c["name"] for c in result.get("channels", []))
    return "\n".join([f"{len(rows)} subscription(s):", *(f"  {r}" for r in rows)])
