import pytest

from zulip_cli.client import ZulipClient
from zulip_cli.config import Config
from zulip_cli.queries import send_message, writes_enabled

CONFIG = Config(site="https://z.example.com", email="me@example.com", api_key="k")


class RecordingTransport:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def call_endpoint(self, url=None, method="POST", request=None, **kwargs):
        self.calls.append({"url": url, "method": method, "request": request})
        return self.responses.pop(0)


def client_with(*responses):
    transport = RecordingTransport(*responses)
    return ZulipClient(CONFIG, transport=transport, sleep=lambda _: None), transport


def test_channel_message_sends_type_stream_with_topic():
    client, transport = client_with({"result": "success", "id": 7})
    out = send_message(client, channel="eng", topic="deploys", content="hi")
    assert transport.calls[0]["request"] == {
        "type": "stream",
        "to": "eng",
        "topic": "deploys",
        "content": "hi",
    }
    assert transport.calls[0]["method"] == "POST"
    assert out == {"id": 7, "destination": "eng > deploys"}


def test_direct_message_sends_type_direct_without_topic():
    client, transport = client_with({"result": "success", "id": 8})
    out = send_message(client, to=[9, 10], content="hi")
    assert transport.calls[0]["request"] == {
        "type": "direct",
        "to": [9, 10],
        "content": "hi",
    }
    assert out["destination"] == "DM: 9, 10"


def test_channel_message_without_topic_is_rejected_before_sending():
    # Why: Zulip would reject it anyway, but failing locally means we never
    # make a write request we know is malformed.
    client, transport = client_with()
    with pytest.raises(ValueError, match="topic"):
        send_message(client, channel="eng", content="hi")
    assert transport.calls == []


def test_sending_to_neither_channel_nor_user_is_rejected():
    client, transport = client_with()
    with pytest.raises(ValueError):
        send_message(client, content="hi")
    assert transport.calls == []


def test_empty_content_is_rejected():
    client, transport = client_with()
    with pytest.raises(ValueError, match="content"):
        send_message(client, channel="eng", topic="t", content="   ")
    assert transport.calls == []


def test_writes_are_disabled_by_default():
    # Why: this default is the entire safety story. If it flips, Claude can
    # post to a company channel without anyone opting in.
    assert writes_enabled(env={}) is False


def test_writes_enabled_by_flag():
    assert writes_enabled(env={}, flag=True) is True


def test_writes_enabled_by_env_var():
    assert writes_enabled(env={"ZULIP_ALLOW_WRITE": "1"}) is True


@pytest.mark.parametrize("value", ["0", "", "false", "no"])
def test_ambiguous_env_values_do_not_enable_writes(value):
    # Why: a half-set env var must fail closed, not open.
    assert writes_enabled(env={"ZULIP_ALLOW_WRITE": value}) is False
