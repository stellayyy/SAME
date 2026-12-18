# 软件文档与验证材料

| 用途 | 入口 | 适用范围 |
| --- | --- | --- |
| 当前发布及本次验证 | [2026-12-18](releases/20261218/README.md) | 最新构建、119 项处理检查、GIF 与页面检查 |
| 仓库清理执行结论 | [清单](repository-audit/SAME仓库精简核对清单.md) | 已执行动作、原因、历史核对原文 |
| 归档/撤销恢复 | [说明](repository-audit/archive-20261218.md) | 大文件去向、SHA256、完整历史审计前提 |
| 最小输入与代表性输出 | [小样例](examples/README.md) | 重新导入或脚本重建工程 |
| 真实数据多格式验证 | [报告](real-data-verification/report.md) | 2026-12-08 历史 20 案例/36 分析及 317 项审计 |
| 多格式分类与预处理 | [分类](classification-verification/README.md) / [预处理](preprocessing-verification/README.md) | 历史最新组 119/119 与 89/89，含早期失败记录 |
| 州界配对与手动试验 | [报告](state-boundary-verification/README.md) | 面积一致性，不能解释为人口或 GDP 产品精度 |
| 拉帘对比 | [报告](swipe-verification/README.md) | 真实栅格/空间属性图层显示 |
| 地图、语言及透明背景 | [报告](map-language-verification/README.md) | 轻量最终验收证据保留 |
| 算法来源 | `algorithm-reference/` | 原型参考，运行代码是 `core/algorithms/` |

现在几何任务仅接收 SHP；其他空间矢量按属性数据处理。属性任务仍支持读取 SHP 数值字段。历史真实数据试验的旧业务分类不代表当前功能承诺。

仓库保留源码、最新 EXE、构建安装脚本、必要验证材料与小样例；大型重复工程、旧二进制、非软件学术报告、虚拟环境和本机缓存不属于最新源码下载内容。历史大文件仍在 Git 历史；只要最新版请使用 ZIP 或新建浅克隆。
