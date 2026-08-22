# zulip-cli

A CLI and a local MCP server for the self-hosted Zulip realm at
`https://zulip.clarisights.com`. Both frontends share one core, so the CLI and
Claude Code see identical data.

## Setup

Create `~/.zuliprc` (Zulip: gear menu -> Personal settings -> Account & privacy
-> API key, then "Download zuliprc"):

    [api]
    email=<your email>
    key=<32-char API key>
    site=https://zulip.clarisights.com

Then `chmod 600 ~/.zuliprc`. Use a personal key, not a bot key: bots cannot see
your DMs or your unread state.

`ZULIP_CONFIG=/path/to/other.rc` overrides the location.

## CLI

```bash
uv run zc catchup                          # unread, grouped by channel > topic
uv run zc catchup --exclude "Data Observability Alerts"
uv run zc search --channel eng --text pgcdc --since 7d
uv run zc topic eng deploys --limit 100
uv run zc channels                         # subscriptions
uv run zc channels --channel eng           # topics in a channel
uv run zc link 'https://zulip.clarisights.com/#narrow/channel/12-eng/topic/deploys/near/4242'
uv run zc raw '[{"operator":"has","operand":"reaction"}]'
uv run zc send --channel eng --topic deploys "shipped"
```

Every read command takes `--json` for piping, and `--full` where the complete
Zulip payload is wanted instead of the lean projection. `--since` / `--until`
accept `YYYY-MM-DD`, an ISO datetime, or a relative `7d` / `6h`.

## MCP in Claude Code

Read-only:

```bash
claude mcp add zulip --scope user -- \
  uv run --directory /root/Workspace/repos/zulip-cli zc-mcp
```

With sending enabled — this is what lets Claude post to real channels:

```bash
claude mcp add zulip --scope user -- \
  uv run --directory /root/Workspace/repos/zulip-cli zc-mcp --allow-write
```

Without `--allow-write` (or `ZULIP_ALLOW_WRITE=1`), `zulip_send_message` is not
registered at all and does not appear in `tools/list`, so there is nothing to
accidentally allowlist.

## Design notes

- **No date operators in Zulip narrows.** `--since` / `--until` are implemented
  with `anchor_date` plus a client-side trim, not a server-side filter.
- **Zulip counts `num_before`/`num_after` in addition to the anchor message**, so
  a request for N can return N+1. Results are truncated to the requested limit:
  reading forward keeps the earliest N, reading backward keeps the newest N.
- **Reads request raw markdown**, not rendered HTML.
- **Paging is never implicit.** Results carry `next_anchor`; continuing is always
  a deliberate second call. Default limit 50, hard cap 200.
- **Errors are never silent.** Zulip's own message is surfaced verbatim; an
  invalid key can never be mistaken for "no messages found".

## Tests

```bash
uv run --extra dev pytest            # 90 tests, offline, against fakes
uv run --extra dev pytest -m live    # 5 tests, hits the real server
```

Docs: `docs/superpowers/specs/` (design) and `docs/superpowers/plans/` (plan).
