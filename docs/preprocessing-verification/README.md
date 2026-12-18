> 2026-12-18 整理：最近历史基准为 89/89，保留早期失败摘要及 KML 空几何用例；重复 fixtures 改用 ../classification-verification/run-20261212-104721/fixtures/。 [结果入口](run-20261212-102310/results.json)。重复完整工程已转本机归档，本文原有日期与验收结论不变。[归档与恢复](../repository-audit/archive-20261218.md)。

# 多格式预处理试验交付说明

验证日期：2026-12-08。代码目录：`SAME-main`。最终结果：**89 项通过，0 项失败**。

## 已实现与验证方式

新增可重复运行的试验脚本 `tools/verify_preprocessing.py`，从同一份数据生成真实格式文件，经客户端实际使用的 `client_bridge.py` 导入与预处理接口运行，再独立读取输出、核对结果和重载项目。没有修改用户已有项目。

| 输入格式 | 导入与字段 | 缺失值筛选 | 唯一键匹配 | 自交修复及空几何清理 | 坐标系转换 | 连续处理、重载 |
| --- | --- | --- | --- | --- | --- | --- |
| .shp | 通过 | 通过 | 通过 | 通过 | 通过 | 通过 |
| .gpkg | 通过 | 通过 | 通过 | 通过 | 通过 | 通过 |
| .geojson | 通过 | 通过 | 通过 | 通过 | 通过 | 通过 |
| .kml | 通过 | 通过 | 通过 | 通过 | 通过 | 通过 |
| .kmz | 通过 | 通过 | 通过 | 通过 | 通过 | 通过 |
| .gml | 通过 | 通过 | 通过 | 通过 | 通过 | 通过 |
| .csv | 通过 | 通过 | 通过 | 不适用 | 不适用 | 通过 |
| .xlsx | 通过 | 通过 | 通过 | 不适用 | 不适用 | 通过 |
| .xlsm | 通过 | 通过 | 通过 | 不适用 | 不适用 | 通过 |
| .xls | 通过 | 通过 | 通过 | 不适用 | 不适用 | 通过 |

测试总数包括负向验证：每种格式的重复连接键与空连接键应被拒绝；预期错误明确出现才算通过。

1. 缺失值：8 条输入包含 1 条数值空值与 1 条空白文本，同时筛选 value_a/label，核对准确留下指定 6 个编号、原数值及中文文本。
2. 匹配：比较 Excel 按 U008/U002/U009/U001 排列，加入不匹配编号，输出必须为 U001/U002/U008，外部数值对应 100/200/800，证明按键匹配。
3. 修复：每种矢量输入均保留 1 个已知自相交面，修复后几何全部有效；额外样例有 2 条 null/empty 几何，准确删除后保留 6 条。
4. 坐标系：EPSG:4326 转 EPSG:32650，核对已知点与回转误差（小于 1e-8 度），保留编号及其他属性。
5. 连续流程：矢量执行修复→坐标转换→筛选→匹配→PNG 预览；属性表执行筛选→匹配。最后从 JSON 子进程加载项目确认输出已登记。
6. 数据保护：检查 Shapefile 伴随文件及 GML .xsd 复制完整，校验原始样例文件哈希未变。读取 xls 前核对 BIFF/OLE 魔数，xlsm 核对宏启用包内容类型。

## 异常诊断、修复与风险

### GPKG 输出图层名问题（已修复）

- 最可能原因与证据：首轮缺失值筛选给输出命名 gpkg_complete，驱动报图层名不能以 gpkg 开头；堆栈定位 client_bridge.py 的 write_vector_output。
- 最低成本验证：对相同文件、相同筛选字段只改变输出名。gpkg_complete 失败，complete_gpkg 成功且精确保留 6 条。详见首轮 diagnosis/root-cause.json。
- 修复方案 1：保持文件名，把 gpkg 开头的内部图层名加 processed_ 前缀（大小写不敏感）。修改集中在 write_vector_output，所有矢量预处理复用该函数。
- 风险：该类文件的内部图层名会和文件名不同。客户端已验证可重新读取，不影响业务字段/几何或用户设置的文件名；外部脚本如果硬编码内部图层名，需按实际图层读取。
- 验证：最终 GPKG 缺失值筛选继续使用 gpkg_complete，筛选、连续流程、重新加载全部通过。

### KML/KMZ 测试样例写入限制（未修改产品）

- 证据：LIBKML 在创建自交面和 POLYGON EMPTY 样例时拒绝写入，发生在客户端导入之前。
- 样例方案：正常几何序列化后在 KML XML 注入已知自交坐标；空 Polygon 采用无几何 Placemark。KMZ 对真实 ZIP 包内的 KML 执行相同操作。导入前后核对记录与几何状态，避免假通过。
- 结果：实际 KML/KMZ 文件均读出指定自交面和空几何记录；修复、清理、重投影与预览通过。

## 结果文件

- [最终完整报告](run-20261208-201949/report.md)
- [逐项结果 JSON（含字段、输出、环境、警告）](run-20261208-201949/results.json)
- [可筛选结果 CSV](run-20261208-201949/results.csv)
- [历史独立试验项目（已归档，恢复后方可打开）](../repository-audit/archive-20261218.md#已归档文件)
- [首轮失败报告](run-20261208-201502/report.md)
- [同一数据更换输出名的根因对照](run-20261208-201502/diagnosis/root-cause.json)
- [修复前 client_bridge.py 备份](run-20261208-201502/diagnosis/backup/client_bridge.py)

最终目录包含 fixtures/ 原格式样例和异常键样例、project/ 导入数据、预处理输出和预览。逐项 JSON 是实际观测结果，首轮失败保留作为诊断记录。

## 未实现与限制

- 本次没有新增缺失值填补、异常值处理、字段重编码等算法；目标是验证已有预处理算法的格式覆盖并修复已证实的问题。
- 本次验证真实桥接接口和文件产物，没有手动点击桌面按钮验证页面交互，也没有进行 GWR/交叉验证计算或栅格性能试验。
- 使用小型单图层、单工作表、面几何样例；未证明多图层、多工作表、三维/曲线、复杂 GML 模式、嵌入资源、任意编码、大文件、损坏文件均可处理。
- 矢量输出统一为 GPKG，表格输出为 UTF-8 BOM CSV；不保留 Excel 样式/公式/宏或 KML 样式等附件信息。xlsm 样例未包含或执行宏。
- Excel 预处理目前由 pandas 读取首工作表；属性展示读取 active 工作表，两者在多工作表文件上可能不一致，本次仅验证单工作表。
- 旧版 .xls 当前读取成功，但 pandas 提示 xlrd 引擎未来弃用；未更换产品依赖。GeoPandas 对空几何 notna 的提示亦已记录，清理结果已单独核对。
- 结论适用于 results.json 中记录的 Python、GDAL、GeoPandas 等当前版本，不代表所有外部文件或依赖组合。

## 重复运行

在 SAME-main 目录打开 PowerShell：

```powershell
./.venv/Scripts/python.exe -X utf8 tools/verify_preprocessing.py
```

生成新的时间戳目录，不覆盖已有报告。生成 .xls 样例所需的 xlwt==1.3.0 已独立安装在 .runtime/preprocess-verification-deps，没有加入产品 requirements 或修改虚拟环境依赖。若该试验目录已移除，先运行：

```powershell
.\.venv\Scripts\python.exe -m pip install --target .runtime/preprocess-verification-deps xlwt==1.3.0
```

## 撤销与恢复

代码仅修改 SAME-main/client_bridge.py 中 write_vector_output。需要恢复时，先退出正在执行预处理的客户端任务，再在 SAME-main 目录执行：

```powershell
Copy-Item -LiteralPath './docs/preprocessing-verification/run-20261208-201502/diagnosis/backup/client_bridge.py' -Destination './client_bridge.py' -Force
```

恢复会重新引入 gpkg 前缀导致的写出失败，请按需要选择。没有修改前端或 C# 宿主，本次无需更换 EXE；客户端宿主按现有逻辑调用同目录 client_bridge.py。

移除试验材料：手动删除 docs/preprocessing-verification 下本次 run-* 目录、kml-empty-targeted-20261208 目录、README.md 与 tools/verify_preprocessing.py；如无后续试验需求，再删除 .runtime/preprocess-verification-deps 和 .runtime/preprocess-probe。保留代码备份直到确认无需恢复。用户正式项目不在这些目录内。
