# 版权与商标说明

## 非官方声明

`l2d-split-mcp` 是独立工具，与 Live2D Inc. 无隶属、赞助、合作或官方认可关系。

Live2D、Live2D Cubism 及相关名称、标志是 Live2D Inc. 的商标或注册商标。本仓库使用这些名称，只为说明本工具处理的是面向 Live2D Cubism 建模前的 PSD 拆分，不表示官方出品或官方推荐。

商标用法参考：[Live2D Logo and Guidelines](https://www.live2d.jp/en/brand/)。

## 本仓库包含什么

- 本仓库的代码、操作说明和整理笔记，由本仓库作者维护。
- 本仓库不附带样例人设图、官方示例模型、Cubism SDK / Core、官方 Photoshop 脚本，也不附带 Live2D 官方手册原文。
- `docs/reference/` 里的三份文件是官方手册的阅读摘要，并保留原文链接。原文版权归 Live2D Inc. 所有。需要核对细节时，请打开对应官方页面。
- `docs/notes/` 是综合官方公开资料和制作经验整理的工作笔记，不能替代官方手册。

官方手册入口：

- [关于素材拆分](https://docs.live2d.com/zh-CHS/cubism-editor-manual/divide-the-material/)
- [如何制作载入 PSD](https://docs.live2d.com/zh-CHS/cubism-editor-manual/reimport-psd/)
- [创建 PSD 的注意事项](https://docs.live2d.com/zh-CHS/cubism-editor-manual/precautions-for-psd-data/)

## 使用者责任

请只打开、拆分和转发你有权使用的 PSD、预览图和导出结果。本工具不检查素材授权。

导出物是素材拆分稿和查看用图集，还不是 Live2D Cubism 载入用 PSD。后续导入 Editor、使用官方示例数据或发布模型时，仍须遵守你自己的 Live2D Cubism 许可，以及对应素材的版权和使用条件。

官方示例角色名若出现在笔记中，只用于区分人设类型。本仓库不提供这些角色的立绘、PSD 或模型。

## 第三方库

运行依赖见 `requirements.txt`：Pillow、numpy、httpx。它们各自遵循原项目许可证，安装时从原发布渠道获取。

## 本仓库代码许可

本仓库目前没有单独发布开源许可证。未另行书面授权前，代码和本仓库原创文档的权利由作者保留。
