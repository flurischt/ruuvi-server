"""Unit tests for RuuviSubscriber routing, sequence deduplication, and structured logging."""

from __future__ import annotations

import json
import logging
import pytest

from ruuvi_mqtt_server.config import LoggingConfig, RuuviConfig
from ruuvi_mqtt_server.decoder import parse_gateway_sensor_message
from ruuvi_mqtt_server.handlers import InMemoryStateHandler, StructuredLoggingHandler
from ruuvi_mqtt_server.subscriber import RuuviSubscriber, SequenceDeduplicator
from tests.vectors import DF5_VALID_FULL_BLE_HEX


def test_sequence_deduplicator_with_sliding_window() -> None:
    dedup = SequenceDeduplicator(max_sensors=2, window_size=4)
    mac1 = "CB:B8:33:4C:88:4F"
    mac2 = "E3:75:CF:37:4E:23"
    mac3 = "AA:BB:CC:DD:EE:FF"

    assert dedup.is_duplicate(mac1, 100) is False
    # Consecutive duplicate
    assert dedup.is_duplicate(mac1, 100) is True
    assert dedup.is_duplicate(mac1, 101) is False
    # Out-of-order duplicate within window (100, 101, 100)
    assert dedup.is_duplicate(mac1, 100) is True
    assert dedup.is_duplicate(mac1, None) is False

    # LRU eviction when max_sensors is exceeded
    assert dedup.is_duplicate(mac2, 50) is False
    assert dedup.is_duplicate(mac3, 60) is False
    # mac1 was evicted so sequence 101 is accepted again
    assert dedup.is_duplicate(mac1, 101) is False


@pytest.mark.asyncio
async def test_subscriber_routes_and_deduplicates(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)
    ruuvi_cfg = RuuviConfig(
        topic_prefix="ruuvi",
        deduplicate=True,
        sensor_names={"CB:B8:33:4C:88:4F": "Office"},
    )
    state_handler = InMemoryStateHandler(max_history=2)
    log_handler = StructuredLoggingHandler(
        logging_config=LoggingConfig(format="pretty"),
        ruuvi_config=ruuvi_cfg,
    )
    subscriber = RuuviSubscriber(
        ruuvi_config=ruuvi_cfg,
        handlers=[state_handler, log_handler],
    )

    sensor_topic = "ruuvi/C8:25:2D:8E:9C:2C/CB:B8:33:4C:88:4F"
    sensor_payload = json.dumps(
        {
            "gw_mac": "C8:25:2D:8E:9C:2C",
            "rssi": -51,
            "ts": 1698727579,
            "data": DF5_VALID_FULL_BLE_HEX,
        }
    )

    # First delivery succeeds
    assert await subscriber.process_raw_message(sensor_topic, sensor_payload) is True
    assert len(state_handler.measurements) == 1
    assert "tag=CB:B8:33:4C:88:4F (Office)" in caplog.text
    assert "temp=24.30°C" in caplog.text
    assert "rh=53.49%" in caplog.text
    assert "press=1000.44hPa" in caplog.text

    # Second identical delivery with same sequence number (205) is deduplicated
    assert await subscriber.process_raw_message(sensor_topic, sensor_payload) is False
    assert len(state_handler.measurements) == 1

    # Gateway status message is routed to on_gateway_status
    status_topic = "ruuvi/C8:25:2D:8E:9C:2C/gw_status"
    status_payload = json.dumps(
        {
            "DEVICE_ADDR": "C8:25:2D:8E:9C:2C",
            "ESP_FW": "v1.15.0",
            "UPTIME": "3600",
            "CONNECTION": "ETH",
            "ACTIVE_SENSORS": "2",
        }
    )
    assert await subscriber.process_raw_message(status_topic, status_payload) is True
    assert "C8:25:2D:8E:9C:2C" in state_handler.gateway_statuses
    assert "GATEWAY | gw=C8:25:2D:8E:9C:2C | conn=ETH | active_sensors=2" in caplog.text


def test_structured_logging_json_format() -> None:
    ruuvi_cfg = RuuviConfig(sensor_names={"CB:B8:33:4C:88:4F": "Bedroom"})
    log_handler = StructuredLoggingHandler(
        logging_config=LoggingConfig(format="json"),
        ruuvi_config=ruuvi_cfg,
    )

    m = parse_gateway_sensor_message(
        "ruuvi/C8:25:2D:8E:9C:2C/CB:B8:33:4C:88:4F",
        json.dumps(
            {
                "gw_mac": "C8:25:2D:8E:9C:2C",
                "rssi": -60,
                "ts": 1700000000,
                "data": DF5_VALID_FULL_BLE_HEX,
            }
        ),
    )
    formatted = log_handler.format_measurement(m)
    parsed = json.loads(formatted)
    assert parsed["event"] == "sensor_measurement"
    assert parsed["sensor_mac"] == "CB:B8:33:4C:88:4F"
    assert parsed["sensor_name"] == "Bedroom"
    assert parsed["temperature_c"] == pytest.approx(24.3)
    assert parsed["humidity_pct"] == pytest.approx(53.49)
    assert parsed["pressure_hpa"] == pytest.approx(1000.44)
    assert parsed["battery_mv"] == 2977


@pytest.mark.asyncio
async def test_subscriber_handles_invalid_payload_gracefully() -> None:
    subscriber = RuuviSubscriber()
    assert await subscriber.process_raw_message("ruuvi/gw/tag", b"invalid-json") is False


@pytest.mark.asyncio
async def test_listen_loop_without_start_raises_runtime_error() -> None:
    subscriber = RuuviSubscriber()
    with pytest.raises(RuntimeError, match="MQTTClient is not initialized"):
        await subscriber._listen_loop()
