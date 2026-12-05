"""Configuration management using TOML (stdlib tomllib) and CLI overrides."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
import tomllib
from types import MappingProxyType
from typing import Any


@dataclass(frozen=True)
class BrokerConfig:
    """Configuration for the embedded MQTT broker."""

    host: str = "0.0.0.0"
    port: int = 1883
    username: str = ""
    password: str = ""

    @property
    def allow_anonymous(self) -> bool:
        return not bool(self.username)


@dataclass(frozen=True)
class RuuviConfig:
    """Configuration for Ruuvi Gateway topic subscription and processing."""

    topic_prefix: str = "ruuvi"
    deduplicate: bool = True
    sensor_names: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.sensor_names, MappingProxyType):
            object.__setattr__(
                self, "sensor_names", MappingProxyType(dict(self.sensor_names))
            )

    def get_sensor_name(self, sensor_mac: str) -> str | None:
        return self.sensor_names.get(sensor_mac.upper())


@dataclass(frozen=True)
class LoggingConfig:
    """Configuration for structured console output."""

    level: str = "INFO"
    format: str = "pretty"  # "pretty" or "json"


@dataclass(frozen=True)
class AppConfig:
    """Top-level application configuration."""

    broker: BrokerConfig = field(default_factory=BrokerConfig)
    ruuvi: RuuviConfig = field(default_factory=RuuviConfig)
    logging: LoggingConfig = field(default_factory=LoggingConfig)


def normalize_mac(mac: str) -> str:
    """Normalize a MAC address string to uppercase colon-separated format."""
    cleaned = mac.strip().upper().replace("-", ":")
    if ":" not in cleaned and len(cleaned) == 12:
        return ":".join(cleaned[i : i + 2] for i in range(0, 12, 2))
    return cleaned


_CLI_OVERRIDE_MAP: tuple[tuple[str, str, str], ...] = (
    ("host", "broker", "host"),
    ("port", "broker", "port"),
    ("username", "broker", "username"),
    ("password", "broker", "password"),
    ("topic_prefix", "ruuvi", "topic_prefix"),
    ("deduplicate", "ruuvi", "deduplicate"),
    ("log_level", "logging", "level"),
    ("log_format", "logging", "format"),
)


def load_config(
    config_path: str | Path | None = None,
    cli_overrides: dict[str, Any] | None = None,
) -> AppConfig:
    """
    Load configuration from a TOML file and apply optional CLI overrides.

    If `config_path` is None, defaults are used without failing.
    If `config_path` is explicitly provided and does not exist, FileNotFoundError is raised.
    """
    raw: dict[str, Any] = {}
    if config_path is not None:
        path = Path(config_path)
        if not path.is_file():
            raise FileNotFoundError(f"Configuration file not found: {path}")
        with path.open("rb") as f:
            raw = tomllib.load(f)

    sections: dict[str, dict[str, Any]] = {
        "broker": dict(raw.get("broker", {})),
        "ruuvi": dict(raw.get("ruuvi", {})),
        "logging": dict(raw.get("logging", {})),
    }

    overrides = cli_overrides or {}
    for cli_key, section_name, target_key in _CLI_OVERRIDE_MAP:
        if overrides.get(cli_key) is not None:
            sections[section_name][target_key] = overrides[cli_key]

    broker_raw = sections["broker"]
    ruuvi_raw = sections["ruuvi"]
    logging_raw = sections["logging"]

    raw_sensor_names = ruuvi_raw.get("sensor_names", {})
    normalized_names = {
        normalize_mac(str(k)): str(v) for k, v in raw_sensor_names.items()
    }

    port = int(broker_raw.get("port", 1883))
    if not (1 <= port <= 65535):
        raise ValueError(f"Invalid broker port: {port}. Must be between 1 and 65535.")

    log_format = str(logging_raw.get("format", "pretty")).lower()
    if log_format not in ("pretty", "json"):
        raise ValueError(
            f"Invalid log format '{log_format}'. Must be 'pretty' or 'json'."
        )

    broker_cfg = BrokerConfig(
        host=str(broker_raw.get("host", "0.0.0.0")),
        port=port,
        username=str(broker_raw.get("username", "")),
        password=str(broker_raw.get("password", "")),
    )

    topic_prefix = str(ruuvi_raw.get("topic_prefix", "ruuvi")).strip("/")
    ruuvi_cfg = RuuviConfig(
        topic_prefix=topic_prefix or "ruuvi",
        deduplicate=bool(ruuvi_raw.get("deduplicate", True)),
        sensor_names=normalized_names,
    )

    logging_cfg = LoggingConfig(
        level=str(logging_raw.get("level", "INFO")).upper(),
        format=log_format,
    )

    return AppConfig(broker=broker_cfg, ruuvi=ruuvi_cfg, logging=logging_cfg)
