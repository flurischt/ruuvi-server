"""Decoders for Ruuvi Gateway MQTT JSON payloads and RuuviTag BLE advertisements."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import struct
import time
from typing import Any

from ruuvi_decoders import Df3Decoder

from ruuvi_mqtt_server.config import normalize_mac
from ruuvi_mqtt_server.models import AccelerationMg, GatewayStatus, RuuviMeasurement

# Ruuvi Innovations Ltd Bluetooth Company ID (0x0499) in little-endian hex
RUUVI_COMPANY_ID_HEX = "9904"
_HEX_CHARS = frozenset("0123456789ABCDEF")
_DF3_DECODER = Df3Decoder()


class DecodeError(ValueError):
    """Raised when a Ruuvi Gateway MQTT payload or BLE frame cannot be decoded."""


@dataclass(frozen=True)
class DecodedSensorPayload:
    """Typed intermediate representation of decoded Ruuvi sensor metrics."""

    data_format: int
    temperature_c: float | None
    humidity_pct: float | None
    pressure_pa: int | None
    battery_mv: int | None = None
    tx_power_dbm: int | None = None
    acceleration_mg: AccelerationMg = field(default_factory=AccelerationMg)
    movement_counter: int | None = None
    sequence_number: int | None = None
    mac: str | None = None


def extract_ruuvi_manufacturer_payload(raw_hex: str) -> str:
    """
    Extract the hex payload following Ruuvi's manufacturer ID (9904) from a BLE frame.

    Supports:
    - Full BLE advertisement hex (e.g., "0201061BFF990405...")
    - Manufacturer-specific AD structure (e.g., "FF990405...")
    - Company ID + payload (e.g., "990405...")
    - Already-stripped format 5/3 payload (48 hex chars starting with "05" or 28 chars with "03")
    """
    cleaned = raw_hex.strip().upper()
    if not cleaned:
        raise DecodeError("Empty raw BLE hex string")

    if len(cleaned) % 2 != 0 or not _HEX_CHARS.issuperset(cleaned):
        raise DecodeError(f"Invalid hexadecimal string: {raw_hex!r}")

    marker_ff = f"FF{RUUVI_COMPANY_ID_HEX}"
    if marker_ff in cleaned:
        idx = cleaned.index(marker_ff) + len(marker_ff)
        return cleaned[idx:]

    if cleaned.startswith(RUUVI_COMPANY_ID_HEX):
        return cleaned[len(RUUVI_COMPANY_ID_HEX) :]

    # Already stripped Data Format 5 (24 bytes = 48 hex chars) or Format 3 (14 bytes = 28 hex chars)
    if (len(cleaned) == 48 and cleaned.startswith("05")) or (
        len(cleaned) == 28 and cleaned.startswith("03")
    ):
        return cleaned

    raise DecodeError(
        f"Ruuvi Manufacturer ID ({RUUVI_COMPANY_ID_HEX}) not found in hex payload: {raw_hex!r}"
    )


def decode_data_format_5(payload_hex: str) -> DecodedSensorPayload:
    """
    Decode a 24-byte (48-hex-char) Ruuvi Data Format 5 (RAWv2) payload.

    Follows the official Ruuvi Data Format 5 specification, including NaN/invalid sentinels.
    """
    if len(payload_hex) < 48:
        raise DecodeError(
            f"Data Format 5 payload too short: expected 48 hex chars (24 bytes), got {len(payload_hex)}"
        )

    try:
        raw_bytes = bytes.fromhex(payload_hex[:48])
    except ValueError as exc:
        raise DecodeError(f"Invalid hex in Data Format 5 payload: {payload_hex!r}") from exc

    (
        data_format,
        temp_raw,
        humidity_raw,
        pressure_raw,
        acc_x_raw,
        acc_y_raw,
        acc_z_raw,
        power_raw,
        movement_raw,
        sequence_raw,
        mac_bytes,
    ) = struct.unpack(">BhHHhhhHBH6s", raw_bytes)

    if data_format != 5:
        raise DecodeError(f"Expected Data Format 5, got {data_format}")

    temperature_c = None if temp_raw == -32768 else round(temp_raw * 0.005, 4)
    humidity_pct = None if humidity_raw == 65535 else round(humidity_raw * 0.0025, 4)
    pressure_pa = None if pressure_raw == 65535 else pressure_raw + 50000

    acc_x = None if acc_x_raw == -32768 else acc_x_raw
    acc_y = None if acc_y_raw == -32768 else acc_y_raw
    acc_z = None if acc_z_raw == -32768 else acc_z_raw

    battery_raw = (power_raw >> 5) & 0x07FF
    tx_power_raw = power_raw & 0x001F

    battery_mv = None if battery_raw == 2047 else battery_raw + 1600
    tx_power_dbm = None if tx_power_raw == 31 else (tx_power_raw * 2) - 40

    movement_counter = None if movement_raw == 255 else movement_raw
    sequence_number = None if sequence_raw == 65535 else sequence_raw

    if mac_bytes == b"\xff\xff\xff\xff\xff\xff":
        mac_str = None
    else:
        mac_str = ":".join(f"{b:02X}" for b in mac_bytes)

    return DecodedSensorPayload(
        data_format=5,
        temperature_c=temperature_c,
        humidity_pct=humidity_pct,
        pressure_pa=pressure_pa,
        battery_mv=battery_mv,
        tx_power_dbm=tx_power_dbm,
        acceleration_mg=AccelerationMg(x=acc_x, y=acc_y, z=acc_z),
        movement_counter=movement_counter,
        sequence_number=sequence_number,
        mac=mac_str,
    )


def decode_data_format_3(payload_hex: str) -> DecodedSensorPayload:
    """Decode a 14-byte (28-hex-char) Ruuvi Data Format 3 (RAWv1) payload using ruuvi-decoders."""
    if len(payload_hex) < 28:
        raise DecodeError(
            f"Data Format 3 payload too short: expected 28 hex chars (14 bytes), got {len(payload_hex)}"
        )
    decoded = _DF3_DECODER.decode_data(payload_hex[:28])
    if not decoded:
        raise DecodeError(f"Failed to decode Data Format 3 payload: {payload_hex!r}")

    pressure_hpa = decoded.get("pressure")
    pressure_pa = int(round(pressure_hpa * 100)) if pressure_hpa is not None else None

    return DecodedSensorPayload(
        data_format=3,
        temperature_c=decoded.get("temperature"),
        humidity_pct=decoded.get("humidity"),
        pressure_pa=pressure_pa,
        battery_mv=decoded.get("battery"),
        tx_power_dbm=None,
        acceleration_mg=AccelerationMg(
            x=decoded.get("acceleration_x"),
            y=decoded.get("acceleration_y"),
            z=decoded.get("acceleration_z"),
        ),
        movement_counter=None,
        sequence_number=None,
        mac=None,
    )


def decode_raw_ble_hex(raw_hex: str) -> DecodedSensorPayload:
    """Extract and decode a raw BLE advertisement hex string from a RuuviTag."""
    payload_hex = extract_ruuvi_manufacturer_payload(raw_hex)
    if len(payload_hex) < 2:
        raise DecodeError(f"Ruuvi payload too short: {payload_hex!r}")

    format_byte = int(payload_hex[:2], 16)
    if format_byte == 5:
        return decode_data_format_5(payload_hex)
    if format_byte == 3:
        return decode_data_format_3(payload_hex)

    raise DecodeError(f"Unsupported Ruuvi data format: {format_byte}")


def _parse_int(val: Any) -> int | None:
    if val is None or val == "":
        return None
    try:
        return int(val)
    except (ValueError, TypeError):
        return None


def _parse_float(val: Any) -> float | None:
    if val is None or val == "":
        return None
    try:
        return float(val)
    except (ValueError, TypeError):
        return None


def _extract_accel_axis_mg(obj: dict[str, Any], g_key: str, mg_key: str) -> int | None:
    """
    Extract an acceleration axis in milli-G (mG).

    In the Ruuvi Gateway firmware schema, `accelX`/`accelY`/`accelZ` are expressed in G,
    whereas `accelerationX`/`accelerationY`/`accelerationZ` are expressed directly in mG.
    """
    if g_key in obj and obj[g_key] is not None:
        val_g = _parse_float(obj[g_key])
        return int(round(val_g * 1000)) if val_g is not None else None
    if mg_key in obj and obj[mg_key] is not None:
        val_mg = _parse_float(obj[mg_key])
        return int(round(val_mg)) if val_mg is not None else None
    return None


def _extract_topic_macs(topic: str) -> tuple[str | None, str | None]:
    """
    Extract (gateway_mac, sensor_mac) from a topic like `ruuvi/<gw_mac>/<sensor_mac>`.
    """
    parts = [p for p in topic.strip("/").split("/") if p]
    if len(parts) >= 3:
        gw_candidate, sensor_candidate = parts[-2], parts[-1]
        if sensor_candidate.lower() != "gw_status":
            return normalize_mac(gw_candidate), normalize_mac(sensor_candidate)
    elif len(parts) == 2 and parts[-1].lower() != "gw_status":
        return None, normalize_mac(parts[-1])
    return None, None


def _parse_predecoded_fields(obj: dict[str, Any]) -> DecodedSensorPayload:
    """Extract sensor values from a Gateway-decoded JSON object."""
    data_format = _parse_int(obj.get("dataFormat") or obj.get("data_format")) or 5
    temperature_c = _parse_float(obj.get("temperature"))
    humidity_pct = _parse_float(obj.get("humidity"))

    # Ruuvi Gateway decoded schema always reports "pressure" in Pascals (Pa).
    pressure_raw = _parse_float(obj.get("pressure"))
    pressure_pa = int(round(pressure_raw)) if pressure_raw is not None else None

    # Gateway decoded schema reports "voltage" in Volts (e.g. 2.977) or "battery" in mV (e.g. 2977)
    battery_mv: int | None = None
    if "voltage" in obj and obj["voltage"] is not None:
        v = _parse_float(obj["voltage"])
        if v is not None:
            battery_mv = int(round(v * 1000))
    elif "battery" in obj and obj["battery"] is not None:
        b = _parse_float(obj["battery"])
        if b is not None:
            battery_mv = int(round(b))

    acc_x = _extract_accel_axis_mg(obj, "accelX", "accelerationX")
    acc_y = _extract_accel_axis_mg(obj, "accelY", "accelerationY")
    acc_z = _extract_accel_axis_mg(obj, "accelZ", "accelerationZ")

    tx_power_dbm = _parse_int(obj.get("txPower"))
    movement_counter = _parse_int(obj.get("movementCounter"))
    sequence_number = _parse_int(obj.get("measurementSequenceNumber"))
    mac = obj.get("id") or obj.get("mac")

    return DecodedSensorPayload(
        data_format=data_format,
        temperature_c=temperature_c,
        humidity_pct=humidity_pct,
        pressure_pa=pressure_pa,
        battery_mv=battery_mv,
        tx_power_dbm=tx_power_dbm,
        acceleration_mg=AccelerationMg(x=acc_x, y=acc_y, z=acc_z),
        movement_counter=movement_counter,
        sequence_number=sequence_number,
        mac=normalize_mac(str(mac)) if mac else None,
    )


def parse_gateway_sensor_message(
    topic: str, payload: bytes | str
) -> RuuviMeasurement:
    """
    Parse an incoming MQTT sensor message from a Ruuvi Gateway into a `RuuviMeasurement`.

    Supports both:
    1. Raw BLE hex string payloads (`{"gw_mac": ..., "rssi": ..., "data": "0201061BFF990405..."}`)
    2. Gateway-decoded JSON payloads (`{"gw_mac": ..., "temperature": 24.3, ...}`)
    """
    try:
        text = payload.decode("utf-8") if isinstance(payload, bytes) else payload
        envelope = json.loads(text)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise DecodeError(f"Invalid JSON payload on topic {topic!r}: {exc}") from exc

    if not isinstance(envelope, dict):
        raise DecodeError(
            f"Expected JSON object on topic {topic!r}, got {type(envelope).__name__}"
        )

    topic_gw_mac, topic_sensor_mac = _extract_topic_macs(topic)

    envelope_gw = envelope.get("gw_mac") or envelope.get("gwmac")
    if envelope_gw:
        gateway_mac = normalize_mac(str(envelope_gw))
    elif topic_gw_mac:
        gateway_mac = topic_gw_mac
    else:
        gateway_mac = "UNKNOWN"

    rssi_dbm = _parse_int(envelope.get("rssi"))
    timestamp = (
        _parse_int(envelope.get("ts"))
        or _parse_int(envelope.get("gwts"))
        or _parse_int(envelope.get("timestamp"))
        or int(time.time())
    )

    raw_data_field = envelope.get("data")
    raw_hex_str: str | None = None
    decoded: DecodedSensorPayload

    if isinstance(raw_data_field, str) and raw_data_field.strip():
        raw_hex_str = raw_data_field.strip()
        try:
            decoded = decode_raw_ble_hex(raw_hex_str)
        except DecodeError:
            # If raw_data is invalid/unsupported but pre-decoded fields exist on envelope, use them
            if "temperature" in envelope or "humidity" in envelope:
                decoded = _parse_predecoded_fields(envelope)
            else:
                raise
    elif isinstance(raw_data_field, dict):
        decoded = _parse_predecoded_fields(raw_data_field)
    elif "temperature" in envelope or "humidity" in envelope or "pressure" in envelope:
        decoded = _parse_predecoded_fields(envelope)
    else:
        raise DecodeError(
            f"Payload on topic {topic!r} contains neither 'data' hex string nor decoded sensor fields"
        )

    sensor_mac = (
        topic_sensor_mac
        or decoded.mac
        or (normalize_mac(str(envelope["id"])) if "id" in envelope else None)
        or "UNKNOWN"
    )

    return RuuviMeasurement(
        sensor_mac=sensor_mac,
        gateway_mac=gateway_mac,
        timestamp=timestamp,
        rssi_dbm=rssi_dbm,
        data_format=decoded.data_format,
        temperature_c=decoded.temperature_c,
        humidity_pct=decoded.humidity_pct,
        pressure_pa=decoded.pressure_pa,
        battery_mv=decoded.battery_mv,
        tx_power_dbm=decoded.tx_power_dbm,
        acceleration_mg=decoded.acceleration_mg,
        movement_counter=decoded.movement_counter,
        sequence_number=decoded.sequence_number,
        raw_data=raw_hex_str,
    )


def parse_gateway_status_message(
    topic: str, payload: bytes | str
) -> GatewayStatus:
    """Parse a Ruuvi Gateway `gw_status` MQTT message into a `GatewayStatus` instance."""
    try:
        text = payload.decode("utf-8") if isinstance(payload, bytes) else payload
        data = json.loads(text)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise DecodeError(f"Invalid JSON on gw_status topic {topic!r}: {exc}") from exc

    if not isinstance(data, dict):
        raise DecodeError(f"Expected JSON object on gw_status topic {topic!r}")

    parts = [p for p in topic.strip("/").split("/") if p]
    topic_gw_mac = parts[-2] if len(parts) >= 2 else "UNKNOWN"
    gw_mac = normalize_mac(str(data.get("DEVICE_ADDR") or topic_gw_mac))

    return GatewayStatus(
        gateway_mac=gw_mac,
        esp_fw=str(data["ESP_FW"]) if "ESP_FW" in data else None,
        nrf_fw=str(data["NRF_FW"]) if "NRF_FW" in data else None,
        uptime_s=_parse_int(data.get("UPTIME")),
        connection=str(data["CONNECTION"]) if "CONNECTION" in data else None,
        num_conn_lost=_parse_int(data.get("NUM_CONN_LOST")),
        sensors_seen=_parse_int(data.get("SENSORS_SEEN")),
        active_sensors=_parse_int(data.get("ACTIVE_SENSORS")),
        inactive_sensors=_parse_int(data.get("INACTIVE_SENSORS")),
        nonce=str(data["NONCE"]) if "NONCE" in data else None,
        raw_payload=data,
    )
