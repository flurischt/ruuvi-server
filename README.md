# Ruuvi MQTT Server

A local, pure-Python embedded MQTT broker (`amqtt`) and Ruuvi Gateway sensor listener that runs entirely inside a Python virtual environment (`.venv`) with zero system-wide daemon dependencies.

## Features
- **Embedded MQTT v3.1.1 Broker:** Uses `amqtt` to host a local broker (default `0.0.0.0:1883`) in Python `asyncio`.
- **Ruuvi Gateway Integration:** Subscribes to `ruuvi/<GATEWAY_MAC>/<SENSOR_MAC>` and `ruuvi/<GATEWAY_MAC>/gw_status`.
- **Dual Payload Support:** Automatically parses both **raw BLE hex advertisements** (Ruuvi Data Format 5 / RAWv2 and Data Format 3 / RAWv1) and **Gateway-decoded JSON payloads**.
- **Structured Console Logging:** Outputs parsed sensor updates (`temperature`, `humidity`, `pressure`, `battery`, `acceleration`, `rssi`, `movement_counter`, `sequence_number`) in either human-readable `pretty` columns or `json` (JSONL) format.
- **Sliding-Window Sequence Deduplication:** Filters consecutive and slightly out-of-order duplicate BLE packets across one or more Ruuvi Gateways using a bounded sliding window per sensor MAC.
- **Configurable & Immutable Models:** Uses `config.toml` (via standard library `tomllib`) plus CLI overrides, backed by frozen dataclasses.

## Quick Start

### 1. Create Virtual Environment & Install Dependencies
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

### 2. Run the Test Suite
```bash
.venv/bin/pytest
```

### 3. Run the Server
```bash
.venv/bin/ruuvi-mqtt-server --config config.toml
```

CLI overrides are also available:
```bash
.venv/bin/ruuvi-mqtt-server --config config.toml --host 0.0.0.0 --port 1883 --log-format pretty
```

## Example Output

### Pretty Format (`format = "pretty"`)
```text
2026-11-07 14:05:12 | SENSOR  | tag=CB:B8:33:4C:88:4F (Living Room) | temp=24.30°C | rh=53.49% | press=1000.44hPa | batt=2.977V | rssi=-51dBm | mov=66 | seq=205 | gw=C8:25:2D:8E:9C:2C
2026-11-07 14:05:15 | GATEWAY | gw=C8:25:2D:8E:9C:2C | conn=WIFI | active_sensors=4 | uptime=86400s | fw=v1.15.0
```

### JSON Format (`format = "json"`)
```json
{"event":"sensor_measurement","timestamp":1698727579,"iso_timestamp":"2023-10-31T04:46:19+00:00","sensor_mac":"CB:B8:33:4C:88:4F","sensor_name":"Living Room","gateway_mac":"C8:25:2D:8E:9C:2C","data_format":5,"temperature_c":24.3,"humidity_pct":53.49,"pressure_pa":100044,"pressure_hpa":1000.44,"battery_mv":2977,"battery_v":2.977,"tx_power_dbm":4,"acceleration_mg":{"x":4,"y":-4,"z":1036},"movement_counter":66,"sequence_number":205,"rssi_dbm":-51}
```

## Connecting Your Ruuvi Gateway
1. Find your computer's LAN IP address (`hostname -I | awk '{print $1}'`).
2. Open the Ruuvi Gateway Web UI (via its LAN IP or by pressing the configuration pinhole button and connecting to the `Configure Ruuvi Gateway` Wi-Fi hotspot at `http://10.10.0.1`).
3. Go to **Cloud Options** -> **Use Ruuvi Cloud and/or a custom server** -> Enable **MQTT**:
   - **Transport:** `MQTT over unencrypted TCP`
   - **Server:** `<YOUR_COMPUTER_LAN_IP>`
   - **Port:** `1883`
   - **Prefix:** Use `'ruuvi'` as a prefix (default)
   - **Username / Password:** Leave blank (unless configured in `config.toml`)
4. Click **Check** / **Save**. Incoming sensor measurements will immediately appear in your terminal.
