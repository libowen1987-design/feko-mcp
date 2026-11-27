# FEKO MCP

通过标准 MCP stdio 接入本机 Altair FEKO，用于生成 CADFEKO Lua、生成可批处理的 PRE 输入、解析结果和生成 POSTFEKO 导出脚本。工程审批、物理校核和批量作业编排由上层 FEKO Copilot 管理。

## 启动

已有 Python 环境需具备 `mcp`，测试需具备 `pytest`。在仓库根目录运行 `python -m feko_mcp.server`。使用其他工作目录的客户端可以从此目录安装包，或将该仓库的绝对路径设置为 `PYTHONPATH`。

以下是可迁移的 MCP stdio 配置示例。将路径替换为本机位置，`FEKO_HOME` 指向包含 `bin` 的 FEKO 目录。适配客户端的外层 JSON 或 TOML 格式即可复用同一命令。

```json
{
  "mcpServers": {
    "feko": {
      "command": "C:/path/to/python.exe",
      "args": ["-m", "feko_mcp.server"],
      "env": {
        "PYTHONPATH": "C:/src/feko-mcp",
        "FEKO_HOME": "C:/path/to/Altair/2022.2/feko"
      }
    }
  }
}
```

先调用 `validate_environment` 检查运行路径。求解需要 FEKO 许可证，环境探测仅检查路径和可执行文件。

## 工具与边界

| 工具 | 用途 |
| --- | --- |
| `generate_pre_file` | 自由空间 PEC 导线或 XY 矩形面；独立导线馈电；单频远场和 S 参数 |
| `generate_model_script` | CADFEKO 参数化建模、网格、线端口、扫频、远场和专用 S 参数配置。几何和端口标签采用字母、数字和下划线 |
| `generate_can_harness_script` | 生成自包含的三节点 CAN 双绞线 CADFEKO 模型脚本，包含中点支线、分裂终端、等效 ECU、差模及对地电压探针 |
| `parse_out_file`、`export_results_csv` | 读取 FEKO ASCII 结果。按配置保留 S 参数，区分实际增益、方向性和 RCS，输出求解完成标志、版本、时间和峰值内存。MCP 返回头 100 条 S 参数，CSV 保留完整表 |
| `generate_postfeko_script`、`parse_mat_file` | 生成 POSTFEKO 导出脚本，或读取 ASCII 矩阵 |
| `validate_environment`、`assemble_script`、`get_geometry_help` | 环境检查、脚本片段组合和几何参数帮助 |

通用 Lua 和 PRE 建模入口覆盖自由空间 PEC 建模子集，CAN 配方提供独立的 MTL 线束建模入口。其他介质、叠层与端口类型需要专用配方。复杂原生项目通过 CADFEKO 官方 API 检查和操作。CSV 导出要求使用空闲的目标文件名。后处理兼容性以测试覆盖的 FEKO 文本格式为准。

## CAN 线束配方

默认模型以 mm 建模。A 至 B 为 2 m 主干，在中点 J 沿 +Y 接 200 mm 支线到 C。双绞线中心距无限 PEC 面 50 mm。三个 Cable Instance 在同一个 J 连接器上明确连接 H→H、L→L。

- A、B 各有两只 60 Ω 电阻串接于 H 与 L 之间。中点经 4.7 nF 接参考地。C 默认只有接收负载。
- `receiver_model="rc"` 在 A、B、C 使用逐腿串联电阻、输入 R/C、局部地和安装搭铁电阻。`"resistive"` 为 B、C 的差分负载。截面、绝缘和等效元件值是可编辑的示例参数。
- `excitation="differential"` 使用 Cable Port 与正弦电压源，两腿串联电阻显式建模。源参考阻抗需与实际串联电阻分别设置。默认使用电路串扰模式，`radiate=true` 选择主动辐射。
- `excitation="plane_wave"` 使用入射场与 `Irradiating` 模式。角度、极化和场强均为显式输入。
- A、B、C 各保存 `Probe_*_DM`、`Probe_*_H`、`Probe_*_L` 三种探针。MCP 返回频率、配置和探针复电压，完整数据可导出到 `voltage_probes.csv`。同一配置和频点下，以 `V_H - V_L` 核对差模，以 `(V_H + V_L) / 2` 计算相对同一参考地的共模。

首次在空目录运行。生成器只返回文本，随后执行以下命令保存模型并预处理。设置工具参数 `solve=true` 时，脚本继续调用求解器。也可从同一目录单独调用 `runfeko` 并设定运行预算。

```powershell
cadfeko --non-interactive --run-script can_harness.lua
runfeko can_harness -np 1 --no-execute-prefeko
```

用独立的 CADFEKO 进程重开 CFX，结合生成的 PRE 核对 `CS:` 路径、`CI:` 电路与 `AK:` 电缆源。更换实际线束时重新确认屏蔽与回流、安装搭铁、参考地、端口方向及负载。从 FEKO 向电路仿真传递时，S 参数和 MTL 电路描述还需和同一参考面下的外场等效激励配合。此配方的证据限于频域线性模型，CAN 位流、收发器非线性、协议反馈和合规结论需要各自的验证。

## 回归

```powershell
python -m pytest -q
$env:FEKO_HOME = 'C:\path\to\Altair\2022.2\feko'
$env:FEKO_MCP_NATIVE = '1'
python -m pytest -q tests/test_native.py
```

实机测试需要本机已安装并获得授权的 FEKO。PRE 用双导线与 PEC 矩形验证双端口矩阵和复数远场。CADFEKO 验证两个频点、两个独立端口和可区分的结果配置。CAN 的原生回归检查三条路径、同名信号、分裂终端和九路探针。

### FEKO 2022.2 实机检查

两种 CAN 示例分别以主动差分 RC 和入射场纯电阻终端设置运行。每组在 1–10 MHz 的三个对数频点得到 27 条复数探针电压。两组的 `V_DM` 与 `V_H - V_L` 最大差值分别为 14.1 μV 和 5.62 μV，受原生 ASCII 表的有效位数影响。首次求解包含约 70 秒的线束单位长度参数计算。主动辐射模式按不同工程工况单独验证。

## 维护入口

新 agent 从仓库的 `AGENTS.md` 开始，将 MCP 客户端指向同一个受 Git 管理的 checkout。版本 0.2.0 在端口、网格、扫频、求解器和结果解析修复的基础上增加 CAN 线束配方。FEKO Copilot 单独保留工程规则、基准和批准记录。
