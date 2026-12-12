"""Write-only clock configuration entity for the Acrel DDSD1352."""

from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime
import logging
from typing import override

from homeassistant.components.datetime import DateTimeEntity, DateTimeEntityDescription
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import COMP_CLOCK
from .coordinator import DDSD1352ConfigEntry, DDSD1352Coordinator
from .entity import DDSD1352Entity, DDSD1352EntityDescription

_LOGGER = logging.getLogger(__name__)
PARALLEL_UPDATES = 0

@dataclass(frozen=True, kw_only=True)
class DDSD1352DateTimeDescription(DateTimeEntityDescription, DDSD1352EntityDescription):
    pass

CLOCK_DESCRIPTION = DDSD1352DateTimeDescription(
    key="clock", name="设置电表时钟", component=COMP_CLOCK, icon="mdi:clock-edit", entity_registry_enabled_default=False,
)

class DDSD1352DateTime(DDSD1352Entity, DateTimeEntity):
    entity_description: DDSD1352DateTimeDescription

    def __init__(self, coordinator: DDSD1352Coordinator, description: DDSD1352DateTimeDescription) -> None:
        super().__init__(coordinator, description)
        self._configured_value: datetime | None = None

    @property
    @override
    def available(self) -> bool:
        return self.coordinator.last_update_success and self.entity_description.component not in self.coordinator.failed

    @property
    @override
    def native_value(self) -> datetime | None:
        return self._configured_value

    @override
    async def async_set_value(self, value: datetime) -> None:
        await self.coordinator.config_entry.runtime_data.device.async_write_datetime(value)
        self._configured_value = value
        self.async_write_ha_state()
        _LOGGER.info("电表时钟已设置为 %s", value)

async def async_setup_entry(hass: HomeAssistant, entry: DDSD1352ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities([DDSD1352DateTime(entry.runtime_data.coordinator, CLOCK_DESCRIPTION)])
