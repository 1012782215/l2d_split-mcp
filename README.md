# l2d-split-mcp

标准 MCP 服务：打开分层 PSD，一次只拆一层，产出给建模用的部件层。

宿主可以是 Cursor、Claude Desktop、OpenCode，或其他支持 MCP stdio 的客户端。推理在宿主完成，本进程只执行工具。

拆分目标是建模能单独驱动的部件。已是 `脸`、`眼白`、`前中` 这类单一部件的层，不会再拆。**本 MCP 不自动补画**；`check_split` 在 `modeling_ready` 之外还会返回 **`paint_gap_checklist`（补画清单 + 出图提示词）**。`modeling_ready=true` 只表示拆层红线通过，**不等于**遮挡已补完；未按清单补画就大转头/张嘴仍会露洞。导出的是素材拆分稿，还不是载入用 PSD。

完整接入步骤见 [MCP集成方案.md](MCP集成方案.md)。**只把 `split-mcp` 文件夹发给朋友**时，让对方看 [docs/用户使用指南.md](docs/用户使用指南.md)，助手用 MCP 工具 `split_knowledge` 读同一套拆分知识（不必再装主仓库知识库）。

## 拆箱安装

先安装 Python 3.10 或更高版本，然后双击：

```text
install.cmd
```

安装脚本会创建 `.venv`、安装依赖、按本机路径写出 MCP 配置，并复制操作 skill。

PSD 可以放在任意可读取的路径。把绝对路径交给助手即可，不必先拷进固定目录。

## 启动

安装完成后，优先用虚拟环境：

```text
split-mcp\.venv\Scripts\python.exe split-mcp\server.py
```

也可以运行 `start.cmd`。Cursor 用户打开本项目后，启用 `.cursor/mcp.json` 里的 `l2d-split-mcp`。

可选：复制 `config.example.json` 为 `config.json`，填写视觉模型。不配也能用，这时由宿主给 `split_layer` 传入部件方案。

## 内置知识库

`docs/` 随插件打包，含建模拆分标准（`notes/02-art-split.md`）、给朋友的使用指南、官方载入 PSD 等摘要。MCP 工具 **`split_knowledge`** 供宿主读取（`list` / `read` / `search`）。

## 工具

1. `list_materials` 按需查找 PSD。可传入任意目录；用户已给出路径时可跳过
2. `open_psd` 打开任意可读取的 PSD。默认继续工作副本；`reset=true` 时从原文件重来
3. `analyze_profile` 根据图层分析人设和将启用的校验。先给用户确认，再 `confirmed=true`
4. `list_layers` 分页列出图层壳，并给出 `role` / `needs_split`
5. `preview_layer` 导出单层预览，返回绝对路径
6. `split_layer` 一次拆一层；已是部件则跳过；`confirmed=false` 只预览。方案必须带贴着轮廓的 `polygon`
7. `rename_layer` 把未命名但已是单一部件的层改成建模部件名
8. `hide_layer` 隐藏空层
9. `delete_layer` 删除有像素的备份层、重复层、残留层。Cubism 会导入隐藏层
10. `merge_layers` 把同一部件的线稿、填色、阴影合并成一层。轮廓线跟着对应部件走
11. `check_split` 按已确认人设启用对应红线，并返回 **`paint_gap_checklist`**。`modeling_ready` 为 false 时不能交付；为 true 时仍须按补画清单处理遮挡
12. `split_knowledge` 读内置 `docs/` 拆分知识（给朋友单包分发时用）
13. `save_psd` 保存工作副本，并紧裁图层
14. `export_texture` 把可见部件紧裁后排进 `texture_00.png` 图集，默认 8192×8192，返回绝对路径。排不下时继续写 `texture_01.png`

`split_layer` 的 `parts` 示例：

```json
[{"name": "前中", "group": "前发", "bbox": [1667, 340, 1812, 666], "polygon": [[1700, 360], [1780, 360], [1760, 640]]}]
```

未命名层、试拆名、整眼名、单独轮廓层、左右不对称，都会被拒绝或判失败。原 PSD 只读，拆分只写工作副本和导出文件。

## 冒烟

默认不依赖任何样例 PSD，也不写死本机路径。脚本会自动生成一张很小的测试图，跑通 MCP 握手和拆层流程。

```powershell
.\.venv\Scripts\python.exe tests\smoke_stdio.py
```

若要用自己的 PSD 再测一遍，把绝对路径当作参数即可：

```powershell
.\.venv\Scripts\python.exe tests\smoke_stdio.py "D:\your\file.psd"
```
