"""Writable select entities for the Acrel DDSD1352."""

from __future__ import annotations
from dataclasses import dataclass
from typing import override

from homeassistant.components.select import SelectEntity, SelectEntityDescription
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from modbus_connection import ModbusError, ModbusTimeoutError

from .const import (
    COMP_BASIC, COMP_COMMUNICATION, COMP_SCHEDULE, COMP_EIGHT_SCHEDULES, COMP_EIGHT_ZONES,
    CODE_BY_PARITY, RATE_NAMES,
)
from .coordinator import DDSD1352ConfigEntry
from .entity import DDSD1352Entity, DDSD1352EntityDescription, _snapshot_key

PARALLEL_UPDATES = 0

_WRITE_ERRORS = (ValueError, TypeError, KeyError, IndexError, ModbusError, ModbusTimeoutError)
BAUD_OPTIONS = ["1200", "2400", "4800", "9600"]
PARITY_OPTIONS = ["N", "O", "E"]
TABLE_OPTIONS = ["第一套", "第二套"]
EIGHT_TABLE_OPTIONS = [f"第{i}套" for i in range(1, 9)]
BASIC_RATE_OPTIONS = ["无费率", "尖", "峰", "平", "谷"]
EIGHT_RATE_OPTIONS = [RATE_NAMES[i] for i in range(9)]

@dataclass(frozen=True, kw_only=True)
class DDSD1352SelectDescription(SelectEntityDescription, DDSD1352EntityDescription):
    pass

def _get_select_descriptions():
    descs = [
        DDSD1352SelectDescription(key="baud_rate", name="波特率", component=COMP_BASIC, icon="mdi:speedometer", options=BAUD_OPTIONS, entity_registry_enabled_default=False),
        DDSD1352SelectDescription(key="parity", name="校验方式", component=COMP_COMMUNICATION, icon="mdi:shield-check", options=PARITY_OPTIONS, entity_registry_enabled_default=False)
    ]
    for i in range(1, 5):
        descs.append(DDSD1352SelectDescription(key=f"basic_zone_{i}_table", name=f"时区{i}-时段表", component=COMP_SCHEDULE, icon="mdi:table", options=TABLE_OPTIONS, entity_registry_enabled_default=False))
    for t in range(1, 3):
        for s in range(1, 15):
            descs.append(DDSD1352SelectDescription(key=f"basic_table_{t}_slot_{s}_rate", name=f"时段表{t}-时段{s}-费率", component=COMP_SCHEDULE, icon="mdi:cash", options=BASIC_RATE_OPTIONS, entity_registry_enabled_default=False))
    for i in range(1, 15):
        descs.append(DDSD1352SelectDescription(key=f"eight_zone_{i}_table", name=f"八费率-时区{i}时段表", component=COMP_EIGHT_ZONES, icon="mdi:table", options=EIGHT_TABLE_OPTIONS, entity_registry_enabled_default=False))
    for t in range(1, 9):
        for s in range(1, 15):
            descs.append(DDSD1352SelectDescription(key=f"eight_table_{t}_slot_{s}_rate", name=f"八费率-表{t}时段{s}费率", component=COMP_EIGHT_SCHEDULES, icon="mdi:cash", options=EIGHT_RATE_OPTIONS, entity_registry_enabled_default=False))
    return tuple(descs)

SELECT_DESCRIPTIONS = _get_select_descriptions()

class DDSD1352Select(DDSD1352Entity, SelectEntity):
    entity_description: DDSD1352SelectDescription

    @property
    @override
    def current_option(self) -> str | None:
        key = self.entity_description.key
        if key in ("baud_rate", "parity"):
            value = self.coordinator.value(key)
            return str(value) if value is not None else None
        if key.startswith("basic_zone_"):
            zone = int(key.split("_")[2])
            data = self.coordinator.value(f"timezone_{zone}")
            if not data: return None
            # table=0 表示未设置，避免 -1 负索引误显示成“第二套”
            return TABLE_OPTIONS[data["table"] - 1 if data["table"] >= 1 else 0]
        if key.startswith("basic_table_"):
            _, _, t, _, s, _ = key.split("_")
            slots = self.coordinator.value(f"tariff_table_{t}")
            return BASIC_RATE_OPTIONS[slots[int(s)-1]["rate"]] if slots else None
        if key.startswith("eight_zone_"):
            zone = int(key.split("_")[2])
            data = self.coordinator.value(f"eight_timezone_{zone}")
            if not data: return None
            return EIGHT_TABLE_OPTIONS[data["table"] - 1 if data["table"] >= 1 else 0]
        if key.startswith("eight_table_"):
            _, _, t, _, s, _ = key.split("_")
            slots = self.coordinator.value(f"eight_schedule_{t}")
            return EIGHT_RATE_OPTIONS[slots[int(s)-1]["rate"]] if slots else None
        return None

    @override
    async def async_select_option(self, option: str) -> None:
        key = self.entity_description.key
        device = self.coordinator.config_entry.runtime_data.device
        source_key = _snapshot_key(key)
        if source_key not in self.coordinator.snapshot:
            raise HomeAssistantError("尚未读取到对应数据，无法设置")
        try:
            if key == "baud_rate":
                unit_id = self.coordinator.value("modbus_address")
                if unit_id is None:
                    raise HomeAssistantError("尚未读取到地址，无法修改波特率")
                await device.async_write_communication(int(unit_id), int(option))
            elif key == "parity":
                await device.async_write_raw(0x0048, CODE_BY_PARITY[option])
            elif key.startswith("basic_zone_"):
                zone = int(key.split("_")[2])
                data = self.coordinator.value(f"timezone_{zone}")
                if not data:
                    raise HomeAssistantError("未读取到时区数据")
                table = TABLE_OPTIONS.index(option) + 1
                await device.async_write_timezone(zone, table, data["month"], data["day"], extended=False)
            elif key.startswith("basic_table_"):
                _, _, t, _, s, _ = key.split("_")
                slots = self.coordinator.value(f"tariff_table_{t}")
                if not slots:
                    raise HomeAssistantError("未读取到时段表数据")
                slot = slots[int(s)-1]
                rate = BASIC_RATE_OPTIONS.index(option)
                await device.async_write_slot(int(t), int(s), rate, slot["hour"], slot["minute"], extended=False)
            elif key.startswith("eight_zone_"):
                zone = int(key.split("_")[2])
                data = self.coordinator.value(f"eight_timezone_{zone}")
                if not data:
                    raise HomeAssistantError("未读取到八费率时区数据")
                table = EIGHT_TABLE_OPTIONS.index(option) + 1
                await device.async_write_timezone(zone, table, data["month"], data["day"], extended=True)
            elif key.startswith("eight_table_"):
                _, _, t, _, s, _ = key.split("_")
                slots = self.coordinator.value(f"eight_schedule_{t}")
                if not slots:
                    raise HomeAssistantError("未读取到八费率时段表数据")
                slot = slots[int(s)-1]
                rate = EIGHT_RATE_OPTIONS.index(option)
                await device.async_write_slot(int(t), int(s), rate, slot["hour"], slot["minute"], extended=True)
        except HomeAssistantError:
            raise
        except _WRITE_ERRORS as err:
            raise HomeAssistantError(f"设置失败: {err}") from err
        await self.coordinator.async_request_refresh()

async def async_setup_entry(hass: HomeAssistant, entry: DDSD1352ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities(DDSD1352Select(entry.runtime_data.coordinator, desc) for desc in SELECT_DESCRIPTIONS)
