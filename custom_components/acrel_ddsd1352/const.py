"""Constants for the Acrel DDSD1352 integration."""

from __future__ import annotations

DOMAIN = "acrel_ddsd1352"

MANUFACTURER = "Acrel"
MODEL = "DDSD1352"

CONF_UNIT_ID = "unit_id"
CONF_LINK_TYPE = "link_type"
CONF_BAUDRATE = "baudrate"
CONF_PARITY = "parity"
CONF_STOPBITS = "stopbits"
CONF_TIMEOUT = "timeout"
CONF_WORD_ORDER = "word_order"
CONF_PACKED_HIGH_FIRST = "packed_high_first"
CONF_ENABLE_HISTORY = "enable_history"
CONF_ENABLE_TARIFF = "enable_tariff"
CONF_ENABLE_EIGHT_TARIFF = "enable_eight_tariff"
CONF_HAS_TARIFF = "has_tariff"
CONF_HAS_EIGHT_TARIFF = "has_eight_tariff"

LINK_SERIAL = "serial"
LINK_TCP = "tcp"
LINK_SERIAL_TCP = "serial_tcp"

WORD_ORDER_BIG = "big"
WORD_ORDER_LITTLE = "little"

DEFAULT_NAME = "安科瑞 DDSD1352 电能表"
DEFAULT_PORT = 502
DEFAULT_UNIT_ID = 1
DEFAULT_BAUDRATE = 9600
DEFAULT_PARITY = "N"
DEFAULT_STOPBITS = 1

# 轮询周期单位改为毫秒
DEFAULT_SCAN_INTERVAL = 1000
MIN_SCAN_INTERVAL = 100
MAX_SCAN_INTERVAL = 3_600_000
SCAN_INTERVAL_STEP = 100
DEFAULT_TIMEOUT = 5.0

BAUD_BY_CODE = {0: 9600, 1: 4800, 2: 2400, 3: 1200}
CODE_BY_BAUD = {value: key for key, value in BAUD_BY_CODE.items()}

PARITY_BY_CODE = {0: "N", 1: "O", 2: "E"}
CODE_BY_PARITY = {value: key for key, value in PARITY_BY_CODE.items()}

PARITY_LABELS = {"N": "无校验 (None)", "O": "奇校验 (Odd)", "E": "偶校验 (Even)"}

RATE_NAMES = {
    0: "无费率",
    1: "尖",
    2: "峰",
    3: "平",
    4: "谷",
    5: "费率5",
    6: "费率6",
    7: "费率7",
    8: "费率8",
}

COMP_BASIC = "basic"
COMP_CLOCK = "clock"
COMP_COMMUNICATION = "communication"
COMP_HISTORY = "history"
COMP_DIRECTION = "direction"
COMP_SCHEDULE = "schedule"
COMP_EIGHT_ZONES = "eight_zones"
COMP_EIGHT_SCHEDULES = "eight_schedules"
COMP_EIGHT_ENERGY = "eight_energy"

ALL_COMPONENTS = (
    COMP_BASIC, COMP_CLOCK, COMP_COMMUNICATION, COMP_HISTORY, COMP_DIRECTION,
    COMP_SCHEDULE, COMP_EIGHT_ZONES, COMP_EIGHT_SCHEDULES, COMP_EIGHT_ENERGY,
)

WRITABLE_REGISTERS = frozenset(
    {0x0012, 0x0013, 0x0014, 0x0015, 0x0048}
    | set(range(0x007C, 0x0082))
    | set(range(0x0082, 0x0097))
    | set(range(0x0097, 0x00AC))
    | set(range(0xE000, 0xE015))
    | set(range(0xE02A, 0xE0D2))
)

SERVICE_WRITE_REGISTER = "write_register"
SERVICE_SET_DATETIME = "set_datetime"
SERVICE_SET_COMMUNICATION = "set_communication"
SERVICE_SET_TIMEZONE = "set_timezone"
SERVICE_SET_TARIFF_SLOT = "set_tariff_slot"
SERVICE_REQUEST_REFRESH = "request_refresh"

SERVICE_ENABLE_DEFAULT_ENTITIES = "enable_default_disabled_entities"
SERVICE_DISABLE_DEFAULT_ENTITIES = "disable_default_disabled_entities"

ATTR_ADDRESS = "address"
ATTR_VALUE = "value"
ATTR_DATETIME = "datetime"
ATTR_UNIT_ID = "unit_id"
ATTR_BAUDRATE = "baudrate"
ATTR_PARITY = "parity"
ATTR_ZONE = "zone"
ATTR_TABLE = "table"
ATTR_MONTH = "month"
ATTR_DAY = "day"
ATTR_SLOT = "slot"
ATTR_RATE = "rate"
ATTR_HOUR = "hour"
ATTR_MINUTE = "minute"
ATTR_EXTENDED = "extended"
