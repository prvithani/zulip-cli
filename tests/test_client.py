import pytest

from zulip_cli.client import (
    AuthError,
    NotFoundError,
    QueryError,
    RateLimitError,
    ZulipClient,
    ZulipError,
)
from zulip_cli.config import Config

CONFIG = Config(site="https://z.example.com", email="me@example.com", api_key="k")


class FakeTransport:
    """Stands in for zulip.Client, which returns error dicts and never raises."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def call_endpoint(self, url=None, method="POST", request=None, **kwargs):
        self.calls.append((url, method, request))
        return self.responses.pop(0)


def make(*responses):
    slept = []
    transport = FakeTransport(*responses)
    client = ZulipClient(CONFIG, transport=transport, sleep=slept.append)
    return client, transport, slept


def test_success_returns_payload():
    client, transport, _ = make({"result": "success", "messages": [1, 2]})
    assert client.get("messages", {"anchor": "newest"})["messages"] == [1, 2]
    assert transport.calls == [("messages", "GET", {"anchor": "newest"})]


def test_unauthorized_maps_to_auth_error():
    # Why: an invalid key must never be reportable as "no results found".
    client, _, _ = make({"result": "error", "code": "UNAUTHORIZED", "msg": "Invalid API key"})
    with pytest.raises(AuthError) as exc:
        client.get("users/me", {})
    assert "Invalid API key" in str(exc.value)


def test_bad_narrow_maps_to_query_error():
    client, _, _ = make(
        {"result": "error", "code": "BAD_NARROW", "msg": "Invalid narrow operator: unknown channel x"}
    )
    with pytest.raises(QueryError) as exc:
        client.get("messages", {})
    assert "unknown channel x" in str(exc.value)


def test_missing_stream_maps_to_not_found():
    client, _, _ = make(
        {"result": "error", "code": "STREAM_DOES_NOT_EXIST", "msg": "Channel 'x' does not exist"}
    )
    with pytest.raises(NotFoundError):
        client.post("messages", {})


def test_unknown_code_raises_base_error_with_verbatim_msg():
    # Why: an unrecognized code must surface, not be swallowed into a generic
    # message that hides what the server actually said.
    client, _, _ = make({"result": "error", "code": "WEIRD_NEW_CODE", "msg": "something odd"})
    with pytest.raises(ZulipError) as exc:
        client.get("messages", {})
    assert exc.value.code == "WEIRD_NEW_CODE"
    assert "something odd" in str(exc.value)


def test_http_error_without_json_body_raises():
    client, _, _ = make({"result": "http-error", "status_code": 502, "msg": "Unexpected error"})
    with pytest.raises(ZulipError) as exc:
        client.get("messages", {})
    assert "502" in str(exc.value)


def test_rate_limit_retries_using_retry_after_then_succeeds():
    # Why: the transport client does NOT handle 429; if we don't, a burst of
    # paging calls fails hard mid-digest.
    limited = {
        "result": "error",
        "code": "RATE_LIMIT_HIT",
        "msg": "API usage exceeded rate limit",
        "retry-after": 1.5,
    }
    client, transport, slept = make(limited, limited, {"result": "success", "ok": True})
    assert client.get("messages", {})["ok"] is True
    assert slept == [1.5, 1.5]
    assert len(transport.calls) == 3


def test_rate_limit_gives_up_after_max_retries():
    limited = {
        "result": "error",
        "code": "RATE_LIMIT_HIT",
        "msg": "API usage exceeded rate limit",
        "retry-after": 0.5,
    }
    client, transport, slept = make(limited, limited, limited, limited)
    with pytest.raises(RateLimitError):
        client.get("messages", {})
    assert len(slept) == 3
    assert len(transport.calls) == 4
