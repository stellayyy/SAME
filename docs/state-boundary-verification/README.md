> 2026-12-18 整理：正式历史组为 verified-20261212，保留 11 项页面审计及面积指标、手动步骤、来源与截图。 [结果入口](verified-20261212/results.json)。重复完整工程已转本机归档，本文原有日期与验收结论不变。[归档与恢复](../repository-audit/archive-20261218.md)。

# GeoJSON / KML 两组真实州界数据试验

本目录是独立试验及证据，不改变客户端生产代码，不修改原始下载文件。

## 本次完整通过的结果

- 完整报告与手动步骤：`verified-20261212/手动操作与试验报告.md`。
- 可在浏览器查看的报告及真实页面截图：`verified-20261212/report.html`。
- GeoJSON项目：`verified-20261212/geojson/project`。
- KML项目：`verified-20261212/kml/project`。
- 可手动导入的输入：两个组目录下各自的 `prepared` 文件夹。
- 运行结果及来源：`results.json`、`source-manifest.json`、`diagnosis.json`。
- 页面检查：`ui-results.json`，11项通过、0个页面错误；只模拟原生文件选择返回值。
- 最终复核：`final-audit.json`，包括局部输出取值/行数、项目重开及原件哈希保护。

## 实验含义

Natural Earth 对 geoBoundaries、US Census 对 GADM，两组各匹配美国本土48州和华盛顿特区，共49单元。
原始文件是边界数据，不具备共有的人口/GDP观测字段。本次显式生成等面积边界面积字段进行属性一致性分析，不是人口/GDP精度验证、留出法预测验证或细尺度科学结论。

## 发现并核验的数据问题

- geoBoundaries 的 South Dakota 代码为 `SU-SD`：只对已核验的名称/代码组合在派生文件中规范为 `SD`。
- GADM原始发布KML字段标签错位，实际州名在 `GID_0`、ISO代码在 `CC_1`：从原始XML和源压缩包逐字节核验后显式映射。
- Natural Earth 的 `area_sqkm` 是占位零，不能直接用于此分析。
- 试验报告脚本曾将R返回的字符串中位数直接做浮点格式化，已修正为仅显示时转数值；未改算法。

## 复现与撤销

在SAME-main根目录运行 `tools/verify_state_boundary_pairs.py`，始终新建输出目录并保留失败证据。
页面检查使用 `tools/verify_state_boundary_pairs_ui.cjs`，参数为已完成的结果目录；需本机Chrome和Playwright。

`run-*`为前期诊断/报告脚本调试证据，并非最终交付项目。以`verified-20261212`为准。
撤销本次试验时关闭试验项目，移走本目录及上述两个新增试验脚本即可；原始四份文件、历史项目与客户端可执行文件无需回滚。
