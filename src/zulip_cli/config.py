"""Credential resolution. Knows nothing about the Zulip API."""

from __future__ import annotations

import configparser
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

REMEDIATION = (
    "Create ~/.zuliprc with:\n"
    "\n"
    "    [api]\n"
    "    email=<your email>\n"
    "    key=<32-char API key>\n"
    "    site=https://zulip.clarisights.com\n"
    "\n"
    "Get the API key from Zulip: gear menu -> Personal settings -> "
    "Account & privacy -> API key. Then: chmod 600 ~/.zuliprc"
)


class ConfigError(Exception):
    """Credentials are missing or unusable. Always actionable."""


@dataclass(frozen=True)
class Config:
    site: str
    email: str
    api_key: str


def load_config(
    env: Mapping[str, str] | None = None,
    home: Path | None = None,
) -> Config:
    env = os.environ if env is None else env
    home = Path.home() if home is None else home

    override = env.get("ZULIP_CONFIG")
    path = Path(override) if override else home / ".zuliprc"

    if not path.is_file():
        raise ConfigError(f"No zuliprc found at {path}.\n\n{REMEDIATION}")

    parser = configparser.ConfigParser()
    parser.read(path)
    if not parser.has_section("api"):
        raise ConfigError(f"{path} has no [api] section.\n\n{REMEDIATION}")

    section = parser["api"]
    missing = [k for k in ("email", "key", "site") if not section.get(k)]
    if missing:
        raise ConfigError(
            f"{path} is missing required key(s): {', '.join(missing)}.\n\n{REMEDIATION}"
        )

    return Config(
        site=section["site"].rstrip("/"),
        email=section["email"],
        api_key=section["key"],
    )
