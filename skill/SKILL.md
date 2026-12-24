---
name: l2d-split-mcp
description: Operates the l2d-split-mcp Live2D splitting MCP. Use when the user asks to split a PSD, 拆图, 拆分图层, open_psd, split_layer, merge_layers, check_split, export texture_00.png, or use this project's split MCP.
---

# l2d-split-mcp 操作

本 MCP 只执行拆分。推理在宿主完成。拆分目标是建模能单独驱动的部件层，不是矩形碎块。

本工具是独立项目，与 Live2D Inc. 无官方关系。只处理用户有权使用的 PSD。版权与商标说明见仓库根目录 `NOTICE.md`。

专业拆分标准：调用 **`split_knowledge`**（`action=read`, `topic=art-split`），或人读 `docs/notes/02-art-split.md`。人设校验见 `topic=character-profiles`。给第一次使用者：`topic=user-guide`。

## 知识库工具

- `split_knowledge` `action=list`：内置文档目录（标准、官方摘要、集成方案）
- `action=read` + `topic=user-guide|art-split|official-import|…`
- `action=search` + `query=…`：在 `docs/` 与 README 里搜关键词

不确定部件该不该拆、两份 PSD 区别、载入前检查项时，**先 read 再拆**。

## 固定流程

1. 用户已经给出 PSD 路径时，直接 `open_psd`。路径可以在任意目录。
2. 需要找文件时再 `list_materials`，可传入用户提到的目录。
3. `open_psd` 默认接着工作副本。要从原文件重来时传 `reset=true`。
4. 立刻 `analyze_profile`，把画幅、体型、将启用/跳过的校验给用户看。用户确认后 `confirmed=true`；判断错了就改 `framing`/`body` 或 `disable_checks`。人设标准可读 `split_knowledge` `topic=character-profiles`。
5. `list_layers`，看 `role`、`needs_split`、`needs_merge`。
6. 对 `needs_split=true` 的层调用 `preview_layer`。
7. `split_layer` 且 `confirmed=false`，把预览路径和方案给用户看。
8. 用户确认后，同样参数再调一次，`confirmed=true`。
9. 一层完成后再拆下一层。
10. 未命名但已经是单一部件的层，用 `rename_layer` 改成建模部件名，不要硬拆。
11. 空层用 `hide_layer` 隐藏。有像素的备份层、重复层、残留层用 `delete_layer` 删除，不能只隐藏。
12. 同一部件的线稿、填色、阴影用 `merge_layers` 合并。先 `confirmed=false`，用户确认后再 `confirmed=true`。
13. 全部完成后必须 `check_split`。`modeling_ready=true` 只表示拆层红线通过。必须把返回的 **`paint_gap_checklist`** 交给用户（含 `when` / `what` / `bbox` / `prompt_zh` / `prompt_en`）。**未按清单补画就大转头/张嘴会露洞**；本 MCP 不自动补画。若用户有其他图像 MCP，可用清单提示词生成透明底补丁贴回对应部件层。
14. 红线未过见 `violations`。动物、龙、半身不要按人形全身清单去改。
15. 然后 `save_psd`，再 `export_texture` 生成 `texture_00.png`。交付时同时给补画清单和确认后的人设，不要让用户自己猜。

一次只拆一层。没有用户确认，不要把 `confirmed` 设为 true。

## 怎么判断要不要拆

- `role=part` 且 `needs_split=false`：已经是单一部件，跳过。
- `role=mixed`：整层里有多个可动部件，要拆。
- `role=paint` 或 `needs_merge=true`：线稿、填色、阴影、轮廓碎层。先按部件切开，再 `merge_layers` 合并回对应部件。不要把绘画碎层再切成矩形，也不要把轮廓单独留成可动层。
- `role=background`：跳过。
- 未命名层，包括 `图层xx`，一律按混层处理，必须拆完并改成建模部件名。

建模最低要能分开：左右眼的睫毛、眼珠、眼白；眉和鼻；上唇、下唇、口腔；完整脸；前发、侧发、后发；脖子、躯干、手臂。左右对称部件分开。图层要紧裁到部件。

衣服、头发、脸的轮廓线属于该部件，必须跟着填色走。丝带、领饰、项链、会晃的裙片可以单独拆。

## 部件方案

`parts` 每项：

```json
{"name": "前发", "group": "头发", "bbox": [left, top, right, bottom], "polygon": [[x, y], [x, y]]}
```

- `polygon` 必填，且要贴着部件轮廓。多边形切开只扩 2 像素边缘，避免把整团头发或脸轮廓吞进一层。
- 只给矩形会被拒绝。
- 结果名必须是建模部件名，例如 `眼白L`、`前发`、`外套L`。禁止 `试拆块`、`图层12`、`眼L`、`外套线`。
- 左右成对部件必须一次拆出两侧，尺寸不能差出一截。
- 切完后的剩余像素会进 `未分配`。有 `未分配` 就不能交付。
- 缺补：`check_split` 的 `paint_gap_checklist`；`split_layer` 预览里的 `gap_hints` 只是粗提示。不要自动补画。

## 合并线稿

`merge_layers` 参数：

```json
{"layer_ids": ["L12", "L13"], "name": "外套L", "group": "衣服", "confirmed": false}
```

同一部件的填色、线稿、阴影合成一层后，结果名用部件名。

## 会话里容易踩的坑

- 原 PSD 只读，不要写回用户给的源文件。
- 工具返回的都是绝对路径。把路径交给用户，不要在对话里反复贴大图。
- 预览是透明底加棋盘格。PSD 层本身是透明的。
- 再次 `open_psd` 同一文件名时，默认继续工作副本。用户要重拆原图，才传 `reset=true`。
- 打开原 PSD，和打开已经导出的拆分稿，是两个会话。继续改拆分稿时，打开拆分稿的绝对路径。
- `save_psd` 会逐层压缩，大文件会慢，等它写完。保存前会把图层紧裁到部件像素。
- 视觉模型可选。没配 `config.json` 时，必须由宿主给出 `parts`。
- `export_texture` 默认输出 8192×8192 的 `texture_00.png`，给查看和对照用。
- `check_split` 的 `modeling_ready` 为 false 时，`save_psd` 和 `export_texture` 仍会写文件，但结果不能当建模可用成品。
- 未命名层、满画布层、线稿阴影碎层、缺左右对称、眼白里还有整眼或中间断开、眼珠带走睫毛或两侧眼白、上眼睑带着眼内填色、脸上留着五官线或耳朵填色、耳朵吞脸或带脸颊填色或留灰残片、头发残片、前发吞侧发、侧发平切、手带着头发或衣服、衬衫带手/外套/脖子、外套带衬衫、项链带皮肤、脖子断开或留项链轮廓、空部件、脸盖住五官、隐藏残留层，都会让检查失败。不要只看图集好不好看。

## 交付时告诉用户

- 拆分稿 PSD 的绝对路径
- `texture_00.png` 的绝对路径
- `check_split` 是否通过，以及 **`paint_gap_checklist` 补画清单**（必须；含出图提示词）
- 还剩哪些 `remaining_split` / `paint_layers` / `未分配`
- 下一步若要进 Cubism，还需要补遮挡；线稿填色应已合并
