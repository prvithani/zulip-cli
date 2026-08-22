import pytest

from zulip_cli.mcp_server import READ_TOOLS, WRITE_TOOLS, build_server


async def tool_names(server):
    return {tool.name for tool in await server.list_tools()}


async def test_read_tools_are_always_registered():
    names = await tool_names(build_server(allow_write=False, client_factory=lambda: object()))
    assert set(READ_TOOLS) <= names


async def test_write_tool_is_absent_by_default():
    # Why: this is THE security assertion. If send appears in tools/list without
    # an explicit opt-in, one careless allowlist entry lets Claude post to a
    # company channel.
    names = await tool_names(build_server(allow_write=False, client_factory=lambda: object()))
    assert names.isdisjoint(WRITE_TOOLS)


async def test_write_tool_appears_only_with_allow_write():
    names = await tool_names(build_server(allow_write=True, client_factory=lambda: object()))
    assert set(WRITE_TOOLS) <= names


async def test_tool_sets_differ_between_the_two_modes():
    read_only = await tool_names(build_server(allow_write=False, client_factory=lambda: object()))
    writable = await tool_names(build_server(allow_write=True, client_factory=lambda: object()))
    assert writable - read_only == set(WRITE_TOOLS)


async def test_search_tool_delegates_to_queries(monkeypatch):
    from zulip_cli import mcp_server

    captured = {}

    def fake_search(client, **kwargs):
        captured.update(kwargs)
        return {"messages": [], "paging": {}}

    monkeypatch.setattr(mcp_server.queries, "search", fake_search)
    server = build_server(allow_write=False, client_factory=lambda: object())
    await server.call_tool("zulip_search", {"channel": "eng", "text": "pgcdc"})
    assert captured["channel"] == "eng"
    assert captured["text"] == "pgcdc"
