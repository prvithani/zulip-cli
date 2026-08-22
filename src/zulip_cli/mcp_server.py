"""MCP stdio frontend. Thin: no API or narrow logic lives here."""

from __future__ import annotations

import argparse
from typing import Any, Callable, Optional

from mcp.server import MCPServer

from zulip_cli import queries
from zulip_cli.client import ZulipClient
from zulip_cli.config import load_config
from zulip_cli.queries import writes_enabled

READ_TOOLS = (
    "zulip_catch_up",
    "zulip_search",
    "zulip_read_topic",
    "zulip_list_channels",
    "zulip_resolve_link",
    "zulip_raw_query",
)
WRITE_TOOLS = ("zulip_send_message",)


def build_server(
    allow_write: bool = False,
    client_factory: Optional[Callable[[], Any]] = None,
) -> MCPServer:
    factory = client_factory or (lambda: ZulipClient(load_config()))
    server = MCPServer(name="zulip", version="0.1.0")

    @server.tool(name="zulip_catch_up")
    def zulip_catch_up(
        limit: int | None = None, exclude_channels: list[str] | None = None
    ) -> dict:
        """Unread Zulip messages, grouped by channel and topic."""
        return queries.catch_up(factory(), limit=limit, exclude_channels=exclude_channels)

    @server.tool(name="zulip_search")
    def zulip_search(
        channel: str | None = None,
        topic: str | None = None,
        sender: str | None = None,
        text: str | None = None,
        since: str | None = None,
        until: str | None = None,
        limit: int | None = None,
        full: bool = False,
    ) -> dict:
        """Search Zulip messages. Dates accept YYYY-MM-DD, ISO, or 7d / 6h."""
        return queries.search(
            factory(),
            channel=channel,
            topic=topic,
            sender=sender,
            text=text,
            since=since,
            until=until,
            limit=limit,
            full=full,
        )

    @server.tool(name="zulip_read_topic")
    def zulip_read_topic(
        channel: str,
        topic: str,
        limit: int | None = None,
        anchor: int | None = None,
        full: bool = False,
    ) -> dict:
        """Read one channel/topic oldest-first. Pass 'anchor' to page further back."""
        return queries.read_topic(
            factory(), channel=channel, topic=topic, limit=limit, anchor=anchor, full=full
        )

    @server.tool(name="zulip_list_channels")
    def zulip_list_channels(channel: str | None = None) -> dict:
        """List subscribed channels, or the topics inside one channel."""
        return queries.list_channels(factory(), channel=channel)

    @server.tool(name="zulip_resolve_link")
    def zulip_resolve_link(url: str, limit: int | None = None, full: bool = False) -> dict:
        """Resolve a Zulip #narrow permalink to the messages it points at."""
        return queries.resolve_link(factory(), url=url, limit=limit, full=full)

    @server.tool(name="zulip_raw_query")
    def zulip_raw_query(
        narrow: list[dict],
        anchor: str = "newest",
        limit: int | None = None,
        full: bool = False,
    ) -> dict:
        """Run a literal Zulip narrow array. Escape hatch for unusual queries."""
        return queries.raw_query(
            factory(), narrow=narrow, anchor=anchor, limit=limit, full=full
        )

    if allow_write:

        @server.tool(name="zulip_send_message")
        def zulip_send_message(
            content: str,
            channel: str | None = None,
            topic: str | None = None,
            to: list[int] | None = None,
        ) -> dict:
            """Send a Zulip message to a channel+topic, or a DM to user ids."""
            return queries.send_message(
                factory(), channel=channel, topic=topic, to=to, content=content
            )

    return server


def main() -> None:
    parser = argparse.ArgumentParser(prog="zc-mcp")
    parser.add_argument(
        "--allow-write",
        action="store_true",
        help="Register the send_message tool. Off by default.",
    )
    args = parser.parse_args()
    build_server(allow_write=writes_enabled(flag=args.allow_write)).run(transport="stdio")
