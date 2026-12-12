"""Device model for the Acrel DDSD1352 Lite (read-only) integration.

This module intentionally contains ONLY register definitions and decoders needed
to read energy measurements. It has no encoders and no write methods: the Lite
integration is strictly read-only.
"""

from __future__ import annotations

from typing import Any

from modbus_connection.model import Component, Device, gauge, raw_register, uint32

from .const import COMP_BASIC, COMP_CLOCK, WORD_ORDER_BIG


def split_word(word: int, high_first: bool = True) -> tuple[int, int]:
    high = (word >> 8) & 0xFF
    low = word & 0xFF
    return (high, low) if high_first else (low, high)


def decode_clock(
    ym: int | None, dh: int | None, ms: int | None, high_first: bool = True
) -> dict[str, Any] | None:
    if ym is None or dh is None or ms is None:
        return None
    year_hi, month = split_word(ym, high_first)
    day, hour = split_word(dh, high_first)
    minute, second = split_word(ms, high_first)
    year = 2000 + year_hi if year_hi < 100 else year_hi
    if not (1 <= month <= 12 and 1 <= day <= 31 and hour <= 23 and minute <= 59 and second <= 59):
        return None
    return {
        "year": year, "month": month, "day": day, "hour": hour,
        "minute": minute, "second": second,
        "iso": f"{year:04d}-{month:02d}-{day:02d}T{hour:02d}:{minute:02d}:{second:02d}",
    }


def _make_basic_class(word_order: str) -> type[Component]:
    return type("BasicRegisters", (Component,), {
        "register_ranges": ((0x0000, 0x0011),),
        "energy_total": uint32(0x0000, scale=0.01, word_order=word_order, unit="kWh"),
        "energy_sharp": uint32(0x0002, scale=0.01, word_order=word_order, unit="kWh"),
        "energy_peak": uint32(0x0004, scale=0.01, word_order=word_order, unit="kWh"),
        "energy_flat": uint32(0x0006, scale=0.01, word_order=word_order, unit="kWh"),
        "energy_valley": uint32(0x0008, scale=0.01, word_order=word_order, unit="kWh"),
        "voltage": gauge(0x000B, 0.1, signed=False, unit="V"),
        "current": gauge(0x000C, 0.01, signed=False, unit="A"),
        "active_power": gauge(0x000D, 0.001, signed=True, unit="kW"),
        "reactive_power": gauge(0x000E, 0.001, signed=True, unit="kvar"),
        "apparent_power": gauge(0x000F, 0.001, signed=True, unit="kVA"),
        "power_factor": gauge(0x0010, 0.001, signed=True),
        "frequency": gauge(0x0011, 0.01, signed=False, unit="Hz"),
    })


def _make_clock_class() -> type[Component]:
    return type("ClockRegisters", (Component,), {
        "register_ranges": ((0x0012, 0x0014),),
        "clock_ym": raw_register(0x0012),
        "clock_dh": raw_register(0x0013),
        "clock_ms": raw_register(0x0014),
    })


class DDSD1352Device(Device):
    """Read-only device model: polls only the basic energy and clock blocks."""

    def __init__(
        self, unit: Any, *, word_order: str = WORD_ORDER_BIG,
        packed_high_first: bool = True,
    ) -> None:
        super().__init__(unit)
        self.unit = unit
        self.word_order = word_order
        self.packed_high_first = packed_high_first
        self.basic = _make_basic_class(word_order)(unit)
        self.clock = _make_clock_class()(unit)

    def poll_names(self) -> tuple[str, ...]:
        return (COMP_BASIC, COMP_CLOCK)

    def snapshot(self) -> dict[str, Any]:
        high_first = self.packed_high_first
        values: dict[str, Any] = {}

        clock_data = decode_clock(
            getattr(self.clock, "clock_ym", None),
            getattr(self.clock, "clock_dh", None),
            getattr(self.clock, "clock_ms", None),
            high_first,
        )
        if clock_data:
            values["clock"] = clock_data

        for key in (
            "energy_total", "energy_sharp", "energy_peak", "energy_flat", "energy_valley",
            "voltage", "current", "active_power", "reactive_power",
            "apparent_power", "power_factor", "frequency",
        ):
            values[key] = getattr(self.basic, key, None)

        return {key: value for key, value in values.items() if value is not None}
