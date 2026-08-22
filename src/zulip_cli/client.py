"""Transport and error mapping. Generic mechanism: knows no use cases."""

from __future__ import annotations

import time
from typing import Any, Callable, Protocol

from zulip_cli.config import Config

MAX_RATE_LIMIT_RETRIES = 3


class ZulipError(Exception):
    """A Zulip API error, surfaced with the server's own message."""

    def __init__(self, msg: str, code: str | None = None, raw: dict | None = None):
        super().__init__(msg)
        self.msg = msg
        self.code = code
        self.raw = raw or {}


class AuthError(ZulipError):
    """Credentials rejected."""


class QueryError(ZulipError):
    """The request was malformed or the narrow was invalid."""


class NotFoundError(ZulipError):
    """A referenced channel, topic, or user does not exist."""


class RateLimitError(ZulipError):
    """Rate limited, and retries were exhausted."""


_CODE_MAP: dict[str, type[ZulipError]] = {
    "UNAUTHORIZED": AuthError,
    "BAD_NARROW": QueryError,
    "BAD_REQUEST": QueryError,
    "STREAM_DOES_NOT_EXIST": NotFoundError,
}


class Transport(Protocol):
    def call_endpoint(
        self, url: str | None = ..., method: str = ..., request: dict | None = ...
    ) -> dict[str, Any]: ...


def _build_transport(config: Config) -> Transport:
    import zulip

    return zulip.Client(
        email=config.email,
        api_key=config.api_key,
        site=config.site,
        client="zulip-cli",
    )


class ZulipClient:
    def __init__(
        self,
        config: Config,
        transport: Transport | None = None,
        sleep: Callable[[float], Any] = time.sleep,
    ):
        self._config = config
        self._transport = transport if transport is not None else _build_transport(config)
        self._sleep = sleep

    def get(self, path: str, params: dict) -> dict:
        return self._call(path, "GET", params)

    def post(self, path: str, params: dict) -> dict:
        return self._call(path, "POST", params)

    def _call(self, path: str, method: str, params: dict) -> dict:
        attempts = 0
        while True:
            response = self._transport.call_endpoint(path, method=method, request=params)
            if response.get("result") == "success":
                return response

            code = response.get("code")
            msg = response.get("msg", "Unknown error from Zulip")

            if code == "RATE_LIMIT_HIT" and attempts < MAX_RATE_LIMIT_RETRIES:
                self._sleep(float(response.get("retry-after", 1.0)))
                attempts += 1
                continue
            if code == "RATE_LIMIT_HIT":
                raise RateLimitError(msg, code, response)

            if response.get("result") == "http-error":
                status = response.get("status_code")
                raise ZulipError(f"HTTP {status} from Zulip: {msg}", code, response)

            raise _CODE_MAP.get(code, ZulipError)(msg, code, response)
