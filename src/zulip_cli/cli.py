"""Human CLI frontend. Thin: no API or narrow logic lives here."""

from __future__ import annotations

import json as jsonlib
from typing import List, Optional

import typer

from zulip_cli import queries
from zulip_cli.client import ZulipClient, ZulipError
from zulip_cli.config import ConfigError, load_config
from zulip_cli.render import render_catch_up, render_channels, render_messages

app = typer.Typer(add_completion=False, help="Read and filter Zulip from the shell.")


def _client() -> ZulipClient:
    return ZulipClient(load_config())


def _emit(result: dict, as_json: bool, renderer) -> None:
    typer.echo(jsonlib.dumps(result, indent=2) if as_json else renderer(result))


def _run(fn, as_json: bool, renderer):
    try:
        _emit(fn(), as_json, renderer)
    except (ConfigError, ZulipError, ValueError) as exc:
        typer.echo(str(exc))
        raise typer.Exit(code=1)


@app.command()
def catchup(
    limit: Optional[int] = typer.Option(None, "--limit"),
    exclude: List[str] = typer.Option([], "--exclude", help="Channel to skip; repeatable."),
    json: bool = typer.Option(False, "--json"),
) -> None:
    """Unread messages, grouped by channel and topic."""
    _run(
        lambda: queries.catch_up(_client(), limit=limit, exclude_channels=list(exclude)),
        json,
        render_catch_up,
    )


@app.command()
def search(
    channel: Optional[str] = typer.Option(None, "--channel"),
    topic: Optional[str] = typer.Option(None, "--topic"),
    sender: Optional[str] = typer.Option(None, "--sender"),
    text: Optional[str] = typer.Option(None, "--text"),
    since: Optional[str] = typer.Option(None, "--since", help="YYYY-MM-DD, ISO, or 7d / 6h."),
    until: Optional[str] = typer.Option(None, "--until"),
    limit: Optional[int] = typer.Option(None, "--limit"),
    full: bool = typer.Option(False, "--full"),
    json: bool = typer.Option(False, "--json"),
) -> None:
    """Search messages with filters."""
    _run(
        lambda: queries.search(
            _client(),
            channel=channel,
            topic=topic,
            sender=sender,
            text=text,
            since=since,
            until=until,
            limit=limit,
            full=full,
        ),
        json,
        render_messages,
    )


@app.command()
def topic(
    channel: str = typer.Argument(...),
    name: str = typer.Argument(...),
    limit: Optional[int] = typer.Option(None, "--limit"),
    anchor: Optional[int] = typer.Option(None, "--anchor"),
    full: bool = typer.Option(False, "--full"),
    json: bool = typer.Option(False, "--json"),
) -> None:
    """Read one channel/topic, oldest first."""
    _run(
        lambda: queries.read_topic(
            _client(), channel=channel, topic=name, limit=limit, anchor=anchor, full=full
        ),
        json,
        render_messages,
    )


@app.command()
def channels(
    channel: Optional[str] = typer.Option(None, "--channel", help="List topics in this channel."),
    json: bool = typer.Option(False, "--json"),
) -> None:
    """List subscriptions, or topics within one channel."""
    _run(lambda: queries.list_channels(_client(), channel=channel), json, render_channels)


@app.command()
def link(
    url: str = typer.Argument(...),
    limit: Optional[int] = typer.Option(None, "--limit"),
    json: bool = typer.Option(False, "--json"),
) -> None:
    """Resolve a Zulip permalink to its messages."""
    _run(lambda: queries.resolve_link(_client(), url=url, limit=limit), json, render_messages)


@app.command()
def raw(
    narrow: str = typer.Argument(..., help='JSON narrow array.'),
    anchor: str = typer.Option("newest", "--anchor"),
    limit: Optional[int] = typer.Option(None, "--limit"),
    json: bool = typer.Option(False, "--json"),
) -> None:
    """Run a literal Zulip narrow."""
    _run(
        lambda: queries.raw_query(
            _client(), narrow=jsonlib.loads(narrow), anchor=anchor, limit=limit
        ),
        json,
        render_messages,
    )


@app.command()
def send(
    content: str = typer.Argument(...),
    channel: Optional[str] = typer.Option(None, "--channel"),
    topic_name: Optional[str] = typer.Option(None, "--topic"),
    to: List[int] = typer.Option([], "--to", help="User id for a DM; repeatable."),
    yes: bool = typer.Option(False, "--yes", help="Skip the confirmation prompt."),
) -> None:
    """Send a message. Confirms first unless --yes."""
    destination = f"{channel} > {topic_name}" if channel else f"DM: {list(to)}"
    if not yes:
        typer.echo(f"About to send to {destination}:\n\n{content}\n")
        typer.confirm("Send it?", abort=True)
    try:
        result = queries.send_message(
            _client(),
            channel=channel,
            topic=topic_name,
            to=list(to) or None,
            content=content,
        )
    except (ConfigError, ZulipError, ValueError) as exc:
        typer.echo(str(exc))
        raise typer.Exit(code=1)
    typer.echo(f"Sent id {result['id']} to {result['destination']}")


def app_main() -> None:
    app()
