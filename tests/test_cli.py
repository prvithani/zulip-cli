import json

from typer.testing import CliRunner

from zulip_cli import cli

runner = CliRunner()


class StubClient:
    pass


def test_search_command_prints_rendered_output(monkeypatch):
    monkeypatch.setattr(cli, "_client", lambda: StubClient())
    monkeypatch.setattr(
        cli.queries,
        "search",
        lambda client, **kw: {
            "messages": [
                {
                    "id": 1,
                    "timestamp": "2026-08-20T09:00:00+00:00",
                    "sender": "Ada",
                    "channel": "eng",
                    "topic": "deploys",
                    "content": "hi",
                }
            ],
            "paging": {"found_oldest": True, "found_newest": True, "next_anchor": None},
        },
    )
    result = runner.invoke(cli.app, ["search", "--channel", "eng", "--text", "hi"])
    assert result.exit_code == 0
    assert "Ada" in result.stdout


def test_json_flag_emits_machine_readable_output(monkeypatch):
    # Why: the CLI is meant to be grepped and piped, so --json must be exactly
    # the same data the MCP server would return.
    payload = {
        "messages": [],
        "paging": {"found_oldest": True, "found_newest": True, "next_anchor": None},
    }
    monkeypatch.setattr(cli, "_client", lambda: StubClient())
    monkeypatch.setattr(cli.queries, "search", lambda client, **kw: payload)
    result = runner.invoke(cli.app, ["search", "--json"])
    assert json.loads(result.stdout) == payload


def test_config_error_exits_nonzero_with_remediation(monkeypatch):
    # Why: an unreadable stack trace here is the difference between a two-second
    # fix and a confusing dead end.
    def boom():
        raise cli.ConfigError("No zuliprc found at /x. Get the API key from Zulip")

    monkeypatch.setattr(cli, "_client", boom)
    result = runner.invoke(cli.app, ["channels"])
    assert result.exit_code != 0
    assert "API key" in result.stdout


def test_send_requires_confirmation_and_aborts_on_no(monkeypatch):
    # Why: an unconfirmed send to a company channel is unrecoverable.
    sent = []
    monkeypatch.setattr(cli, "_client", lambda: StubClient())
    monkeypatch.setattr(
        cli.queries,
        "send_message",
        lambda client, **kw: (sent.append(kw), {"id": 1, "destination": "eng > t"})[1],
    )
    result = runner.invoke(
        cli.app, ["send", "--channel", "eng", "--topic", "t", "hello"], input="n\n"
    )
    assert sent == []
    assert result.exit_code != 0


def test_send_proceeds_with_yes_flag(monkeypatch):
    sent = []
    monkeypatch.setattr(cli, "_client", lambda: StubClient())
    monkeypatch.setattr(
        cli.queries,
        "send_message",
        lambda client, **kw: (sent.append(kw), {"id": 1, "destination": "eng > t"})[1],
    )
    result = runner.invoke(
        cli.app, ["send", "--channel", "eng", "--topic", "t", "--yes", "hello"]
    )
    assert result.exit_code == 0
    assert sent[0]["content"] == "hello"


def test_send_shows_destination_and_body_before_confirming(monkeypatch):
    monkeypatch.setattr(cli, "_client", lambda: StubClient())
    monkeypatch.setattr(
        cli.queries, "send_message", lambda client, **kw: {"id": 1, "destination": "d"}
    )
    result = runner.invoke(
        cli.app, ["send", "--channel", "eng", "--topic", "t", "hello there"], input="n\n"
    )
    assert "eng" in result.stdout
    assert "hello there" in result.stdout
