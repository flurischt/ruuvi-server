"""Unit tests for configuration loading and CLI argument overrides."""

from __future__ import annotations

from pathlib import Path
import pytest

from ruuvi_mqtt_server.cli import resolve_config_from_args
from ruuvi_mqtt_server.config import load_config, normalize_mac


def test_normalize_mac() -> None:
    assert normalize_mac("cb:b8:33:4c:88:4f") == "CB:B8:33:4C:88:4F"
    assert normalize_mac("cb-b8-33-4c-88-4f") == "CB:B8:33:4C:88:4F"
    assert normalize_mac("cbb8334c884f") == "CB:B8:33:4C:88:4F"


def test_default_config_when_no_file() -> None:
    cfg = load_config(config_path=None)
    assert cfg.broker.host == "0.0.0.0"
    assert cfg.broker.port == 1883
    assert cfg.broker.allow_anonymous is True
    assert cfg.ruuvi.topic_prefix == "ruuvi"
    assert cfg.ruuvi.deduplicate is True
    assert cfg.logging.format == "pretty"
    assert cfg.logging.level == "INFO"


def test_load_config_from_toml_file_and_immutability(tmp_path: Path) -> None:
    toml_file = tmp_path / "custom.toml"
    toml_file.write_text(
        """
[broker]
host = "127.0.0.1"
port = 11883
username = "ruuvi_gw"
password = "secret"

[ruuvi]
topic_prefix = "home/ruuvi"
deduplicate = false

[ruuvi.sensor_names]
"cb:b8:33:4c:88:4f" = "Sauna"

[logging]
level = "debug"
format = "json"
""",
        encoding="utf-8",
    )

    cfg = load_config(config_path=toml_file)
    assert cfg.broker.host == "127.0.0.1"
    assert cfg.broker.port == 11883
    assert cfg.broker.username == "ruuvi_gw"
    assert cfg.broker.password == "secret"
    assert cfg.broker.allow_anonymous is False
    assert cfg.ruuvi.topic_prefix == "home/ruuvi"
    assert cfg.ruuvi.deduplicate is False
    assert cfg.ruuvi.get_sensor_name("CB:B8:33:4C:88:4F") == "Sauna"
    assert cfg.logging.level == "DEBUG"
    assert cfg.logging.format == "json"

    with pytest.raises(TypeError):
        cfg.ruuvi.sensor_names["AA:BB:CC:DD:EE:FF"] = "Kitchen"  # type: ignore[index]


def test_cli_overrides_take_precedence(tmp_path: Path) -> None:
    toml_file = tmp_path / "config.toml"
    toml_file.write_text(
        """
[broker]
host = "0.0.0.0"
port = 1883
""",
        encoding="utf-8",
    )

    cfg = resolve_config_from_args(
        [
            "--config",
            str(toml_file),
            "--host",
            "127.0.0.1",
            "--port",
            "19999",
            "--topic-prefix",
            "custom_prefix",
            "--log-format",
            "json",
            "--log-level",
            "DEBUG",
            "--no-deduplicate",
        ]
    )
    assert cfg.broker.host == "127.0.0.1"
    assert cfg.broker.port == 19999
    assert cfg.ruuvi.topic_prefix == "custom_prefix"
    assert cfg.logging.format == "json"
    assert cfg.logging.level == "DEBUG"
    assert cfg.ruuvi.deduplicate is False


def test_missing_config_file_raises() -> None:
    with pytest.raises(FileNotFoundError):
        load_config(config_path="/nonexistent/path/to/config.toml")


def test_invalid_port_or_format_raises() -> None:
    with pytest.raises(ValueError, match="Invalid broker port"):
        load_config(cli_overrides={"port": 70000})

    with pytest.raises(ValueError, match="Invalid log format"):
        load_config(cli_overrides={"log_format": "xml"})
