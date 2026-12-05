"""Official Ruuvi Data Format 5 (RAWv2) and Data Format 3 (RAWv1) test vectors."""

from __future__ import annotations

# Official Ruuvi Data Format 5 (RAWv2) specification test vectors:
# 1. Valid normal data:
#    Temp: 24.3 C (0x12FC = 4860 * 0.005)
#    Humidity: 53.49% (0x5394 = 21396 * 0.0025)
#    Pressure: 100044 Pa / 1000.44 hPa (0xC37C = 50044 + 50000)
#    Accel X: 4 mG (0x0004), Accel Y: -4 mG (0xFFFC), Accel Z: 1036 mG (0x040C)
#    Power: 0xAC36 -> Battery 2977 mV (2.977 V), TX Power +4 dBm
#    Movement: 66 (0x42), Sequence: 205 (0x00CD)
#    MAC: CB:B8:33:4C:88:4F
DF5_VALID_PAYLOAD = "0512FC5394C37C0004FFFC040CAC364200CDCBB8334C884F"
DF5_VALID_FULL_BLE_HEX = f"0201061BFF9904{DF5_VALID_PAYLOAD}"

# 2. Maximum values test vector from Ruuvi specification:
DF5_MAX_PAYLOAD = "057FFFFFFEFFFE7FFF7FFF7FFFFFDEFEFFFECBB8334C884F"

# 3. Minimum values test vector from Ruuvi specification:
DF5_MIN_PAYLOAD = "058001000000008001800180010000000000CBB8334C884F"

# 4. Invalid / NaN values test vector from Ruuvi specification:
DF5_INVALID_PAYLOAD = "058000FFFFFFFF800080008000FFFFFFFFFFFFFFFFFFFFFF"

# Official Ruuvi Data Format 3 (RAWv1) test vector:
DF3_VALID_FULL_BLE_HEX = "02010611FF990403291A1ECE1EFC18F94202CA0B53"
