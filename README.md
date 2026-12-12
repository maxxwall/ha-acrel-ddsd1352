# 安科瑞 DDSD1352 电能表 Home Assistant 集成

通过 Modbus 读取安科瑞 DDSD1352 导轨式多功能电能表的本地集成，**无需云端**。同一仓库包含两个可共存的集成：

| 集成 | Domain | 用途 |
|---|---|---|
| **完整版** | `acrel_ddsd1352` | 读取全部电能数据 + 复费率/时区/时段表配置 + 电表参数设置（可写） |
| **精简只读版** | `acrel_ddsd1352_lite` | 只读取核心电能数据，纯只读，无任何写入功能 |

两者 domain 不同，可同时安装、互不干扰。按需选择其一，或完整版用于配置、精简版用于纯数据看板。

## 功能对比

| 功能 | 完整版 | 精简版 |
|---|---|---|
| 电压 / 电流 / 有功·无功·视在功率 / 功率因数 / 频率 | ✅ | ✅ |
| 组合有功电能（总 / 尖 / 峰 / 平 / 谷） | ✅ | ✅ |
| 电表时钟读取 | ✅ | ✅（默认禁用，可手动启用） |
| 历史电能 / 正反向电能 / 八费率电能 | ✅ | — |
| 时区表 / 时段表 / 费率配置（number / select 实体） | ✅ | — |
| 写入服务（写寄存器 / 校时 / 通信参数 / 时区 / 时段） | ✅ 8 个 | —（零写入） |
| 读取寄存器块 | 全部 | 仅基础 + 时钟 |
| 加载平台 | sensor / number / select / datetime | 仅 sensor |

精简版是严格只读的：代码中不含任何编码/写入方法，也不注册任何服务。

## 安装

### HACS（推荐）

1. HACS → 集成 → 右上角 ⋮ → 自定义存储库
2. 填入本仓库地址，类别选「集成」
3. 安装后重启 Home Assistant
4. 设置 → 设备与服务 → 添加集成 → 搜索「DDSD1352」或「DDSD1352 精简版」

### 手动安装

把本仓库 `custom_components/` 下的 `acrel_ddsd1352/` 和/或 `acrel_ddsd1352_lite/` 复制到 HA 配置目录的 `custom_components/`，重启 Home Assistant。

依赖：`modbus-connection[tmodbus]==4.12.8`（HA 会自动安装）。

## 配置

添加集成时选择连接方式：

- **MODBUS TCP** — 通过 TCP 网关 / 串口服务器（Modbus TCP）
- **串口服务器 (RTU over TCP)** — RTU 帧经 TCP 透明透传
- **本地串口 (RS485)** — 直接连接 USB-RS485，可设波特率（默认 9600）、校验位（默认 N）、停止位、MODBUS 地址（默认 1）

添加时会探测电表寄存器以验证连接：

- 探测带有限重试，规避 USB-RS485 与 TCP 网关首帧丢失导致的误报
- 本地串口会先做可访问性自检，把「设备不存在 / 权限不足 / 被占用」明确区分提示

### 容器 / Docker 注意事项

本地串口方式下，若 HA 运行在容器内，必须把串口设备映射进容器，否则会报「串口设备不存在」：

```yaml
# docker-compose.yml
services:
  homeassistant:
    devices:
      - /dev/ttyUSB0:/dev/ttyUSB0
    group_add:
      - dialout
```

改完需**重建容器**（`docker compose down && up -d`），单纯 restart 不会应用新的设备映射。

## 选项

两个集成的选项均可调整：轮询周期（毫秒，默认 1000）、请求超时、32 位数据字序、压缩字节序。

完整版额外可开关「历史电能 / 基本复费率 / 八费率」寄存器块的读取。

## 服务（仅完整版）

完整版提供以下服务，可在「开发者工具 → 操作」中调用：

- `write_register` 写单个寄存器
- `set_datetime` 校准电表时钟
- `set_communication` 设置通信地址 / 波特率 / 校验
- `set_timezone` 设置时区表
- `set_tariff_slot` 设置时段表
- `request_refresh` 请求立即刷新
- `enable_default_disabled_entities` / `disable_default_disabled_entities` 批量启用 / 禁用默认关闭的配置实体

> `request_refresh`、`enable_default_disabled_entities`、`disable_default_disabled_entities` 无目标字段，直接执行即可（作用于全部已加载电表）；写寄存器 / 设置类服务通过「目标电表」字段（device selector）选择 DDSD1352 设备。

> 复费率相关的 number / select / datetime 实体默认禁用。完整版用户若看不到时区/时段表实体，调用一次 `acrel_ddsd1352.enable_default_disabled_entities` 即可。

## 仪表板示例

仓库 `dashboards/` 目录提供 Lovelace 卡片配置，基于真实实体 ID 生成（含时区表、时段表等）：

- `dashboards/ddsd1352_dashboard.yaml` — 基础版（完整 `views` 结构，可直接粘进原始配置编辑器）
- `dashboards/ddsd1352_dashboard_full.yaml` — 完整版（含时段表 3、4 占位）
- `dashboards/ddsd1352_card_only.yaml` — 纯卡片片段（UI 添加卡片时使用）

> 实体 ID 由设备名称按中文拼音生成（如 `sensor.an_ke_rui_ddsd1352_dian_ya`），以你 HA 里的实际 ID 为准。

## 寄存器参考

完整地址表（协议地址、`mbpoll -r` 1-based 地址、字节布局、lite 读取范围）见 [REGISTERS.md](REGISTERS.md)。

基于 DDSD1352 说明书（V2.9）：基础数据 `0000–0011H`、时钟 `0012–0014H`、通信 `0015H`、校验方式 `0048H`、基本时区表 `007C–0081H`、第一套时段表 `0082–0096H`、第二套 `0097–00ABH`、八费率 `E000H` 起。

DDSD1352 规格：**4 个时区、2 套基本时段表（各 14 段）、4 种费率**。八费率功能在部分固件上不可用。

## 版本

- `1.0.0` — 初始版本，含完整版与精简只读版

最低 Home Assistant 版本：`2026.12.0`
