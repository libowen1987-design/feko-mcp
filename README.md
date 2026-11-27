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
| `parse_out_file`、`export_results_csv` | 读取 FEKO ASCII 结果。按配置保留 S 参数，区分实际增益、方向性和 RCS，输出求解完成标志、版本、时间和峰值内存。MCP 返回头 100 条 S 参数，CSV 保留完整表 |
| `generate_postfeko_script`、`parse_mat_file` | 生成 POSTFEKO 导出脚本，或读取 ASCII 矩阵 |
| `validate_environment`、`assemble_script`、`get_geometry_help` | 环境检查、脚本片段组合和几何参数帮助 |

Lua 和 PRE 建模入口针对当前公开参数支持的自由空间 PEC 子集。介质、叠层与非线端口需要专用配方。复杂原生项目通过 CADFEKO 官方 API 检查和操作。CSV 导出要求使用空闲的目标文件名。后处理兼容性以测试覆盖的 FEKO 文本格式为准。

## 回归

```powershell
python -m pytest -q
$env:FEKO_HOME = 'C:\path\to\Altair\2022.2\feko'
$env:FEKO_MCP_NATIVE = '1'
python -m pytest -q tests/test_native.py
```

实机测试使用自动生成的双导线与 PEC 矩形。PRE 验证双端口矩阵和复数远场。CADFEKO 验证两个频点、两个独立端口和可区分的结果配置。实机测试需要本机已安装并获得授权的 FEKO。

## 维护入口

新 agent 从仓库的 `AGENTS.md` 开始。版本 0.1.1 聚焦端口绑定、网格和扫频设置、求解器配置及结果语义。FEKO Copilot 单独保留工程规则、基准和批准记录，MCP 独立维护以便多个客户端复用。
