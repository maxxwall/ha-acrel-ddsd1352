"""Config flow for the Acrel DDSD1352 Lite (read-only) integration."""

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
    CONF_BAUDRATE, CONF_LINK_TYPE, CONF_PACKED_HIGH_FIRST, CONF_PARITY,
    CONF_STOPBITS, CONF_TIMEOUT, CONF_UNIT_ID, CONF_WORD_ORDER,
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

# 精简版只读基础块；探测重试对所有链路生效，包含本地串口与 TCP 网关。
# 首帧丢失并非 USB-RS485 独有，部分串口服务器/Modbus TCP 网关同样会丢首帧。
_PROBE_RETRIES = 2
_PROBE_RETRY_DELAY = 0.15
_PROBE_CANDIDATES = (0x0012, 0x0000, 0x000B)

# 串口在 HA 进程内打不开时，tmodbus 只报笼统错误，真实 errno 藏在异常链里。
# 用 os.open 预检可直接告诉用户是「设备不存在 / 权限不足 / 被占用」。
_SERIAL_ERR_KEYS = {
    errno.ENOENT: "serial_not_found",
    errno.EACCES: "serial_permission",
    errno.EPERM: "serial_permission",
    errno.EBUSY: "serial_busy",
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
    """在 HA 进程内试探性打开串口，失败则抛出带准确原因的 SerialAccessError。"""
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
        _LOGGER.warning("DDSD1352 Lite 串口自检失败 %s: errno=%s %s", device, err.errno, err)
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


async def _async_probe(hass: HomeAssistant, data: Mapping[str, Any]) -> None:
    params = create_modbus_params(data)
    if data.get(CONF_LINK_TYPE) == LINK_SERIAL:
        await _check_serial_access(data[CONF_DEVICE])

    async with async_get_temporary_unit(hass, params, data[CONF_UNIT_ID]) as unit:
        unit.require_timeout(DEFAULT_TIMEOUT)
        words: list[int] | None = None
        last_error: Exception | None = None
        for attempt in range(1, _PROBE_RETRIES + 1):
            for address in _PROBE_CANDIDATES:
                try:
                    result = await unit.read_holding_registers(address, 1)
                except ModbusError as err:
                    last_error = err
                    _LOGGER.debug(
                        "DDSD1352 Lite 探测寄存器 0x%04X 失败（第 %d/%d 次）: %s",
                        address, attempt, _PROBE_RETRIES, err,
                    )
                    continue
                if result:
                    words = result
                    break
                last_error = HomeAssistantError(f"寄存器 0x{address:04X} 未返回数据")
            if words:
                break
            if attempt < _PROBE_RETRIES:
                await asyncio.sleep(_PROBE_RETRY_DELAY)

        if not words:
            raise HomeAssistantError(f"电表未响应探测读取: {last_error}")


class DDSD1352ConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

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
                await _async_probe(self.hass, data)
            except SerialAccessError as err:
                _LOGGER.warning("DDSD1352 Lite 串口不可用: %s", _describe_error_chain(err))
                errors["base"] = err.error_key
            except (ModbusError, HomeAssistantError) as err:
                _LOGGER.warning("DDSD1352 Lite 连接探测失败: %s", _describe_error_chain(err))
                errors["base"] = "cannot_connect"
            else:
                unique_id = f"{endpoint_id(data)}:{data[CONF_UNIT_ID]}"
                await self.async_set_unique_id(unique_id)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title="安科瑞 DDSD1352 精简版", data=data)

        return self.async_show_form(step_id=link_type, data_schema=_schema_for(link_type), errors=errors)

    @override
    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        entry = self._get_reconfigure_entry()
        link_type = entry.data.get(CONF_LINK_TYPE, LINK_TCP)
        errors: dict[str, str] = {}
        if user_input is not None:
            data = {CONF_LINK_TYPE: link_type, **user_input}
            try:
                await _async_probe(self.hass, data)
            except SerialAccessError as err:
                _LOGGER.warning("DDSD1352 Lite 串口不可用: %s", _describe_error_chain(err))
                errors["base"] = err.error_key
            except (ModbusError, HomeAssistantError) as err:
                _LOGGER.warning("DDSD1352 Lite 连接探测失败: %s", _describe_error_chain(err))
                errors["base"] = "cannot_connect"
            else:
                unique_id = f"{endpoint_id(data)}:{data[CONF_UNIT_ID]}"
                await self.async_set_unique_id(unique_id)
                self._abort_if_unique_id_mismatch()
                return self.async_update_reload_and_abort(entry, data=data)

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
        # 精简版选项只保留轮询与解析参数，没有任何复费率开关。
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
        })
        current: dict[str, Any] = {
            CONF_SCAN_INTERVAL: entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
            CONF_TIMEOUT: entry.options.get(CONF_TIMEOUT, DEFAULT_TIMEOUT),
            CONF_WORD_ORDER: entry.options.get(CONF_WORD_ORDER, WORD_ORDER_BIG),
            CONF_PACKED_HIGH_FIRST: entry.options.get(CONF_PACKED_HIGH_FIRST, True),
        }
        return self.async_show_form(step_id="init", data_schema=self.add_suggested_values_to_schema(schema, current))
