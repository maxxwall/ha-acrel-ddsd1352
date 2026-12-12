"""Services that write the R/W registers of the DDSD1352."""

from __future__ import annotations
import asyncio
from datetime import datetime
from functools import partial
import logging
from typing import Any

from modbus_connection import ModbusError, ModbusTimeoutError

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_registry import RegistryEntryDisabler
from homeassistant.util import dt as dt_util

from .const import (
    ATTR_ADDRESS, ATTR_BAUDRATE, ATTR_DATETIME, ATTR_DAY, ATTR_EXTENDED,
    ATTR_HOUR, ATTR_MINUTE, ATTR_MONTH, ATTR_PARITY, ATTR_RATE, ATTR_SLOT,
    ATTR_TABLE, ATTR_UNIT_ID, ATTR_VALUE, ATTR_ZONE, DOMAIN,
    SERVICE_DISABLE_DEFAULT_ENTITIES, SERVICE_ENABLE_DEFAULT_ENTITIES,
    SERVICE_REQUEST_REFRESH, SERVICE_SET_COMMUNICATION, SERVICE_SET_DATETIME,
    SERVICE_SET_TARIFF_SLOT, SERVICE_SET_TIMEZONE, SERVICE_WRITE_REGISTER,
    WRITABLE_REGISTERS,
)
from .coordinator import DDSD1352ConfigEntry

_LOGGER = logging.getLogger(__name__)

_WRITE_ERRORS = (ValueError, TypeError, KeyError, ModbusError, ModbusTimeoutError)


def _as_set(value: Any) -> set[str]:
    """Normalize a target field that may arrive as a string or a list."""
    if value is None:
        return set()
    if isinstance(value, str):
        return {value}
    return set(value)


def _parse_address(raw: Any) -> int:
    """Accept 0x-prefixed hex or plain decimal, without base=0's leading-zero pitfall."""
    if isinstance(raw, int):
        return raw
    text = str(raw).strip().lower()
    if text.startswith("0x"):
        return int(text[2:], 16)
    return int(text, 10)


def _entries_for_call(hass: HomeAssistant, call: ServiceCall) -> list[DDSD1352ConfigEntry]:
    device_ids = _as_set(call.data.get("device_id"))
    entity_ids = _as_set(call.data.get("entity_id"))
    found: list[DDSD1352ConfigEntry] = []

    entity_registry = er.async_get(hass)
    for entity_id in entity_ids:
        entry = entity_registry.async_get(entity_id)
        if entry is not None and entry.config_entry_id and entry.device_id:
            device_ids.add(entry.device_id)

    for config_entry in hass.config_entries.async_entries(DOMAIN):
        if config_entry.state != ConfigEntryState.LOADED: continue
        if config_entry.runtime_data.device_id in device_ids or not (device_ids or entity_ids):
            found.append(config_entry)
    return found

def _entry_for_call(hass: HomeAssistant, call: ServiceCall) -> DDSD1352ConfigEntry:
    entries = _entries_for_call(hass, call)
    if len(entries) != 1: raise ServiceValidationError("请精确选择一个 DDSD1352 电能表设备")
    return entries[0]

async def _after_write(entry: DDSD1352ConfigEntry) -> None:
    entry.async_create_background_task(
        entry.runtime_data.coordinator.hass,
        asyncio.shield(entry.runtime_data.coordinator.async_request_refresh()),
        f"{DOMAIN}_after_write",
    )

def _default_disabled_keys() -> set[str]:
    keys: set[str] = set()
    try:
        from .datetime import CLOCK_DESCRIPTION
        if CLOCK_DESCRIPTION.entity_registry_enabled_default is False: keys.add(CLOCK_DESCRIPTION.key)
    except ImportError: pass
    try:
        from .number import NUMBER_DESCRIPTIONS
        keys.update(d.key for d in NUMBER_DESCRIPTIONS if d.entity_registry_enabled_default is False)
    except ImportError: pass
    try:
        from .select import SELECT_DESCRIPTIONS
        keys.update(d.key for d in SELECT_DESCRIPTIONS if d.entity_registry_enabled_default is False)
    except ImportError: pass
    try:
        from .sensor import SENSOR_DESCRIPTIONS
        keys.update(d.key for d in SENSOR_DESCRIPTIONS if d.entity_registry_enabled_default is False)
    except ImportError: pass
    return keys

def _unique_id_suffixes(keys: set[str]) -> tuple[str, ...]:
    return tuple(f"_{key}" for key in keys)

async def _async_enable_default_disabled(hass: HomeAssistant, call: ServiceCall) -> None:
    entries = _entries_for_call(hass, call)
    if not entries: raise ServiceValidationError("没有可操作的 DDSD1352 电能表")
    registry = er.async_get(hass)
    enabled_count = 0
    for entry in entries:
        for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
            if entity.disabled_by != RegistryEntryDisabler.INTEGRATION: continue
            registry.async_update_entity(entity.entity_id, disabled_by=None)
            enabled_count += 1
    _LOGGER.info("%s: 已启用 %d 个默认禁用的实体", DOMAIN, enabled_count)

async def _async_disable_default_disabled(hass: HomeAssistant, call: ServiceCall) -> None:
    entries = _entries_for_call(hass, call)
    if not entries: raise ServiceValidationError("没有可操作的 DDSD1352 电能表")
    suffixes = _unique_id_suffixes(_default_disabled_keys())
    if not suffixes: return
    registry = er.async_get(hass)
    disabled_count = 0
    for entry in entries:
        for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
            if not entity.unique_id.endswith(suffixes) or entity.disabled_by == RegistryEntryDisabler.INTEGRATION: continue
            registry.async_update_entity(entity.entity_id, disabled_by=RegistryEntryDisabler.INTEGRATION)
            disabled_count += 1
    _LOGGER.info("%s: 已恢复 %d 个实体为默认禁用状态", DOMAIN, disabled_count)

async def _async_write_register(hass: HomeAssistant, call: ServiceCall) -> None:
    entry = _entry_for_call(hass, call)
    raw_address = call.data[ATTR_ADDRESS]
    try:
        address = _parse_address(raw_address)
    except (ValueError, TypeError) as err:
        raise ServiceValidationError(f"无效的寄存器地址: {raw_address}") from err
    if address not in WRITABLE_REGISTERS:
        raise ServiceValidationError(f"寄存器 0x{address:04X} 不可写")
    try:
        await entry.runtime_data.device.async_write_raw(address, int(call.data[ATTR_VALUE]))
    except _WRITE_ERRORS as err:
        raise ServiceValidationError(str(err)) from err
    await _after_write(entry)

async def _async_set_datetime(hass: HomeAssistant, call: ServiceCall) -> None:
    entry = _entry_for_call(hass, call)
    raw = call.data[ATTR_DATETIME]
    value = raw if isinstance(raw, datetime) else dt_util.parse_datetime(str(raw))
    if value is None: raise ServiceValidationError("时间格式无效")
    try:
        await entry.runtime_data.device.async_write_datetime(value)
    except _WRITE_ERRORS as err:
        raise ServiceValidationError(str(err)) from err
    await _after_write(entry)

async def _async_set_communication(hass: HomeAssistant, call: ServiceCall) -> None:
    entry = _entry_for_call(hass, call)
    try:
        await entry.runtime_data.device.async_write_communication(
            int(call.data[ATTR_UNIT_ID]), int(call.data[ATTR_BAUDRATE]), call.data.get(ATTR_PARITY)
        )
    except _WRITE_ERRORS as err:
        raise ServiceValidationError(str(err)) from err
    _LOGGER.warning("%s: 通信参数已写入；请修改连接设置并重新加载", entry.title)
    await _after_write(entry)

async def _async_set_timezone(hass: HomeAssistant, call: ServiceCall) -> None:
    entry = _entry_for_call(hass, call)
    try:
        await entry.runtime_data.device.async_write_timezone(
            int(call.data[ATTR_ZONE]), int(call.data[ATTR_TABLE]),
            int(call.data[ATTR_MONTH]), int(call.data[ATTR_DAY]),
            extended=bool(call.data.get(ATTR_EXTENDED, False)),
        )
    except _WRITE_ERRORS as err:
        raise ServiceValidationError(str(err)) from err
    await _after_write(entry)

async def _async_set_tariff_slot(hass: HomeAssistant, call: ServiceCall) -> None:
    entry = _entry_for_call(hass, call)
    try:
        await entry.runtime_data.device.async_write_slot(
            int(call.data[ATTR_TABLE]), int(call.data[ATTR_SLOT]),
            int(call.data[ATTR_RATE]), int(call.data[ATTR_HOUR]),
            int(call.data[ATTR_MINUTE]), extended=bool(call.data.get(ATTR_EXTENDED, False)),
        )
    except _WRITE_ERRORS as err:
        raise ServiceValidationError(str(err)) from err
    await _after_write(entry)

async def _async_request_refresh(hass: HomeAssistant, call: ServiceCall) -> None:
    for entry in _entries_for_call(hass, call):
        await entry.runtime_data.coordinator.async_request_refresh()

def async_setup_services(hass: HomeAssistant) -> None:
    if hass.services.has_service(DOMAIN, SERVICE_WRITE_REGISTER): return
    # HA 调用服务时只传 ServiceCall 一个参数，处理函数签名须为 (call)。
    # 用 partial 预绑定 hass，保留内部 (hass, call) 的写法。
    hass.services.async_register(DOMAIN, SERVICE_WRITE_REGISTER, partial(_async_write_register, hass))
    hass.services.async_register(DOMAIN, SERVICE_SET_DATETIME, partial(_async_set_datetime, hass))
    hass.services.async_register(DOMAIN, SERVICE_SET_COMMUNICATION, partial(_async_set_communication, hass))
    hass.services.async_register(DOMAIN, SERVICE_SET_TIMEZONE, partial(_async_set_timezone, hass))
    hass.services.async_register(DOMAIN, SERVICE_SET_TARIFF_SLOT, partial(_async_set_tariff_slot, hass))
    hass.services.async_register(DOMAIN, SERVICE_REQUEST_REFRESH, partial(_async_request_refresh, hass))
    hass.services.async_register(DOMAIN, SERVICE_ENABLE_DEFAULT_ENTITIES, partial(_async_enable_default_disabled, hass))
    hass.services.async_register(DOMAIN, SERVICE_DISABLE_DEFAULT_ENTITIES, partial(_async_disable_default_disabled, hass))
