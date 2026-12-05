"""Command-line entrypoint for running the embedded MQTT broker and Ruuvi listener."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import logging
from pathlib import Path
import signal
from typing import Sequence

from ruuvi_mqtt_server.broker import EmbeddedBroker
from ruuvi_mqtt_server.config import AppConfig, load_config
from ruuvi_mqtt_server.handlers import RuuviEventHandler, StructuredLoggingHandler
from ruuvi_mqtt_server.subscriber import RuuviSubscriber


def build_arg_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="ruuvi-mqtt-server",
        description="Local embedded MQTT broker and Ruuvi Gateway sensor listener.",
    )
    parser.add_argument(
        "-c",
        "--config",
        type=str,
        default=None,
        help="Path to TOML configuration file (default: ./config.toml if present).",
    )
    parser.add_argument(
        "--host",
        type=str,
        default=None,
        help="Broker bind address override (e.g., 0.0.0.0 or 127.0.0.1).",
    )
    parser.add_argument(
        "-p",
        "--port",
        type=int,
        default=None,
        help="Broker TCP port override (e.g., 1883).",
    )
    parser.add_argument(
        "--topic-prefix",
        type=str,
        default=None,
        help="MQTT topic prefix override (default: ruuvi).",
    )
    parser.add_argument(
        "--log-format",
        choices=["pretty", "json"],
        default=None,
        help="Structured output log format ('pretty' or 'json').",
    )
    parser.add_argument(
        "--log-level",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        default=None,
        help="Application log verbosity.",
    )
    parser.add_argument(
        "--no-deduplicate",
        action="store_true",
        help="Disable sequence-number deduplication of repeated BLE packets.",
    )
    return parser


def configure_logging(level_name: str) -> None:
    """Configure root and amqtt logging."""
    level = getattr(logging, level_name.upper(), logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    # Keep internal amqtt state-machine chatter quiet unless DEBUG is requested
    if level > logging.DEBUG:
        logging.getLogger("amqtt").setLevel(logging.WARNING)
        logging.getLogger("transitions").setLevel(logging.WARNING)


def resolve_config_from_args(argv: Sequence[str] | None = None) -> AppConfig:
    """Parse CLI arguments and load the resulting AppConfig."""
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    config_path: str | Path | None = args.config
    if config_path is None:
        default_toml = Path("config.toml")
        if default_toml.is_file():
            config_path = default_toml

    cli_overrides = {
        "host": args.host,
        "port": args.port,
        "topic_prefix": args.topic_prefix,
        "log_format": args.log_format,
        "log_level": args.log_level,
        "deduplicate": False if args.no_deduplicate else None,
    }
    return load_config(config_path=config_path, cli_overrides=cli_overrides)


async def run_application(
    config: AppConfig,
    extra_handlers: Sequence[RuuviEventHandler] = (),
    stop_event: asyncio.Event | None = None,
    ready_event: asyncio.Event | None = None,
) -> None:
    """Run the embedded MQTT broker and Ruuvi subscriber until `stop_event` is set or cancelled."""
    handlers: list[RuuviEventHandler] = [
        StructuredLoggingHandler(
            logging_config=config.logging,
            ruuvi_config=config.ruuvi,
        ),
        *extra_handlers,
    ]

    shutdown_event = stop_event or asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        with contextlib.suppress(NotImplementedError):
            loop.add_signal_handler(sig, shutdown_event.set)

    async with EmbeddedBroker(config.broker):
        async with RuuviSubscriber(
            broker_config=config.broker,
            ruuvi_config=config.ruuvi,
            handlers=handlers,
        ):
            if ready_event is not None:
                ready_event.set()
            await shutdown_event.wait()


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint."""
    config = resolve_config_from_args(argv)
    configure_logging(config.logging.level)
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(run_application(config))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
