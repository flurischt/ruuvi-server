"""Async MQTT subscriber that listens for Ruuvi Gateway updates, decodes, deduplicates, and dispatches."""

from __future__ import annotations

import asyncio
from collections import OrderedDict, deque
import contextlib
import logging
from typing import Iterable
from urllib.parse import quote

from amqtt.client import MQTTClient
from amqtt.errors import ClientError
from amqtt.mqtt.constants import QOS_1

from ruuvi_mqtt_server.config import BrokerConfig, RuuviConfig
from ruuvi_mqtt_server.decoder import (
    DecodeError,
    parse_gateway_sensor_message,
    parse_gateway_status_message,
)
from ruuvi_mqtt_server.handlers import RuuviEventHandler

logger = logging.getLogger(__name__)


class SequenceDeduplicator:
    """
    Bounded LRU cache tracking a recent sliding window of measurement sequence numbers
    per sensor MAC (handles both consecutive and slightly out-of-order multi-gateway duplicates).
    """

    def __init__(self, max_sensors: int = 256, window_size: int = 8) -> None:
        self.max_sensors = max_sensors
        self.window_size = window_size
        self._recent_seqs: OrderedDict[str, deque[int]] = OrderedDict()

    def is_duplicate(self, sensor_mac: str, sequence_number: int | None) -> bool:
        """
        Return True if `sequence_number` is already in the recent sequence window
        for `sensor_mac`.
        """
        if sequence_number is None:
            return False

        key = sensor_mac.upper()
        window = self._recent_seqs.get(key)
        if window is not None:
            self._recent_seqs.move_to_end(key)
            if sequence_number in window:
                return True
            window.append(sequence_number)
            return False

        new_window: deque[int] = deque((sequence_number,), maxlen=self.window_size)
        self._recent_seqs[key] = new_window
        while len(self._recent_seqs) > self.max_sensors:
            self._recent_seqs.popitem(last=False)
        return False


def build_local_broker_url(broker_config: BrokerConfig) -> str:
    """Build the local MQTT client connection URI for the subscriber."""
    connect_host = (
        "127.0.0.1"
        if broker_config.host in ("0.0.0.0", "::", "")
        else broker_config.host
    )
    if not broker_config.allow_anonymous:
        user = quote(broker_config.username, safe="")
        password = quote(broker_config.password, safe="")
        return f"mqtt://{user}:{password}@{connect_host}:{broker_config.port}/"
    return f"mqtt://{connect_host}:{broker_config.port}/"


class RuuviSubscriber:
    """
    Subscribes to `<topic_prefix>/#` on the local MQTT broker, parses incoming
    Ruuvi Gateway packets, deduplicates repeated sequence numbers, and notifies handlers.
    """

    def __init__(
        self,
        broker_config: BrokerConfig | None = None,
        ruuvi_config: RuuviConfig | None = None,
        handlers: Iterable[RuuviEventHandler] = (),
    ) -> None:
        self.broker_config = broker_config or BrokerConfig()
        self.ruuvi_config = ruuvi_config or RuuviConfig()
        self.handlers: list[RuuviEventHandler] = list(handlers)
        self.deduplicator = SequenceDeduplicator()
        self._client: MQTTClient | None = None
        self._listen_task: asyncio.Task[None] | None = None
        self._running = False

    @property
    def subscription_topic(self) -> str:
        return f"{self.ruuvi_config.topic_prefix}/#"

    async def process_raw_message(self, topic: str, payload: bytes | str) -> bool:
        """
        Parse and dispatch a single MQTT message `(topic, payload)`.
        Returns True if the message was processed and dispatched to handlers, False otherwise.
        """
        clean_topic = topic.strip("/")
        is_status = clean_topic.lower().endswith("/gw_status") or clean_topic.lower() == "gw_status"

        try:
            if is_status:
                status = parse_gateway_status_message(topic, payload)
                for handler in self.handlers:
                    await handler.on_gateway_status(status)
                return True

            measurement = parse_gateway_sensor_message(topic, payload)
        except DecodeError as exc:
            logger.warning("Failed to decode message on topic %r: %s", topic, exc)
            return False

        if self.ruuvi_config.deduplicate and self.deduplicator.is_duplicate(
            measurement.sensor_mac, measurement.sequence_number
        ):
            logger.debug(
                "Skipping duplicate measurement from %s (seq=%s)",
                measurement.sensor_mac,
                measurement.sequence_number,
            )
            return False

        for handler in self.handlers:
            await handler.on_measurement(measurement)
        return True

    async def start(self) -> None:
        """Connect to the MQTT broker, subscribe to the Ruuvi topic tree, and begin listening."""
        if self._running:
            return

        broker_url = build_local_broker_url(self.broker_config)
        self._client = MQTTClient(
            client_id="ruuvi-local-subscriber",
            config={"auto_reconnect": False},
        )
        await self._client.connect(broker_url)
        await self._client.subscribe([(self.subscription_topic, QOS_1)])
        self._running = True
        self._listen_task = asyncio.create_task(
            self._listen_loop(), name="ruuvi-subscriber-loop"
        )
        logger.info("Subscribed to MQTT topic filter %r", self.subscription_topic)

    async def _listen_loop(self) -> None:
        if self._client is None:
            raise RuntimeError("MQTTClient is not initialized; call start() first")

        while self._running:
            try:
                message = await self._client.deliver_message()
                if message is None or message.publish_packet is None:
                    continue
                packet = message.publish_packet
                topic = packet.variable_header.topic_name
                payload_bytes = (
                    bytes(packet.payload.data)
                    if packet.payload and packet.payload.data is not None
                    else b""
                )
                await self.process_raw_message(topic, payload_bytes)
            except asyncio.CancelledError:
                break
            except ClientError as exc:
                if self._running:
                    logger.error("MQTT client error in subscriber loop: %s", exc)
                break
            except Exception as exc:
                if self._running:
                    logger.exception("Unexpected error processing message in subscriber loop: %s", exc)

    async def stop(self) -> None:
        """Stop listening and disconnect cleanly from the broker."""
        self._running = False
        if self._listen_task is not None:
            self._listen_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._listen_task
            self._listen_task = None

        if self._client is not None:
            with contextlib.suppress(ClientError, OSError, asyncio.TimeoutError, RuntimeError):
                await self._client.disconnect()
            self._client = None
        logger.info("Ruuvi MQTT subscriber stopped.")

    async def __aenter__(self) -> RuuviSubscriber:
        await self.start()
        return self

    async def __aexit__(self, exc_type: object, exc: object, tb: object) -> None:
        await self.stop()
