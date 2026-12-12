"""Writable number entities for the Acrel DDSD1352."""

from __future__ import annotations
from dataclasses import dataclass
from typing import Any, override

from homeassistant.components.number import NumberEntity, NumberEntityDescription, NumberMode
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from modbus_connection import ModbusError, ModbusTimeoutError

from .const import COMP_BASIC, COMP_SCHEDULE, COMP_EIGHT_SCHEDULES, COMP_EIGHT_ZONES
from .coordinator import DDSD1352ConfigEntry
from .entity import DDSD1352Entity, DDSD1352EntityDescription, _snapshot_key

PARALLEL_UPDATES = 0

_WRITE_ERRORS = (ValueError, TypeError, KeyError, IndexError, ModbusError, ModbusTimeoutError)

@dataclass(frozen=True, kw_only=True)
class DDSD1352NumberDescription(NumberEntityDescription, DDSD1352EntityDescription):
    pass

def _get_number_descriptions():
    descs = [
        DDSD1352NumberDescription(
            key="modbus_address", name="MODBUS 地址", component=COMP_BASIC,
            icon="mdi:identifier", native_min_value=1, native_max_value=247, native_step=1,
            mode=NumberMode.BOX, entity_registry_enabled_default=False,
        )
    ]
    for i in range(1, 5):
        descs.extend([
            DDSD1352NumberDescription(key=f"basic_zone_{i}_month", name=f"时区{i}-月", component=COMP_SCHEDULE, icon="mdi:calendar-month", native_min_value=1, native_max_value=12, native_step=1, mode=NumberMode.BOX, entity_registry_enabled_default=False),
            DDSD1352NumberDescription(key=f"basic_zone_{i}_day", name=f"时区{i}-日", component=COMP_SCHEDULE, icon="mdi:calendar-today", native_min_value=1, native_max_value=31, native_step=1, mode=NumberMode.BOX, entity_registry_enabled_default=False),
        ])
    for t in range(1, 3):
        for s in range(1, 15):
            descs.extend([
                DDSD1352NumberDescription(key=f"basic_table_{t}_slot_{s}_hour", name=f"表{t}-段{s}-时", component=COMP_SCHEDULE, icon="mdi:clock-time-twelve", native_min_value=0, native_max_value=23, native_step=1, mode=NumberMode.BOX, entity_registry_enabled_default=False),
                DDSD1352NumberDescription(key=f"basic_table_{t}_slot_{s}_minute", name=f"表{t}-段{s}-分", component=COMP_SCHEDULE, icon="mdi:clock-time-twelve", native_min_value=0, native_max_value=59, native_step=1, mode=NumberMode.BOX, entity_registry_enabled_default=False),
            ])
    for i in range(1, 15):
        descs.extend([
            DDSD1352NumberDescription(key=f"eight_zone_{i}_month", name=f"八时区{i}-月", component=COMP_EIGHT_ZONES, icon="mdi:calendar-month", native_min_value=1, native_max_value=12, native_step=1, mode=NumberMode.BOX, entity_registry_enabled_default=False),
            DDSD1352NumberDescription(key=f"eight_zone_{i}_day", name=f"八时区{i}-日", component=COMP_EIGHT_ZONES, icon="mdi:calendar-today", native_min_value=1, native_max_value=31, native_step=1, mode=NumberMode.BOX, entity_registry_enabled_default=False),
        ])
    for t in range(1, 9):
        for s in range(1, 15):
            descs.extend([
                DDSD1352NumberDescription(key=f"eight_table_{t}_slot_{s}_hour", name=f"八表{t}-段{s}-时", component=COMP_EIGHT_SCHEDULES, icon="mdi:clock-time-twelve", native_min_value=0, native_max_value=23, native_step=1, mode=NumberMode.BOX, entity_registry_enabled_default=False),
                DDSD1352NumberDescription(key=f"eight_table_{t}_slot_{s}_minute", name=f"八表{t}-段{s}-分", component=COMP_EIGHT_SCHEDULES, icon="mdi:clock-time-twelve", native_min_value=0, native_max_value=59, native_step=1, mode=NumberMode.BOX, entity_registry_enabled_default=False),
            ])
    return tuple(descs)

NUMBER_DESCRIPTIONS: tuple[DDSD1352NumberDescription, ...] = _get_number_descriptions()

class DDSD1352Number(DDSD1352Entity, NumberEntity):
    entity_description: DDSD1352NumberDescription

    @property
    @override
    def native_value(self) -> float | None:
        key = self.entity_description.key
        if key == "modbus_address": return self.coordinator.value("modbus_address")
        if key.startswith("basic_zone_"):
            _, _, i, field = key.split("_")
            data = self.coordinator.value(f"timezone_{i}")
            return data[field] if data else None
        if key.startswith("basic_table_"):
            _, _, t, _, s, field = key.split("_")
            slots = self.coordinator.value(f"tariff_table_{t}")
            return slots[int(s)-1][field] if slots else None
        if key.startswith("eight_zone_"):
            _, _, i, field = key.split("_")
            data = self.coordinator.value(f"eight_timezone_{i}")
            return data[field] if data else None
        if key.startswith("eight_table_"):
            _, _, t, _, s, field = key.split("_")
            slots = self.coordinator.value(f"eight_schedule_{t}")
            return slots[int(s)-1][field] if slots else None
        return None

    @override
    async def async_set_native_value(self, value: float) -> None:
        key = self.entity_description.key
        device = self.coordinator.config_entry.runtime_data.device
        val = int(value)
        source_key = _snapshot_key(key)
        if source_key not in self.coordinator.snapshot:
            raise HomeAssistantError("尚未读取到对应数据，无法设置")
        try:
            if key == "modbus_address":
                baudrate = self.coordinator.value("baud_rate")
                if baudrate is None:
                    raise HomeAssistantError("尚未读取到波特率，无法修改地址")
                await device.async_write_communication(val, int(baudrate))
                return
            if key.startswith("basic_zone_"):
                _, _, i, field = key.split("_")
                data = self.coordinator.value(f"timezone_{i}")
                if not data:
                    raise HomeAssistantError("未读取到时区数据")
                table, month, day = data["table"], data["month"], data["day"]
                if field == "month": month = val
                if field == "day": day = val
                await device.async_write_timezone(int(i), table, month, day, extended=False)
            elif key.startswith("basic_table_"):
                _, _, t, _, s, field = key.split("_")
                slots = self.coordinator.value(f"tariff_table_{t}")
                if not slots:
                    raise HomeAssistantError("未读取到时段表数据")
                slot = slots[int(s)-1]
                hour, minute = slot["hour"], slot["minute"]
                if field == "hour": hour = val
                if field == "minute": minute = val
                await device.async_write_slot(int(t), int(s), slot["rate"], hour, minute, extended=False)
            elif key.startswith("eight_zone_"):
                _, _, i, field = key.split("_")
                data = self.coordinator.value(f"eight_timezone_{i}")
                if not data:
                    raise HomeAssistantError("未读取到八费率时区数据")
                table, month, day = data["table"], data["month"], data["day"]
                if field == "month": month = val
                if field == "day": day = val
                await device.async_write_timezone(int(i), table, month, day, extended=True)
            elif key.startswith("eight_table_"):
                _, _, t, _, s, field = key.split("_")
                slots = self.coordinator.value(f"eight_schedule_{t}")
                if not slots:
                    raise HomeAssistantError("未读取到八费率时段表数据")
                slot = slots[int(s)-1]
                hour, minute = slot["hour"], slot["minute"]
                if field == "hour": hour = val
                if field == "minute": minute = val
                await device.async_write_slot(int(t), int(s), slot["rate"], hour, minute, extended=True)
        except HomeAssistantError:
            raise
        except _WRITE_ERRORS as err:
            raise HomeAssistantError(f"设置失败: {err}") from err
        await self.coordinator.async_request_refresh()

async def async_setup_entry(hass: HomeAssistant, entry: DDSD1352ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities(DDSD1352Number(entry.runtime_data.coordinator, desc) for desc in NUMBER_DESCRIPTIONS)
