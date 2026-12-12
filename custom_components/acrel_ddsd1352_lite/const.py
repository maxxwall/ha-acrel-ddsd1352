"""Constants for the Acrel DDSD1352 Lite (read-only) integration."""

from __future__ import annotations

DOMAIN = "acrel_ddsd1352_lite"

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

LINK_SERIAL = "serial"
LINK_TCP = "tcp"
LINK_SERIAL_TCP = "serial_tcp"

WORD_ORDER_BIG = "big"
WORD_ORDER_LITTLE = "little"

DEFAULT_NAME = "安科瑞 DDSD1352 电能表 (精简版)"
DEFAULT_PORT = 502
DEFAULT_UNIT_ID = 1
DEFAULT_BAUDRATE = 9600
DEFAULT_PARITY = "N"
DEFAULT_STOPBITS = 1

# 轮询周期单位为毫秒
DEFAULT_SCAN_INTERVAL = 1000
MIN_SCAN_INTERVAL = 100
MAX_SCAN_INTERVAL = 3_600_000
SCAN_INTERVAL_STEP = 100
DEFAULT_TIMEOUT = 5.0

BAUD_BY_CODE = {0: 9600, 1: 4800, 2: 2400, 3: 1200}
CODE_BY_BAUD = {value: key for key, value in BAUD_BY_CODE.items()}

PARITY_BY_CODE = {0: "N", 1: "O", 2: "E"}
CODE_BY_PARITY = {value: key for key, value in PARITY_BY_CODE.items()}

# 精简版只读取这两个寄存器块：基础电能数据与电表时钟（均为只读）。
COMP_BASIC = "basic"
COMP_CLOCK = "clock"
