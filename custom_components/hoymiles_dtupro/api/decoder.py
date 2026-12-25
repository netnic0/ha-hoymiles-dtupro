"""Binary decoders for raw Modbus payloads.

All functions in this module are PURE (no I/O, no globals). They take raw
`bytes` from the Modbus layer and return either decoded model instances or
raise typed exceptions from `.exceptions`.

This isolation lets us unit-test the decoders against synthetic payloads
without any pymodbus / network dependency.
"""

from __future__ import annotations

import struct
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:  # pragma: no cover
    from collections.abc import Sequence

from .const import (
    DTU_SERIAL_BYTES,
    INVERTER_FMT,
    INVERTER_PAYLOAD_BYTES,
    METER_BLOCK_PAYLOAD_BYTES,
    METER_SCALE_CURRENT,
    METER_SCALE_ENERGY,
    METER_SCALE_POWER,
    METER_SCALE_POWER_FACTOR,
    METER_SCALE_VOLTAGE,
    SCALE_GRID_FREQUENCY,
    SCALE_GRID_VOLTAGE,
    SCALE_PV_CURRENT_HM,
    SCALE_PV_CURRENT_MI,
    SCALE_PV_POWER,
    SCALE_PV_VOLTAGE,
    SCALE_TEMPERATURE,
    SERIES_PREFIX_MI,
)
from .exceptions import HoymilesDecodeError, HoymilesProtocolError
from .models import InverterReading, SmartMeterReading


def decode_serial_number(raw: bytes) -> str:
    """Decode a 6-byte raw block into a 12-char uppercase hex serial.

    Raises HoymilesDecodeError if the buffer is shorter than expected.
    """
    if len(raw) < DTU_SERIAL_BYTES:
        raise HoymilesDecodeError(
            f"serial number requires {DTU_SERIAL_BYTES} bytes, got {len(raw)}"
        )
    return raw[:DTU_SERIAL_BYTES].hex().upper()


def _pv_current_scale(serial: str) -> float:
    """Pick the PV-current scale factor based on the inverter series."""
    if serial.startswith(SERIES_PREFIX_MI):
        return SCALE_PV_CURRENT_MI
    return SCALE_PV_CURRENT_HM


def decode_inverter_payload(raw: bytes) -> InverterReading:
    """Decode a 40-byte inverter payload into an InverterReading.

    Layout reference: ../../projets/photovoltaique-ve/MODBUS_PROTOCOL_DTUPRO.md §2.

    Raises:
        HoymilesDecodeError: if the buffer length is not exactly INVERTER_PAYLOAD_BYTES.
    """
    if len(raw) != INVERTER_PAYLOAD_BYTES:
        raise HoymilesDecodeError(
            f"inverter payload must be {INVERTER_PAYLOAD_BYTES} bytes, got {len(raw)}"
        )

    try:
        unpacked = struct.unpack(INVERTER_FMT, raw)
    except struct.error as exc:
        raise HoymilesDecodeError(f"struct.unpack failed: {exc}") from exc

    (
        data_type,
        serial_raw,
        port_number,
        pv_v_raw,
        pv_a_raw,
        grid_v_raw,
        grid_hz_raw,
        pv_p_raw,
        today_wh,
        total_wh,
        temp_raw,  # int16 signed
        operating_status,
        alarm_code,
        alarm_count,
        link_status_byte,
        # 7 bytes of reserved padding
        _r0,
        _r1,
        _r2,
        _r3,
        _r4,
        _r5,
        _r6,
    ) = unpacked

    serial = serial_raw.hex().upper()
    pv_current_scale = _pv_current_scale(serial)

    return InverterReading(
        serial_number=serial,
        port_number=port_number,
        pv_voltage=pv_v_raw * SCALE_PV_VOLTAGE,
        pv_current=pv_a_raw * pv_current_scale,
        grid_voltage=grid_v_raw * SCALE_GRID_VOLTAGE,
        grid_frequency=grid_hz_raw * SCALE_GRID_FREQUENCY,
        pv_power=pv_p_raw * SCALE_PV_POWER,
        today_production=int(today_wh),
        total_production=int(total_wh),
        temperature=temp_raw * SCALE_TEMPERATURE,
        operating_status=int(operating_status),
        alarm_code=int(alarm_code),
        alarm_count=int(alarm_count),
        link_status=bool(link_status_byte),
        data_type=int(data_type),
    )


# ─── Smart meter (Meter 1 block, registers 0x3163-0x318E) ──────────────────────
# Offsets are relative to the block start (0x3163)
_METER_TOTAL_POWER_OFFSET: Final[int] = 0  # 0x3163
_METER_PHASE_POWER_OFFSETS: Final[tuple[int, int, int]] = (2, 4, 6)  # 0x3165/0x3167/0x3169
_METER_TOTAL_PF_OFFSET: Final[int] = 8  # 0x316B
_METER_ENERGY_IMPORT_OFFSET: Final[int] = 10  # 0x316D
_METER_ENERGY_EXPORT_OFFSET: Final[int] = 18  # 0x3175
_METER_PHASE_VOLTAGE_OFFSETS: Final[tuple[int, int, int]] = (26, 28, 30)  # 0x317D/0x317F/0x3181
_METER_PHASE_CURRENT_OFFSETS: Final[tuple[int, int, int]] = (32, 34, 36)  # 0x3183/0x3185/0x3187
_METER_PHASE_PF_OFFSETS: Final[tuple[int, int, int]] = (38, 40, 42)  # 0x3189/0x318B/0x318D


def _registers(raw: bytes) -> tuple[int, ...]:
    """Split a big-endian register payload into 16-bit unsigned registers."""
    return tuple(int.from_bytes(raw[i : i + 2], "big") for i in range(0, len(raw), 2))


def _triple(values: Sequence[float]) -> tuple[float, float, float]:
    """Narrow a scaled per-phase measurement list to the (A, B, C) tuple type."""
    return (values[0], values[1], values[2])


def decode_smart_meter_payload(raw: bytes) -> SmartMeterReading:
    """Decode the 44-register Meter 1 block (0x3163-0x318E) into a SmartMeterReading.

    Every Int32 field spans two 16-bit registers, high word first (the DTU's
    documented word order). The V1.3 table prints kW for the meter power rows
    and kWh for the meter energy rows; the documented scale factors are applied
    and the documented units are converted into the engineering units the models
    use (W / Wh).

    Raises:
        HoymilesDecodeError: if the payload length is not exactly
            METER_BLOCK_PAYLOAD_BYTES (88 bytes = 44 registers).
    """
    if len(raw) != METER_BLOCK_PAYLOAD_BYTES:
        raise HoymilesDecodeError(
            f"meter payload must be {METER_BLOCK_PAYLOAD_BYTES} bytes "
            f"({METER_BLOCK_PAYLOAD_BYTES // 2} registers), got {len(raw)}"
        )

    regs = _registers(raw)

    def u32(offset: int) -> int:
        """Reassemble a UInt32 from two big-endian 16-bit registers."""
        return (regs[offset] << 16) | regs[offset + 1]

    def s32(offset: int) -> int:
        """Reassemble a signed Int32 from two big-endian 16-bit registers."""
        val = u32(offset)
        if val & 0x80000000:  # Check, if signbit (bit 31) is set
            val -= 0x100000000
        return val

    return SmartMeterReading(
        total_active_power_w=s32(_METER_TOTAL_POWER_OFFSET) * METER_SCALE_POWER,
        phase_active_power_w=_triple(
            [s32(o) * METER_SCALE_POWER for o in _METER_PHASE_POWER_OFFSETS]
        ),
        total_power_factor=s32(_METER_TOTAL_PF_OFFSET) * METER_SCALE_POWER_FACTOR,
        energy_import_wh=round(s32(_METER_ENERGY_IMPORT_OFFSET) * METER_SCALE_ENERGY),
        energy_export_wh=round(s32(_METER_ENERGY_EXPORT_OFFSET) * METER_SCALE_ENERGY),
        phase_voltage_v=_triple(
            [s32(o) * METER_SCALE_VOLTAGE for o in _METER_PHASE_VOLTAGE_OFFSETS]
        ),
        phase_current_a=_triple(
            [s32(o) * METER_SCALE_CURRENT for o in _METER_PHASE_CURRENT_OFFSETS]
        ),
        phase_power_factor=_triple(
            [s32(o) * METER_SCALE_POWER_FACTOR for o in _METER_PHASE_PF_OFFSETS]
        ),
    )


def apply_data_size_fix(packet: bytes) -> bytes:
    """Patch the 1st byte of a Modbus response so it matches the actual payload length.

    Some Hoymiles DTU firmwares (notably V00.07.04 — see I3 in
    REVUE_CODE_AREKKUBACKI.md) return responses where the leading byte advertises
    an incorrect data size. This helper re-computes it from the trailing payload.

    This is a PURE function. The pymodbus integration hook (subclassing
    ReadHoldingRegistersResponse on async client) is intentionally NOT done here;
    it must be wired up only after live-DTU validation. See FI3 in plan review.
    """
    if not packet:
        raise HoymilesProtocolError("empty Modbus packet")

    fixed = bytearray(packet)
    actual = len(fixed) - 1  # everything except the size byte itself
    fixed[0] = actual & 0xFF
    return bytes(fixed)
