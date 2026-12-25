"""Constants for the Hoymiles DTU-Pro Modbus client.

Source of truth: ../../projets/photovoltaique-ve/MODBUS_PROTOCOL_DTUPRO.md (sections 1-2).

Reverse-engineered from ArekKubacki/Hoymiles-Plant-DTU-Pro (MIT).
Validated against `datatypes.py` of that repo (cloned in `_research/arekkubacki/`).
"""

from __future__ import annotations

import struct
from typing import Final

# ─── Modbus register map (DTU type 0 — standard Hoymiles HMS / HM series) ──────
MODBUS_REGISTER_INVERTER_BASE: Final[int] = 0x1000
"""First inverter register address. Inverter `i` lives at BASE + i * 40."""

INVERTER_REGISTER_STRIDE: Final[int] = 40
"""Register offset between two consecutive inverters (DTU type 0)."""

INVERTER_REGISTER_COUNT: Final[int] = 20
"""Number of registers (16-bit each) to read per inverter = 40 bytes raw."""

INVERTER_PAYLOAD_BYTES: Final[int] = 40
"""Decoded payload size per inverter, in bytes (after Modbus header strip)."""

MODBUS_REGISTER_DTU_SERIAL: Final[int] = 0x2000
"""DTU serial-number register block start."""

DTU_SERIAL_REGISTER_COUNT: Final[int] = 3
"""Number of registers for the DTU serial number (= 6 bytes)."""

DTU_SERIAL_BYTES: Final[int] = 6
"""DTU serial number length in bytes (decoded as 12-char uppercase hex)."""

# ─── Smart meter register map (DTU-Pro S V1.3 input map, FC 0x04) ────────────
# Source: https://modbusconnect.com/configurations/hoymiles-dtu-pro-s (V1.3, 0x3000 block). The DTU reports the
# number of connected meters at 0x3003 and lays out each meter's block every 0x80
# registers starting at 0x3163 (= 12643). Only Meter 1 is in scope.
MODBUS_REGISTER_METER_COUNT: Final[int] = 0x3003
""""Meter number" register address (0x3003). 0 == no meter connected."""

MODBUS_REGISTER_METER_BLOCK_START: Final[int] = 0x3163
"""First register of the Meter 1 block (0x3163)."""

METER_BLOCK_REGISTER_COUNT: Final[int] = 44
"""Registers to read for Meter 1: 0x3163-0x318E inclusive (= 44 registers, 88 bytes).
"""

METER_BLOCK_PAYLOAD_BYTES: Final[int] = METER_BLOCK_REGISTER_COUNT * 2
"""Raw payload size of the Meter 1 block, in bytes."""

# Note: Documented scale factors (https://modbusconnect.com/configurations/hoymiles-dtu-pro-s)
# seem to be wrong.
METER_SCALE_POWER: Final[float] = 0.1  # unit: W
METER_SCALE_ENERGY: Final[float] = 1.0  # unit: Wh
METER_SCALE_POWER_FACTOR: Final[float] = 0.001  # dimensionless
METER_SCALE_VOLTAGE: Final[float] = 0.001  # unit: V
METER_SCALE_CURRENT: Final[float] = 0.001  # unit: A


# ─── Sentinel values ──────────────────────────────────────────────────────────
NULL_INVERTER_SERIAL: Final[str] = "000000000000"
"""Serial number returned by an unmapped inverter slot (loop terminator)."""

MAX_INVERTER_SCAN: Final[int] = 100
"""Hard upper bound on the inverter-scan loop (mirrors ArekKubacki). The actual
loop stops earlier when NULL_INVERTER_SERIAL is encountered."""

# ─── Default Modbus connection settings ───────────────────────────────────────
DEFAULT_PORT: Final[int] = 502
DEFAULT_UNIT_ID: Final[int] = 1
DEFAULT_TIMEOUT_S: Final[float] = 5.0
DEFAULT_RETRY_ATTEMPTS: Final[int] = 3
"""Maximum number of attempts for a single transactional fetch.

Reduced from ArekKubacki's 5 to lower DTU stress. Wraps the full
open → read → close cycle (a fresh TCP socket is opened per attempt).
"""

DEFAULT_BACKOFF_INITIAL_S: Final[float] = 0.5
"""Initial backoff delay between retry attempts, in seconds."""

DEFAULT_BACKOFF_MAX_S: Final[float] = 4.0
"""Upper bound for the exponential backoff between retry attempts, in seconds.

Worst-case wall-clock for a fetch with 3 attempts and DEFAULT_TIMEOUT_S = 5 s:
5 + 0.5 + 5 + 1 + 5 ≈ 16.5 s — well below the 60 s coordinator interval.
"""

# ─── DTU type discriminator ───────────────────────────────────────────────────
DTU_TYPE_STANDARD: Final[int] = 0
"""Standard DTU-Pro Hoymiles (40-byte inverter payload). Tested in production."""

DTU_TYPE_LEGACY: Final[int] = 1
"""Variant with i*20 stride. Mentioned upstream but not confirmed."""

DTU_TYPE_OPENDTU: Final[int] = 2
"""OpenDTU 80-byte payload. Out of scope for this PoC."""

# ─── Inverter binary layout (40 bytes, big-endian) ────────────────────────────
# See MODBUS_PROTOCOL_DTUPRO.md §2 for the byte-by-byte breakdown.
#
# Layout:
#   B    data_type             (1 byte,  uint8)
#   6s   serial_number         (6 bytes, raw — decoded to 12-char hex)
#   B    port_number           (1 byte,  uint8)
#   H    pv_voltage_raw        (2 bytes, uint16, scale 0.1 V)
#   H    pv_current_raw        (2 bytes, uint16, scale 0.01 A)
#   H    grid_voltage_raw      (2 bytes, uint16, scale 0.1 V)
#   H    grid_frequency_raw    (2 bytes, uint16, scale 0.01 Hz)
#   H    pv_power_raw          (2 bytes, uint16, scale 0.1 W)
#   H    today_production      (2 bytes, uint16, Wh)
#   I    total_production      (4 bytes, uint32, Wh)
#   h    temperature_raw       (2 bytes, INT16 signed, scale 0.1 °C)
#   H    operating_status      (2 bytes, uint16)
#   H    alarm_code            (2 bytes, uint16)
#   H    alarm_count           (2 bytes, uint16)
#   B    link_status           (1 byte,  uint8)
#   7B   reserved              (7 bytes, padding — ignored)
INVERTER_FMT: Final[str] = ">B6sBHHHHHHIhHHHB7B"

# Compile-time guard: catch any future edit that breaks the 40-byte contract.
assert struct.calcsize(INVERTER_FMT) == INVERTER_PAYLOAD_BYTES, (
    f"INVERTER_FMT must encode exactly {INVERTER_PAYLOAD_BYTES} bytes, "
    f"got {struct.calcsize(INVERTER_FMT)}"
)

# ─── Scale factors (decode integer registers into engineering units) ──────────
SCALE_PV_VOLTAGE: Final[float] = 0.1  # V
SCALE_PV_CURRENT_HM: Final[float] = 0.01  # A (HM/HMS series, SN starts with "11")
SCALE_PV_CURRENT_MI: Final[float] = 0.01  # A (MI series, SN starts with "10")
SCALE_GRID_VOLTAGE: Final[float] = 0.1  # V
SCALE_GRID_FREQUENCY: Final[float] = 0.01  # Hz
SCALE_PV_POWER: Final[float] = 0.1  # W
SCALE_TEMPERATURE: Final[float] = 0.1  # °C (signed)

# ─── Inverter-series prefix discriminator (first 2 chars of serial) ───────────
SERIES_PREFIX_MI: Final[str] = "10"
SERIES_PREFIX_HM: Final[str] = "11"
"""HM and HMS share prefix "11" — see MODBUS_PROTOCOL_DTUPRO.md §2."""
