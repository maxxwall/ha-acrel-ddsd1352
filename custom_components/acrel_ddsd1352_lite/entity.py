"""Base entity for the Acrel DDSD1352 Lite integration."""

from __future__ import annotations
from dataclasses import dataclass
from typing import override

from homeassistant.helpers.entity import EntityDescription
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .coordinator import DDSD1352Coordinator


@dataclass(frozen=True, kw_only=True)
class DDSD1352EntityDescription(EntityDescription):
    component: str


class DDSD1352Entity(CoordinatorEntity[DDSD1352Coordinator]):
    _attr_has_entity_name = True
    entity_description: DDSD1352EntityDescription

    def __init__(self, coordinator: DDSD1352Coordinator, description: DDSD1352EntityDescription) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{coordinator.config_entry.unique_id}_{description.key}"
        self._attr_device_info = coordinator.device_info

    @property
    @override
    def available(self) -> bool:
        return (
            super().available
            and self.entity_description.component not in self.coordinator.failed
            and self.entity_description.key in self.coordinator.snapshot
        )
