> 2026-12-18 整理：以下为 2026-12-08 历史结果。完整重复工程、大型 XLSM 和旧恢复脚本已归档；正式摘要、来源许可、小样例和关键输出保留。历史工程清单不能直接当作新克隆可打开项目；全量审计需先恢复。[归档与恢复](../repository-audit/archive-20261218.md)。

# SAME 真实地理文件预处理与交叉验证试验报告

日期：2026-12-08（Asia/Shanghai）。工作目录：SAME-main。

**10 种格式 × 每种 2 份在线真实文件 = 20 个案例，最终完整复验 20/20 通过；36/36 次分析成功。**

完整报告含诊断证据、数据链接、全部结果与图片：[打开 report.html](report.html)。逐项清单：[experiment-results.csv](experiment-results.csv)；原件摘要：[sources.csv](sources.csv)。

## 逐种格式结果

| 格式 | 两份数据 | 有效记录数 | 全流程 | 结果 |
|---|---|---|---|---|
| .shp | GeoDa Atlanta / GeoDa Houston | 90 / 52 | 缺失筛选 → 几何修复 → 投影 → 预览 → 几何比较 + 全局属性 + GWR | 2 / 2 通过 |
| .gpkg | GeoDa Atlanta / GeoDa Houston | 90 / 52 | 缺失筛选 → 几何修复 → 投影 → 预览 → 几何比较 + 全局属性 + GWR | 2 / 2 通过 |
| .geojson | GeoDa Atlanta / GeoDa Houston | 90 / 52 | 缺失筛选 → 几何修复 → 投影 → 预览 → 几何比较 + 全局属性 + GWR | 2 / 2 通过 |
| .kml | GeoDa Atlanta / GeoDa Houston | 90 / 52 | 缺失筛选 → 几何修复 → 投影 → 预览 → 几何比较 + 全局属性 + GWR | 2 / 2 通过 |
| .kmz | NOAA Irma 预报锥 / NOAA Irma 风圈 | 1 / 18 | 缺失筛选 → 几何修复 → 投影 → 预览 → 几何比较 | 2 / 2 通过 |
| .gml | OS HW 建筑 / OS HT 建筑 | 3 / 67 | 缺失筛选 → 几何修复 → 投影 → 预览 → 几何比较 | 2 / 2 通过 |
| .csv | GeoDa Atlanta / GeoDa Houston | 90 / 52 | 缺失筛选 → 全局属性比较 | 2 / 2 通过 |
| .xlsx | GeoDa Atlanta / GeoDa Houston | 90 / 52 | 缺失筛选 → 全局属性比较 | 2 / 2 通过 |
| .xls | 世界银行总人口 / 世界银行城镇人口 | 265 / 265 | 结构整理 → 缺失筛选 → 全局属性比较 | 2 / 2 通过 |
| .xlsm | 英国分区能源统计 / 英国 TAG 交通成本 | 437 / 15 | 结构整理 → 缺失筛选 → 全局属性比较 | 2 / 2 通过 |

## 方法与成功标准

- 实际调用客户端 JSON 桥接子进程：导入 → 预处理 → 预览（矢量）→ 属性/几何分析 → 图件/报告 → 保存及重载项目。
- 完整试验：16 次全局属性、12 次几何、8 次 GWR；216 个唯一产物均非空。独立 NumPy 核对误差/回归/相关；Spearman 单独复核；GWR 结果核对有限值、记录数与跨格式一致性。
- 补充：7/7（唯一键 2、带宽搜索 1、复杂 Excel 3、非法布局 1）；R 边界 4/4（含 2 个预期拒绝）；已有人工预处理回归 89/89；最终审计 317/317 断言。不同组不相加为独立数据案例。
- 原始 20 个主输入的 SHA256 前后不变；client-host.json 的构建前后哈希相同；项目保存在独立目录。

## 已定位并修复的产品问题

### 复杂 Excel 结构与默认读表不一致

- 证据：原始能源工作簿默认首行不是表头，筛选 2007/2008 报“字段不存在”；预览曾读活动表 Cover Page，分析读第一表。
- 最小验证：只检查工作簿的工作表和前几行；指定 Raw Data / 第 5 行表头 / 第 8 行起始后字段与数据出现。
- 方案 1：共享只读 Excel 读取器；新增“表格结构整理”与工作表/行列参数；统一默认第一表、第一行表头。
- 风险：需要用户明确复杂布局；多行表头/公式重算未自动推断；保留原工作簿，结果写 CSV。
- 证据文件：[diagnosis/excel-root-cause.json](diagnosis/excel-root-cause.json)

### KML 三维面无法进入 sp

- 证据：KML 为 XYZ POLYGON；as(..., "Spatial") 报 sp 不支持该类 Z/M 面。
- 最小验证：同一份几何仅对建模副本执行 st_zm，转换立即成功；X/Y 坐标、属性及 90 行均不变。
- 方案 1：GWR 和带宽搜索在二维建模副本上去 Z/M。
- 风险：这是二维 GWR；高程不参与距离或模型。原件、预处理数据与最终 Z 型 SHP 保留 Z。
- 证据文件：[diagnosis/z-dimension-control.json](diagnosis/z-dimension-control.json)

### KML 数值属性被读取为文本

- 证据：两个 HR 字段在 R 中为 character，gwss 报 requires numeric/complex matrix/vector arguments。
- 最小验证：仅将分析字段转 numeric 后，同几何同值 90 条的 gwss 成功；没有新增缺失。
- 方案 1：两个 R 入口统一转换所选字段，非有限值置 NA，再共同筛选样本。
- 风险：不可转换的选定字段值会被剔除，返回 dropped 数量；全无效时明确拒绝，不产生伪结果。
- 证据文件：[diagnosis/numeric-type-control.json](diagnosis/numeric-type-control.json)

### 三维 SHP 导出被静默忽略

- 证据：完整检查发现 status=success 但 output_shp 为空；旧 tryCatch 把导出错误变为 FALSE。
- 最小验证：相同 XYZ 面默认导出失败，增加 SHPT=POLYGONZ 后成功、重读为 90 行；转 XY 也成功。采用保留 Z 的方案。
- 方案 1：按几何类型显式提供 Z 型 SHPT，并将导出失败作为带路径的可读错误上报。
- 风险：SHP/DBF 仍有 10 字符字段名、长文本截断与日期类型限制；保留完整 GPKG/JSON；本轮 Z 导出实测为面。
- 证据文件：[diagnosis/shp-export-native-locale.log](diagnosis/shp-export-native-locale.log)

## 结果摘录

- Atlanta：90 条；全局 R²≈0.431318；局部 R² 中位数 0.5070。
- Houston：52 条；全局 R²≈0.245367；局部 R² 中位数 0.3741。
- 12 个几何案例：中位 IoU=1、双向匹配率=1；包括 OS 3/67 个建筑及 NOAA 1/18 个预报面。
- 世界银行两个 XLS：269 默认读取行 → 266 正式数据行 → 265 有效；能源 XLSM：464 → 458 → 437；TAG XLSM：15 条。
- 带宽搜索 30/35/40，按 AICc 选择 40；跨文件唯一键分别匹配 90/52 条。

## 未实现与限制

- 本次“一致性比较”不是预测留出/折叠交叉验证。原几何与处理后几何的比较只能证明转换一致性，不能证明独立来源精度。
- 20 个原生文件包含同一 GeoDa 数据的多格式表达，不是 20 份独立观测集。
- GML 只覆盖默认 Building 第一层；GML/KMZ 仅做适配的几何分析。未实现多图层选择、三维 GWR、所有局部指标独立数值证明。
- XLSM 不运行宏或重算公式；复杂布局需指定范围。国家数据含汇总行；交通成本关系受定义约束；不能据高 R² 声称独立验证效果。
- SHP/DBF 有字段名/长文本/日期限制，保留 GPKG 和 JSON 作为完整数据。
- 未覆盖超大文件/12GB、栅格 GeoTIFF 或逐按钮桌面 UI；本轮构建成功（0 警告、0 错误）与语法检查不等同于全面界面验收。

## 修改和撤销

修改 5 个现有产品源文件，新增 core/io/excel.py，并重新构建 SAME.Client.exe。详细清单：[product-changes.json](product-changes.json)；差异：[product-changes.patch](product-changes.patch)。

默认只预览恢复清单；需要恢复时关闭客户端，在以下命令末尾添加 `-Apply`。脚本会先备份当前版本再恢复本轮之前的源文件和 exe，新增 helper 移入备份，不删除试验或用户项目；实际恢复未执行。

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File docs\real-data-verification\restore-round.ps1
```

## 复现

```powershell
# 在 SAME-main 中运行，给每次验证使用新的目录。
.\.venv\Scripts\python.exe -X utf8 -u tools\verify_real_workflow.py --out docs\real-data-verification\rerun-01
.\.venv\Scripts\python.exe -X utf8 -u tools\verify_real_supplement.py --out docs\real-data-verification\supplement-rerun-01
.\.venv\Scripts\python.exe -X utf8 -u tools\verify_gwr_text_fields.py --out docs\real-data-verification\edge-rerun-01
.\.venv\Scripts\python.exe -X utf8 -u tools\audit_real_workflow.py
.\.venv\Scripts\python.exe -X utf8 tools\generate_real_data_report.py
```

完整试验项目：[project.same.json](final-20261208/project/project.same.json)。保留失败诊断与最终成功证据，重复运行使用新目录；审计/报告生成脚本引用固定最终证据。报告 HTML 已在浏览器查看，59 个本地引用均可解析。

## 环境

```json
{
  "python": "3.13.7 (tags/v3.13.7:bcee1c3, Aug 14 2025, 14:15:11) [MSC v.1944 64 bit (AMD64)]",
  "platform": "Windows-11-10.0.22000-SP0",
  "numpy": "2.5.5",
  "pandas": "3.1.2",
  "geopandas": "1.2.1",
  "shapely": "2.2.0",
  "pyogrio": "0.13.0",
  "gdal": [
    3,
    12,
    4
  ],
  "pyproj": "3.8.0",
  "R": "R version 4.5.3 (2026-03-11 ucrt)",
  "sf": "1.1.1",
  "GWmodel": "2.4.1",
  "sp": "2.2.1",
  "jsonlite": "2.0.0"
}
```
