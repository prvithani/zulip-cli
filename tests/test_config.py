import pytest
from pathlib import Path

from zulip_cli.config import Config, ConfigError, load_config

ZULIPRC = """\
[api]
email=me@example.com
key=abc123
site=https://zulip.example.com/
"""


def write_rc(dirpath: Path, body: str = ZULIPRC) -> Path:
    path = dirpath / ".zuliprc"
    path.write_text(body)
    return path


def test_loads_from_home_zuliprc(tmp_path):
    write_rc(tmp_path)
    cfg = load_config(env={}, home=tmp_path)
    assert cfg == Config(
        site="https://zulip.example.com",
        email="me@example.com",
        api_key="abc123",
    )


def test_zulip_config_env_var_overrides_home(tmp_path):
    # Why: switching machines or testing against a second realm must not require
    # editing the file the rest of the system reads.
    home = tmp_path / "home"
    home.mkdir()
    write_rc(home, ZULIPRC.replace("me@example.com", "wrong@example.com"))
    other = tmp_path / "other.rc"
    other.write_text(ZULIPRC)
    cfg = load_config(env={"ZULIP_CONFIG": str(other)}, home=home)
    assert cfg.email == "me@example.com"


def test_missing_file_raises_with_remediation(tmp_path):
    # Why: a silent empty result here looks identical to "no messages", which is
    # the failure mode this whole error path exists to prevent.
    with pytest.raises(ConfigError) as exc:
        load_config(env={}, home=tmp_path)
    message = str(exc.value)
    assert "zuliprc" in message
    assert "API key" in message


def test_missing_key_names_the_missing_field(tmp_path):
    write_rc(tmp_path, "[api]\nemail=me@example.com\nsite=https://z.example.com\n")
    with pytest.raises(ConfigError) as exc:
        load_config(env={}, home=tmp_path)
    assert "key" in str(exc.value)


def test_missing_api_section_raises(tmp_path):
    write_rc(tmp_path, "[wrong]\nemail=a\nkey=b\nsite=c\n")
    with pytest.raises(ConfigError) as exc:
        load_config(env={}, home=tmp_path)
    assert "[api]" in str(exc.value)


def test_site_trailing_slash_is_stripped(tmp_path):
    # Why: every URL we build joins onto site; a trailing slash yields "//api/v1".
    write_rc(tmp_path)
    assert load_config(env={}, home=tmp_path).site.endswith(".com")
