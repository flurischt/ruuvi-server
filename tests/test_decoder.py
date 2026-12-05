"""Unit tests for Ruuvi BLE hex decoders and Gateway MQTT JSON parsers."""

from __future__ import annotations

import json
import pytest

from ruuvi_mqtt_server.decoder import (
    DecodeError,
    decode_data_format_5,
    decode_raw_ble_hex,
    extract_ruuvi_manufacturer_payload,
    parse_gateway_sensor_message,
    parse_gateway_status_message,
)
from tests.vectors import (
    DF3_VALID_FULL_BLE_HEX,
    DF5_INVALID_PAYLOAD,
    DF5_MAX_PAYLOAD,
    DF5_MIN_PAYLOAD,
    DF5_VALID_FULL_BLE_HEX,
    DF5_VALID_PAYLOAD,
)


def test_extract_manufacturer_payload_variants() -> None:
    assert extract_ruuvi_manufacturer_payload(DF5_VALID_FULL_BLE_HEX) == DF5_VALID_PAYLOAD
    assert extract_ruuvi_manufacturer_payload(f"FF9904{DF5_VALID_PAYLOAD}") == DF5_VALID_PAYLOAD
    assert extract_ruuvi_manufacturer_payload(f"9904{DF5_VALID_PAYLOAD}") == DF5_VALID_PAYLOAD
    assert extract_ruuvi_manufacturer_payload(DF5_VALID_PAYLOAD) == DF5_VALID_PAYLOAD


@pytest.mark.parametrize(
    ("invalid_hex", "expected_match"),
    [
        ("   ", "Empty"),
        ("ZZZZ", "Invalid hexadecimal"),
        ("02010", "Invalid hexadecimal"),
        ("02010605FF12340500", "not found"),
    ],
)
def test_extract_manufacturer_payload_errors(
    invalid_hex: str, expected_match: str
) -> None:
    with pytest.raises(DecodeError, match=expected_match):
        extract_ruuvi_manufacturer_payload(invalid_hex)


def test_decode_data_format_5_valid_vector() -> None:
    res = decode_data_format_5(DF5_VALID_PAYLOAD)
    assert res.data_format == 5
    assert res.temperature_c == pytest.approx(24.3)
    assert res.humidity_pct == pytest.approx(53.49)
    assert res.pressure_pa == 100044
    assert res.acceleration_mg.x == 4
    assert res.acceleration_mg.y == -4
    assert res.acceleration_mg.z == 1036
    assert res.battery_mv == 2977
    assert res.tx_power_dbm == 4
    assert res.movement_counter == 66
    assert res.sequence_number == 205
    assert res.mac == "CB:B8:33:4C:88:4F"


def test_decode_data_format_5_max_vector() -> None:
    res = decode_data_format_5(DF5_MAX_PAYLOAD)
    assert res.temperature_c == pytest.approx(163.835)
    assert res.humidity_pct == pytest.approx(163.835)
    assert res.pressure_pa == 115534
    assert res.acceleration_mg.x == 32767
    assert res.acceleration_mg.y == 32767
    assert res.acceleration_mg.z == 32767
    assert res.battery_mv == 3646
    assert res.tx_power_dbm == 20
    assert res.movement_counter == 254
    assert res.sequence_number == 65534
    assert res.mac == "CB:B8:33:4C:88:4F"


def test_decode_data_format_5_min_vector() -> None:
    res = decode_data_format_5(DF5_MIN_PAYLOAD)
    assert res.temperature_c == pytest.approx(-163.835)
    assert res.humidity_pct == pytest.approx(0.0)
    assert res.pressure_pa == 50000
    assert res.acceleration_mg.x == -32767
    assert res.acceleration_mg.y == -32767
    assert res.acceleration_mg.z == -32767
    assert res.battery_mv == 1600
    assert res.tx_power_dbm == -40
    assert res.movement_counter == 0
    assert res.sequence_number == 0
    assert res.mac == "CB:B8:33:4C:88:4F"


def test_decode_data_format_5_invalid_nan_sentinels() -> None:
    res = decode_data_format_5(DF5_INVALID_PAYLOAD)
    assert res.temperature_c is None
    assert res.humidity_pct is None
    assert res.pressure_pa is None
    assert res.acceleration_mg.x is None
    assert res.acceleration_mg.y is None
    assert res.acceleration_mg.z is None
    assert res.battery_mv is None
    assert res.tx_power_dbm is None
    assert res.movement_counter is None
    assert res.sequence_number is None
    assert res.mac is None


def test_decode_data_format_3_rawv1() -> None:
    res = decode_raw_ble_hex(DF3_VALID_FULL_BLE_HEX)
    assert res.data_format == 3
    assert res.temperature_c == pytest.approx(26.3)
    assert res.humidity_pct == pytest.approx(20.5)
    assert res.pressure_pa == 102766
    assert res.battery_mv == 2899


def test_parse_gateway_sensor_message_raw_mode() -> None:
    topic = "ruuvi/C8:25:2D:8E:9C:2C/CB:B8:33:4C:88:4F"
    payload = json.dumps(
        {
            "gw_mac": "C8:25:2D:8E:9C:2C",
            "rssi": -51,
            "aoa": [],
            "gwts": "1698727580",
            "ts": "1698727579",
            "data": DF5_VALID_FULL_BLE_HEX,
            "coords": "",
        }
    ).encode("utf-8")

    m = parse_gateway_sensor_message(topic, payload)
    assert m.gateway_mac == "C8:25:2D:8E:9C:2C"
    assert m.sensor_mac == "CB:B8:33:4C:88:4F"
    assert m.timestamp == 1698727579
    assert m.rssi_dbm == -51
    assert m.data_format == 5
    assert m.temperature_c == pytest.approx(24.3)
    assert m.humidity_pct == pytest.approx(53.49)
    assert m.pressure_pa == 100044
    assert m.pressure_hpa == pytest.approx(1000.44)
    assert m.battery_mv == 2977
    assert m.battery_v == pytest.approx(2.977)
    assert m.movement_counter == 66
    assert m.sequence_number == 205


def test_parse_gateway_sensor_message_decoded_mode() -> None:
    topic = "ruuvi/C8:25:2D:8E:9C:2C/E3:75:CF:37:4E:23"
    payload = json.dumps(
        {
            "gw_mac": "C8:25:2D:8E:9C:2C",
            "rssi": -47,
            "gwts": 1698727580,
            "ts": 1698727580,
            "dataFormat": 5,
            "temperature": 21.5,
            "humidity": 48.25,
            "pressure": 101325,
            "accelX": 0.012,
            "accelY": -0.008,
            "accelZ": 1.004,
            "movementCounter": 12,
            "voltage": 3.012,
            "txPower": 4,
            "measurementSequenceNumber": 912,
            "id": "E3:75:CF:37:4E:23",
        }
    ).encode("utf-8")

    m = parse_gateway_sensor_message(topic, payload)
    assert m.sensor_mac == "E3:75:CF:37:4E:23"
    assert m.gateway_mac == "C8:25:2D:8E:9C:2C"
    assert m.temperature_c == pytest.approx(21.5)
    assert m.humidity_pct == pytest.approx(48.25)
    assert m.pressure_pa == 101325
    assert m.pressure_hpa == pytest.approx(1013.25)
    assert m.battery_mv == 3012
    assert m.acceleration_mg.x == 12
    assert m.acceleration_mg.y == -8
    assert m.acceleration_mg.z == 1004
    assert m.movement_counter == 12
    assert m.sequence_number == 912


def test_parse_gateway_sensor_message_nested_data_dict_with_mg_accel() -> None:
    topic = "ruuvi/AA:BB:CC:DD:EE:FF/11:22:33:44:55:66"
    payload = json.dumps(
        {
            "gw_mac": "AA:BB:CC:DD:EE:FF",
            "rssi": -65,
            "data": {
                "dataFormat": 5,
                "temperature": 21.87,
                "humidity": 41.59,
                "pressure": 101442,
                "accelerationX": 3,
                "accelerationY": -4,
                "accelerationZ": 1024,
                "txPower": 4,
                "battery": 2975,
                "movementCounter": 12,
                "measurementSequenceNumber": 245,
                "mac": "11:22:33:44:55:66",
            },
        }
    ).encode("utf-8")

    m = parse_gateway_sensor_message(topic, payload)
    assert m.acceleration_mg.x == 3
    assert m.acceleration_mg.y == -4
    assert m.acceleration_mg.z == 1024
    assert m.battery_mv == 2975


def test_parse_gateway_status_message_and_immutability() -> None:
    topic = "ruuvi/C8:25:2D:8E:9C:2C/gw_status"
    payload = json.dumps(
        {
            "DEVICE_ADDR": "C8:25:2D:8E:9C:2C",
            "ESP_FW": "v1.15.0",
            "NRF_FW": "v0.7.2",
            "UPTIME": "86400",
            "NONCE": "149203948",
            "CONNECTION": "WIFI",
            "NUM_CONN_LOST": "0",
            "SENSORS_SEEN": "5",
            "ACTIVE_SENSORS": "4",
            "INACTIVE_SENSORS": "1",
        }
    ).encode("utf-8")

    status = parse_gateway_status_message(topic, payload)
    assert status.gateway_mac == "C8:25:2D:8E:9C:2C"
    assert status.esp_fw == "v1.15.0"
    assert status.nrf_fw == "v0.7.2"
    assert status.uptime_s == 86400
    assert status.connection == "WIFI"
    assert status.active_sensors == 4
    assert status.sensors_seen == 5
    assert status.to_dict()["event"] == "gateway_status"

    with pytest.raises(TypeError):
        status.raw_payload["UPTIME"] = "0"  # type: ignore[index]


def test_decode_data_format_5_too_short_raises() -> None:
    with pytest.raises(DecodeError, match="too short"):
        decode_data_format_5("051234")


def test_decode_raw_ble_hex_unsupported_format_raises() -> None:
    with pytest.raises(DecodeError, match="Unsupported Ruuvi data format"):
        decode_raw_ble_hex("0201061BFF9904990000")


@pytest.mark.parametrize(
    ("raw_payload", "expected_match"),
    [
        (b"{not-json", "Invalid JSON"),
        (b"[1, 2, 3]", "Expected JSON object"),
        (json.dumps({"gw_mac": "AA:BB"}).encode("utf-8"), "neither 'data' hex string nor decoded"),
    ],
)
def test_parse_gateway_sensor_message_errors(
    raw_payload: bytes, expected_match: str
) -> None:
    with pytest.raises(DecodeError, match=expected_match):
        parse_gateway_sensor_message("ruuvi/gw/tag", raw_payload)


def test_parse_gateway_status_message_invalid_json_raises() -> None:
    with pytest.raises(DecodeError, match="Invalid JSON"):
        parse_gateway_status_message("ruuvi/gw/gw_status", b"bad-json")
