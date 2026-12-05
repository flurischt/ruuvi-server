"""End-to-end integration tests with a live embedded amqtt broker and simulated Ruuvi Gateway."""

from __future__ import annotations

import asyncio
import json
import pytest
from amqtt.client import MQTTClient
from amqtt.errors import ConnectError
from amqtt.mqtt.constants import QOS_1

from ruuvi_mqtt_server.broker import EmbeddedBroker
from ruuvi_mqtt_server.cli import run_application
from ruuvi_mqtt_server.config import AppConfig, BrokerConfig, LoggingConfig, RuuviConfig
from ruuvi_mqtt_server.handlers import InMemoryStateHandler
from ruuvi_mqtt_server.subscriber import RuuviSubscriber
from tests.vectors import DF5_VALID_FULL_BLE_HEX


@pytest.mark.asyncio
async def test_e2e_broker_and_ruuvi_gateway_publishing(free_tcp_port: int) -> None:
    """
    Spin up the real EmbeddedBroker + RuuviSubscriber on an ephemeral localhost port,
    connect a second MQTTClient acting as a Ruuvi Gateway, and verify end-to-end
    ingestion of raw BLE advertisements, pre-decoded measurements, and gw_status.
    """
    broker_cfg = BrokerConfig(host="127.0.0.1", port=free_tcp_port)
    ruuvi_cfg = RuuviConfig(
        topic_prefix="ruuvi",
        deduplicate=True,
        sensor_names={"CB:B8:33:4C:88:4F": "Living Room"},
    )
    app_cfg = AppConfig(
        broker=broker_cfg,
        ruuvi=ruuvi_cfg,
        logging=LoggingConfig(level="INFO", format="pretty"),
    )

    state_handler = InMemoryStateHandler()
    stop_event = asyncio.Event()
    ready_event = asyncio.Event()

    server_task = asyncio.create_task(
        run_application(
            config=app_cfg,
            extra_handlers=[state_handler],
            stop_event=stop_event,
            ready_event=ready_event,
        )
    )

    await asyncio.wait_for(ready_event.wait(), timeout=3.0)

    gateway_client = MQTTClient(client_id="simulated-ruuvi-gateway")
    await gateway_client.connect(f"mqtt://127.0.0.1:{free_tcp_port}/")

    try:
        # 1. Publish a raw BLE Data Format 5 sensor update
        raw_payload = json.dumps(
            {
                "gw_mac": "C8:25:2D:8E:9C:2C",
                "rssi": -49,
                "aoa": [],
                "gwts": "1698727580",
                "ts": "1698727579",
                "data": DF5_VALID_FULL_BLE_HEX,
                "coords": "",
            }
        ).encode("utf-8")

        await gateway_client.publish(
            "ruuvi/C8:25:2D:8E:9C:2C/CB:B8:33:4C:88:4F",
            raw_payload,
            qos=QOS_1,
        )

        await asyncio.wait_for(state_handler.wait_for_measurements(1), timeout=3.0)
        assert "CB:B8:33:4C:88:4F" in state_handler.latest_by_sensor
        m1 = state_handler.latest_by_sensor["CB:B8:33:4C:88:4F"]
        assert m1.temperature_c == pytest.approx(24.3)
        assert m1.humidity_pct == pytest.approx(53.49)
        assert m1.pressure_hpa == pytest.approx(1000.44)
        assert m1.battery_mv == 2977
        assert m1.rssi_dbm == -49

        # 2. Publish a Gateway status heartbeat
        status_payload = json.dumps(
            {
                "DEVICE_ADDR": "C8:25:2D:8E:9C:2C",
                "ESP_FW": "v1.15.0",
                "NRF_FW": "v0.7.2",
                "UPTIME": "12345",
                "CONNECTION": "WIFI",
                "ACTIVE_SENSORS": "3",
            }
        ).encode("utf-8")

        await gateway_client.publish(
            "ruuvi/C8:25:2D:8E:9C:2C/gw_status",
            status_payload,
            qos=QOS_1,
        )

        await asyncio.wait_for(
            state_handler.wait_for_status("C8:25:2D:8E:9C:2C"), timeout=3.0
        )
        st = state_handler.gateway_statuses["C8:25:2D:8E:9C:2C"]
        assert st.esp_fw == "v1.15.0"
        assert st.uptime_s == 12345
        assert st.active_sensors == 3
    finally:
        await gateway_client.disconnect()
        stop_event.set()
        await asyncio.wait_for(server_task, timeout=5.0)


@pytest.mark.asyncio
async def test_e2e_broker_with_username_password_auth_and_rejection(
    free_tcp_port: int,
) -> None:
    """Verify optional username/password authentication accepts valid credentials and rejects invalid ones."""
    broker_cfg = BrokerConfig(
        host="127.0.0.1",
        port=free_tcp_port,
        username="ruuvi_user",
        password="ruuvi_password",
    )
    state_handler = InMemoryStateHandler()

    async with EmbeddedBroker(broker_cfg):
        async with RuuviSubscriber(
            broker_config=broker_cfg,
            ruuvi_config=RuuviConfig(),
            handlers=[state_handler],
        ):
            # 1. Invalid credentials must be rejected by StaticCredentialsAuthPlugin
            bad_client = MQTTClient(
                client_id="unauthorized-client",
                config={"auto_reconnect": False},
            )
            with pytest.raises(ConnectError):
                await bad_client.connect(
                    f"mqtt://ruuvi_user:wrong_password@127.0.0.1:{free_tcp_port}/"
                )

            # 2. Valid credentials succeed and publish measurements
            gw_client = MQTTClient(client_id="authenticated-ruuvi-gw")
            await gw_client.connect(
                f"mqtt://ruuvi_user:ruuvi_password@127.0.0.1:{free_tcp_port}/"
            )
            try:
                payload = json.dumps(
                    {
                        "gw_mac": "AA:BB:CC:DD:EE:FF",
                        "rssi": -55,
                        "ts": 1700000001,
                        "data": DF5_VALID_FULL_BLE_HEX,
                    }
                ).encode("utf-8")
                await gw_client.publish(
                    "ruuvi/AA:BB:CC:DD:EE:FF/CB:B8:33:4C:88:4F",
                    payload,
                    qos=QOS_1,
                )
                await asyncio.wait_for(
                    state_handler.wait_for_measurements(1), timeout=3.0
                )
                assert len(state_handler.measurements) == 1
                assert state_handler.measurements[0].gateway_mac == "AA:BB:CC:DD:EE:FF"
            finally:
                await gw_client.disconnect()
