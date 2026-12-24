# l2d-split-mcp 集成方案

这份方案只服务本仓库的 Live2D 拆分 MCP。宿主负责看图和出方案，MCP 负责打开 PSD、切层、保存和导出图集。

## 目标

朋友拿到文件夹后，应能做到：

1. 双击 `split-mcp/install.cmd`
2. 用 Cursor 打开本项目
3. 启用 MCP `l2d-split-mcp`
4. 把 PSD 路径告诉助手，按一层一层拆

不要求朋友安装 Anaconda，也不要求手改本机绝对路径。

## 角色分工

| 角色 | 做什么 |
| --- | --- |
| 用户 | 给出 PSD 路径、确认每一层怎么拆、决定是否重来 |
| 宿主模型 | 看图层分类和预览，给出部件方案，调用 MCP |
| `l2d-split-mcp` | 读写工作副本，切层，保存 PSD，导出 `texture_00.png` |
| `l2d-split-mcp` skill | 约束调用顺序、确认步骤和交付内容 |
| `split_knowledge` 工具 + `docs/` | 内置拆分标准与用户指南；**只发插件包时替代主仓库 `doc/`** |
| `l2d-knowledge` skill（可选） | 主仓库有更全的 Live2D 文献；朋友没装仓库时用 `split_knowledge` 即可 |

## 安装后生成什么

`install.ps1` 会：

1. 寻找 Python 3.10+
2. 在 `split-mcp/.venv` 创建虚拟环境并安装依赖
3. 确保 `workspace/` 存在。`material/` 只是可选的方便目录，不是打开文件的前提
4. 按当前机器路径写出：
   - `.cursor/mcp.json`
   - `split-mcp/hosts/cursor.mcp.json`
   - `split-mcp/hosts/claude_desktop_config.json`
   - `split-mcp/hosts/opencode.json`
5. 把 `split-mcp/skill/SKILL.md` 复制到 `.cursor/skills/l2d-split-mcp/`
6. 做一次 MCP initialize 握手

启动命令优先使用 `split-mcp/.venv/Scripts/python.exe`。`start.cmd` 也按这个顺序找解释器。

## 宿主接入

### Cursor

安装后项目里已有 `.cursor/mcp.json`。打开本文件夹，到 MCP 设置里启用 `l2d-split-mcp`。

### Claude Desktop

把 `split-mcp/hosts/claude_desktop_config.json` 里的 `l2d-split-mcp` 段合并进 Claude 的 MCP 配置，然后重启 Claude。

### OpenCode

把 `split-mcp/hosts/opencode.json` 合并进 OpenCode 配置。

### 其他 stdio 客户端

```text
<项目>/split-mcp/.venv/Scripts/python.exe <项目>/split-mcp/server.py
```

环境变量建议带上：

- `PYTHONUNBUFFERED=1`
- `PYTHONIOENCODING=utf-8`
- `L2D_WORKSPACE_DIR=<项目>/split-mcp/workspace`
- `L2D_MATERIAL_DIR` 可选，只作为额外搜索目录

服务走标准 MCP stdio，消息用 `Content-Length` 帧。

## 工具顺序

1. 用户已经给出 PSD 路径时，直接 `open_psd`。需要找文件时再 `list_materials`，可传入任意目录
2. `open_psd` 打开任意可读取的 PSD。默认继续上次工作副本；`reset=true` 才从原文件重来
3. `analyze_profile` 分析人设和校验开关，给用户确认后再 `confirmed=true`
4. `list_layers` 看 `role` / `needs_split`
4. `preview_layer` 导出单层预览，返回绝对路径
5. `split_layer`，`confirmed=false` 只预览。方案必须带 `polygon`
6. 用户确认后，同样参数再调 `split_layer`，`confirmed=true`
7. 重复 3 到 6，一次一层
8. 未命名但已是单一部件的层用 `rename_layer` 改名
9. 空层用 `hide_layer` 隐藏。有像素的备份层、重复层、残留层用 `delete_layer` 删除
10. 同一部件的线稿、填色、阴影用 `merge_layers` 合并，轮廓跟着部件走
11. `check_split`。只有 `modeling_ready=true` 才能交付拆层稿。同时会返回 **`paint_gap_checklist`** 与 **`paint_gap_summary`**。**`modeling_ready=true` 不等于遮挡已补完**；必须把补画清单交给用户，未补画就大动作会露洞。本 MCP **不自动补画**。清单内每项含 `prompt_zh` / `prompt_en`，可交给支持出图的其他 MCP 生成**透明底补丁**再贴回对应部件层
12. 向用户交付：`save_psd` 路径、`texture_00.png` 路径、`modeling_ready`、**补画清单**（不要让用户自己猜）
13. `save_psd` 保存拆分稿
14. `export_texture` 生成 `texture_00.png`

没有视觉模型也能用。这时宿主必须自己给出 `parts`。若要让 MCP 代提方案，复制 `config.example.json` 为 `config.json` 并填写接口。

## 拆分标准

以建模能用为准。插件内见 `docs/notes/02-art-split.md`，宿主用 **`split_knowledge`** `topic=art-split` 读取（与主仓库 `doc/notes/02-art-split.md` 同源，可单独打包）：

- 已是单一部件的层跳过
- 混层拆成可动部件，左右分开，紧裁
- 未命名层必须拆完并改成建模部件名
- `polygon` 必填，切开只扩 2 像素边缘
- 衣服、头发、脸的轮廓线合并回对应部件，不能单独当可动层
- 剩余像素进入 `未分配`。有未分配就不能交付
- **缺补不自动画**：`check_split` → `paint_gap_checklist`（含 bbox 与出图提示词）
- `check_split` 会看像素内容、图层顺序和隐藏残留层，不只看名字
- `check_split` 未通过时，导出物只能查看，不能当建模可用成品
- `modeling_ready` 通过后仍须按补画清单处理，再进 Cubism 做大转头/张嘴
- 导出物是素材拆分稿和查看用图集，还不是载入用 PSD

## 给朋友的最短说明（只发 split-mcp 文件夹）

1. 安装 Python 3.10 或更高版本，并勾选加入 PATH
2. 双击 `install.cmd`
3. 用 Cursor **打开 `split-mcp` 这一层文件夹**，启用 MCP `l2d-split-mcp`（配置在 `split-mcp/.cursor/mcp.json`）
4. 可先让人读 `docs/用户使用指南.md`；助手可 `split_knowledge` `topic=user-guide`
5. 对助手说：拆这个 PSD 绝对路径，按建模部件拆，每层先预览，我确认后再切

## 故障排查

| 现象 | 处理 |
| --- | --- |
| 找不到 Python | 安装 Python 3.10+，重开终端后再运行 `install.cmd` |
| MCP 起不来 | 确认 `.cursor/mcp.json` 里的 python 和 `server.py` 都是本机绝对路径 |
| 提示还没有打开 PSD | 先 `open_psd` |
| 提示未传入 parts | 宿主补部件方案，或配置视觉模型 |
| 重开文件后拆分还在 | 这是默认续做。要从原图重来，给 `open_psd` 传 `reset=true` |
| 保存很慢 | `save_psd` 在逐层压缩，等它写完 |
| 图集不是运行时贴图 | `texture_00.png` 只用于查看拆分结果 |
