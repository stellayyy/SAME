# 多格式预处理实测报告

生成时间：2026-12-08T20:15:25.330267+08:00
结果：67 项通过，4 项失败。

测试范围为 SAME-main 真实 Python 桥接接口、独立项目导入、预处理输出重新读取与项目重载；未操作客户端按钮或验证页面布局。

## 每种格式结果

| 格式 | 导入/元数据 | 缺失值 | 按键匹配 | 自交修复 | 空几何清理 | 坐标转换 | 拒绝重复键 | 拒绝空键 | 连续处理/重载 | 原文件保护 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| .shp | PASS | PASS | PASS | PASS | PASS | PASS | PASS | PASS | PASS | PASS |
| .gpkg | PASS | FAIL | PASS | PASS | PASS | PASS | PASS | PASS | FAIL | PASS |
| .geojson | PASS | PASS | PASS | PASS | PASS | PASS | PASS | PASS | PASS | PASS |
| .kml | FAIL | 未执行 | 未执行 | 未执行 | 未执行 | 未执行 | 未执行 | 未执行 | 未执行 | 未执行 |
| .kmz | FAIL | 未执行 | 未执行 | 未执行 | 未执行 | 未执行 | 未执行 | 未执行 | 未执行 | 未执行 |
| .gml | PASS | PASS | PASS | PASS | PASS | PASS | PASS | PASS | PASS | PASS |
| .csv | PASS | PASS | PASS | 不适用 | 不适用 | 不适用 | PASS | PASS | PASS | PASS |
| .xlsx | PASS | PASS | PASS | 不适用 | 不适用 | 不适用 | PASS | PASS | PASS | PASS |
| .xlsm | PASS | PASS | PASS | 不适用 | 不适用 | 不适用 | PASS | PASS | PASS | PASS |
| .xls | PASS | PASS | PASS | 不适用 | 不适用 | 不适用 | PASS | PASS | PASS | PASS |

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
  "python_executable": "E:\\gis综合实习\\客户端\\gisshixi-main\\desktop_client\\SAME-main\\.venv\\Scripts\\python.exe",
  "gdal": "3.12.4",
  "vector_drivers": {
    "GML": "rw",
    "GPKG": "raw",
    "LIBKML": "raw",
    "ESRI Shapefile": "raw",
    "GeoJSON": "raw"
  }
}
```

## 限制

- 结论针对本报告记录的依赖版本和这些可控样例，不代表任意外部文件、驱动组合、大文件或损坏文件均受支持。
- 矢量统一输出 GPKG，属性表统一输出 UTF-8 BOM CSV；不承诺原格式往返或保留 Excel 格式/公式/宏、KML 样式、字段别名等附加信息。
- 使用单图层矢量和首工作表；未覆盖多图层选择、多个工作表、三维/曲线几何、远程链接或复杂 GML 应用模式。
- 样例使用 Polygon；几何修复可能将其变为 MultiPolygon。不同驱动可能将空 Polygon 序列化为 null，按总清理数及保留编号判断。
- 本次不验证 GWR/交叉验证计算、栅格处理、桌面界面交互或性能上限。

## 文件与撤销

- fixtures/：原始格式样例和异常键样例。project/project.same.json：可用客户端打开的独立验证项目。
- results.json：逐项细节、输出路径、警告及失败堆栈；results.csv：便于筛选的结果清单。
- 验证输出位于独立目录，正式业务代码和用户项目未修改。删除本次输出目录即可移除试验数据。
- 可选的 xlwt 仅写入 SAME-main/.runtime/preprocess-verification-deps，用于生成 .xls，不是产品运行依赖。

## 失败证据

### gpkg / missing_values_cli

The layer name may not begin with 'gpkg' as it is a reserved geopackage prefix

```
Traceback (most recent call last):
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\SAME-main\tools\verify_preprocessing.py", line 136, in check
    row['evidence'] = fn()
                      ~~^^
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\SAME-main\tools\verify_preprocessing.py", line 338, in <lambda>
    self.check(fmt, 'missing_values_cli', lambda f=fmt:self.filtering(f,cli=True))
                                                       ~~~~~~~~~~~~~~^^^^^^^^^^^^
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\SAME-main\tools\verify_preprocessing.py", line 218, in filtering
    result = self.cli('preprocess', {'task': task}) if cli else self.rpc('preprocess', task)
             ~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\SAME-main\tools\verify_preprocessing.py", line 158, in cli
    require('error' not in result, result.get('error', ''))
    ~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\SAME-main\tools\verify_preprocessing.py", line 46, in require
    raise AssertionError(message)
AssertionError: The layer name may not begin with 'gpkg' as it is a reserved geopackage prefix

```

### gpkg / full_chain_and_project_reload

The layer name may not begin with 'gpkg' as it is a reserved geopackage prefix

```
Traceback (most recent call last):
  File "pyogrio/_io.pyx", line 2863, in pyogrio._io.create_ogr_dataset_layer
  File "pyogrio/_err.pyx", line 228, in pyogrio._err.check_pointer
pyogrio._err.CPLE_AppDefinedError: The layer name may not begin with 'gpkg' as it is a reserved geopackage prefix

During handling of the above exception, another exception occurred:

Traceback (most recent call last):
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\SAME-main\tools\verify_preprocessing.py", line 136, in check
    row['evidence'] = fn()
                      ~~^^
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\SAME-main\tools\verify_preprocessing.py", line 346, in <lambda>
    self.check(fmt, 'full_chain_and_project_reload', lambda f=fmt:self.chain(f))
                                                                  ~~~~~~~~~~^^^
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\SAME-main\tools\verify_preprocessing.py", line 308, in chain
    filtered = self.filtering(fmt, source=source)['output']
               ~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\SAME-main\tools\verify_preprocessing.py", line 218, in filtering
    result = self.cli('preprocess', {'task': task}) if cli else self.rpc('preprocess', task)
                                                                ~~~~~~~~^^^^^^^^^^^^^^^^^^^^
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\SAME-main\tools\verify_preprocessing.py", line 147, in rpc
    result = bridge.dispatch(operation, {'project': str(self.project), 'task': task})
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\SAME-main\client_bridge.py", line 642, in dispatch
    return preprocess_missing_values(store, sources[0], task)
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\SAME-main\client_bridge.py", line 142, in preprocess_missing_values
    write_vector_output(cleaned, target)
    ~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\SAME-main\client_bridge.py", line 119, in write_vector_output
    frame.to_file(target, driver="GPKG", layer=target.stem, index=False)
    ~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\SAME-main\.venv\Lib\site-packages\geopandas\geodataframe.py", line 1674, in to_file
    _to_file(self, filename, driver, schema, index, **kwargs)
    ~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\SAME-main\.venv\Lib\site-packages\geopandas\io\file.py", line 737, in _to_file
    _to_file_pyogrio(df, filename, driver, schema, crs, mode, metadata, **kwargs)
    ~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\SAME-main\.venv\Lib\site-packages\geopandas\io\file.py", line 799, in _to_file_pyogrio
    pyogrio.write_dataframe(df, filename, driver=driver, metadata=metadata, **kwargs)
    ~~~~~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\SAME-main\.venv\Lib\site-packages\pyogrio\geopandas.py", line 948, in write_dataframe
    write(
    ~~~~~^
        path,
        ^^^^^
    ...<18 lines>...
        **kwargs,
        ^^^^^^^^^
    )
    ^
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\SAME-main\.venv\Lib\site-packages\pyogrio\raw.py", line 733, in write
    ogr_write(
    ~~~~~~~~~^
        path,
        ^^^^^
    ...<16 lines>...
        gdal_tz_offsets=gdal_tz_offsets,
        ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
    )
    ^
  File "pyogrio/_io.pyx", line 2986, in pyogrio._io.ogr_write
  File "pyogrio/_io.pyx", line 2879, in pyogrio._io.create_ogr_dataset_layer
pyogrio.errors.DataLayerError: The layer name may not begin with 'gpkg' as it is a reserved geopackage prefix

```

### kml / import_cli_and_metadata

Could not add feature to layer at index 1: Cannot translate feature: OGRFeature(units):-1   unit_id (String) = U002   label (String) = 单元乙   value_a (Real) = 20   value_b (Real) = 22   POLYGON ((116.01 39.01,116.016 39.016,116.016 39.01,116.01 39.016,116.01 39.01))  

```
Traceback (most recent call last):
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\SAME-main\tools\verify_preprocessing.py", line 136, in check
    row['evidence'] = fn()
                      ~~^^
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\SAME-main\tools\verify_preprocessing.py", line 336, in <lambda>
    if self.check(fmt, 'import_cli_and_metadata', lambda f=fmt:self.baseline(f)) is None:
                                                               ~~~~~~~~~~~~~^^^
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\SAME-main\tools\verify_preprocessing.py", line 182, in baseline
    write_fixture(fixture_frame(), path, fmt)
    ~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\SAME-main\tools\verify_preprocessing.py", line 82, in write_fixture
    frame.to_file(path, **kwargs)
    ~~~~~~~~~~~~~^^^^^^^^^^^^^^^^
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\SAME-main\.venv\Lib\site-packages\geopandas\geodataframe.py", line 1674, in to_file
    _to_file(self, filename, driver, schema, index, **kwargs)
    ~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\SAME-main\.venv\Lib\site-packages\geopandas\io\file.py", line 737, in _to_file
    _to_file_pyogrio(df, filename, driver, schema, crs, mode, metadata, **kwargs)
    ~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\SAME-main\.venv\Lib\site-packages\geopandas\io\file.py", line 799, in _to_file_pyogrio
    pyogrio.write_dataframe(df, filename, driver=driver, metadata=metadata, **kwargs)
    ~~~~~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\SAME-main\.venv\Lib\site-packages\pyogrio\geopandas.py", line 948, in write_dataframe
    write(
    ~~~~~^
        path,
        ^^^^^
    ...<18 lines>...
        **kwargs,
        ^^^^^^^^^
    )
    ^
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\SAME-main\.venv\Lib\site-packages\pyogrio\raw.py", line 733, in write
    ogr_write(
    ~~~~~~~~~^
        path,
        ^^^^^
    ...<16 lines>...
        gdal_tz_offsets=gdal_tz_offsets,
        ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
    )
    ^
  File "pyogrio/_io.pyx", line 3219, in pyogrio._io.ogr_write
pyogrio.errors.FeatureError: Could not add feature to layer at index 1: Cannot translate feature: OGRFeature(units):-1   unit_id (String) = U002   label (String) = 单元乙   value_a (Real) = 20   value_b (Real) = 22   POLYGON ((116.01 39.01,116.016 39.016,116.016 39.01,116.01 39.016,116.01 39.01))  

```

### kmz / import_cli_and_metadata

Could not add feature to layer at index 1: Cannot translate feature: OGRFeature(units):-1   unit_id (String) = U002   label (String) = 单元乙   value_a (Real) = 20   value_b (Real) = 22   POLYGON ((116.01 39.01,116.016 39.016,116.016 39.01,116.01 39.016,116.01 39.01))  

```
Traceback (most recent call last):
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\SAME-main\tools\verify_preprocessing.py", line 136, in check
    row['evidence'] = fn()
                      ~~^^
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\SAME-main\tools\verify_preprocessing.py", line 336, in <lambda>
    if self.check(fmt, 'import_cli_and_metadata', lambda f=fmt:self.baseline(f)) is None:
                                                               ~~~~~~~~~~~~~^^^
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\SAME-main\tools\verify_preprocessing.py", line 182, in baseline
    write_fixture(fixture_frame(), path, fmt)
    ~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\SAME-main\tools\verify_preprocessing.py", line 82, in write_fixture
    frame.to_file(path, **kwargs)
    ~~~~~~~~~~~~~^^^^^^^^^^^^^^^^
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\SAME-main\.venv\Lib\site-packages\geopandas\geodataframe.py", line 1674, in to_file
    _to_file(self, filename, driver, schema, index, **kwargs)
    ~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\SAME-main\.venv\Lib\site-packages\geopandas\io\file.py", line 737, in _to_file
    _to_file_pyogrio(df, filename, driver, schema, crs, mode, metadata, **kwargs)
    ~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\SAME-main\.venv\Lib\site-packages\geopandas\io\file.py", line 799, in _to_file_pyogrio
    pyogrio.write_dataframe(df, filename, driver=driver, metadata=metadata, **kwargs)
    ~~~~~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\SAME-main\.venv\Lib\site-packages\pyogrio\geopandas.py", line 948, in write_dataframe
    write(
    ~~~~~^
        path,
        ^^^^^
    ...<18 lines>...
        **kwargs,
        ^^^^^^^^^
    )
    ^
  File "E:\gis综合实习\客户端\gisshixi-main\desktop_client\SAME-main\.venv\Lib\site-packages\pyogrio\raw.py", line 733, in write
    ogr_write(
    ~~~~~~~~~^
        path,
        ^^^^^
    ...<16 lines>...
        gdal_tz_offsets=gdal_tz_offsets,
        ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
    )
    ^
  File "pyogrio/_io.pyx", line 3219, in pyogrio._io.ogr_write
pyogrio.errors.FeatureError: Could not add feature to layer at index 1: Cannot translate feature: OGRFeature(units):-1   unit_id (String) = U002   label (String) = 单元乙   value_a (Real) = 20   value_b (Real) = 22   POLYGON ((116.01 39.01,116.016 39.016,116.016 39.01,116.01 39.016,116.01 39.01))  

```

