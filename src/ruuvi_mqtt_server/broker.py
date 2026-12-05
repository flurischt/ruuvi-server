"""Embedded MQTT v3.1.1 broker wrapper built on amqtt."""

from __future__ import annotations

from dataclasses import dataclass, field
import logging
from typing import Any

from amqtt.broker import Broker
from amqtt.plugins.authentication import BaseAuthPlugin
from amqtt.session import Session

from ruuvi_mqtt_server.config import BrokerConfig

logger = logging.getLogger(__name__)


class StaticCredentialsAuthPlugin(BaseAuthPlugin):
    """
    Authentication plugin for amqtt that validates a configured username/password
    pair in memory without requiring an external password file on disk.
    """

    @dataclass
    class Config:
        username: str = field(default="")
        password: str = field(default="")

    async def authenticate(self, *, session: Session) -> bool:
        authenticated = await super().authenticate(session=session)
        if not authenticated or session is None:
            return False

        expected_user = self._get_config_option("username", "")
        expected_pass = self._get_config_option("password", "")
        if not expected_user:
            session.is_anonymous = True
            return True

        is_valid = (
            session.username == expected_user and session.password == expected_pass
        )
        if not is_valid:
            logger.warning(
                "Rejected MQTT client authentication for username=%r",
                session.username,
            )
        return is_valid


def build_amqtt_config(broker_config: BrokerConfig) -> dict[str, Any]:
    """Construct a modern, warning-free amqtt Broker configuration dictionary."""
    if broker_config.allow_anonymous:
        auth_plugin: dict[str, Any] = {
            "amqtt.plugins.authentication.AnonymousAuthPlugin": {
                "allow_anonymous": True,
            }
        }
    else:
        auth_plugin = {
            "ruuvi_mqtt_server.broker.StaticCredentialsAuthPlugin": {
                "username": broker_config.username,
                "password": broker_config.password,
            }
        }

    return {
        "listeners": {
            "default": {
                "type": "tcp",
                "bind": f"{broker_config.host}:{broker_config.port}",
            }
        },
        "timeout_disconnect_delay": 2,
        "plugins": {
            **auth_plugin,
        },
    }


class EmbeddedBroker:
    """Async lifecycle manager around an embedded `amqtt.broker.Broker` instance."""

    def __init__(self, config: BrokerConfig | None = None) -> None:
        self.config = config or BrokerConfig()
        self._broker: Broker | None = None

    @property
    def broker(self) -> Broker | None:
        return self._broker

    async def start(self) -> None:
        """Start the embedded MQTT broker."""
        amqtt_cfg = build_amqtt_config(self.config)
        self._broker = Broker(amqtt_cfg)
        await self._broker.start()
        logger.info(
            "Embedded MQTT broker listening on %s:%d (anonymous=%s)",
            self.config.host,
            self.config.port,
            self.config.allow_anonymous,
        )

    async def stop(self) -> None:
        """Shut down the embedded MQTT broker cleanly."""
        if self._broker is not None:
            await self._broker.shutdown()
            self._broker = None
            logger.info("Embedded MQTT broker stopped.")

    async def __aenter__(self) -> EmbeddedBroker:
        await self.start()
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        await self.stop()
