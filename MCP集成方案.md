# l2d-split-mcp 集成方案

这份方案说明如何把本仓库接到 MCP 客户端。宿主负责看图和出方案，MCP 负责打开 PSD、切层、保存和导出图集。

本项目是独立工具，与 Live2D Inc. 无隶属、赞助或官方认可关系。版权与商标说明见 [NOTICE.md](NOTICE.md)。

给人看的最短步骤见 [好友必读.txt](好友必读.txt) 和 [README.md](README.md)。操作细节见 [docs/用户使用指南.md](docs/用户使用指南.md)。

## 目标

拿到本仓库后，应能做到：

1. 双击 `install.cmd`
2. 用 Cursor 打开本仓库根目录
3. 启用 MCP `l2d-split-mcp`
4. 把 PSD 路径告诉助手，按一层一层拆

不要求安装特定 Python 发行版，也不要求手改本机绝对路径。

## 角色分工

| 角色 | 做什么 |
| --- | --- |
| 用户 | 给出 PSD 路径、确认人设、确认每一层怎么拆、决定是否重来 |
| 宿主模型 | 看图层分类和预览，给出部件方案，调用 MCP |
| `l2d-split-mcp` | 读写工作副本，切层，保存 PSD，导出 `texture_00.png` |
| `skill/SKILL.md` | 约束调用顺序、确认步骤和交付内容 |
| `split_knowledge` + `docs/` | 内置拆分标准、人设校验说明和用户指南 |

## 安装后生成什么

`install.ps1` 会：

1. 寻找 Python 3.10+
2. 在 `.venv` 创建虚拟环境并安装依赖
3. 确保 `workspace/` 存在。`material/` 只是可选的方便目录，不是打开文件的前提
4. 按当前机器路径写出：
   - `.cursor/mcp.json`
   - `hosts/cursor.mcp.json`
   - `hosts/claude_desktop_config.json`
   - `hosts/opencode.json`
5. 把 `skill/SKILL.md` 复制到 `.cursor/skills/l2d-split-mcp/`
6. 做一次 MCP initialize 握手

启动命令优先使用 `.venv/Scripts/python.exe`。`start.cmd` 也按这个顺序找解释器。

仓库里自带的 `hosts/*.json` 在安装前只是占位，必须先运行 `install.cmd`。

## 宿主接入

### Cursor

安装后已有 `.cursor/mcp.json`。打开本仓库根目录，到 MCP 设置里启用 `l2d-split-mcp`。

### Claude Desktop

把 `hosts/claude_desktop_config.json` 里的 `l2d-split-mcp` 段合并进 Claude 的 MCP 配置，然后重启 Claude。

### OpenCode

把 `hosts/opencode.json` 合并进 OpenCode 配置。

### 其他 stdio 客户端

```text
<仓库根目录>/.venv/Scripts/python.exe <仓库根目录>/server.py
```

环境变量建议带上：

- `PYTHONUNBUFFERED=1`
- `PYTHONIOENCODING=utf-8`
- `L2D_WORKSPACE_DIR=<仓库根目录>/workspace`
- `L2D_MATERIAL_DIR` 可选，只作为额外搜索目录

服务走标准 MCP stdio，消息用 `Content-Length` 帧。

## 工具顺序

1. 用户已经给出 PSD 路径时，直接 `open_psd`。需要找文件时再 `list_materials`
2. `open_psd`。默认继续上次工作副本；`reset=true` 才从原文件重来
3. `analyze_profile` 分析人设和校验开关，给用户确认后再 `confirmed=true`
4. `list_layers` 看 `role` / `needs_split`
5. `preview_layer` 导出单层预览，返回绝对路径
6. `split_layer`，`confirmed=false` 只预览。方案必须带 `polygon`
7. 用户确认后，同样参数再调 `split_layer`，`confirmed=true`
8. 重复 4 到 7，一次一层
9. 未命名但已是单一部件的层用 `rename_layer` 改名
10. 空层用 `hide_layer` 隐藏。有像素的备份层、重复层、残留层用 `delete_layer` 删除
11. 同一部件的线稿、填色、阴影用 `merge_layers` 合并，轮廓跟着部件走
12. `check_split`。只有 `modeling_ready=true` 才能交付拆层稿。同时返回 `profile`、`paint_gap_checklist` 与 `paint_gap_summary`。`modeling_ready=true` 不等于遮挡已补完
13. 向用户交付：`save_psd` 路径、`texture_00.png` 路径、确认后的人设、补画清单
14. `save_psd` 保存拆分稿
15. `export_texture` 生成 `texture_00.png`

没有视觉模型也能用。这时宿主必须自己给出 `parts`。若要让 MCP 代提方案，复制 `config.example.json` 为 `config.json` 并填写接口。不要把填好密钥的 `config.json` 提交或发给别人。

## 拆分标准

以建模能用为准。见 `docs/notes/02-art-split.md` 和 `docs/notes/07-character-profiles.md`，宿主用 `split_knowledge` 读取：

- 先分析人设，再决定启用哪些校验。动物、非人、半身不要套人形全身清单
- 已是单一部件的层跳过
- 混层拆成可动部件，左右分开，紧裁
- 未命名层必须拆完并改成建模部件名
- `polygon` 必填，切开只扩 2 像素边缘
- 衣服、头发、脸的轮廓线合并回对应部件，不能单独当可动层
- 剩余像素进入 `未分配`。有未分配就不能交付
- 缺补不自动画：`check_split` 返回 `paint_gap_checklist`
- `check_split` 未通过时，导出物只能查看，不能当建模可用成品
- 导出物是素材拆分稿和查看用图集，还不是载入用 PSD

## 故障排查

| 现象 | 处理 |
| --- | --- |
| 找不到 Python | 安装 Python 3.10+，重开终端后再运行 `install.cmd` |
| MCP 起不来 | 先运行 `install.cmd`，确认 `.cursor/mcp.json` 里的路径是本机路径 |
| 提示还没有打开 PSD | 先 `open_psd` |
| 提示未传入 parts | 宿主补部件方案，或配置视觉模型 |
| 重开文件后拆分还在 | 这是默认续做。要从原图重来，给 `open_psd` 传 `reset=true` |
| 保存很慢 | `save_psd` 在逐层压缩，等它写完 |
| 图集不是运行时贴图 | `texture_00.png` 只用于查看拆分结果 |

## 版权与商标

详见 [NOTICE.md](NOTICE.md)。请只接入并处理你有权使用的 PSD。
