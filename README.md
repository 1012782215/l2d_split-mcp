# l2d-split-mcp

面向 Live2D® Cubism 建模前拆分的 MCP。打开分层 PSD，一次只拆一层，产出给建模用的部件层。

本项目是独立工具，与 Live2D Inc. 无隶属、赞助或官方认可关系。Live2D、Cubism 及相关名称是 Live2D Inc. 的商标。完整说明见 [NOTICE.md](NOTICE.md)。

宿主可以是 Cursor、Claude Desktop、OpenCode，或其他支持 MCP stdio 的客户端。看图和出方案由宿主完成，本进程只执行工具。

本仓库可以单独使用，不附带样例人设图。请只处理你有权使用的 PSD。PSD 放在任意可读取路径即可。

## 先看哪份说明

| 文档 | 给谁看 | 内容 |
| --- | --- | --- |
| [好友必读.txt](好友必读.txt) | 第一次拿到仓库的人 | 最短安装和开口方式 |
| [docs/用户使用指南.md](docs/用户使用指南.md) | 实际操作的人 | 安装、对助手怎么说、流程、补画、冒烟 |
| [MCP集成方案.md](MCP集成方案.md) | 要接到客户端的人 | Cursor / Claude / OpenCode 接入、工具顺序、排错 |
| [docs/notes/02-art-split.md](docs/notes/02-art-split.md) | 助手或建模的人 | 建模能用的拆分标准 |
| [docs/notes/07-character-profiles.md](docs/notes/07-character-profiles.md) | 助手 | 先判断人设，再决定启用哪些校验 |
| [NOTICE.md](NOTICE.md) | 所有人 | 非官方声明、文档版权、商标和素材责任 |

助手也可以调用 `split_knowledge` 读取同一套内置文档。

## 这个工具做什么、不做什么

- 做：打开 PSD、按部件拆层、合并线稿填色、检查拆分结果、保存拆分稿、导出查看用图集。
- 不做：自动补画、直接生成 Live2D Cubism 载入用 PSD、改写你给的原始 PSD。
- `modeling_ready=true` 只表示当前人设下的拆层红线通过，不等于遮挡已经补完。大转头、张嘴前仍要按 `paint_gap_checklist` 补画。

## 安装

1. 安装 [Python 3.10+](https://www.python.org/downloads/)，勾选加入 PATH。
2. 双击 `install.cmd`。
3. 用 Cursor 打开**本仓库根目录**，启用 MCP `l2d-split-mcp`。
4. 把 PSD 的绝对路径告诉助手。

安装脚本会创建 `.venv`、安装依赖、按本机路径写出 MCP 配置，并复制操作 skill。不需要手改绝对路径。

可选：复制 `config.example.json` 为 `config.json`，填写视觉模型。不配也能用，这时由宿主给 `split_layer` 传入部件方案。`config.json` 含密钥，不要提交到仓库。

## 启动

安装完成后：

```text
.\.venv\Scripts\python.exe .\server.py
```

也可以运行 `start.cmd`。

## 建议流程

1. `open_psd`
2. `analyze_profile`，确认人设和将启用的校验
3. `list_layers` → `preview_layer`
4. `split_layer`：先 `confirmed=false` 预览，确认后再 `confirmed=true`
5. 一次只拆一层；未命名层改成建模部件名
6. 线稿、填色、阴影用 `merge_layers` 合并回对应部件
7. `check_split` → `save_psd` → `export_texture`
8. 交付拆分稿、`texture_00.png`、确认后的人设、补画清单

对助手可以直接说：

```text
用 l2d-split-mcp 拆这个 PSD：<绝对路径>
先分析人设给我确认。按建模部件拆，每层先预览，我确认后再切开。
拆完做检查，把结果、补画清单和导出路径给我。
```

## 工具

1. `list_materials` 按需查找 PSD。用户已给出路径时可跳过
2. `open_psd` 打开任意可读取的 PSD。默认继续工作副本；`reset=true` 时从原文件重来
3. `analyze_profile` 分析人设和校验开关。先给用户确认，再 `confirmed=true`
4. `list_layers` 分页列出图层壳，并给出 `role` / `needs_split`
5. `preview_layer` 导出单层预览，返回绝对路径
6. `split_layer` 一次拆一层；已是部件则跳过。方案必须带贴着轮廓的 `polygon`
7. `rename_layer` 把未命名但已是单一部件的层改成建模部件名
8. `hide_layer` 隐藏空层
9. `delete_layer` 删除有像素的备份层、重复层、残留层
10. `merge_layers` 把同一部件的线稿、填色、阴影合并成一层
11. `check_split` 按已确认人设检查，并返回补画清单
12. `split_knowledge` 读取内置 `docs/`
13. `save_psd` 保存工作副本，并紧裁图层
14. `export_texture` 导出查看用 `texture_00.png`

`split_layer` 的 `parts` 示例：

```json
[{"name": "前发", "group": "头发", "bbox": [20, 10, 80, 70], "polygon": [[24, 14], [76, 14], [70, 66], [28, 66]]}]
```

原 PSD 只读。工作副本和导出文件默认写在 `workspace/`。

## 冒烟

默认不依赖样例 PSD，也不写死本机路径。脚本会自动生成一张很小的测试图。

```powershell
.\.venv\Scripts\python.exe tests\smoke_stdio.py
```

若要用自己的 PSD 再测一遍：

```powershell
.\.venv\Scripts\python.exe tests\smoke_stdio.py "D:\path\to\file.psd"
```

## 版权与商标

详见 [NOTICE.md](NOTICE.md)。`docs/reference/` 中的官方手册摘要只保留要点和原文链接，原文版权归 Live2D Inc.。
