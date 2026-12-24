# 客户端接入

本服务是标准 MCP stdio 子进程。宿主负责推理，本进程只执行工具。

先运行上一级目录的 `install.cmd`。安装脚本会按当前机器路径重写本目录里的配置。本目录里的 json 在安装前只是占位，不要直接拿去用。

- Cursor：直接用项目里的 `.cursor/mcp.json`
- Claude Desktop：合并 `claude_desktop_config.json`
- OpenCode：合并 `opencode.json`

配置里带有 `PYTHONUNBUFFERED=1`，避免 stdio 帧被缓冲卡住。工具返回的预览图、工作副本、导出文件都是绝对路径。

更完整的步骤见 [../MCP集成方案.md](../MCP集成方案.md)。版权与商标说明见 [../NOTICE.md](../NOTICE.md)。
