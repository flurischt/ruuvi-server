"""Data models for parsed RuuviTag measurements and Ruuvi Gateway status messages."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from types import MappingProxyType
from typing import Any


@dataclass(frozen=True)
class AccelerationMg:
    """3-axis acceleration in milli-G (mG)."""

    x: int | None = None
    y: int | None = None
    z: int | None = None

    def to_dict(self) -> dict[str, int | None]:
        return {"x": self.x, "y": self.y, "z": self.z}


@dataclass(frozen=True)
class RuuviMeasurement:
    """Decoded measurement from a Ruuvi sensor relayed by a Ruuvi Gateway."""

    sensor_mac: str
    gateway_mac: str
    timestamp: int
    rssi_dbm: int | None
    data_format: int
    temperature_c: float | None
    humidity_pct: float | None
    pressure_pa: int | None
    battery_mv: int | None = None
    tx_power_dbm: int | None = None
    acceleration_mg: AccelerationMg = field(default_factory=AccelerationMg)
    movement_counter: int | None = None
    sequence_number: int | None = None
    raw_data: str | None = None

    @property
    def pressure_hpa(self) -> float | None:
        """Atmospheric pressure in hectopascals (hPa / mbar)."""
        if self.pressure_pa is None:
            return None
        return round(self.pressure_pa / 100.0, 2)

    @property
    def battery_v(self) -> float | None:
        """Battery voltage in Volts (V)."""
        if self.battery_mv is None:
            return None
        return round(self.battery_mv / 1000.0, 3)

    @property
    def iso_timestamp(self) -> str:
        """ISO-8601 UTC timestamp string."""
        return datetime.fromtimestamp(self.timestamp, tz=timezone.utc).isoformat()

    def to_dict(self, sensor_name: str | None = None) -> dict[str, Any]:
        """Serialize measurement to a structured dictionary."""
        return {
            "event": "sensor_measurement",
            "timestamp": self.timestamp,
            "iso_timestamp": self.iso_timestamp,
            "sensor_mac": self.sensor_mac,
            "sensor_name": sensor_name,
            "gateway_mac": self.gateway_mac,
            "data_format": self.data_format,
            "temperature_c": self.temperature_c,
            "humidity_pct": self.humidity_pct,
            "pressure_pa": self.pressure_pa,
            "pressure_hpa": self.pressure_hpa,
            "battery_mv": self.battery_mv,
            "battery_v": self.battery_v,
            "tx_power_dbm": self.tx_power_dbm,
            "acceleration_mg": self.acceleration_mg.to_dict(),
            "movement_counter": self.movement_counter,
            "sequence_number": self.sequence_number,
            "rssi_dbm": self.rssi_dbm,
        }


@dataclass(frozen=True)
class GatewayStatus:
    """Diagnostic status heartbeat published by a Ruuvi Gateway to gw_status."""

    gateway_mac: str
    esp_fw: str | None = None
    nrf_fw: str | None = None
    uptime_s: int | None = None
    connection: str | None = None
    num_conn_lost: int | None = None
    sensors_seen: int | None = None
    active_sensors: int | None = None
    inactive_sensors: int | None = None
    nonce: str | None = None
    raw_payload: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.raw_payload, MappingProxyType):
            object.__setattr__(
                self, "raw_payload", MappingProxyType(dict(self.raw_payload))
            )

    def to_dict(self) -> dict[str, Any]:
        """Serialize gateway status to a structured dictionary."""
        return {
            "event": "gateway_status",
            "gateway_mac": self.gateway_mac,
            "esp_fw": self.esp_fw,
            "nrf_fw": self.nrf_fw,
            "uptime_s": self.uptime_s,
            "connection": self.connection,
            "num_conn_lost": self.num_conn_lost,
            "sensors_seen": self.sensors_seen,
            "active_sensors": self.active_sensors,
            "inactive_sensors": self.inactive_sensors,
            "nonce": self.nonce,
        }
