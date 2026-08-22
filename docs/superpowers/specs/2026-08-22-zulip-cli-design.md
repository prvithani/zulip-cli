# zulip-cli — Design

Date: 2026-08-22
Status: implemented on branch feat/zulip-cli

## Purpose

A local CLI for reading, filtering, and posting to the self-hosted Zulip realm
at `https://zulip.clarisights.com`, with a second frontend that exposes the same
operations to Claude Code as a stdio MCP server.

Two audiences, one core:

- A human at a shell who wants to grep their Zulip.
- Claude Code, which needs catch-up digests, search/recall, thread context while
  working on code, and (gated) the ability to reply.

## Verified environment

All of the following were checked against the live server on 2026-08-22 rather
than assumed from documentation.

| Fact | Value |
| --- | --- |
| Server version | `12.0-843-g2fed00ab6b`, feature level 509 |
| Auth methods enabled | password, email (no SSO) |
| Credential | personal API key, `user_id: 12`, `is_bot: false` |
| Subscriptions | 71 channels |
| `apply_markdown=false` | returns `content_type: text/x-markdown` |
| `is:unread` narrow | supported server-side (`result: success`) |
| `anchor=date` + `anchor_date` | supported (`result: success`) |
| Paging metadata | `found_oldest`, `found_newest`, `found_anchor`, `history_limited` |

Confirmed message payload fields (20): `avatar_url`, `client`, `content`,
`content_type`, `display_recipient`, `flags`, `id`, `is_me_message`, `reactions`,
`recipient_id`, `sender_email`, `sender_full_name`, `sender_id`,
`sender_realm_str`, `stream_id`, `subject`, `submessages`, `timestamp`,
`topic_links`, `type`.

### Constraint: no date operators in narrows

Zulip's narrow language has no `before:`/`after:` operators. Date filtering is
therefore client-side logic in this tool, expressed through the anchor:

- Neither bound: `anchor="newest"`, `num_before=limit`.
- `since` only: `anchor="date"`, `anchor_date=since`, `num_after=limit`.
- `until` given: anchor at `until`, `num_before=limit`, then discard messages
  older than `since` client-side.

## Architecture

Shared core, two thin frontends. No subprocess bridge; the MCP server imports
the same functions the CLI calls.

```
src/zulip_cli/
  config.py       ~/.zuliprc + env -> Config (site, email, key)
  client.py       HTTP transport: auth, 429/retry-after, Zulip error -> typed exception
  narrow.py       filter kwargs -> Zulip narrow array; date -> anchor/anchor_date
  queries.py      one function per use case; returns plain data
  project.py      message dict -> lean projection, or untouched payload
  render.py       plain data -> human-readable text for the CLI
  cli.py          typer frontend            (entry point: zc)
  mcp_server.py   MCPServer stdio frontend  (entry point: zc-mcp)
tests/
```

Layering rule: `client.py` and `narrow.py` provide generic mechanism and must not
know the name of any use case. `queries.py` sets policy by composing them.
`render.py` and `mcp_server.py` never call `client.py` directly.

Packaging: `uv`-managed `pyproject.toml`, two console scripts.

Transport dependency: the official `zulip` PyPI client is used for HTTP transport
(maintained by Zulip; provides `.zuliprc` parsing, session reuse, 5xx and
connection retry, and a `call_endpoint` escape hatch for endpoints it lacks).
We do not expose its objects past `client.py`.

Verified library behavior, checked by introspecting the installed packages
(`zulip 0.9.1`, `mcp 2.0.0`) rather than assumed:

- `zulip.Client` **never raises on API errors.** It returns
  `{"result": "error", "msg": ..., "code": ...}`, or
  `{"result": "http-error", "status_code": N}` when the body is not JSON.
  Converting these into typed exceptions is entirely `client.py`'s job.
- `retry_on_errors=True` covers **only 5xx and connection errors**, with a fixed
  1-second sleep and at most 10 attempts. **It does not handle 429.** Rate-limit
  responses fall straight through to the caller, so `client.py` implements
  `retry-after` handling itself (see Error handling).
- `mcp.server.fastmcp` **does not exist** in `mcp 2.0.0`; `FastMCP` was replaced.
  The high-level API is `mcp.server.MCPServer`, with a `@server.tool()`
  decorator, `add_tool`/`remove_tool`, and `server.run(transport="stdio")`.
  `remove_tool` is what makes conditional write-tool registration clean.

Pinned floors: `zulip>=0.9.1`, `mcp>=2.0.0`, `typer>=0.27`, `pytest>=9.1`.

## Surface

Seven operations, identical in both frontends.

| Operation | Behavior |
| --- | --- |
| `catch_up` | Unread messages across subscriptions via the `is:unread` narrow, grouped channel -> topic. No event queue. |
| `search` | Full-text plus filters: channel, topic, sender, `has`, `is`, date range, limit. |
| `read_topic` | One channel/topic in full, oldest -> newest, paged. |
| `list_channels` | Subscriptions; optionally the topic list for one channel. |
| `resolve_link` | A `#narrow/...` permalink -> the messages it points at. The message id in the link becomes the anchor; the `with` operator resolves it to its containing conversation. (`near` is not used: it is accepted but has no server-side filtering effect.) |
| `send_message` | Channel+topic or DM. Registered only when writes are enabled. |
| `raw_query` | Escape hatch: literal narrow array plus anchor/limit. |

## Output shape

Requests set `apply_markdown=false` so message bodies arrive as raw markdown
rather than rendered HTML.

Lean projection (default): `id`, `timestamp`, `sender`, `channel`, `topic`,
`content`. Passing `full=true` returns the untouched Zulip payload, so no field
is irrecoverably dropped.

Zulip counts `num_before` / `num_after` in addition to the anchor message, so a
request for N can return N+1 (confirmed live: `--limit 3` returned 4). Results
are therefore truncated to the requested limit: reading forward keeps the
earliest N, reading backward keeps the newest N, so "the latest 3" never drops
the latest message. `resolve_link` splits its window in half either side of the
anchor so its total also respects the limit.

Paging is never implicit. Every query takes an explicit `limit` (default 50, hard
cap 200 on the MCP path). Each response carries Zulip's `found_oldest` /
`found_newest` plus a next-anchor value, so continuing is always a deliberate
second call rather than a silent multi-thousand-message fetch.

## Configuration

`ZULIP_CONFIG` (path) takes precedence, else `~/.zuliprc`, which must contain:

```ini
[api]
email=<user email>
key=<32-char API key>
site=https://zulip.clarisights.com
```

The file is a bearer credential in plaintext and must be mode `600`. A personal
key is required: bot keys see only their own subscriptions and no DMs.

Missing or malformed config fails immediately with the steps to mint a key
(Personal settings -> Account & privacy -> API key), never with a generic stack
trace.

## Write gating

Default is read-only. `zc-mcp` enables writes only with `--allow-write` or
`ZULIP_ALLOW_WRITE=1`; without it, `send_message` is **not registered** — it does
not appear in `tools/list`, so there is nothing to accidentally allowlist in the
harness.

The CLI's `zc send` is always available (a human is typing) but confirms
interactively, showing destination and rendered body, unless `--yes` is passed.

## Error handling

Fail loud. Zulip's `msg` string is surfaced verbatim; no error is collapsed into
an empty result set, because "no messages found" and "your key is invalid" must
never look alike.

Because the transport client returns error dicts rather than raising,
`client.py` inspects `result` on every response and raises a typed exception.
Nothing downstream of `client.py` ever sees a raw error dict.

Error responses always carry a `code` field, so mapping is keyed on `code` and
never needs the HTTP status (which the transport client discards for JSON
bodies). Codes observed against the live server:

| Case | `code` | Maps to |
| --- | --- | --- |
| Invalid API key | `UNAUTHORIZED` | `AuthError` |
| Unknown channel in a narrow | `BAD_NARROW` | `QueryError` |
| Unknown narrow operator | `BAD_NARROW` | `QueryError` |
| Send to nonexistent channel | `STREAM_DOES_NOT_EXIST` | `NotFoundError` |
| Rate limited | `RATE_LIMIT_HIT` | retried, then `RateLimitError` |

Any unrecognized `code` raises the base `ZulipError` carrying Zulip's `msg`
verbatim. Unknown codes are never swallowed.

- Config missing/invalid: exit non-zero with remediation steps.
- 401: reported as invalid credentials.
- Missing channel / no permission: Zulip's own message, verbatim.
- 429 (`code == "RATE_LIMIT_HIT"`): sleep for the response's `retry-after`
  (a float, in seconds), at most 3 bounded retries, then raise. This is our
  code — the transport client does not do it.
- MCP path: the above become MCP tool errors, not empty successful responses.

## Testing

Tests encode why each behavior matters, not merely what it does.

- `narrow.py`: table-driven. A `since` bound must produce a forward anchor; an
  `until` bound must produce a backward one; negated operators must round-trip.
- `project.py`: the lean projection must always retain the message `id`, because
  losing it makes paging impossible.
- `config.py`: env must beat `.zuliprc`; absent config must fail loudly.
- `queries.py`: against a fake client.
- `client.py`: against recorded response fixtures, so projections are tested
  against real payload shapes rather than a guess at the schema.
- `mcp_server.py`: assert the registered tool set differs with and without
  `--allow-write`. This is the security-relevant assertion.
- One live smoke test, marked and skipped by default, requiring real
  credentials. It is the only test that proves auth works end to end.

Fixtures are captured from a scratch channel, and sender names and emails are
redacted before anything is committed. Real colleagues' messages do not enter
version control.

## Registration in Claude Code

```
claude mcp add zulip --scope user -- \
  uv run --directory /root/Workspace/repos/zulip-cli zc-mcp
```

Adding `--allow-write` to that command is the deliberate act that enables
posting.

## Out of scope

- Real-time event queue / streaming (`/register`, `/events`). Unread counts are
  served by the `is:unread` narrow instead.
- Server-side summarization. Digesting stays in the model's hands so nothing is
  dropped outside the user's view.
- Message editing, reactions, channel administration.
- Any credential store beyond `.zuliprc` and env vars.
