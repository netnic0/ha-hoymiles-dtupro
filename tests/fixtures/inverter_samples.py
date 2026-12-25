"""Synthetic binary fixtures for inverter payload tests.

Builds 40-byte payloads in pure Python so tests don't depend on a real DTU.
The serial numbers are FAKE (no real hardware exposed in this repo).
"""

from __future__ import annotations

import struct
from typing import Final

from custom_components.hoymiles_dtupro.api.const import (
    INVERTER_FMT,
    METER_SCALE_CURRENT,
    METER_SCALE_ENERGY,
    METER_SCALE_POWER,
    METER_SCALE_POWER_FACTOR,
    METER_SCALE_VOLTAGE,
    NULL_INVERTER_SERIAL,
)


def build_inverter_payload(
    *,
    serial_hex: str = "1144000000A1",
    port_number: int = 1,
    pv_voltage_v: float = 38.5,
    pv_current_a: float = 8.21,
    grid_voltage_v: float = 233.4,
    grid_frequency_hz: float = 50.02,
    pv_power_w: float = 312.6,
    today_wh: int = 1850,
    total_wh: int = 985_000,
    temperature_c: float = 41.3,
    operating_status: int = 1,
    alarm_code: int = 0,
    alarm_count: int = 0,
    link_status: int = 1,
    data_type: int = 0,
) -> bytes:
    """Pack realistic field values into a 40-byte payload matching INVERTER_FMT."""
    if len(serial_hex) != 12:
        raise ValueError("serial_hex must be 12 hex characters")
    serial_bytes = bytes.fromhex(serial_hex)

    return struct.pack(
        INVERTER_FMT,
        data_type,
        serial_bytes,
        port_number,
        round(pv_voltage_v / 0.1),
        round(pv_current_a / 0.01),
        round(grid_voltage_v / 0.1),
        round(grid_frequency_hz / 0.01),
        round(pv_power_w / 0.1),
        today_wh,
        total_wh,
        round(temperature_c / 0.1),
        operating_status,
        alarm_code,
        alarm_count,
        link_status,
        0,
        0,
        0,
        0,
        0,
        0,
        0,  # 7 reserved bytes
    )


def build_null_inverter_payload() -> bytes:
    """Build the sentinel payload that terminates the inverter scan loop."""
    return build_inverter_payload(serial_hex=NULL_INVERTER_SERIAL, link_status=0)


# Pre-built payload for a synthetic 7-inverter HMS-1000-2T plant.
# Serial numbers are FAKE: the "1144" prefix preserves the HM-series detection
# (cf. InverterSeries.from_serial), the rest is intentionally non-real.
SEVEN_HMS_INVERTERS: Final[tuple[bytes, ...]] = (
    build_inverter_payload(serial_hex="1144000000A1", port_number=1, pv_power_w=310.0),
    build_inverter_payload(serial_hex="1144000000A2", port_number=1, pv_power_w=308.5),
    build_inverter_payload(serial_hex="1144000000A3", port_number=1, pv_power_w=315.2),
    build_inverter_payload(serial_hex="1144000000A4", port_number=1, pv_power_w=311.0),
    build_inverter_payload(serial_hex="1144000000A5", port_number=1, pv_power_w=128.5),
    build_inverter_payload(serial_hex="1144000000A6", port_number=1, pv_power_w=129.0),
    build_inverter_payload(serial_hex="1144000000A7", port_number=1, pv_power_w=127.8),
)


def dtu_serial_payload() -> bytes:
    """Six-byte synthetic DTU serial number used in fixtures (AABBCCDDEEFF)."""
    return bytes.fromhex("AABBCCDDEEFF")


# --- Smart meter fixtures (Meter 1 block, registers 0x3163-0x3195) -------------


def meter_count_payload(count: int) -> bytes:
    """Single-register (FC 0x03) payload for the meter-count register 0x3003."""
    if not 0 <= count <= 0xFFFF:
        raise ValueError("meter count must fit in one 16-bit register")
    return struct.pack(">H", count)


def _u32_regs(value: int) -> tuple[int, int]:
    """Split a UInt32 into two big-endian 16-bit registers (high word first)."""
    return ((value >> 16) & 0xFFFF, value & 0xFFFF)


def build_meter_payload(
    *,
    total_active_power_w: float = 1230.0,
    phase_active_power_w: tuple[float, float, float] = (400.0, 420.0, 410.0),
    total_power_factor: float = 0.987,
    energy_import_wh: int = 543_210,
    energy_export_wh: int = 12_340,
    phase_voltage_v: tuple[float, float, float] = (230.1, 229.8, 231.2),
    phase_current_a: tuple[float, float, float] = (5.4, 5.5, 5.3),
    phase_power_factor: tuple[float, float, float] = (0.99, 0.98, 0.995),
) -> bytes:
    """Pack a synthetic 44-register Meter 1 block (88 bytes).

    Field arguments are in ENGINEERING units (W, Wh, V, A); the raw register
    values are derived from the documented scale factors so the decoder round-trips
    them back (to rounding precision).
    """
    regs: list[int] = [0] * 44

    def put_u32(offset: int, value: int) -> None:
        hi, lo = _u32_regs(value)
        regs[offset] = hi
        regs[offset + 1] = lo

    # Raw register encodings derived from the documented scale factors in api.const.
    put_u32(0, round(total_active_power_w / METER_SCALE_POWER))
    for i, offset in enumerate((2, 4, 6)):
        put_u32(offset, round(phase_active_power_w[i] / METER_SCALE_POWER))
    put_u32(8, round(total_power_factor / METER_SCALE_POWER_FACTOR))
    put_u32(10, round(energy_import_wh / METER_SCALE_ENERGY))
    put_u32(18, round(energy_export_wh / METER_SCALE_ENERGY))
    for i, offset in enumerate((26, 28, 30)):
        put_u32(offset, round(phase_voltage_v[i] / METER_SCALE_VOLTAGE))
    for i, offset in enumerate((32, 34, 36)):
        put_u32(offset, round(phase_current_a[i] / METER_SCALE_CURRENT))
    for i, offset in enumerate((38, 40, 42)):
        put_u32(offset, round(phase_power_factor[i] / METER_SCALE_POWER_FACTOR))

    return struct.pack(">" + "H" * 44, *regs)
