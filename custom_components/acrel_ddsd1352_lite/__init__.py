"""The Acrel DDSD1352 Lite (read-only) Modbus energy meter integration."""

from __future__ import annotations

from datetime import timedelta
import logging

from homeassistant.components.modbus import async_get_unit
from homeassistant.const import CONF_SCAN_INTERVAL, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv, device_registry as dr
from homeassistant.helpers.typing import ConfigType

from .const import (
    CONF_PACKED_HIGH_FIRST,
    CONF_TIMEOUT,
    CONF_UNIT_ID,
    CONF_WORD_ORDER,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_TIMEOUT,
    DOMAIN,
    MIN_SCAN_INTERVAL,
    WORD_ORDER_BIG,
)
from .coordinator import DDSD1352ConfigEntry, DDSD1352Coordinator, DDSD1352RuntimeData
from .device import DDSD1352Device
from .helpers import create_modbus_params

_LOGGER = logging.getLogger(__name__)

# 精简版只加载只读传感器平台，没有写入实体与服务。
PLATFORMS: list[Platform] = [Platform.SENSOR]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up the Lite integration (no services to register)."""
    return True


async def async_setup_entry(hass: HomeAssistant, entry: DDSD1352ConfigEntry) -> bool:
    """Set up the DDSD1352 Lite from a config entry."""
    params = create_modbus_params(entry.data)
    unit = async_get_unit(hass, entry, params, entry.data[CONF_UNIT_ID])
    unit.require_timeout(entry.options.get(CONF_TIMEOUT, DEFAULT_TIMEOUT))

    device = DDSD1352Device(
        unit,
        word_order=entry.options.get(CONF_WORD_ORDER, WORD_ORDER_BIG),
        packed_high_first=entry.options.get(CONF_PACKED_HIGH_FIRST, True),
    )

    interval_ms = max(
        MIN_SCAN_INTERVAL,
        int(entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)),
    )

    coordinator = DDSD1352Coordinator(
        hass,
        entry,
        device,
        timedelta(milliseconds=interval_ms),
    )
    await coordinator.async_config_entry_first_refresh()

    device_entry = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, str(entry.unique_id))},
    )
    entry.runtime_data = DDSD1352RuntimeData(
        coordinator=coordinator,
        device=device,
        device_id=device_entry.id,
    )

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def _async_update_listener(hass: HomeAssistant, entry: DDSD1352ConfigEntry) -> None:
    """Reload the entry when options or connection settings change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: DDSD1352ConfigEntry) -> bool:
    """Unload a DDSD1352 Lite config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
