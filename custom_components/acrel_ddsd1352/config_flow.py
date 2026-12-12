"""Config flow for the Acrel DDSD1352 integration."""

from __future__ import annotations

from collections.abc import Mapping
import asyncio
import errno
import logging
import os
from typing import Any, override

import probatio
from modbus_connection import ModbusError

from homeassistant.components.modbus import async_get_temporary_unit
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_DEVICE, CONF_HOST, CONF_PORT, CONF_SCAN_INTERVAL
from homeassistant.core import callback, HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.selector import (
    BooleanSelector, NumberSelector, NumberSelectorConfig, NumberSelectorMode,
    SelectOptionDict, SelectSelector, SelectSelectorConfig, SerialPortSelector, TextSelector,
)

from .const import (
    CONF_BAUDRATE, CONF_ENABLE_EIGHT_TARIFF, CONF_ENABLE_HISTORY, CONF_ENABLE_TARIFF,
    CONF_HAS_EIGHT_TARIFF, CONF_HAS_TARIFF, CONF_LINK_TYPE, CONF_PACKED_HIGH_FIRST,
    CONF_PARITY, CONF_STOPBITS, CONF_TIMEOUT, CONF_UNIT_ID, CONF_WORD_ORDER,
    DEFAULT_BAUDRATE, DEFAULT_PARITY, DEFAULT_PORT, DEFAULT_SCAN_INTERVAL,
    DEFAULT_STOPBITS, DEFAULT_TIMEOUT, DEFAULT_UNIT_ID, DOMAIN,
    LINK_SERIAL, LINK_SERIAL_TCP, LINK_TCP, MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL, SCAN_INTERVAL_STEP, WORD_ORDER_BIG, WORD_ORDER_LITTLE,
)
from .helpers import create_modbus_params, endpoint_id

_LOGGER = logging.getLogger(__name__)

BAUD_OPTIONS = [SelectOptionDict(value=str(value), label=str(value)) for value in (9600, 4800, 2400, 1200)]
PARITY_OPTIONS = [
    SelectOptionDict(value="N", label="None (无校验)"),
    SelectOptionDict(value="E", label="Even (偶校验)"),
    SelectOptionDict(value="O", label="Odd (奇校验)"),
]
STOPBITS_OPTIONS = [SelectOptionDict(value="1", label="1"), SelectOptionDict(value="2", label="2")]
WORD_ORDER_OPTIONS = [
    SelectOptionDict(value=WORD_ORDER_BIG, label="高字在前 (ABCD)"),
    SelectOptionDict(value=WORD_ORDER_LITTLE, label="低字在前 (CDAB)"),
]

# 配置探测不像运行期 coordinator 那样持续轮询，首帧易丢失。
# 该重试对所有链路生效：本地串口、串口转 TCP、Modbus TCP 网关都包含；
# 只有本地串口额外做 os.open 自检，网关没有本地设备节点可检查。
# 关键：每轮重试都会重建 Modbus 连接（重新进入 async_get_temporary_unit）。
# modbus_connection 的连接失败后不会在同一 unit 上下文内自动重连；对网关或
# 串口转 TCP，首帧丢失/连接被拒后同一 unit 里的后续读取只会复用坏连接而全部
# 失败。重建连接与用户反复点提交等价，但在一次提交内自动完成。
_PROBE_RETRIES = 3
_PROBE_RETRY_DELAY = 0.3
# 探测候选寄存器：优先用实测稳定可读的基础块，最后回退到电压寄存器。
# 依次尝试，任意一个读到数据即判定连接成功。
_PROBE_CANDIDATES = (0x0012, 0x0000, 0x000B)

# 串口在 HA 进程里打不开时，tmodbus 只报笼统的 "could not open serial port"，
# 真实 errno 藏在异常的 __cause__ 链里。提前用 os.open 自检可拿到确切原因，
# 直接告诉用户是「设备不存在 / 权限不足 / 被占用」，而不是让他盲目查波特率。
_SERIAL_ERR_KEYS = {
    errno.ENOENT: "serial_not_found",     # 设备节点不存在（多见于容器未映射设备）
    errno.EACCES: "serial_permission",    # 权限不足（HA 用户不在 dialout 组）
    errno.EPERM: "serial_permission",
    errno.EBUSY: "serial_busy",           # 设备被 mbpoll 等进程占用
    errno.ENXIO: "serial_not_found",
    errno.ENODEV: "serial_not_found",
}

class SerialAccessError(HomeAssistantError):
    """串口在 HA 进程内无法打开，携带可直接展示给用户的原因。"""

    def __init__(self, error_key: str, detail: str = "") -> None:
        super().__init__(detail or error_key)
        self.error_key = error_key

def _describe_error_chain(err: BaseException) -> str:
    """展开异常链，暴露被包装掉的底层 OSError/errno。"""
    parts: list[str] = []
    seen: set[int] = set()
    current: BaseException | None = err
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        text = f"{type(current).__name__}"
        if isinstance(current, OSError) and current.errno is not None:
            text += f" [errno={current.errno} {errno.errorcode.get(current.errno, '')}]"
        text += f": {current}"
        parts.append(text)
        current = current.__cause__ or current.__context__
    return " <- ".join(parts)

async def _check_serial_access(device: str) -> None:
    """在 HA 进程内试探性打开串口，失败则抛出带准确原因的 SerialAccessError。

    用 O_NONBLOCK 避免串口因未载波而阻塞；O_NOCTTY 避免抢占控制终端。
    open 成功后立即关闭，不会影响随后 modbus_connection 的正常连接。
    """
    def _try_open() -> OSError | None:
        fd: int | None = None
        try:
            fd = os.open(device, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        except OSError as err:
            return err
        finally:
            if fd is not None:
                os.close(fd)
        return None

    err = await asyncio.to_thread(_try_open)
    if err is not None:
        error_key = _SERIAL_ERR_KEYS.get(err.errno, "serial_open_failed")
        _LOGGER.warning("DDSD1352 串口自检失败 %s: errno=%s %s", device, err.errno, err)
        raise SerialAccessError(error_key, f"{device}: {err}")

def _unit_id_validator() -> Any:
    return probatio.All(
        NumberSelector(NumberSelectorConfig(mode=NumberSelectorMode.BOX, min=1, max=247, step=1)),
        probatio.Coerce(int),
    )

def _network_schema() -> probatio.Schema:
    return probatio.Schema({
        probatio.Required(CONF_HOST): TextSelector(),
        probatio.Required(CONF_PORT, default=DEFAULT_PORT): probatio.All(
            NumberSelector(NumberSelectorConfig(mode=NumberSelectorMode.BOX, min=1, max=65535, step=1)),
            probatio.Coerce(int),
        ),
        probatio.Required(CONF_UNIT_ID, default=DEFAULT_UNIT_ID): _unit_id_validator(),
    })

def _serial_tcp_schema() -> probatio.Schema:
    return probatio.Schema({
        probatio.Required(CONF_HOST): TextSelector(),
        probatio.Required(CONF_PORT, default=DEFAULT_PORT): probatio.All(
            NumberSelector(NumberSelectorConfig(mode=NumberSelectorMode.BOX, min=1, max=65535, step=1)),
            probatio.Coerce(int),
        ),
        probatio.Required(CONF_UNIT_ID, default=DEFAULT_UNIT_ID): _unit_id_validator(),
    })

def _serial_schema() -> probatio.Schema:
    return probatio.Schema({
        probatio.Required(CONF_DEVICE): SerialPortSelector(),
        probatio.Required(CONF_BAUDRATE, default=str(DEFAULT_BAUDRATE)): probatio.All(
            SelectSelector(SelectSelectorConfig(options=BAUD_OPTIONS)),
            probatio.Coerce(int),
        ),
        probatio.Required(CONF_PARITY, default=DEFAULT_PARITY): SelectSelector(
            SelectSelectorConfig(options=PARITY_OPTIONS)
        ),
        probatio.Required(CONF_STOPBITS, default=str(DEFAULT_STOPBITS)): probatio.All(
            SelectSelector(SelectSelectorConfig(options=STOPBITS_OPTIONS)),
            probatio.Coerce(int),
        ),
        probatio.Required(CONF_UNIT_ID, default=DEFAULT_UNIT_ID): _unit_id_validator(),
    })

def _schema_for(link_type: str) -> probatio.Schema:
    if link_type == LINK_SERIAL:
        return _serial_schema()
    if link_type == LINK_SERIAL_TCP:
        return _serial_tcp_schema()
    return _network_schema()

async def _async_probe(hass: HomeAssistant, data: Mapping[str, Any]) -> tuple[bool, bool]:
    params = create_modbus_params(data)
    # 本地串口先在 HA 进程内自检，拿到 tmodbus 包装掉的真实 errno。
    # 自检只做一次；真正的连接建立放在下面的重试循环里。
    if data.get(CONF_LINK_TYPE) == LINK_SERIAL:
        await _check_serial_access(data[CONF_DEVICE])

    # 重试必须覆盖「建立连接」这一步：把 async_get_temporary_unit 放进循环，
    # 每轮都拿一个全新的 unit（对 TCP/串口转 TCP 即重建 socket）。这样网关
    # 丢首帧或拒连后，下一次尝试不会复用已经坏掉的连接。
    words: list[int] | None = None
    last_error: Exception | None = None
    has_tariff = True
    has_eight_tariff = True

    for attempt in range(1, _PROBE_RETRIES + 1):
        try:
            async with async_get_temporary_unit(hass, params, data[CONF_UNIT_ID]) as unit:
                unit.require_timeout(DEFAULT_TIMEOUT)

                # 逐个候选寄存器探测，任意一个读到数据即说明链路与从站地址正确。
                for address in _PROBE_CANDIDATES:
                    try:
                        result = await unit.read_holding_registers(address, 1)
                    except ModbusError as err:
                        # 单个寄存器不支持（非法地址等）不代表整条链路不通，
                        # 继续试下一个候选；真正的断链/超时交给下一轮重建连接。
                        last_error = err
                        _LOGGER.debug(
                            "DDSD1352 探测寄存器 0x%04X 失败（第 %d/%d 次）: %s",
                            address, attempt, _PROBE_RETRIES, err,
                        )
                        continue
                    if result:
                        words = result
                        break
                    last_error = HomeAssistantError(f"寄存器 0x{address:04X} 未返回数据")

                # 可选功能块：读不到只表示电表不带该功能，不影响连接判定。
                if words:
                    try:
                        await unit.read_holding_registers(0x007C, 1)
                    except ModbusError as err:
                        _LOGGER.debug("DDSD1352 未响应基本复费率寄存器 0x007C: %s", err)
                        has_tariff = False
                    try:
                        await unit.read_holding_registers(0xE200, 1)
                    except ModbusError as err:
                        _LOGGER.debug("DDSD1352 未响应八费率寄存器 0xE200: %s", err)
                        has_eight_tariff = False
        except (ModbusError, HomeAssistantError, OSError) as err:
            # 连接建立阶段本身失败（例如 could not connect to host:port）。
            # 旧版在 async with 之外重试，连不进上下文，只能靠用户反复提交。
            last_error = err
            _LOGGER.debug(
                "DDSD1352 第 %d/%d 次连接探测失败: %s",
                attempt, _PROBE_RETRIES, err,
            )

        if words:
            break
        if attempt < _PROBE_RETRIES:
            # 首帧丢失通常只影响首次请求，短暂等待后重建连接重试。
            await asyncio.sleep(_PROBE_RETRY_DELAY)

    if not words:
        raise HomeAssistantError(f"电表未响应探测读取: {last_error}")
    return has_tariff, has_eight_tariff

class DDSD1352ConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._link_type: str = LINK_TCP

    @override
    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_show_menu(
            step_id="user", menu_options=[LINK_TCP, LINK_SERIAL_TCP, LINK_SERIAL],
        )

    async def async_step_tcp(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._async_step_link(LINK_TCP, user_input)

    async def async_step_serial_tcp(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._async_step_link(LINK_SERIAL_TCP, user_input)

    async def async_step_serial(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._async_step_link(LINK_SERIAL, user_input)

    async def _async_step_link(self, link_type: str, user_input: dict[str, Any] | None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            data = {CONF_LINK_TYPE: link_type, **user_input}
            try:
                has_tariff, has_eight_tariff = await _async_probe(self.hass, data)
            except SerialAccessError as err:
                _LOGGER.warning("DDSD1352 串口不可用: %s", _describe_error_chain(err))
                errors["base"] = err.error_key
            except (ModbusError, HomeAssistantError) as err:
                _LOGGER.warning("DDSD1352 连接探测失败: %s", _describe_error_chain(err))
                errors["base"] = "cannot_connect"
            else:
                data[CONF_HAS_TARIFF] = has_tariff
                data[CONF_HAS_EIGHT_TARIFF] = has_eight_tariff
                unique_id = f"{endpoint_id(data)}:{data[CONF_UNIT_ID]}"
                await self.async_set_unique_id(unique_id)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title="安科瑞 DDSD1352", data=data)

        return self.async_show_form(step_id=link_type, data_schema=_schema_for(link_type), errors=errors)

    @override
    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        entry = self._get_reconfigure_entry()
        link_type = entry.data.get(CONF_LINK_TYPE, LINK_TCP)
        errors: dict[str, str] = {}
        if user_input is not None:
            data = {CONF_LINK_TYPE: link_type, **user_input}
            try:
                has_tariff, has_eight_tariff = await _async_probe(self.hass, data)
            except SerialAccessError as err:
                _LOGGER.warning("DDSD1352 串口不可用: %s", _describe_error_chain(err))
                errors["base"] = err.error_key
            except (ModbusError, HomeAssistantError) as err:
                _LOGGER.warning("DDSD1352 连接探测失败: %s", _describe_error_chain(err))
                errors["base"] = "cannot_connect"
            else:
                unique_id = f"{endpoint_id(data)}:{data[CONF_UNIT_ID]}"
                await self.async_set_unique_id(unique_id)
                self._abort_if_unique_id_mismatch()
                return self.async_update_reload_and_abort(
                    entry,
                    data={**data, CONF_HAS_TARIFF: has_tariff, CONF_HAS_EIGHT_TARIFF: has_eight_tariff},
                )

        suggested = dict(entry.data)
        for key in (CONF_BAUDRATE, CONF_STOPBITS):
            if key in suggested:
                suggested[key] = str(suggested[key])
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(_schema_for(link_type), suggested),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: Any) -> OptionsFlow:
        return DDSD1352OptionsFlow()

class DDSD1352OptionsFlow(OptionsFlow):
    @override
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)

        entry = self.config_entry
        schema = probatio.Schema({
            probatio.Required(CONF_SCAN_INTERVAL, default=DEFAULT_SCAN_INTERVAL): probatio.All(
                NumberSelector(NumberSelectorConfig(mode=NumberSelectorMode.BOX, min=MIN_SCAN_INTERVAL, max=MAX_SCAN_INTERVAL, step=SCAN_INTERVAL_STEP)),
                probatio.Coerce(int),
            ),
            probatio.Required(CONF_TIMEOUT, default=DEFAULT_TIMEOUT): probatio.All(
                NumberSelector(NumberSelectorConfig(mode=NumberSelectorMode.BOX, min=1, max=30, step=0.5)),
                probatio.Coerce(float),
            ),
            probatio.Required(CONF_WORD_ORDER, default=WORD_ORDER_BIG): SelectSelector(SelectSelectorConfig(options=WORD_ORDER_OPTIONS)),
            probatio.Required(CONF_PACKED_HIGH_FIRST, default=True): BooleanSelector(),
            probatio.Required(CONF_ENABLE_HISTORY, default=True): BooleanSelector(),
            probatio.Required(CONF_ENABLE_TARIFF, default=True): BooleanSelector(),
            probatio.Required(CONF_ENABLE_EIGHT_TARIFF, default=True): BooleanSelector(),
        })
        current: dict[str, Any] = {
            CONF_SCAN_INTERVAL: entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
            CONF_TIMEOUT: DEFAULT_TIMEOUT,
            CONF_WORD_ORDER: WORD_ORDER_BIG,
            CONF_PACKED_HIGH_FIRST: True,
            CONF_ENABLE_HISTORY: True,
            CONF_ENABLE_TARIFF: True,
            CONF_ENABLE_EIGHT_TARIFF: True,
        }
        current.update({k: v for k, v in entry.options.items() if k in current})
        return self.async_show_form(step_id="init", data_schema=self.add_suggested_values_to_schema(schema, current))
