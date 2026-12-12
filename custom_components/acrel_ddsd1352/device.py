"""Device model for the Acrel DDSD1352 energy meter."""

from __future__ import annotations
import asyncio
from collections.abc import Mapping
from datetime import datetime
import logging
from typing import Any

from modbus_connection import ModbusTimeoutError
from modbus_connection.model import Component, Device, gauge, raw_register, uint32

from .const import (
    BAUD_BY_CODE, CODE_BY_BAUD, CODE_BY_PARITY, COMP_BASIC, COMP_CLOCK,
    COMP_COMMUNICATION, COMP_DIRECTION, COMP_EIGHT_ENERGY, COMP_EIGHT_SCHEDULES,
    COMP_EIGHT_ZONES, COMP_HISTORY, COMP_SCHEDULE, PARITY_BY_CODE,
    RATE_NAMES, WORD_ORDER_BIG,
)

_LOGGER = logging.getLogger(__name__)

_WRITE_RETRY_ATTEMPTS = 3
_WRITE_RETRY_DELAY = 0.2

def split_word(word: int, high_first: bool = True) -> tuple[int, int]:
    high = (word >> 8) & 0xFF
    low = word & 0xFF
    return (high, low) if high_first else (low, high)

def make_word(first: int, second: int, high_first: bool = True) -> int:
    if high_first:
        return ((first & 0xFF) << 8) | (second & 0xFF)
    return ((second & 0xFF) << 8) | (first & 0xFF)

def byte_stream(words: list[int] | tuple[int, ...], high_first: bool = True) -> list[int]:
    return [byte for word in words for byte in split_word(word, high_first)]

def decode_clock(ym: int | None, dh: int | None, ms: int | None, high_first: bool = True) -> dict[str, Any] | None:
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

def encode_clock(value: datetime, high_first: bool = True) -> tuple[int, int, int]:
    year = value.year % 100
    return (
        make_word(year, value.month, high_first),
        make_word(value.day, value.hour, high_first),
        make_word(value.minute, value.second, high_first),
    )

def decode_communication(word: int, high_first: bool = True) -> dict[str, Any] | None:
    if word is None: return None
    address, baud_code = split_word(word, high_first)
    if not 1 <= address <= 247 or baud_code not in BAUD_BY_CODE: return None
    return {"unit_id": address, "baud_code": baud_code, "baudrate": BAUD_BY_CODE[baud_code]}

def encode_communication(unit_id: int, baudrate: int, high_first: bool = True) -> int:
    if not 1 <= unit_id <= 247: raise ValueError("unit_id must be between 1 and 247")
    if baudrate not in CODE_BY_BAUD: raise ValueError("unsupported baud rate")
    return make_word(unit_id, CODE_BY_BAUD[baudrate], high_first)

def decode_parity(word: int | None) -> dict[str, Any] | None:
    if word is None: return None
    code = word & 0xFFFF
    parity = PARITY_BY_CODE.get(code)
    if parity is None: return None
    return {"code": code, "parity": parity}

def decode_basic_zones(words: list[int], high_first: bool = True) -> list[dict[str, Any]]:
    data = byte_stream(words, high_first)
    if len(data) < 12: return []
    return [{"table": data[3*i], "day": data[3*i+1], "month": data[3*i+2]} for i in range(4)]

def encode_basic_zone(words: list[int], zone: int, table: int, month: int, day: int, high_first: bool = True) -> list[int]:
    if not 1 <= zone <= 4:
        raise ValueError("invalid timezone parameters")
    # 电表未配置时读回 0，表示“未设置”。只改其中一项时其余项仍是 0，
    # 若原样写回会触发校验失败；把 0 规范化为合法默认值再写。
    table = table or 1
    month = month or 1
    day = day or 1
    if not 1 <= table <= 2 or not 1 <= month <= 12 or not 1 <= day <= 31:
        raise ValueError("invalid timezone parameters")
    data = byte_stream(words, high_first)
    data[3*(zone-1):3*zone] = [table, day, month]
    return [make_word(data[i], data[i+1], high_first) for i in range(0, 12, 2)]

def decode_eight_zones(words: list[int], high_first: bool = True) -> list[dict[str, Any]]:
    data = byte_stream(words, high_first)
    if len(data) < 42: return []
    return [{"table": data[3*i], "month": data[3*i+1], "day": data[3*i+2]} for i in range(14)]

def encode_eight_zone(words: list[int], zone: int, table: int, month: int, day: int, high_first: bool = True) -> list[int]:
    if not 1 <= zone <= 14:
        raise ValueError("invalid timezone parameters")
    # 同 encode_basic_zone：把未配置的 0 规范化为默认值，避免只改一项时写回失败。
    table = table or 1
    month = month or 1
    day = day or 1
    if not 1 <= table <= 8 or not 1 <= month <= 12 or not 1 <= day <= 31:
        raise ValueError("invalid timezone parameters")
    data = byte_stream(words, high_first)
    data[3*(zone-1):3*zone] = [table, month, day]
    return [make_word(data[i], data[i+1], high_first) for i in range(0, 42, 2)]

def decode_basic_schedule(words: list[int], high_first: bool = True) -> list[dict[str, Any]]:
    data = byte_stream(words, high_first)
    if len(data) < 42: return []
    return [{"rate": data[3*i], "rate_name": RATE_NAMES.get(data[3*i], f"费率{data[3*i]}"), "minute": data[3*i+1], "hour": data[3*i+2]} for i in range(14)]

def encode_basic_slot(words: list[int], slot: int, rate: int, hour: int, minute: int, high_first: bool = True) -> list[int]:
    if not 1 <= slot <= 14 or not 0 <= rate <= 4 or not 0 <= hour <= 23 or not 0 <= minute <= 59:
        raise ValueError("invalid schedule slot parameters")
    data = byte_stream(words, high_first)
    data[3*(slot-1):3*slot] = [rate, minute, hour]
    return [make_word(data[i], data[i+1], high_first) for i in range(0, 42, 2)]

def decode_eight_schedule(words: list[int], high_first: bool = True) -> list[dict[str, Any]]:
    data = byte_stream(words, high_first)
    if len(data) < 42: return []
    return [{"rate": data[3*i], "rate_name": RATE_NAMES.get(data[3*i], f"费率{data[3*i]}"), "hour": data[3*i+1], "minute": data[3*i+2]} for i in range(14)]

def encode_eight_slot(words: list[int], slot: int, rate: int, hour: int, minute: int, high_first: bool = True) -> list[int]:
    if not 1 <= slot <= 14 or not 0 <= rate <= 8 or not 0 <= hour <= 23 or not 0 <= minute <= 59:
        raise ValueError("invalid schedule slot parameters")
    data = byte_stream(words, high_first)
    data[3*(slot-1):3*slot] = [rate, hour, minute]
    return [make_word(data[i], data[i+1], high_first) for i in range(0, 42, 2)]

_HISTORY_KEYS = tuple(f"prev{month}_energy_{rate}" for month in (1, 2, 3) for rate in ("total", "sharp", "peak", "flat", "valley"))
_HISTORY_ADDRESSES = tuple(0x0022 + 2 * i for i in range(15))
_DIRECTION_KEYS = tuple(f"{direction}_energy_{rate}" for direction in ("forward", "reverse") for rate in ("total", "sharp", "peak", "flat", "valley"))
_DIRECTION_ADDRESSES = tuple(0x0068 + 2 * i for i in range(10))
_EIGHT_ENERGY_KEYS = (
    "e8_total_energy", "e8_forward_energy", "e8_reverse_energy", "e8_total_reactive_energy",
    "e8_forward_reactive_energy", "e8_reverse_reactive_energy", "e8_total_apparent_energy",
    *(f"e8_total_active_rate_{i}" for i in range(1, 9)),
    *(f"e8_forward_active_rate_{i}" for i in range(1, 9)),
    *(f"e8_reverse_active_rate_{i}" for i in range(1, 9)),
    *(f"e8_forward_reactive_rate_{i}" for i in range(1, 9)),
    *(f"e8_reverse_reactive_rate_{i}" for i in range(1, 9)),
)
_EIGHT_ENERGY_ADDRESSES = tuple(0xE200 + 2 * i for i in range(47))

_BASIC_ZONE_ADDRESSES = tuple(range(0x007C, 0x0082))
_SCHEDULE_1_ADDRESSES = tuple(range(0x0082, 0x0097))
_SCHEDULE_2_ADDRESSES = tuple(range(0x0097, 0x00AC))
_EIGHT_ZONE_ADDRESSES = tuple(range(0xE000, 0xE015))
_EIGHT_SCHEDULE_ADDRESSES = {table: tuple(0xE02A + 21 * (table - 1) + i for i in range(21)) for table in range(1, 9)}

def _word_key(address: int) -> str:
    return f"w_{address:04X}"

_FIELD_BY_ADDRESS = {0x0012: "clock_ym", 0x0013: "clock_dh", 0x0014: "clock_ms", 0x0015: "comm", 0x0048: "parity_raw"}

def _make_basic_class(word_order: str) -> type[Component]:
    return type("BasicRegisters", (Component,), {
        "register_ranges": ((0x0000, 0x0011), (0x0015, 0x0015)),
        "energy_total": uint32(0x0000, scale=0.01, word_order=word_order, unit="kWh"),
        "energy_sharp": uint32(0x0002, scale=0.01, word_order=word_order, unit="kWh"),
        "energy_peak": uint32(0x0004, scale=0.01, word_order=word_order, unit="kWh"),
        "energy_flat": uint32(0x0006, scale=0.01, word_order=word_order, unit="kWh"),
        "energy_valley": uint32(0x0008, scale=0.01, word_order=word_order, unit="kWh"),
        "password": raw_register(0x000A),
        "voltage": gauge(0x000B, 0.1, signed=False, unit="V"),
        "current": gauge(0x000C, 0.01, signed=False, unit="A"),
        "active_power": gauge(0x000D, 0.001, signed=True, unit="kW"),
        "reactive_power": gauge(0x000E, 0.001, signed=True, unit="kvar"),
        "apparent_power": gauge(0x000F, 0.001, signed=True, unit="kVA"),
        "power_factor": gauge(0x0010, 0.001, signed=True),
        "frequency": gauge(0x0011, 0.01, signed=False, unit="Hz"),
        "comm": raw_register(0x0015, writable=True),
    })

def _make_clock_class() -> type[Component]:
    return type("ClockRegisters", (Component,), {
        "register_ranges": ((0x0012, 0x0014),),
        "clock_ym": raw_register(0x0012, writable=True),
        "clock_dh": raw_register(0x0013, writable=True),
        "clock_ms": raw_register(0x0014, writable=True),
    })

def _make_history_class(word_order: str) -> type[Component]:
    attrs = {"register_ranges": ((0x0022, 0x0048),)}
    attrs.update({key: uint32(address, scale=0.01, word_order=word_order, unit="kWh") for key, address in zip(_HISTORY_KEYS, _HISTORY_ADDRESSES)})
    return type("HistoryRegisters", (Component,), attrs)

def _make_communication_class() -> type[Component]:
    return type("CommunicationRegisters", (Component,), {"register_ranges": ((0x0048, 0x0048),), "parity_raw": raw_register(0x0048, writable=True)})

def _make_direction_class(word_order: str) -> type[Component]:
    attrs = {"register_ranges": ((0x0068, 0x007B),)}
    attrs.update({key: uint32(address, scale=0.01, word_order=word_order, unit="kWh") for key, address in zip(_DIRECTION_KEYS, _DIRECTION_ADDRESSES)})
    return type("DirectionRegisters", (Component,), attrs)

def _make_schedule_class() -> type[Component]:
    attrs = {"register_ranges": ((0x007C, 0x00AB),)}
    for address in _BASIC_ZONE_ADDRESSES + _SCHEDULE_1_ADDRESSES + _SCHEDULE_2_ADDRESSES:
        attrs[_word_key(address)] = raw_register(address, writable=True)
    return type("ScheduleRegisters", (Component,), attrs)

def _make_eight_zones_class() -> type[Component]:
    attrs = {"register_ranges": ((0xE000, 0xE014),)}
    for address in _EIGHT_ZONE_ADDRESSES:
        attrs[_word_key(address)] = raw_register(address, writable=True)
    return type("EightTariffZones", (Component,), attrs)

def _make_eight_schedules_class() -> type[Component]:
    attrs = {"register_ranges": ((0xE02A, 0xE0D1),)}
    for addresses in _EIGHT_SCHEDULE_ADDRESSES.values():
        for address in addresses:
            attrs[_word_key(address)] = raw_register(address, writable=True)
    return type("EightTariffSchedules", (Component,), attrs)

def _make_eight_energy_class(word_order: str) -> type[Component]:
    attrs = {"register_ranges": ((0xE200, 0xE25D),)}
    attrs.update({key: uint32(address, scale=0.01, word_order=word_order, unit="kWh") for key, address in zip(_EIGHT_ENERGY_KEYS, _EIGHT_ENERGY_ADDRESSES)})
    return type("EightTariffEnergy", (Component,), attrs)

class DDSD1352Device(Device):
    def __init__(
        self, unit: Any, *, word_order: str = WORD_ORDER_BIG,
        packed_high_first: bool = True, has_tariff: bool = True,
        has_eight_tariff: bool = True, enable_history: bool = True,
    ) -> None:
        super().__init__(unit)
        self.unit = unit
        self.word_order = word_order
        self.packed_high_first = packed_high_first
        self.has_tariff = has_tariff
        self.has_eight_tariff = has_eight_tariff
        self.enable_history = enable_history

        self._write_lock = asyncio.Lock()
        self.basic = _make_basic_class(word_order)(unit)
        self.clock = _make_clock_class()(unit)
        self.communication = _make_communication_class()(unit)
        self.history = _make_history_class(word_order)(unit)
        self.direction = _make_direction_class(word_order)(unit)
        self.schedule = _make_schedule_class()(unit)
        self.eight_zones = _make_eight_zones_class()(unit)
        self.eight_schedules = _make_eight_schedules_class()(unit)
        self.eight_energy = _make_eight_energy_class(word_order)(unit)
        self.raw: dict[int, int] = {}

    def poll_names(self) -> tuple[str, ...]:
        names = [COMP_BASIC, COMP_COMMUNICATION, COMP_CLOCK]
        if self.enable_history: names.append(COMP_HISTORY)
        if self.has_tariff: names.extend((COMP_DIRECTION, COMP_SCHEDULE))
        if self.has_eight_tariff: names.extend((COMP_EIGHT_ZONES, COMP_EIGHT_SCHEDULES, COMP_EIGHT_ENERGY))
        return tuple(names)

    def _words(self, component: Component, addresses: tuple[int, ...]) -> list[int]:
        return [0 if getattr(component, _word_key(a), None) is None else int(getattr(component, _word_key(a))) for a in addresses]

    def _update_raw(self) -> None:
        self.raw = {}
        for component, addresses in (
            (self.basic, (0x0015,)), (self.communication, (0x0048,)),
            (self.clock, (0x0012, 0x0013, 0x0014)),
            (self.schedule, _BASIC_ZONE_ADDRESSES + _SCHEDULE_1_ADDRESSES + _SCHEDULE_2_ADDRESSES),
            (self.eight_zones, _EIGHT_ZONE_ADDRESSES),
            (self.eight_schedules, tuple(a for addrs in _EIGHT_SCHEDULE_ADDRESSES.values() for a in addrs)),
        ):
            for address in addresses:
                value = getattr(component, _FIELD_BY_ADDRESS.get(address, _word_key(address)), None)
                if value is not None: self.raw[address] = int(value)

    def snapshot(self) -> dict[str, Any]:
        high_first = self.packed_high_first
        values: dict[str, Any] = {}

        clock_data = decode_clock(getattr(self.clock, "clock_ym", None), getattr(self.clock, "clock_dh", None), getattr(self.clock, "clock_ms", None), high_first)
        if clock_data: values["clock"] = clock_data

        for key in (
            "energy_total", "energy_sharp", "energy_peak", "energy_flat", "energy_valley",
            "password", "voltage", "current", "active_power", "reactive_power", "apparent_power", "power_factor", "frequency",
        ): values[key] = getattr(self.basic, key, None)

        comm = decode_communication(getattr(self.basic, "comm", None), high_first)
        if comm:
            values["modbus_address"], values["baud_code"], values["baud_rate"] = comm["unit_id"], comm["baud_code"], comm["baudrate"]

        parity = decode_parity(getattr(self.communication, "parity_raw", None))
        if parity:
            values["parity_code"], values["parity"] = parity["code"], parity["parity"]

        if self.enable_history: values.update({key: getattr(self.history, key, None) for key in _HISTORY_KEYS})

        if self.has_tariff:
            values.update({key: getattr(self.direction, key, None) for key in _DIRECTION_KEYS})
            zones = decode_basic_zones(self._words(self.schedule, _BASIC_ZONE_ADDRESSES), high_first)
            for index, zone in enumerate(zones, start=1): values[f"timezone_{index}"] = zone
            for table, addresses in enumerate((_SCHEDULE_1_ADDRESSES, _SCHEDULE_2_ADDRESSES), start=1):
                slots = decode_basic_schedule(self._words(self.schedule, addresses), high_first)
                values[f"tariff_table_{table}"] = slots

        if self.has_eight_tariff:
            zones = decode_eight_zones(self._words(self.eight_zones, _EIGHT_ZONE_ADDRESSES), high_first)
            for index, zone in enumerate(zones, start=1): values[f"eight_timezone_{index}"] = zone
            for table, addresses in _EIGHT_SCHEDULE_ADDRESSES.items():
                slots = decode_eight_schedule(self._words(self.eight_schedules, addresses), high_first)
                values[f"eight_schedule_{table}"] = slots
            values.update({key: getattr(self.eight_energy, key, None) for key in _EIGHT_ENERGY_KEYS})

        self._update_raw()
        return {key: value for key, value in values.items() if value is not None}

    def _component_for(self, address: int) -> tuple[Component, str]:
        if address in (0x0012, 0x0013, 0x0014): return self.clock, _FIELD_BY_ADDRESS[address]
        if address == 0x0015: return self.basic, _FIELD_BY_ADDRESS[address]
        if address == 0x0048: return self.communication, _FIELD_BY_ADDRESS[address]
        if address in _BASIC_ZONE_ADDRESSES + _SCHEDULE_1_ADDRESSES + _SCHEDULE_2_ADDRESSES: return self.schedule, _word_key(address)
        if address in _EIGHT_ZONE_ADDRESSES: return self.eight_zones, _word_key(address)
        for addresses in _EIGHT_SCHEDULE_ADDRESSES.values():
            if address in addresses: return self.eight_schedules, _word_key(address)
        raise ValueError(f"register 0x{address:04X} is not writable")

    async def _write_single_with_retry(self, address: int, value: int) -> None:
        last_error = None
        for attempt in range(1, _WRITE_RETRY_ATTEMPTS + 1):
            try:
                await self.unit.write_register(address, value)
                self.raw[address] = value
                return
            except ModbusTimeoutError as err:
                last_error = err
                if attempt < _WRITE_RETRY_ATTEMPTS: await asyncio.sleep(_WRITE_RETRY_DELAY)
        raise ModbusTimeoutError(f"写寄存器 0x{address:04X} 在 {_WRITE_RETRY_ATTEMPTS} 次尝试后超时") from last_error

    async def _write_multiple_with_retry(self, address: int, values: list[int]) -> None:
        last_error = None
        for attempt in range(1, _WRITE_RETRY_ATTEMPTS + 1):
            try:
                await self.unit.write_registers(address, values)
                for i, val in enumerate(values): self.raw[address + i] = val
                return
            except ModbusTimeoutError as err:
                last_error = err
                if attempt < _WRITE_RETRY_ATTEMPTS: await asyncio.sleep(_WRITE_RETRY_DELAY)
        raise ModbusTimeoutError(f"写连续寄存器 0x{address:04X} 在 {_WRITE_RETRY_ATTEMPTS} 次尝试后超时") from last_error

    async def async_write_raw(self, address: int, value: int) -> None:
        if not 0 <= value <= 0xFFFF: raise ValueError("value must be between 0 and 65535")
        self._component_for(address)
        async with self._write_lock: await self._write_single_with_retry(address, value)

    async def async_write_datetime(self, value: datetime) -> None:
        async with self._write_lock:
            await self._write_multiple_with_retry(0x0012, list(encode_clock(value, self.packed_high_first)))

    async def async_write_communication(self, unit_id: int, baudrate: int, parity: str | None = None) -> None:
        async with self._write_lock:
            word = encode_communication(unit_id, baudrate, self.packed_high_first)
            await self._write_single_with_retry(0x0015, word)
            if parity is not None:
                if parity not in CODE_BY_PARITY: raise ValueError("unsupported parity")
                await self._write_single_with_retry(0x0048, CODE_BY_PARITY[parity])

    async def async_write_timezone(self, zone: int, table: int, month: int, day: int, *, extended: bool = False) -> None:
        async with self._write_lock:
            if extended:
                words = self._words(self.eight_zones, _EIGHT_ZONE_ADDRESSES)
                new_words = encode_eight_zone(words, zone, table, month, day, self.packed_high_first)
                await self._write_multiple_with_retry(0xE000, new_words)
            else:
                words = self._words(self.schedule, _BASIC_ZONE_ADDRESSES)
                new_words = encode_basic_zone(words, zone, table, month, day, self.packed_high_first)
                await self._write_multiple_with_retry(0x007C, new_words)

    async def async_write_slot(self, table: int, slot: int, rate: int, hour: int, minute: int, *, extended: bool = False) -> None:
        async with self._write_lock:
            if extended:
                if table not in _EIGHT_SCHEDULE_ADDRESSES: raise ValueError("table must be between 1 and 8")
                addresses = _EIGHT_SCHEDULE_ADDRESSES[table]
                words = self._words(self.eight_schedules, addresses)
                new_words = encode_eight_slot(words, slot, rate, hour, minute, self.packed_high_first)
                await self._write_multiple_with_retry(addresses[0], new_words)
            else:
                if table not in (1, 2): raise ValueError("table must be 1 or 2")
                addresses = _SCHEDULE_1_ADDRESSES if table == 1 else _SCHEDULE_2_ADDRESSES
                words = self._words(self.schedule, addresses)
                new_words = encode_basic_slot(words, slot, rate, hour, minute, self.packed_high_first)
                await self._write_multiple_with_retry(addresses[0], new_words)

WRITABLE_COMPONENTS: Mapping[str, str] = {
    "basic": COMP_BASIC, "communication": COMP_COMMUNICATION, "history": COMP_HISTORY,
    "schedule": COMP_SCHEDULE, "eight_zones": COMP_EIGHT_ZONES, "eight_schedules": COMP_EIGHT_SCHEDULES,
}
