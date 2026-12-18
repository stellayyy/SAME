# SAME 2026-12-18 发布验证

本次从 `12.11/SAME-main` 同步最新客户端，构建新的 `SAME.Client.exe`，并按照核对清单精简仓库。开发目录及本机原始数据保留。

## 本次软件成果

- 属性与栅格任务提供带宽区间探索，位于具体任务的指标下方。属性使用米，栅格使用奇数像元窗口；局部指标使用统一色标生成 GIF。
- 可视化包含“拉帘对比”和“带宽变化”；支持 GIF 加载、切换和可见失败提示。
- GIF 标题独占一行靠左、生成按钮居右，参数网格排列。
- 预处理属性工具在左，栅格与几何在右上下相邻，间隔 8px；窄屏单列。
- 同步保留已有项目打开、新建任务、参数沿用、多格式属性处理、地图定位/英文显示及透明背景等成果。

## 本次实际验证（2026-12-18）

| 检查 | 结果 | 证据 |
| --- | --- | --- |
| .NET Release 构建 | 0 警告、0 错误 | [build.json](build.json) |
| 全格式处理、NumPy 数值对照、旧项目重载、真实 GeoJSON/KML 配对 GWR | 119 通过，0 失败 | [results](classification/results.json) |
| 分类与页面路由 | 13 通过，0 页面脚本异常 | [results](classification-ui/results.json) |
| 属性/栅格完整带宽 GIF 与全无效值拒绝 | 3 通过，0 失败 | [results](bandwidth-verified/results.json)、[属性 GIF](bandwidth-verified/attribute.gif)、[栅格 GIF](bandwidth-verified/raster.gif) |
| 排版、GIF 实际解码与切换、加载失败反馈、窄屏 | 6 通过，0 页面脚本异常 | [results](ui/results.json) |

属性 GIF 使用真实 Atlanta GeoJSON/KML 的 HR7983/HR8995，FIPS 连接，EPSG:26916，100000/200000/300000 米。栅格使用明确标注的合成 20×20 输入，3/5/7 像元窗口及局部 MAE。两份 GIF 均为 900×600、三帧，Pillow 逐帧读取和 Chrome 显示实际解码通过。

首次新增 GIF 验证脚本使用了不符合接口的 `band1` 字符串，错误明确发生于 `int()` 波段解析；将测试参数改为 `1` 后重跑通过，未为该测试错误修改产品算法。

页面自动化使用 Chrome，未自动操作 Windows 原生 WebView2 对话框。本次未重新运行完整历史 317 项产物审计，未做 12GB 大数据、所有指标/驱动组合或高并发性能承诺。旧报告的 12-08/12-12/12-14/12-15 日期与结果保留原义。

## 构建标识与回退

- EXE 大小：51,257,942 字节。
- EXE SHA256：`892eb105b656013d13429bcbdb08986ead8047493e96faf9bc5d981ef32bcd11`。
- 源码/内嵌宿主一致性见 [build.json](build.json)；53 个 Python 文件、6 个 JavaScript 文件的语法检查、49 个最新业务文件逐字节一致性、127 个本地报告链接及页面资源检查见 [repository-checks.json](repository-checks.json)。
- [仓库精简与恢复](../../repository-audit/archive-20261218.md)；软件更新和仓库清理分开提交，可单独撤销清理提交。
