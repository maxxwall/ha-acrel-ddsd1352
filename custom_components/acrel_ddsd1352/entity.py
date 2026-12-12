"""Base entity for the Acrel DDSD1352 integration."""

from __future__ import annotations
from dataclasses import dataclass
from typing import override

from homeassistant.helpers.entity import EntityDescription
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .coordinator import DDSD1352Coordinator

@dataclass(frozen=True, kw_only=True)
class DDSD1352EntityDescription(EntityDescription):
    component: str


def _snapshot_key(key: str) -> str:
    """Map a derived configuration key to the aggregate key used in the snapshot."""
    parts = key.split("_")
    if len(parts) >= 3 and parts[0] in ("basic", "eight") and parts[1] == "zone":
        prefix = "eight_timezone" if parts[0] == "eight" else "timezone"
        return f"{prefix}_{parts[2]}"
    if len(parts) >= 4 and parts[0] in ("basic", "eight") and parts[1] == "table":
        prefix = "eight_schedule" if parts[0] == "eight" else "tariff_table"
        return f"{prefix}_{parts[2]}"
    return key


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
            and _snapshot_key(self.entity_description.key) in self.coordinator.snapshot
        )
