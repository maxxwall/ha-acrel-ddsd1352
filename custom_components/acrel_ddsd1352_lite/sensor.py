"""Read-only energy sensors for the Acrel DDSD1352 Lite integration."""

from __future__ import annotations
from dataclasses import dataclass
from typing import Any, override

from homeassistant.components.sensor import (
    SensorDeviceClass, SensorEntity, SensorEntityDescription, SensorStateClass,
)
from homeassistant.const import (
    UnitOfElectricCurrent, UnitOfElectricPotential,
    UnitOfEnergy, UnitOfFrequency, UnitOfPower, UnitOfReactiveEnergy,
    UnitOfReactivePower, UnitOfApparentPower,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.typing import StateType

from .const import COMP_BASIC, COMP_CLOCK
from .coordinator import DDSD1352ConfigEntry
from .entity import DDSD1352Entity, DDSD1352EntityDescription

PARALLEL_UPDATES = 0
KWH = UnitOfEnergy.KILO_WATT_HOUR
KVARH = UnitOfReactiveEnergy.KILO_VOLT_AMPERE_REACTIVE_HOUR


@dataclass(frozen=True, kw_only=True)
class DDSD1352SensorDescription(SensorEntityDescription, DDSD1352EntityDescription):
    pass


def _numeric(
    key: str, name: str, component: str, *, unit: str | None = None,
    device_class=None, state_class=None, icon=None, precision=None,
    enabled: bool = True,
) -> DDSD1352SensorDescription:
    return DDSD1352SensorDescription(
        key=key, name=name, component=component, native_unit_of_measurement=unit,
        device_class=device_class, state_class=state_class, icon=icon,
        suggested_display_precision=precision,
        entity_registry_enabled_default=enabled,
    )


# 精简版只暴露核心电能数据：实时测量量 + 组合有功电能（总/尖/峰/平/谷）+ 电表时钟。
SENSOR_DESCRIPTIONS = (
    _numeric("voltage", "电压", COMP_BASIC, unit=UnitOfElectricPotential.VOLT,
             device_class=SensorDeviceClass.VOLTAGE, state_class=SensorStateClass.MEASUREMENT,
             icon="mdi:flash-triangle", precision=1),
    _numeric("current", "电流", COMP_BASIC, unit=UnitOfElectricCurrent.AMPERE,
             device_class=SensorDeviceClass.CURRENT, state_class=SensorStateClass.MEASUREMENT,
             icon="mdi:current-ac", precision=2),
    _numeric("active_power", "有功功率", COMP_BASIC, unit=UnitOfPower.KILO_WATT,
             device_class=SensorDeviceClass.POWER, state_class=SensorStateClass.MEASUREMENT,
             icon="mdi:flash", precision=3),
    _numeric("reactive_power", "无功功率", COMP_BASIC, unit=UnitOfReactivePower.KILO_VOLT_AMPERE_REACTIVE,
             device_class=SensorDeviceClass.REACTIVE_POWER, state_class=SensorStateClass.MEASUREMENT,
             icon="mdi:flash-outline", precision=3),
    _numeric("apparent_power", "视在功率", COMP_BASIC, unit=UnitOfApparentPower.KILO_VOLT_AMPERE,
             device_class=SensorDeviceClass.APPARENT_POWER, state_class=SensorStateClass.MEASUREMENT,
             icon="mdi:flash-outline", precision=3),
    _numeric("power_factor", "功率因数", COMP_BASIC,
             state_class=SensorStateClass.MEASUREMENT, icon="mdi:sine-wave", precision=3),
    _numeric("frequency", "频率", COMP_BASIC, unit=UnitOfFrequency.HERTZ,
             device_class=SensorDeviceClass.FREQUENCY, state_class=SensorStateClass.MEASUREMENT,
             icon="mdi:sine-wave", precision=2),
    _numeric("energy_total", "组合有功总电能", COMP_BASIC, unit=KWH,
             device_class=SensorDeviceClass.ENERGY, state_class=SensorStateClass.TOTAL_INCREASING,
             icon="mdi:flash", precision=2),
    _numeric("energy_sharp", "组合有功尖电能", COMP_BASIC, unit=KWH,
             device_class=SensorDeviceClass.ENERGY, state_class=SensorStateClass.TOTAL_INCREASING,
             icon="mdi:flash", precision=2),
    _numeric("energy_peak", "组合有功峰电能", COMP_BASIC, unit=KWH,
             device_class=SensorDeviceClass.ENERGY, state_class=SensorStateClass.TOTAL_INCREASING,
             icon="mdi:flash", precision=2),
    _numeric("energy_flat", "组合有功平电能", COMP_BASIC, unit=KWH,
             device_class=SensorDeviceClass.ENERGY, state_class=SensorStateClass.TOTAL_INCREASING,
             icon="mdi:flash", precision=2),
    _numeric("energy_valley", "组合有功谷电能", COMP_BASIC, unit=KWH,
             device_class=SensorDeviceClass.ENERGY, state_class=SensorStateClass.TOTAL_INCREASING,
             icon="mdi:flash", precision=2),
    # 电表时钟为只读诊断信息，默认禁用（需要时可在实体设置里启用）。
    _numeric("clock", "电表时钟", COMP_CLOCK, icon="mdi:clock", enabled=False),
)


class DDSD1352Sensor(DDSD1352Entity, SensorEntity):
    entity_description: DDSD1352SensorDescription

    @property
    @override
    def native_value(self) -> StateType:
        value: Any = self.coordinator.value(self.entity_description.key)
        if isinstance(value, dict) and "iso" in value:
            return str(value["iso"])
        return value


async def async_setup_entry(
    hass: HomeAssistant, entry: DDSD1352ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data.coordinator
    async_add_entities(DDSD1352Sensor(coordinator, desc) for desc in SENSOR_DESCRIPTIONS)
