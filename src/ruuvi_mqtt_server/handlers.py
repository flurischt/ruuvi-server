"""Event handlers for structured logging and in-memory state tracking."""

from __future__ import annotations

import asyncio
from collections import deque
import json
import logging
from typing import Protocol

from ruuvi_mqtt_server.config import LoggingConfig, RuuviConfig
from ruuvi_mqtt_server.models import GatewayStatus, RuuviMeasurement


class RuuviEventHandler(Protocol):
    """Protocol for consumers of parsed Ruuvi measurements and gateway status events."""

    async def on_measurement(self, measurement: RuuviMeasurement) -> None:
        ...

    async def on_gateway_status(self, status: GatewayStatus) -> None:
        ...


class StructuredLoggingHandler:
    """
    Logs parsed Ruuvi sensor measurements and gateway status messages in a
    structured, human-readable (`pretty`) or machine-readable (`json`) format.
    """

    def __init__(
        self,
        logging_config: LoggingConfig | None = None,
        ruuvi_config: RuuviConfig | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        self.logging_config = logging_config or LoggingConfig()
        self.ruuvi_config = ruuvi_config or RuuviConfig()
        self.logger = logger or logging.getLogger("ruuvi_mqtt_server.data")

    def format_measurement_pretty(self, m: RuuviMeasurement) -> str:
        """Format a RuuviMeasurement into an aligned, structured single-line log string."""
        sensor_name = self.ruuvi_config.get_sensor_name(m.sensor_mac)
        tag_label = f"{m.sensor_mac} ({sensor_name})" if sensor_name else m.sensor_mac

        temp_str = f"{m.temperature_c:.2f}°C" if m.temperature_c is not None else "N/A"
        hum_str = f"{m.humidity_pct:.2f}%" if m.humidity_pct is not None else "N/A"
        press_str = f"{m.pressure_hpa:.2f}hPa" if m.pressure_hpa is not None else "N/A"
        batt_str = f"{m.battery_v:.3f}V" if m.battery_v is not None else "N/A"
        rssi_str = f"{m.rssi_dbm}dBm" if m.rssi_dbm is not None else "N/A"
        mov_str = str(m.movement_counter) if m.movement_counter is not None else "N/A"
        seq_str = str(m.sequence_number) if m.sequence_number is not None else "N/A"

        return (
            f"SENSOR  | tag={tag_label} | temp={temp_str} | rh={hum_str} | "
            f"press={press_str} | batt={batt_str} | rssi={rssi_str} | "
            f"mov={mov_str} | seq={seq_str} | gw={m.gateway_mac}"
        )

    def format_measurement_json(self, m: RuuviMeasurement) -> str:
        """Format a RuuviMeasurement as a compact single-line JSON string."""
        sensor_name = self.ruuvi_config.get_sensor_name(m.sensor_mac)
        return json.dumps(m.to_dict(sensor_name=sensor_name), separators=(",", ":"))

    def format_measurement(self, m: RuuviMeasurement) -> str:
        if self.logging_config.format == "json":
            return self.format_measurement_json(m)
        return self.format_measurement_pretty(m)

    def format_status_pretty(self, s: GatewayStatus) -> str:
        """Format a GatewayStatus into a structured single-line log string."""
        conn_str = s.connection or "N/A"
        active_str = str(s.active_sensors) if s.active_sensors is not None else "N/A"
        uptime_str = f"{s.uptime_s}s" if s.uptime_s is not None else "N/A"
        fw_str = s.esp_fw or "N/A"
        return (
            f"GATEWAY | gw={s.gateway_mac} | conn={conn_str} | "
            f"active_sensors={active_str} | uptime={uptime_str} | fw={fw_str}"
        )

    def format_status_json(self, s: GatewayStatus) -> str:
        """Format a GatewayStatus as a compact single-line JSON string."""
        return json.dumps(s.to_dict(), separators=(",", ":"))

    def format_status(self, s: GatewayStatus) -> str:
        if self.logging_config.format == "json":
            return self.format_status_json(s)
        return self.format_status_pretty(s)

    async def on_measurement(self, measurement: RuuviMeasurement) -> None:
        self.logger.info(self.format_measurement(measurement))

    async def on_gateway_status(self, status: GatewayStatus) -> None:
        self.logger.info(self.format_status(status))


class InMemoryStateHandler:
    """
    Maintains the latest measurements and gateway statuses in memory using O(1) bounded deques.
    Provides async wait helpers for deterministic integration testing.
    """

    def __init__(self, max_history: int = 500) -> None:
        self.max_history = max_history
        self.measurements: deque[RuuviMeasurement] = deque(maxlen=max_history)
        self.latest_by_sensor: dict[str, RuuviMeasurement] = {}
        self.gateway_statuses: dict[str, GatewayStatus] = {}
        self.measurement_event = asyncio.Event()
        self.status_event = asyncio.Event()
        self._condition = asyncio.Condition()

    async def on_measurement(self, measurement: RuuviMeasurement) -> None:
        async with self._condition:
            self.latest_by_sensor[measurement.sensor_mac] = measurement
            self.measurements.append(measurement)
            self.measurement_event.set()
            self._condition.notify_all()

    async def on_gateway_status(self, status: GatewayStatus) -> None:
        async with self._condition:
            self.gateway_statuses[status.gateway_mac] = status
            self.status_event.set()
            self._condition.notify_all()

    async def wait_for_measurements(self, count: int = 1) -> None:
        """Wait until at least `count` measurements have been recorded."""
        async with self._condition:
            await self._condition.wait_for(lambda: len(self.measurements) >= count)

    async def wait_for_status(self, gateway_mac: str | None = None) -> None:
        """Wait until a gateway status (optionally for a specific `gateway_mac`) arrives."""
        async with self._condition:
            if gateway_mac is None:
                await self._condition.wait_for(lambda: len(self.gateway_statuses) > 0)
            else:
                target = gateway_mac.upper()
                await self._condition.wait_for(lambda: target in self.gateway_statuses)
