# 多格式预处理实测报告

生成时间：2026-12-12T10:22:22.160838+08:00
结果：61 项通过，4 项失败。

测试范围为 SAME-main 真实 Python 桥接接口、独立项目导入、预处理输出重新读取与项目重载；未操作客户端按钮或验证页面布局。

## 每种格式结果

| 格式 | 导入/元数据 | 缺失值 | 按键匹配 | 自交修复 | 空几何清理 | 坐标转换 | 拒绝重复键 | 拒绝空键 | 连续处理/重载 | 原文件保护 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| .shp | PASS | PASS | PASS | PASS | PASS | PASS | PASS | PASS | PASS | PASS |
| .gpkg | PASS | PASS | PASS | PASS | PASS | PASS | PASS | PASS | PASS | PASS |
| .geojson | PASS | PASS | PASS | PASS | PASS | PASS | PASS | PASS | PASS | PASS |
| .kml | PASS | PASS | PASS | PASS | PASS | PASS | PASS | PASS | PASS | PASS |
| .kmz | FAIL | 未执行 | 未执行 | 未执行 | 未执行 | 未执行 | 未执行 | 未执行 | 未执行 | 未执行 |
| .gml | FAIL | 未执行 | 未执行 | 未执行 | 未执行 | 未执行 | 未执行 | 未执行 | 未执行 | 未执行 |
| .csv | PASS | PASS | PASS | 不适用 | 不适用 | 不适用 | PASS | PASS | FAIL | PASS |
| .xlsx | PASS | PASS | PASS | 不适用 | 不适用 | 不适用 | PASS | PASS | PASS | PASS |
| .xlsm | PASS | PASS | PASS | 不适用 | 不适用 | 不适用 | PASS | PASS | PASS | PASS |
| .xls | FAIL | 未执行 | 未执行 | 不适用 | 不适用 | 不适用 | 未执行 | 未执行 | 未执行 | 未执行 |

## 试验数据与判定标准

- 所有格式由同一份 8 条记录生成，包含中文、8 个唯一编号、两列数值、1 个数值空值和 1 个空白文本。
- 缺失值筛选 value_a 与 label，必须删除 U003/U004，并准确保留 U001/U002/U005/U006/U007/U008 及原数值。
- 比较 Excel 表按 U008/U002/U009/U001 排序，匹配必须得到 U001/U002/U008，并对应 100/200/800，验证不按行号配对。
- 所有矢量都包含 1 个蝴蝶结自交面；修复后要素有效且编号/CRS 保留。额外样例包含 null 和空 Polygon，必须清理 2 条并保留正确的 6 条。
- EPSG:4326 转 EPSG:32650，核对已知点坐标及回转误差小于 1e-8 度。
- 每种格式都验证重复键和空键被明确拒绝，保护一对一连接关系；预期拒绝计为通过。
- 每种格式执行连续预处理后重新加载项目；矢量再生成实际 PNG 预览并解码检查。
- .xls 由 xlwt 生成真实 BIFF/OLE 文件；.xlsm 使用宏启用 OOXML 内容类型，不包含或执行宏。
- 每个导入和缺失值操作通过客户端同样的 client_bridge.py JSON 子进程执行，拒绝 NaN/Infinity 等非法 JSON。
- 核对 Shapefile 伴随文件与 GML .xsd 的导入复制、输入文件 SHA256，以及正式代码未被试验修改。

## 环境

```json
{
  "geopandas": "1.2.1",
  "pyogrio": "0.13.0",
  "shapely": "2.2.0",
  "pandas": "3.1.2",
  "numpy": "2.5.5",
  "pyproj": "3.8.0",
  "openpyxl": "3.1.5",
  "xlrd": "2.0.2",
  "python": "3.13.7 (tags/v3.13.7:bcee1c3, Aug 14 2025, 14:15:11) [MSC v.1944 64 bit (AMD64)]",
  "python_executable": "E:\\gis综合实习\\客户端\\gisshixi-main\\desktop_client\\12.11\\SAME-main\\.venv\\Scripts\\python.exe",
  "gdal": "3.12.4",
  "vector_drivers": {
    "GeoJSON": "raw",
    "LIBKML": "raw",
    "GPKG": "raw",
    "ESRI Shapefile": "raw",
    "GML": "rw"
  }
}
```

## 限制

- 结论针对本报告记录的依赖版本和这些可控样例，不代表任意外部文件、驱动组合、大文件或损坏文件均受支持。
- SHP 筛选、修复及坐标转换保留 SHP；其他空间属性数据和矢量键匹配输出属性 GPKG，普通属性表输出 UTF-8 BOM CSV；不承诺原格式往返或保留 Excel 格式/公式/宏、KML 样式、字段别名等附加信息。
- 使用单图层矢量和首工作表；未覆盖多图层选择、多个工作表、三维/曲线几何、远程链接或复杂 GML 应用模式。
- 样例使用 Polygon；几何修复可能将其变为 MultiPolygon。不同驱动可能将空 Polygon 序列化为 null，按总清理数及保留编号判断。
- KML/KMZ 写入驱动拒绝写出自交面，因此先生成正常文件，再在 KML XML 坐标中注入已知自交面；客户端仍读取真实格式文件。
- 本次不验证 GWR/交叉验证计算、栅格处理、桌面界面交互或性能上限。

## 文件与撤销

- fixtures/：原始格式样例和异常键样例。project/project.same.json：可用客户端打开的独立验证项目。
- results.json：逐项细节、输出路径、警告及失败堆栈；results.csv：便于筛选的结果清单。
- 验证输出位于独立目录，正式业务代码和用户项目未修改。删除本次输出目录即可移除试验数据。
- 可选的 xlwt 仅写入 SAME-main/.runtime/preprocess-verification-deps，用于生成 .xls，不是产品运行依赖。

## 失败证据

### kmz / import_cli_and_metadata

OpenBLAS error: Memory allocation still failed after 10 retries, giving up.
OpenBLAS error: Memory allocation still failed after 10 retries, giving up.


```
Traceback (most recent call last):
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\12.11\SAME-main\tools\verify_preprocessing.py", line 172, in check
    row['evidence'] = fn()
                      ~~^^
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\12.11\SAME-main\tools\verify_preprocessing.py", line 376, in <lambda>
    if self.check(fmt, 'import_cli_and_metadata', lambda f=fmt:self.baseline(f)) is None:
                                                               ~~~~~~~~~~~~~^^^
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\12.11\SAME-main\tools\verify_preprocessing.py", line 222, in baseline
    source = self.import_file(path, cli=True)
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\12.11\SAME-main\tools\verify_preprocessing.py", line 199, in import_file
    result = self.cli('import', {'paths': [str(path)]}) if cli else bridge.dispatch('import', payload)
             ~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\12.11\SAME-main\tools\verify_preprocessing.py", line 192, in cli
    require(completed.returncode == 0, completed.stderr)
    ~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\12.11\SAME-main\tools\verify_preprocessing.py", line 47, in require
    raise AssertionError(message)
AssertionError: OpenBLAS error: Memory allocation still failed after 10 retries, giving up.
OpenBLAS error: Memory allocation still failed after 10 retries, giving up.


```

### gml / import_cli_and_metadata

OpenBLAS error: Memory allocation still failed after 10 retries, giving up.
OpenBLAS error: Memory allocation still failed after 10 retries, giving up.


```
Traceback (most recent call last):
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\12.11\SAME-main\tools\verify_preprocessing.py", line 172, in check
    row['evidence'] = fn()
                      ~~^^
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\12.11\SAME-main\tools\verify_preprocessing.py", line 376, in <lambda>
    if self.check(fmt, 'import_cli_and_metadata', lambda f=fmt:self.baseline(f)) is None:
                                                               ~~~~~~~~~~~~~^^^
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\12.11\SAME-main\tools\verify_preprocessing.py", line 222, in baseline
    source = self.import_file(path, cli=True)
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\12.11\SAME-main\tools\verify_preprocessing.py", line 199, in import_file
    result = self.cli('import', {'paths': [str(path)]}) if cli else bridge.dispatch('import', payload)
             ~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\12.11\SAME-main\tools\verify_preprocessing.py", line 192, in cli
    require(completed.returncode == 0, completed.stderr)
    ~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\12.11\SAME-main\tools\verify_preprocessing.py", line 47, in require
    raise AssertionError(message)
AssertionError: OpenBLAS error: Memory allocation still failed after 10 retries, giving up.
OpenBLAS error: Memory allocation still failed after 10 retries, giving up.


```

### csv / full_chain_and_project_reload

OpenBLAS error: Memory allocation still failed after 10 retries, giving up.
OpenBLAS error: Memory allocation still failed after 10 retries, giving up.
OpenBLAS error: Memory allocation still failed after 10 retries, giving up.
OpenBLAS error: Memory allocation still failed after 10 retries, giving up.
OpenBLAS error: Memory allocation still failed after 10 retries, giving up.
OpenBLAS error: Memory allocation still failed after 10 retries, giving up.
OpenBLAS error: Memory allocation still failed after 10 retries, giving up.
OpenBLAS error: Memory allocation still failed after 10 retries, giving up.
OpenBLAS error: Memory allocation still failed after 10 retries, giving up.
OpenBLAS error: Memory allocation still failed after 10 retries, giving up.
OpenBLAS error: Memory allocation still failed after 10 retries, giving up.
OpenBLAS error: Memory allocation still failed after 10 retries, giving up.
OpenBLAS error: Memory allocation still failed after 10 retries, giving up.
OpenBLAS error: Memory allocation still failed after 10 retries, giving up.
OpenBLAS error: Memory allocation still failed after 10 retries, giving up.
OpenBLAS error: Memory allocation still failed after 10 retries, giving up.
OpenBLAS error: Memory allocation still failed after 10 retries, giving up.


```
Traceback (most recent call last):
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\12.11\SAME-main\tools\verify_preprocessing.py", line 172, in check
    row['evidence'] = fn()
                      ~~^^
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\12.11\SAME-main\tools\verify_preprocessing.py", line 386, in <lambda>
    self.check(fmt, 'full_chain_and_project_reload', lambda f=fmt:self.chain(f))
                                                                  ~~~~~~~~~~^^^
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\12.11\SAME-main\tools\verify_preprocessing.py", line 361, in chain
    loaded = self.cli('load', {})
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\12.11\SAME-main\tools\verify_preprocessing.py", line 192, in cli
    require(completed.returncode == 0, completed.stderr)
    ~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\12.11\SAME-main\tools\verify_preprocessing.py", line 47, in require
    raise AssertionError(message)
AssertionError: OpenBLAS error: Memory allocation still failed after 10 retries, giving up.
OpenBLAS error: Memory allocation still failed after 10 retries, giving up.
OpenBLAS error: Memory allocation still failed after 10 retries, giving up.
OpenBLAS error: Memory allocation still failed after 10 retries, giving up.
OpenBLAS error: Memory allocation still failed after 10 retries, giving up.
OpenBLAS error: Memory allocation still failed after 10 retries, giving up.
OpenBLAS error: Memory allocation still failed after 10 retries, giving up.
OpenBLAS error: Memory allocation still failed after 10 retries, giving up.
OpenBLAS error: Memory allocation still failed after 10 retries, giving up.
OpenBLAS error: Memory allocation still failed after 10 retries, giving up.
OpenBLAS error: Memory allocation still failed after 10 retries, giving up.
OpenBLAS error: Memory allocation still failed after 10 retries, giving up.
OpenBLAS error: Memory allocation still failed after 10 retries, giving up.
OpenBLAS error: Memory allocation still failed after 10 retries, giving up.
OpenBLAS error: Memory allocation still failed after 10 retries, giving up.
OpenBLAS error: Memory allocation still failed after 10 retries, giving up.
OpenBLAS error: Memory allocation still failed after 10 retries, giving up.


```

### xls / import_cli_and_metadata

No module named 'xlwt'

```
Traceback (most recent call last):
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\12.11\SAME-main\tools\verify_preprocessing.py", line 172, in check
    row['evidence'] = fn()
                      ~~^^
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\12.11\SAME-main\tools\verify_preprocessing.py", line 376, in <lambda>
    if self.check(fmt, 'import_cli_and_metadata', lambda f=fmt:self.baseline(f)) is None:
                                                               ~~~~~~~~~~~~~^^^
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\12.11\SAME-main\tools\verify_preprocessing.py", line 220, in baseline
    write_fixture(fixture_frame(), path, fmt)
    ~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\12.11\SAME-main\tools\verify_preprocessing.py", line 124, in write_fixture
    import xlwt
ModuleNotFoundError: No module named 'xlwt'

```

