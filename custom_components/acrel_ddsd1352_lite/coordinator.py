"""Data update coordinator for the Acrel DDSD1352 Lite."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import timedelta
import logging
from typing import TYPE_CHECKING, Any, TypeAlias

from modbus_connection import ModbusConnectionError, ModbusError, ModbusTimeoutError
from modbus_connection.model import UpdateReport

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import DOMAIN, MANUFACTURER, MODEL
from .device import DDSD1352Device

_LOGGER = logging.getLogger(__name__)

_FIRST_FRAME_RETRY_DELAY = 0.15


@dataclass
class DDSD1352RuntimeData:
    """Runtime data stored on the config entry."""

    coordinator: DDSD1352Coordinator
    device: DDSD1352Device
    device_id: str
    failed: set[str] = field(default_factory=set)


DDSD1352ConfigEntry: TypeAlias = ConfigEntry[DDSD1352RuntimeData]


class DDSD1352Coordinator(DataUpdateCoordinator[UpdateReport]):
    """Poll read-only register blocks, tolerating a lost first frame."""

    config_entry: DDSD1352ConfigEntry
    device: DDSD1352Device

    def __init__(
        self, hass: HomeAssistant, entry: DDSD1352ConfigEntry,
        device: DDSD1352Device, interval: timedelta
    ) -> None:
        super().__init__(
            hass, _LOGGER, config_entry=entry, name=MODEL, update_interval=interval,
        )
        self.device = device
        self.snapshot: dict[str, Any] = {}
        self.failed: set[str] = set()

    @property
    def device_info(self) -> dr.DeviceInfo:
        return dr.DeviceInfo(
            identifiers={(DOMAIN, str(self.config_entry.unique_id))},
            name=self.config_entry.title,
            manufacturer=MANUFACTURER,
            model=MODEL,
        )

    async def _async_update_data(self) -> UpdateReport:
        if self.data is None:
            # 首帧可能丢失，短暂等待后重试一次。
            try:
                return await self._async_poll_once()
            except (ModbusConnectionError, ModbusTimeoutError, UpdateFailed) as err:
                _LOGGER.debug("%s: 首次轮询失败（疑似首帧丢失），%.0fms 后重试", self.name, _FIRST_FRAME_RETRY_DELAY * 1000)
                await asyncio.sleep(_FIRST_FRAME_RETRY_DELAY)
                try:
                    return await self._async_poll_once()
                except (ModbusConnectionError, ModbusTimeoutError) as retry_err:
                    raise UpdateFailed(f"电能表无响应: {retry_err}") from retry_err
                except ModbusError as retry_err:
                    raise UpdateFailed(f"MODBUS 通信错误: {retry_err}") from retry_err
            except ModbusError as err:
                raise UpdateFailed(f"MODBUS 通信错误: {err}") from err

        try:
            return await self._async_poll_once()
        except (ModbusConnectionError, ModbusTimeoutError) as err:
            raise UpdateFailed(f"电能表无响应: {err}") from err
        except ModbusError as err:
            raise UpdateFailed(f"MODBUS 通信错误: {err}") from err

    async def _async_poll_once(self) -> UpdateReport:
        report = await self.device.async_poll(self.device.poll_names())
        if not report.updated:
            raise UpdateFailed("没有任何寄存器块响应")

        if self.failed != set(report.failed):
            for name in set(report.failed) - self.failed:
                _LOGGER.warning("%s: 寄存器块 %s 读取失败: %s", self.name, name, report.failed[name])
            for name in self.failed - set(report.failed):
                _LOGGER.info("%s: 寄存器块 %s 恢复正常", self.name, name)

        self.failed = set(report.failed)
        if TYPE_CHECKING:
            assert isinstance(report, UpdateReport)
        self.snapshot = self.device.snapshot()
        return report

    def value(self, key: str) -> Any:
        return self.snapshot.get(key)
