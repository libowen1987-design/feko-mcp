# FEKO MCP

**通过标准 MCP stdio 协议将本机 Altair FEKO 接入 AI 客户端** —— 覆盖 CADFEKO Lua 参数化建模、PREFEKO `.pre` 批处理输入生成、三节点 CAN 双绞线 MTL 线束配方、POSTFEKO 导出脚本与 `.out`/`.mat` 结果解析。

`v0.2.0` · `Python >= 3.10` · `MCP >= 1.8` · `Altair FEKO 2022.2 Verified`

> 职责边界：`feko-mcp` 负责底层建模脚本生成、环境探测与结构化结果解析；工程审批、物理校核、数值基准与批量作业编排由上层 **FEKO Copilot** 管理。

---

## 核心能力与工作流

```text
AI 客户端 (Claude / Codex / Cursor / Antigravity)
        │  MCP (stdio)
        ▼
    feko-mcp
   ├── 建模与配方 ──► CADFEKO Lua / PREFEKO (.pre) / CAN 线束配方
   ├── 求解与导出 ──► cadfeko / prefeko / runfeko / POSTFEKO Lua
   └── 解析与落盘 ──► .out / .mat 结构化解析 + 防覆盖 CSV 导出
```

- **双建模后端**：同时支持 `CADFEKO` 参数化 Lua（6 类自由空间 PEC 几何、线扫频、3D 远场、多端口 S 参数、表面电流与直角坐标近场）和轻量单频 `PREFEKO` `.pre` 批处理输入，覆盖 `MoM` 与 `MLFMM` 求解器。
- **内置 CAN 线束 MTL 配方**：一键生成自包含的三节点 CAN 双绞线 CADFEKO 模型脚本，含中点支线、分裂终端、等效 ECU 接收模型与 9 路复数电压探针。
- **结构化后处理与防覆盖导出**：`parse_out_file` 按 `CONFIGURATION` 保留 S 参数、区分实际增益 / 方向性 / RCS 并提取复数电压探针；`export_results_csv` 导出完整表格且强制检查目标文件空闲，避免误覆盖历史结果。
- **离线 + 实机双层回归**：提供不依赖 FEKO 授权的离线单元测试，以及面向本机授权安装环境的原生端到端实机回归。

---

## 快速开始

### 环境要求

- Python `>= 3.10`
- 依赖：`mcp>=1.8,<2`（运行回归测试需 `pytest>=7`）
- 实际求解与原生实机测试需本机已安装并获得授权的 **Altair FEKO**

### 安装与启动

在仓库根目录执行以下任一方式：

```powershell
# 方式 1：推荐可编辑安装（安装后可直接运行 feko-mcp 或 python -m feko_mcp.server）
pip install -e .

# 如需运行测试，同时安装测试依赖
pip install -e ".[test]"

# 方式 2：直接使用已有 Python 环境从仓库根目录启动
python -m feko_mcp.server
```

> 使用其他工作目录启动的客户端，可采用可编辑安装，或在启动环境变量中将仓库绝对路径加入 `PYTHONPATH`。

### MCP 客户端配置示例

以下为可迁移的 MCP stdio 配置示例。将路径替换为本机实际位置，`FEKO_HOME` 指向包含 `bin` 子目录的 FEKO 安装目录；适配不同客户端外层 JSON 或 TOML 格式即可复用同一命令：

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

### 首次运行自检

接入客户端后，建议先调用 `validate_environment` 检查 `FEKO_HOME`、`ALTAIR_HOME` / `FEKO_INSTALL_DIR` 与 `runfeko` 可执行路径是否就绪。

> 环境探测仅检查本地路径与可执行文件是否存在；实际求解与预处理仍需要有效 FEKO 许可证。

---

## MCP 工具总览（共 10 个工具）

### 建模与配方

| 工具 | 能力说明 | 关键约束与边界 |
| --- | --- | --- |
| `generate_model_script` | 生成 CADFEKO 参数化建模与求解 Lua 脚本，支持 `rectangle`、`line`、`sphere`、`cylinder`、`cuboid`、`polygon`、线端口、`MoM`/`MLFMM`、扫频、3D 远场、专用多端口 S 参数配置、表面电流与直角坐标近场 | 仅支持自由空间 PEC 几何与显式绑定的线端口；几何与端口标签须为唯一 ASCII 标识符（字母、数字、下划线）；扫频 `frequency_stop` 须等于 `frequency_start` 加整数倍步长 |
| `generate_pre_file` | 生成可批处理的 PREFEKO `.pre` 输入文本 | 仅支持单频自由空间 PEC 导线（`line`）与 XY 平面矩形面（`rectangle`），每根导线至多绑定 1 个独立线端口，仅支持 `MoM` 与 `MLFMM` |
| `generate_can_harness_script` | 生成自包含的三节点 CAN 双绞线 CADFEKO Lua 配方 | 默认 mm 建模、MTL 线束方法；详见下方 [CAN 线束配方](#can-线束配方) |

### 后处理与解析

| 工具 | 能力说明 | 关键约束与边界 |
| --- | --- | --- |
| `parse_out_file` | 解析 FEKO `.out` ASCII 结果：提取错误标记、完成状态、求解器版本、耗时与峰值内存；按 `CONFIGURATION` 保留 S 参数；区分实际增益、方向性与 RCS；提取复数电压探针 | MCP 响应最多返回前 100 条 S 参数与前 100 条电压探针，并返回总数与截断标志（`*_total` / `*_truncated`） |
| `export_results_csv` | 解析 `.out` 并将完整结果导出至指定目录（含 S 参数、远场、近场、屏蔽效能与 `voltage_probes.csv`） | 目标 CSV 文件名必须空闲；若文件已存在会抛出 `FileExistsError` 防止误覆盖 |
| `generate_postfeko_script` | 生成 POSTFEKO Lua 脚本，导出远场 CSV（`far_field`）、近场 CSV（`near_field`）或原生视图截图（`screenshots`） | 后处理兼容范围以测试覆盖的 FEKO 文本格式与 POSTFEKO API 为准 |
| `parse_mat_file` | 解析 POSTFEKO 导出的 ASCII `.mat` 矩阵文件 | 返回表头、列名、行数及前 10 行数据预览（`data_preview`） |

### 环境与辅助

| 工具 | 能力说明 |
| --- | --- |
| `validate_environment` | 检查 `FEKO_HOME` / `FEKO_INSTALL_DIR` / `ALTAIR_HOME` 与 `runfeko` 可执行文件可用性，返回 `valid`、路径与问题列表 |
| `assemble_script` | 将多个 Lua / POSTFEKO 脚本片段按 `cadfeko` 或 `postfeko` 模式拼接头尾并生成完整脚本 |
| `get_geometry_help` | 返回 `generate_model_script` 支持的 6 类几何体与线端口参数字段说明 |

### 适用范围与边界

- 通用 Lua（`generate_model_script`）与 PRE（`generate_pre_file`）入口覆盖**自由空间 PEC 建模子集**；CAN 配方提供独立的 **MTL 线束建模入口**。
- 其他介质材料、多层衬底、边缘/波导端口等需要专用配方；复杂原生项目建议通过 CADFEKO 官方 API 检查与操作。
- 后处理解析兼容性以测试覆盖的 FEKO ASCII 文本格式为准。

---

## CAN 线束配方

`generate_can_harness_script` 构建一个面向频域 EMC 教学与对比验证的三节点 CAN 双绞线线束模型（长度单位为 `mm`，参考面为无限大 PEC 地平面）：

```text
节点 A ──── 1000 mm (Trunk_A_J) ──── 连接器 J ──── 1000 mm (Trunk_J_B) ──── 节点 B
  │                                     │                                     │
  ├─ 60Ω + 60Ω 分裂终端 (4.7 nF 接地)   └── 200 mm +Y (Stub_J_C) ── 节点 C    ├─ 60Ω + 60Ω 分裂终端 (4.7 nF 接地)
  └─ 探针 Probe_A_{DM,H,L}                                          │         └─ 探针 Probe_B_{DM,H,L}
                                                                    └─ 接收负载 + Probe_C_{DM,H,L}
```

### 核心模型与参数设计

- **几何与连通性**：默认 `A` 至 `B` 为 2 m（`2000 mm`）主干，在中点 `J` 沿 `+Y` 方向引出 `200 mm` 支线至 `C`；双绞线中心距无限 PEC 面 `50 mm`。3 个 Cable Instance 在同一个连接器 `J` 上显式连通 `CAN_H → CAN_H`、`CAN_L → CAN_L`。
- **分裂终端**：`A`、`B` 两端均串接两只 `60 Ω` 电阻于 `CAN_H` 与 `CAN_L` 之间，中点经 `4.7 nF` 电容接参考地；`C` 默认仅挂接接收负载。
- **等效 ECU 模型（`receiver_model`）**：
  - `"rc"`（默认）：在 `A`、`B`、`C` 使用逐腿 `10 Ω` 串联电阻、`30 kΩ // 20 pF` 输入 R/C、局部地与 `0.1 Ω` 安装搭铁电阻。
  - `"resistive"`：在 `B`、`C` 使用 `30 kΩ` 纯差分负载。
  - 注：线芯截面、绝缘介质（示例 εr=2.3）及等效元件值均为可编辑的示例参数。
- **激励模式（`excitation`）**：
  - `"differential"`（默认）：使用 `CablePort` 与正弦电压源，两腿串联电阻显式建模；源参考阻抗（`source_reference_ohm`）需与实际串联电阻（`source_resistance_per_leg_ohm`）分别设置。默认采用 `CircuitCrosstalk`（电路串扰模式），设置 `radiate=true` 可切换为 `Radiating`（主动辐射模式）。
  - `"plane_wave"`：使用外场平面波入射与 `Irradiating` 模式，`theta_deg`、`phi_deg`、`polarisation_deg` 与 `incident_field_v_per_m` 均为显式输入。
- **九路复数电压探针**：`A`、`B`、`C` 各保存 `Probe_*_DM`、`Probe_*_H`、`Probe_*_L` 三种电压探针。MCP 返回频点、配置名与复电压实虚部，完整表可导出至 `voltage_probes.csv`。在同一配置与同一频点下，可用 `V_H - V_L` 核对差模探针 `V_DM`，用 `(V_H + V_L) / 2` 计算相对同一参考地的共模电压。

### 典型运行流程

首次请在**空目录**或使用新 `model_name` 运行（脚本内会检查同名前缀 `.cfx/.pre/.cfm/.fek/.out/.bof` 是否已存在以避免覆盖）。生成器默认只返回 Lua 脚本文本；运行以下指令保存模型并执行 PREFEKO 预处理（传入 `solve=true` 时脚本会继续调用求解器，也可在同目录单独调用 `runfeko` 控制运行预算）：

```powershell
cadfeko --non-interactive --run-script can_harness.lua
runfeko can_harness -np 1 --no-execute-prefeko
```

### 工程核查与模型边界

- **原生复核**：建议用独立的 CADFEKO 进程重新打开保存的 `.cfx`，结合生成的 `.pre` 核对 `CS:` 电缆路径、`CI:` 电路连接与 `AK:` 电缆源卡片。
- **工况适配**：替换至实际工程线束时，须重新核实屏蔽层与回流路径、安装搭铁阻抗、参考地定义、端口极性方向及真实收发器负载。
- **场路协同**：从 FEKO 向外部电路仿真传递数据时，S 参数与 MTL 电路描述需配合同一参考面下的外场等效激励使用。
- **线性频域边界**：当前配方证据仅限于**频域线性模型**；CAN 瞬态位流波形、收发器非线性保护特性、协议层误码反馈及最终整车/零部件合规结论均需各自独立验证。

---

## 测试验证与实机基线

```powershell
# 1. 离线单元测试与解析/校验回归（无需 FEKO 授权）
python -m pytest -q

# 2. 原生实机端到端回归（需本机已安装并授权 Altair FEKO）
$env:FEKO_HOME = 'C:\path\to\Altair\2022.2\feko'
$env:FEKO_MCP_NATIVE = '1'
python -m pytest -q tests/test_native.py
```

原生回归覆盖范围：
- **PRE 后端**：双导线与 PEC 矩形面模型，验证双端口 S 参数矩阵与复数远场输出。
- **CADFEKO Lua 后端**：双频点、双独立线端口与可区分的 `SParameter1` 结果配置。
- **CAN 线束配方**：检查三条 `CS:` 路径、同名 `CAN_H`/`CAN_L` 信号连通、`A/B` 两端分裂终端及九路 `VoltageProbe`。

### FEKO 2022.2 实机检查记录

- 以**主动差分 RC 终端**与**平面波入射纯电阻终端**两组 CAN 示例在 `Altair FEKO 2022.2` 上实机运行；
- 每组在 `1–10 MHz` 的 3 个对数频点共输出 `27` 条复数探针电压；
- 两组 `V_DM` 与 `V_H - V_L` 的最大差值分别为 **`14.1 μV`** 与 **`5.62 μV`**（受原生 `.out` ASCII 表的有效位数截断影响）；
- 首次求解包含约 `70 s` 的线束单位长度（PUL）参数计算；
- `radiate=true` 主动辐射模式需按具体工程工况单独验证。

---

## 项目结构与维护入口

```text
feko-mcp/
├── pyproject.toml                 # v0.2.0 包配置与 feko-mcp 命令行入口
├── AGENTS.md                      # 仓库维护规范与提交前门禁要求
├── README.md
├── feko_mcp/
│   ├── server.py                  # FastMCP 服务入口与核心工具注册
│   ├── geometry.py                # CADFEKO 几何、端口、介质与参考面 Lua 构建
│   ├── mesh.py                    # 全局网格设置 Lua 构建
│   ├── solution.py                # 求解器、扫频、激励、场请求与 S 参数 Lua 构建
│   ├── prefile.py / pre_model.py  # PREFEKO 卡片与自由空间 PEC .pre 模型构建
│   ├── can_harness.py             # 三节点 CAN 双绞线配方参数校验与 Lua 组装
│   ├── recipes/can_harness.lua    # 原生 CADFEKO CAN MTL 线束模板
│   └── postprocessing.py          # .out / .mat 解析、错误检测、CSV 导出与 POSTFEKO 脚本
└── tests/
    ├── test_regressions.py        # 离线解析、CSV 防覆盖与输入校验回归
    └── test_native.py             # FEKO 原生实机端到端回归
```

### 维护提示

- 接手开发或修改工具前，请先阅读仓库内的 `AGENTS.md` 并运行 `python -m pytest -q`，确保所有 MCP 客户端指向同一个受 Git 管理的 checkout。
- `v0.2.0` 在修复端口绑定、网格设置、扫频步长、求解器配置与 `.out` 结果解析的基础上，新增了三节点 CAN 线束配方与复数电压探针导出支持。
- 工程级审批规则、物理数值基线与多作业编排规范由上层 **FEKO Copilot** 单独维护。
