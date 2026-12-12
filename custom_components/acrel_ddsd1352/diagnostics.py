"""Diagnostics support for the Acrel DDSD1352 integration."""

from __future__ import annotations
from typing import Any

from homeassistant.const import CONF_DEVICE, CONF_HOST
from homeassistant.core import HomeAssistant

from .const import DOMAIN
from .coordinator import DDSD1352ConfigEntry

REDACTED = "**REDACTED**"

async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: DDSD1352ConfigEntry) -> dict[str, Any]:
    coordinator = entry.runtime_data.coordinator
    device = entry.runtime_data.device

    config = dict(entry.data)
    for key in (CONF_HOST, CONF_DEVICE):
        if key in config: config[key] = REDACTED

    snapshot = dict(coordinator.snapshot)
    if "password" in snapshot: snapshot["password"] = REDACTED

    return {
        "config": config,
        "options": dict(entry.options),
        "last_update_success": coordinator.last_update_success,
        "failed_blocks": sorted(coordinator.failed),
        "polled_blocks": list(device.poll_names()),
        "snapshot": snapshot,
        "raw_registers": {f"0x{address:04X}": value for address, value in sorted(device.raw.items())},
    }
