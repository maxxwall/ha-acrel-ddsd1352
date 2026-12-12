"""Sensors for the Acrel DDSD1352 energy meter."""

from __future__ import annotations
from dataclasses import dataclass
from typing import Any, override

from homeassistant.components.sensor import (
    SensorDeviceClass, SensorEntity, SensorEntityDescription, SensorStateClass,
)
from homeassistant.const import (
    EntityCategory, UnitOfElectricCurrent, UnitOfElectricPotential,
    UnitOfEnergy, UnitOfFrequency, UnitOfPower, UnitOfReactiveEnergy,
    UnitOfReactivePower, UnitOfApparentPower,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.typing import StateType

from .const import (
    COMP_BASIC, COMP_CLOCK, COMP_COMMUNICATION, COMP_DIRECTION,
    COMP_EIGHT_ENERGY, COMP_EIGHT_SCHEDULES, COMP_EIGHT_ZONES,
    COMP_HISTORY, COMP_SCHEDULE,
)
from .coordinator import DDSD1352ConfigEntry
from .device import _DIRECTION_KEYS, _EIGHT_ENERGY_KEYS, _HISTORY_KEYS
from .entity import DDSD1352Entity, DDSD1352EntityDescription

PARALLEL_UPDATES = 0
KWH = UnitOfEnergy.KILO_WATT_HOUR
KVARH = UnitOfReactiveEnergy.KILO_VOLT_AMPERE_REACTIVE_HOUR

@dataclass(frozen=True, kw_only=True)
class DDSD1352SensorDescription(SensorEntityDescription, DDSD1352EntityDescription):
    pass

def _numeric(key: str, name: str, component: str, *, unit: str | None = None, device_class=None, state_class=None, icon=None, precision=None, enabled=True, diagnostic=False):
    return DDSD1352SensorDescription(
        key=key, name=name, component=component, native_unit_of_measurement=unit,
        device_class=device_class, state_class=state_class, icon=icon,
        suggested_display_precision=precision,
        entity_category=EntityCategory.DIAGNOSTIC if diagnostic else None,
        entity_registry_enabled_default=enabled,
    )

def _text(key: str, name: str, component: str, *, icon="mdi:calendar-clock", enabled=False):
    return DDSD1352SensorDescription(
        key=key, name=name, component=component, icon=icon,
        entity_category=EntityCategory.DIAGNOSTIC, entity_registry_enabled_default=enabled,
    )

_BASIC_SENSORS = (
    _numeric("clock", "电表时钟", COMP_CLOCK, icon="mdi:clock", enabled=True),
    _numeric("energy_total", "组合有功总电能", COMP_BASIC, unit=KWH, device_class=SensorDeviceClass.ENERGY, state_class=SensorStateClass.TOTAL_INCREASING, icon="mdi:flash", precision=2),
    _numeric("energy_sharp", "组合有功尖电能", COMP_BASIC, unit=KWH, device_class=SensorDeviceClass.ENERGY, state_class=SensorStateClass.TOTAL_INCREASING, icon="mdi:flash", precision=2),
    _numeric("energy_peak", "组合有功峰电能", COMP_BASIC, unit=KWH, device_class=SensorDeviceClass.ENERGY, state_class=SensorStateClass.TOTAL_INCREASING, icon="mdi:flash", precision=2),
    _numeric("energy_flat", "组合有功平电能", COMP_BASIC, unit=KWH, device_class=SensorDeviceClass.ENERGY, state_class=SensorStateClass.TOTAL_INCREASING, icon="mdi:flash", precision=2),
    _numeric("energy_valley", "组合有功谷电能", COMP_BASIC, unit=KWH, device_class=SensorDeviceClass.ENERGY, state_class=SensorStateClass.TOTAL_INCREASING, icon="mdi:flash", precision=2),
    _numeric("voltage", "电压", COMP_BASIC, unit=UnitOfElectricPotential.VOLT, device_class=SensorDeviceClass.VOLTAGE, state_class=SensorStateClass.MEASUREMENT, icon="mdi:flash-triangle", precision=1),
    _numeric("current", "电流", COMP_BASIC, unit=UnitOfElectricCurrent.AMPERE, device_class=SensorDeviceClass.CURRENT, state_class=SensorStateClass.MEASUREMENT, icon="mdi:current-ac", precision=2),
    _numeric("active_power", "有功功率", COMP_BASIC, unit=UnitOfPower.KILO_WATT, device_class=SensorDeviceClass.POWER, state_class=SensorStateClass.MEASUREMENT, icon="mdi:flash", precision=3),
    _numeric("reactive_power", "无功功率", COMP_BASIC, unit=UnitOfReactivePower.KILO_VOLT_AMPERE_REACTIVE, device_class=SensorDeviceClass.REACTIVE_POWER, state_class=SensorStateClass.MEASUREMENT, icon="mdi:flash-outline", precision=3),
    _numeric("apparent_power", "视在功率", COMP_BASIC, unit=UnitOfApparentPower.KILO_VOLT_AMPERE, device_class=SensorDeviceClass.APPARENT_POWER, state_class=SensorStateClass.MEASUREMENT, icon="mdi:flash-outline", precision=3),
    _numeric("power_factor", "功率因数", COMP_BASIC, state_class=SensorStateClass.MEASUREMENT, icon="mdi:sine-wave", precision=3),
    _numeric("frequency", "频率", COMP_BASIC, unit=UnitOfFrequency.HERTZ, device_class=SensorDeviceClass.FREQUENCY, state_class=SensorStateClass.MEASUREMENT, icon="mdi:sine-wave", precision=2),
    _numeric("password", "编程密码", COMP_BASIC, icon="mdi:lock", enabled=False, diagnostic=True),
    _numeric("modbus_address", "MODBUS 地址", COMP_BASIC, icon="mdi:identifier", enabled=False, diagnostic=True),
    _numeric("baud_rate", "波特率", COMP_BASIC, icon="mdi:speedometer", enabled=False, diagnostic=True),
    _numeric("baud_code", "波特率代码", COMP_BASIC, icon="mdi:speedometer", enabled=False, diagnostic=True),
    _text("parity", "校验方式", COMP_COMMUNICATION, icon="mdi:shield-check", enabled=False),
    _numeric("parity_code", "校验方式代码", COMP_COMMUNICATION, icon="mdi:shield-check", enabled=False, diagnostic=True),
)

_RATE_LABELS = {"total": "总", "sharp": "尖", "peak": "峰", "flat": "平", "valley": "谷"}

_HISTORY_SENSORS = tuple(
    _numeric(key, f"上{month}月组合有功-{_RATE_LABELS[rate]}电能", COMP_HISTORY, unit=KWH, device_class=SensorDeviceClass.ENERGY, state_class=SensorStateClass.TOTAL_INCREASING, icon="mdi:history", precision=2, enabled=False)
    for month in (1, 2, 3) for key in _HISTORY_KEYS if key.startswith(f"prev{month}_energy_") for rate in (key.rsplit("_", 1)[1],)
)

_DIRECTION_SENSORS = tuple(
    _numeric(key, f"{'正向' if key.startswith('forward') else '反向'}有功-{_RATE_LABELS[rate]}电能", COMP_DIRECTION, unit=KWH, device_class=SensorDeviceClass.ENERGY, state_class=SensorStateClass.TOTAL_INCREASING, icon="mdi:flash", precision=2, enabled=False)
    for key in _DIRECTION_KEYS for rate in (key.rsplit("_", 1)[1],)
)

_SCHEDULE_SENSORS = tuple([
    *(_text(f"timezone_{i}", f"时区{i}配置", COMP_SCHEDULE) for i in range(1, 5)),
    *(_text(f"tariff_table_{i}", f"第一套/第二套时段表{i}", COMP_SCHEDULE) for i in range(1, 3)),
])

_EIGHT_ZONE_SENSORS = tuple(_text(f"eight_timezone_{i}", f"八费率-时区{i}配置", COMP_EIGHT_ZONES) for i in range(1, 15))
_EIGHT_SCHEDULE_SENSORS = tuple(_text(f"eight_schedule_{i}", f"八费率-第{i}套时段表", COMP_EIGHT_SCHEDULES) for i in range(1, 9))

_EIGHT_ENERGY_NAMES = (
    ("e8_total_energy", "八费率-当前组合有功总电能", KWH),
    ("e8_forward_energy", "八费率-当前组合正向有功电能", KWH),
    ("e8_reverse_energy", "八费率-当前组合反向有功电能", KWH),
    ("e8_total_reactive_energy", "八费率-当前组合总无功电能", KVARH),
    ("e8_forward_reactive_energy", "八费率-当前组合正向无功电能", KVARH),
    ("e8_reverse_reactive_energy", "八费率-当前组合反向无功电能", KVARH),
    ("e8_total_apparent_energy", "八费率-当前组合视在总电能", "kVAh"),
)

def _eight_energy_sensor(key: str, name: str, unit: str) -> DDSD1352SensorDescription:
    return _numeric(key, name, COMP_EIGHT_ENERGY, unit=unit, device_class=SensorDeviceClass.ENERGY if unit == KWH else None, state_class=SensorStateClass.TOTAL_INCREASING, icon="mdi:flash", precision=2, enabled=False)

_EIGHT_ENERGY_SENSORS = tuple(
    _eight_energy_sensor(key, name, unit) for key, name, unit in _EIGHT_ENERGY_NAMES
) + tuple(
    _numeric(key, f"八费率-{scope}-{_RATE_LABELS.get(rate, f'费率{rate}')}电能", COMP_EIGHT_ENERGY, unit=KWH if "reactive" not in key else KVARH, device_class=SensorDeviceClass.ENERGY if "reactive" not in key else None, state_class=SensorStateClass.TOTAL_INCREASING, icon="mdi:flash", precision=2, enabled=False)
    for key in _EIGHT_ENERGY_KEYS[7:]
    for scope in (
        "当前总有功" if "total_active" in key else
        "当前正向有功" if "forward_active" in key else
        "当前反向有功" if "reverse_active" in key else
        "当前正向无功" if "forward_reactive" in key else
        "当前反向无功",
    ) for rate in (int(key.rsplit("_", 1)[1]),)
)

SENSOR_DESCRIPTIONS = (
    _BASIC_SENSORS + _HISTORY_SENSORS + _DIRECTION_SENSORS + _SCHEDULE_SENSORS
    + _EIGHT_ZONE_SENSORS + _EIGHT_SCHEDULE_SENSORS + _EIGHT_ENERGY_SENSORS
)

class DDSD1352Sensor(DDSD1352Entity, SensorEntity):
    entity_description: DDSD1352SensorDescription

    @property
    @override
    def native_value(self) -> StateType:
        value: Any = self.coordinator.value(self.entity_description.key)
        if isinstance(value, (dict, list)):
            return _summary(value)
        return value

    @property
    @override
    def extra_state_attributes(self) -> dict[str, Any] | None:
        value = self.coordinator.value(self.entity_description.key)
        # 明细放属性里，state 只保留简短摘要，避免超过 HA 的 255 字符上限。
        if isinstance(value, dict): return value
        if isinstance(value, list): return {"slots": value}
        return None

def _summary(value: dict[str, Any] | list[Any]) -> str:
    if isinstance(value, list):
        return f"{len(value)} 段时段"
    if "iso" in value: return str(value["iso"])
    if "table" in value: return f"时段表{value['table']} / {value.get('month', value.get('day'))}月{value.get('day')}日"
    if "rate_name" in value: return f"{value['hour']:02d}:{value['minute']:02d} {value['rate_name']}"
    return ", ".join(f"{k}={v}" for k, v in value.items())

async def async_setup_entry(hass: HomeAssistant, entry: DDSD1352ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    coordinator = entry.runtime_data.coordinator
    async_add_entities(DDSD1352Sensor(coordinator, desc) for desc in SENSOR_DESCRIPTIONS)
