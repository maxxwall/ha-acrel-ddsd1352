"""Helpers for the Acrel DDSD1352 Lite integration."""

from __future__ import annotations
from collections.abc import Mapping
from typing import Any
from modbus_connection import ModbusSerialParams, ModbusTcpParams
from homeassistant.const import CONF_DEVICE, CONF_HOST, CONF_PORT

from .const import (
    CONF_BAUDRATE, CONF_LINK_TYPE, CONF_PARITY, CONF_STOPBITS,
    DEFAULT_BAUDRATE, DEFAULT_PARITY, DEFAULT_STOPBITS,
    LINK_SERIAL, LINK_SERIAL_TCP, LINK_TCP,
)


def create_modbus_params(data: Mapping[str, Any]) -> ModbusSerialParams | ModbusTcpParams:
    link_type = data.get(CONF_LINK_TYPE, LINK_TCP)
    if link_type == LINK_TCP:
        return ModbusTcpParams(host=data[CONF_HOST], port=data[CONF_PORT])
    if link_type == LINK_SERIAL_TCP:
        return ModbusSerialParams(
            device=f"socket://{data[CONF_HOST]}:{data[CONF_PORT]}",
            baudrate=data.get(CONF_BAUDRATE, DEFAULT_BAUDRATE),
            parity=data.get(CONF_PARITY, DEFAULT_PARITY),
            stopbits=data.get(CONF_STOPBITS, DEFAULT_STOPBITS),
            framer="rtu",
        )
    return ModbusSerialParams(
        device=data[CONF_DEVICE],
        baudrate=data.get(CONF_BAUDRATE, DEFAULT_BAUDRATE),
        parity=data.get(CONF_PARITY, DEFAULT_PARITY),
        stopbits=data.get(CONF_STOPBITS, DEFAULT_STOPBITS),
        framer="rtu",
    )


def endpoint_id(data: Mapping[str, Any]) -> str:
    if data.get(CONF_LINK_TYPE) == LINK_SERIAL:
        return f"serial:{data[CONF_DEVICE]}"
    return f"{data.get(CONF_LINK_TYPE, LINK_TCP)}:{data[CONF_HOST]}:{data[CONF_PORT]}"
