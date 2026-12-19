from __future__ import annotations

import contextlib
import hashlib
import html
import json
import math
import os
import re
import shutil
import sys
import traceback
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from uuid import uuid4

for variable in ("PROJ_DATA", "PROJ_LIB", "GDAL_DATA"):
    os.environ.pop(variable, None)

from core.engine import AnalysisEngine
from core.io.readers import read_attribute_page, read_attributes, read_metadata, read_vector_frame
from core.project import ProjectStore
from core.algorithms.r_runner import RRunner
from core.diagnostics import AlgorithmExecutionError, exception_diagnostics


ROOT = Path(__file__).resolve().parent
KINDS = {"属性数据": "attribute", "栅格数据": "raster", "几何数据": "geometry"}


def write_json(target, payload):
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    temporary.replace(target)


def source_id(source):
    return hashlib.sha256(str(Path(source.path).resolve()).encode("utf-8")).hexdigest()[:20]


def is_vector_source(source):
    return Path(source.path).suffix.lower() in {".shp", ".gpkg", ".geojson", ".json", ".kml", ".kmz", ".gml"}


def vector_output_suffix(source):
    return ".shp" if Path(source.path).suffix.lower() == ".shp" else ".gpkg"


def source_payload(source):
    metadata = read_metadata(source.path)
    preview = metadata.get("preview", [])
    fields = source.fields
    if source.data_type == "栅格数据":
        try:
            import rasterio
        except ImportError:
            band_count = 1
            match = re.search(r"(\d+)\s*波段", source.records)
            if match:
                band_count = max(1, int(match.group(1)))
            fields = [str(index) for index in range(1, band_count + 1)]
        else:
            with rasterio.open(source.path) as dataset:
                fields = [str(index) for index in range(1, dataset.count + 1)]
    return {"id": source_id(source), "name": Path(source.path).name, "path": source.path,
            "kind": KINDS.get(source.data_type, "geometry"), "format": Path(source.path).suffix[1:].upper(),
            "source": source.source, "fields": fields, "extent": source.extent,
            "unit": source.crs, "crs": source.crs, "records": source.records,
            "preview": preview, "warnings": source.warnings, "hasGeometry": is_vector_source(source)}


def load_project(store):
    client = store.project_metadata.get("client_state", {})
    return {**client, "project": store.project_name, "projectLocation": str(store.project_dir),
            "data": [source_payload(source) for source in store.sources]}


def selected_sources(store, identifiers):
    known = {source_id(source): source for source in store.sources}
    if any(identifier not in known for identifier in identifiers):
        raise ValueError("请选择当前项目中已成功导入的数据 / Select imported project data")
    sources = [known[identifier] for identifier in identifiers]
    if any(not Path(source.path).resolve().is_relative_to(store.project_dir) for source in sources):
        raise ValueError("输入数据必须位于当前项目目录内 / Inputs must be inside the project")
    return sources


def positive(value, name, minimum=0, integer=False):
    number = float(value)
    if not math.isfinite(number) or number <= minimum or (integer and number != int(number)):
        raise ValueError(f"{name}: invalid value {value}")
    return int(number) if integer else number


def read_table(source):
    import pandas as pd
    suffix = Path(source).suffix.lower()
    if suffix in {".csv", ".xlsx", ".xls", ".xlsm"}:
        if suffix in {".xlsx", ".xls", ".xlsm"}:
            from core.io.excel import read_excel_frame
            return read_excel_frame(source)
        result = read_attributes(source)
        return pd.DataFrame(result["rows"], columns=result["fields"])
    return read_vector_frame(source)


def validate_unique_join_key(frame, key, label):
    if key not in frame:
        raise ValueError(f"{label}连接键不存在 / Join key not found: {key}")
    values = frame[key]
    normalized = values.astype(str)
    if values.isna().any() or normalized.str.strip().eq("").any() or normalized.duplicated().any():
        raise ValueError(f"{label}连接键含空值或重复值 / Join key contains missing or duplicate values: {key}")


def infer_unique_join_keys(reference, comparison):
    """Choose a shared, semantically named key only when it is unique in both tables."""
    preferred_keys = (
        "region_year", "country_year", "unit_year", "spatial_unit_year",
        "region_code", "country_code", "unit_code", "spatial_unit_code",
        "region_id", "country_id", "unit_id", "spatial_unit_id",
    )
    for key in preferred_keys:
        if key not in reference.columns or key not in comparison.columns:
            continue
        try:
            validate_unique_join_key(reference, key, "参考数据")
            validate_unique_join_key(comparison, key, "比较数据")
        except ValueError:
            continue
        return [key, key]
    return []


def preprocess_output_path(store, name, suffix):
    stem = Path(str(name or "processed")).stem
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", stem).strip(" .") or "processed"
    directory = store.project_dir / ".runtime" / "preprocess"
    directory.mkdir(parents=True, exist_ok=True)
    return directory / f"{stem}_{uuid4().hex[:8]}{suffix}"


def write_vector_output(frame, target):
    if not hasattr(frame, "geometry"):
        raise ValueError("输入数据没有几何列 / The input has no geometry column")
    if target.suffix.lower() == ".shp":
        frame.to_file(target, driver="ESRI Shapefile", encoding="UTF-8", index=False)
        return
    layer_name = target.stem
    # GDAL reserves the gpkg prefix for GeoPackage internal tables.
    if layer_name.casefold().startswith("gpkg"):
        layer_name = "processed_" + layer_name
    frame.to_file(target, driver="GPKG", layer=layer_name, index=False)


def preprocess_excel_table(store, source, task):
    from core.io.excel import read_excel_frame

    if Path(source.path).suffix.lower() not in {".xlsx", ".xls", ".xlsm"}:
        raise ValueError("表格结构整理需要 Excel 工作簿 / Select an Excel workbook")
    layout = task.get("tableLayout", {})
    sheet = str(layout.get("sheetName") or "").strip() or 0
    frame = read_excel_frame(source.path, sheet=sheet, header_row=layout.get("headerRow") or 1,
                             first_data_row=layout.get("firstDataRow") or None,
                             last_data_row=layout.get("lastDataRow") or None,
                             usecols=layout.get("usecols", ""))
    if frame.empty or not len(frame.columns):
        raise ValueError("所选工作表范围没有数据 / No data in selected worksheet range")
    target = preprocess_output_path(store, task.get("outputName") or "normalized_table", ".csv")
    frame.to_csv(target, index=False, encoding="utf-8-sig")
    imported = store.import_source(str(target))
    return {"message": f"表格结构整理完成：保留 {len(frame)} 条、{len(frame.columns)} 个字段；公式使用已缓存的值。",
            "message_en": f"Extracted {len(frame)} rows and {len(frame.columns)} fields using cached formula values.",
            "data": [source_payload(imported)],
            "details": {"source_path": source.path, "table_layout": layout, "retained_rows": len(frame),
                        "fields": frame.columns.tolist(), "macros_executed": False, "formulas_recalculated": False}}


def preprocess_missing_values(store, source, task):
    import geopandas as gpd
    import numpy as np

    fields = list(dict.fromkeys(task.get("fields", [])))
    if not fields:
        raise ValueError("请选择至少一个用于缺失值筛选的字段 / Select at least one field for missing-value filtering")
    frame = read_table(source.path)
    missing_fields = [field for field in fields if field not in frame.columns]
    if missing_fields:
        raise ValueError("筛选字段不存在 / Filter fields not found: " + ", ".join(missing_fields))
    before = len(frame)
    frame[fields] = frame[fields].replace(r"^\s*$", np.nan, regex=True)
    cleaned = frame.dropna(subset=fields).copy()
    if cleaned.empty:
        raise ValueError("筛选后没有剩余记录 / No records remain after filtering")
    is_vector = isinstance(frame, gpd.GeoDataFrame)
    suffix = vector_output_suffix(source) if is_vector else ".csv"
    target = preprocess_output_path(store, task.get("outputName") or f"{Path(source.path).stem}_complete", suffix)
    if is_vector:
        write_vector_output(cleaned, target)
    else:
        cleaned.to_csv(target, index=False, encoding="utf-8-sig")
    imported = store.import_source(str(target))
    removed = before - len(cleaned)
    return {
        "message": f"缺失值筛选完成：检查 {len(fields)} 个字段，移除 {removed} 条，保留 {len(cleaned)} 条。",
        "message_en": f"Missing-value filtering complete: checked {len(fields)} fields, removed {removed} rows, retained {len(cleaned)}.",
        "data": [source_payload(imported)],
        "details": {"input_rows": before, "removed_rows": removed, "retained_rows": len(cleaned), "fields": fields},
    }


def preprocess_attribute_match(store, sources, task):
    import geopandas as gpd
    import pandas as pd

    if len(sources) != 2 or any(source.data_type == "栅格数据" for source in sources):
        raise ValueError("请选择两份属性表或矢量数据 / Select two attribute tables or vector datasets")
    left_frame, right_frame = (read_table(source.path) for source in sources)
    keys = task.get("joinKeys", [])
    if len(keys) != 2:
        raise ValueError("请选择两侧的空间单元连接键 / Select a spatial-unit key for each dataset")
    validate_unique_join_key(left_frame, keys[0], "参考数据")
    validate_unique_join_key(right_frame, keys[1], "比较数据")

    left_geometry = left_frame.geometry.name if isinstance(left_frame, gpd.GeoDataFrame) else None
    right_geometry = right_frame.geometry.name if isinstance(right_frame, gpd.GeoDataFrame) else None
    left = pd.DataFrame({"join_key": left_frame[keys[0]].astype(str)})
    for field in left_frame.columns:
        if field not in {keys[0], left_geometry}:
            left[f"reference_{field}"] = left_frame[field].to_numpy()
    if left_geometry:
        left[left_geometry] = left_frame.geometry.to_numpy()

    right = pd.DataFrame({"join_key": right_frame[keys[1]].astype(str)})
    for field in right_frame.columns:
        if field not in {keys[1], right_geometry}:
            right[f"comparison_{field}"] = right_frame[field].to_numpy()

    matched = left.merge(right, how="inner", on="join_key", validate="one_to_one")
    if matched.empty:
        raise ValueError("连接键没有匹配记录 / No records matched on the selected keys")
    if left_geometry:
        matched = gpd.GeoDataFrame(matched, geometry=left_geometry, crs=left_frame.crs)
        target = preprocess_output_path(store, task.get("outputName") or "matched_units", ".gpkg")
        write_vector_output(matched, target)
    else:
        target = preprocess_output_path(store, task.get("outputName") or "matched_attributes", ".csv")
        matched.to_csv(target, index=False, encoding="utf-8-sig")

    imported = store.import_source(str(target))
    return {
        "message": f"空间单元匹配完成：参考数据 {len(left_frame)} 条、比较数据 {len(right_frame)} 条，匹配 {len(matched)} 条；结果作为属性数据用于交叉验证。",
        "message_en": f"Spatial-unit matching complete: {len(matched)} matched records from {len(left_frame)} reference and {len(right_frame)} comparison rows.",
        "data": [source_payload(imported)],
        "details": {"reference_rows": len(left_frame), "comparison_rows": len(right_frame), "matched_rows": len(matched),
                    "unmatched_reference": len(left_frame) - len(matched), "unmatched_comparison": len(right_frame) - len(matched),
                    "join_keys": keys, "reference_geometry_preserved": bool(left_geometry)},
    }


def preprocess_boundary_join(store, sources, task):
    from core.agent.tools.attribute.spatial_data import prepare_spatial_dataset

    mode = task.get("boundaryMode")
    if mode not in {"project", "datav"} or len(sources) != (2 if mode == "project" else 1):
        raise ValueError("请选择 CSV 属性表和对应边界来源。")
    table = sources[0]
    if mode == "project" and (sources[1].path == table.path or not is_vector_source(sources[1])):
        raise ValueError("请选择项目内的矢量边界。")
    table_key = task.get("tableKey")
    boundary_key = task.get("boundaryKey") if mode == "project" else "adcode"
    fields = task.get("keepFields")
    if not isinstance(table_key, str) or not table_key or not isinstance(boundary_key, str) or not boundary_key:
        raise ValueError("请选择两侧的连接字段。")
    if fields is not None and (not isinstance(fields, list) or not all(isinstance(field, str) for field in fields)):
        raise ValueError("保留字段设置无效。")

    joined, details = prepare_spatial_dataset(
        table.path, table_key, fields=fields, boundary_path=sources[1].path if mode == "project" else None,
        boundary_key=boundary_key, cache_dir=store.project_dir / "data" / "original" / "datav_boundaries",
    )
    return archive_boundary_join(store, joined, details, task.get("outputName") or f"{Path(table.path).stem}_boundaries")


def archive_boundary_join(store, joined, details, output_name):
    target = preprocess_output_path(store, output_name, ".gpkg")
    write_vector_output(joined, target)
    imported = store.import_source(str(target))
    if imported.reader == "fallback":
        raise ValueError("生成的 GPKG 无法登记为项目图层。")
    metadata = store.project_dir / "data" / "metadata" / f"{Path(imported.path).stem}.json"
    details["output"] = str(Path(imported.path).relative_to(store.project_dir))
    details["created_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    write_json(metadata, details)
    details["metadata"] = str(metadata)
    count, repaired = details["matched_rows"], len(details["repaired_codes"])
    return {"message": f"已连接 {count} 条属性记录，修复 {repaired} 个边界，已生成 GPKG 图层。",
            "message_en": f"Joined {count} records, repaired {repaired} boundaries, and added a GPKG layer.",
            "data": [source_payload(imported)], "details": details}


def preprocess_vector_crs(store, source, task):
    import geopandas as gpd

    if not is_vector_source(source):
        raise ValueError("坐标系转换目前仅支持矢量数据 / CRS transformation currently supports vector datasets only")
    target_crs = str(task.get("targetCrs", "")).strip()
    if not target_crs:
        raise ValueError("请输入目标坐标系，例如 EPSG:32650 / Enter a target CRS, for example EPSG:32650")
    frame = read_table(source.path)
    if not isinstance(frame, gpd.GeoDataFrame) or frame.crs is None:
        raise ValueError("输入矢量数据缺少 CRS，无法安全转换 / The vector input has no CRS and cannot be transformed safely")
    converted = frame.to_crs(target_crs)
    target = preprocess_output_path(store, task.get("outputName") or f"{Path(source.path).stem}_reprojected", vector_output_suffix(source))
    write_vector_output(converted, target)
    imported = store.import_source(str(target))
    return {
        "message": f"坐标系转换完成：{frame.crs} → {converted.crs}，共 {len(converted)} 个要素。",
        "message_en": f"CRS transformation complete: {frame.crs} → {converted.crs}; {len(converted)} features processed.",
        "data": [source_payload(imported)],
        "details": {"source_crs": str(frame.crs), "target_crs": str(converted.crs), "feature_count": len(converted)},
    }


def preprocess_vector_repair(store, source, task):
    import geopandas as gpd
    from shapely import make_valid

    if not is_vector_source(source):
        raise ValueError("矢量修复仅支持矢量数据 / Geometry repair supports vector datasets only")
    frame = read_table(source.path)
    if not isinstance(frame, gpd.GeoDataFrame):
        raise ValueError("输入数据没有可修复的几何列 / The input has no geometry column to repair")
    original_count = len(frame)
    null_before = int(frame.geometry.isna().sum())
    empty_before = int(frame.geometry.is_empty.sum())
    invalid = ~frame.geometry.is_valid & frame.geometry.notna() & ~frame.geometry.is_empty
    repaired_count = int(invalid.sum())
    if repaired_count:
        frame.loc[invalid, frame.geometry.name] = make_valid(frame.loc[invalid].geometry.array)
    frame = frame[frame.geometry.notna() & ~frame.geometry.is_empty].copy()
    if frame.empty:
        raise ValueError("修复并移除空几何后没有可用要素 / No usable features remain after geometry repair")
    target = preprocess_output_path(store, task.get("outputName") or f"{Path(source.path).stem}_repaired", vector_output_suffix(source))
    write_vector_output(frame, target)
    imported = store.import_source(str(target))
    removed = original_count - len(frame)
    return {
        "message": f"矢量修复完成：修复 {repaired_count} 个无效几何，移除 {null_before} 个空值和 {empty_before} 个空几何，输出 {len(frame)} 个要素。",
        "message_en": f"Geometry repair complete: repaired {repaired_count} invalid geometries, removed {null_before} null and {empty_before} empty geometries, retained {len(frame)} features.",
        "data": [source_payload(imported)],
        "details": {"repaired_geometries": repaired_count, "null_geometries_removed": null_before,
                    "empty_geometries_removed": empty_before, "retained_features": len(frame), "removed_features": removed},
    }


def attribute_config(task, sources, directory):
    fields = task.get("fields", [])
    if len(fields) != 2 or any(field not in source.fields for source, field in zip(sources[:2], fields)):
        raise ValueError("请选择有效的比较字段 / Select valid comparison fields")
    config = {}
    frame = read_table(sources[0].path)
    if sources[0].path == sources[1].path:
        variables = task.get("variables") or fields
        variables = list(dict.fromkeys(variables))
        if len(variables) < 2 or any(field not in frame for field in variables):
            raise ValueError("至少选择两个不同字段 / Select at least two different fields")
        config.update(data_path=sources[0].path, variables=variables)
    else:
        import geopandas as gpd
        import pandas as pd
        other = read_table(sources[1].path)
        keys = task.get("joinKeys", [])
        inferred_join_keys = False
        if len(keys) != 2:
            keys = infer_unique_join_keys(frame, other)
            inferred_join_keys = bool(keys)
        if len(keys) != 2 or keys[0] not in frame or keys[1] not in other:
            raise ValueError("不同属性表必须选择唯一的连接键，不能默认按行配对 / Select unique join keys for both tables")
        validate_unique_join_key(frame, keys[0], "参考数据")
        validate_unique_join_key(other, keys[1], "比较数据")
        left = pd.DataFrame({"join_key": frame[keys[0]].astype(str), "reference_Y": frame[fields[0]]})
        geometry_name = frame.geometry.name if isinstance(frame, gpd.GeoDataFrame) else None
        if geometry_name:
            left[geometry_name] = frame.geometry.to_numpy()
        coordinates = task.get("coordinates", {})
        for coordinate in (coordinates.get("x"), coordinates.get("y")):
            if coordinate and coordinate in frame:
                left["coord_" + coordinate] = frame[coordinate]
        right = pd.DataFrame({"join_key": other[keys[1]].astype(str), "comparison_X": other[fields[1]]})
        joined = left.merge(right, how="inner", on="join_key", validate="one_to_one")
        if len(joined) < 2:
            raise ValueError("连接后有效空间单元不足两个 / Fewer than two matching spatial units")
        if geometry_name:
            joined = gpd.GeoDataFrame(joined, geometry=geometry_name, crs=frame.crs)
            target = directory / "paired_attributes.gpkg"
            write_vector_output(joined, target)
        else:
            target = directory / "paired_attributes.csv"
            joined.to_csv(target, index=False, encoding="utf-8-sig")
        config.update(data_path=str(target), variables=["reference_Y", "comparison_X"], join_keys=keys,
                      join_summary={"reference_rows": len(frame), "comparison_rows": len(other), "matched": len(joined),
                                    "unmatched_reference": len(frame) - len(joined), "unmatched_comparison": len(other) - len(joined),
                                    "join_keys_inferred": inferred_join_keys})
        config["coordinate_prefix"] = "coord_"
    coordinates = task.get("coordinates", {})
    prefix = config.pop("coordinate_prefix", "")
    x, y = coordinates.get("x"), coordinates.get("y")
    config.update(coordinate_x=prefix + x if x else "", coordinate_y=prefix + y if y else "",
                  coordinate_crs=coordinates.get("crs", "") if x and y else "")
    return config


def rscript_path(configured):
    if configured:
        if not Path(configured).is_file():
            raise ValueError("配置的 Rscript.exe 不存在 / Rscript.exe not found")
        return configured
    found = shutil.which("Rscript")
    if found:
        return found
    candidates = sorted(Path(os.environ.get("ProgramFiles", "C:/Program Files"), "R").glob("R-*/bin/Rscript.exe"), reverse=True)
    return str(candidates[0]) if candidates else ""


def build_config(store, task, directory):
    kind = task["kind"]
    sources = selected_sources(store, task.get("dataIds", []))
    if kind == "geometry" and any(Path(source.path).suffix.lower() != ".shp" for source in sources):
        raise ValueError("几何数据任务仅支持 Shapefile（.shp）。其他矢量格式请新建属性数据任务并选择数值字段；历史结果保持不变。 / Geometry tasks support .shp only; create an attribute task for other vector formats.")
    compatible_types = {"属性数据", "几何数据"} if kind == "attribute" else {
        {"raster": "栅格数据", "geometry": "几何数据"}.get(kind, "")
    }
    if len(sources) < 2 or any(source.data_type not in compatible_types for source in sources):
        raise ValueError("至少选择两份对应类型的数据 / Select at least two compatible inputs")
    selected = list(dict.fromkeys(task.get("selected", [])))
    outputs = set(task.get("outputs", []))
    if not selected and not outputs:
        raise ValueError("请选择指标或图件 / Select metrics or outputs")
    figure_outputs = {"figures", "error_hist", "local_r2_hist", "coefficient_hist", "local_maps"}
    config = {"analysis_type": kind, "selected_metrics": selected, "output_dir": str(directory),
              "write_scatter_plot": "scatter" in outputs, "write_figures": bool(outputs & figure_outputs),
              "write_error_histogram": "error_hist" in outputs,
              "write_local_r2_histogram": "local_r2_hist" in outputs,
              "write_coefficient_histogram": "coefficient_hist" in outputs,
              "write_local_maps": "local_maps" in outputs,
              "write_difference": "difference" in outputs, "write_shp": True}
    bandwidth = task.get("bandwidth", {})
    if kind == "attribute":
        config.update(attribute_config(task, sources, directory))
        local = {"local_r2", "coefficient", "gwr_r2", "aicc", "local_corr", "lme", "lmae", "lmre", "lrmse"}
        config["gwr_enabled"] = bool(set(selected) & local)
        if config["gwr_enabled"]:
            strategy = bandwidth.get("strategy", "自动选择")
            config.update(kernel=bandwidth.get("kernel", "bisquare"),
                          bandwidth_mode="最近邻个数" if bandwidth.get("neighborhood", "自适应邻居数") == "自适应邻居数" else "距离（米）",
                          auto_bandwidth=strategy == "自动选择", bandwidth_strategy=strategy,
                          bandwidth_approach=bandwidth.get("approach", "AICc"), p=positive(bandwidth.get("p", 2), "p"),
                          theta_degrees=float(bandwidth.get("theta", 0)), crs=bandwidth.get("crs") or "")
            if strategy == "指定单值":
                config["bandwidth"] = positive(bandwidth.get("single"), "bandwidth")
            if not math.isfinite(config["theta_degrees"]):
                raise ValueError("Invalid rotation angle")
            config.update(task.get("figureOptions", {}))
        return config
    if kind == "raster":
        window = positive(bandwidth.get("window", 25), "window", integer=True)
        if window < 3 or window % 2 == 0:
            raise ValueError("局部窗口必须是至少为 3 的奇数 / Window must be an odd integer >= 3")
        config.update(raster_paths=[source.path for source in sources], raster_names=[Path(source.path).stem for source in sources],
                      raster_bands=[int(str(field).split()[-1]) for field in task.get("fields", ["1"] * len(sources))],
                      window_size=window, resampling=bandwidth.get("resampling", "bilinear"), align_rasters=bool(bandwidth.get("align", True)),
                      zero_epsilon=positive(bandwidth.get("epsilon", 1e-12), "zero_epsilon"),
                      write_local_rasters=bool(bandwidth.get("localRasters", True)), raster_backend=bandwidth.get("backend", "Python / NumPy"))
        return config
    if kind != "geometry":
        raise ValueError("Unsupported task type")
    geometry = task.get("geometry", {})
    mappings = geometry.get("mappings", [])
    if isinstance(mappings, str):
        mappings = json.loads(mappings)
    mappings = [mapping for mapping in mappings if mapping.get("enabled", True)]
    if not mappings:
        raise ValueError("请至少启用一组类别映射 / Enable at least one category mapping")
    thresholds = geometry.get("thresholds", "0.1,0.3,0.5,0.7,0.9")
    thresholds = [float(value.strip()) for value in str(thresholds).replace("，", ",").split(",")]
    if not thresholds or any(not math.isfinite(value) or value <= 0 or value > 1 for value in thresholds):
        raise ValueError("IoU 阈值必须在 (0,1] 内 / IoU thresholds must be in (0,1]")
    area = float(geometry.get("minimumArea", 0))
    if not math.isfinite(area) or area < 0:
        raise ValueError("Invalid minimum area")
    from pyproj import CRS
    crs = CRS(geometry.get("crs") or "EPSG:32650")
    if not crs.is_projected or any(axis.unit_conversion_factor != 1 for axis in crs.axis_info):
        raise ValueError("几何分析必须使用米制投影 CRS / Geometry analysis requires a projected CRS in metres")
    config.update(geometry_a=sources[0].path, geometry_b=sources[1].path,
                  category_field_a=task["fields"][0], category_field_b=task["fields"][1], category_mappings=mappings,
                  projected_crs=geometry.get("crs") or "EPSG:32650", thresholds=thresholds, min_area_m2=area,
                  compute_gw=any(key.startswith("gw_") for key in selected),
                  bandwidth_m=positive(geometry.get("bandwidth", 5000), "geometry bandwidth"),
                  radius_factor=positive(geometry.get("radius", 3), "radius factor"))
    return config


def map_preview(store, task):
    import numpy as np
    import pandas as pd
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.colors import BoundaryNorm
    from core.symbology import classify
    source = selected_sources(store, task["dataIds"])[0]
    field = task.get("field", "")
    method = task.get("method", "自然间断点")
    classes = int(task.get("classes", 5))
    if method not in {"自然间断点", "等间隔", "分位数"} or not 2 <= classes <= 12:
        raise ValueError("Invalid classification configuration")
    figure = Figure(figsize=(9, 6), dpi=140)
    FigureCanvasAgg(figure)
    axis = figure.add_subplot(111)
    if source.data_type == "栅格数据":
        import rasterio
        with rasterio.open(source.path) as dataset:
            scale = min(1, 1200 / max(dataset.shape))
            values = dataset.read(int(field or 1), out_shape=(max(1, int(dataset.height * scale)), max(1, int(dataset.width * scale))), masked=True).astype(float).filled(np.nan)
        finite = values[np.isfinite(values)]
        if not finite.size:
            raise ValueError("No valid raster cells")
        breaks, _ = classify(finite.tolist(), method, classes)
        if len(breaks) < 2 or breaks[0] == breaks[-1]:
            breaks = [float(finite.min()) - 0.5, float(finite.max()) + 0.5]
        image = axis.imshow(values, cmap="YlGnBu", norm=BoundaryNorm(breaks, 256))
        figure.colorbar(image, ax=axis, shrink=0.8)
    else:
        frame = read_table(source.path)
        if not hasattr(frame, "geometry") or field not in frame:
            raise ValueError("属性表没有可绘制的几何信息 / The attribute table has no spatial geometry")
        numeric = pd.to_numeric(frame[field], errors="coerce").to_numpy(float)
        breaks, indices = classify([value if np.isfinite(value) else None for value in numeric], method, classes)
        if not breaks:
            raise ValueError("请选择数值字段 / Select a numeric field")
        frame = frame.copy()
        frame["same_class"] = indices
        frame.plot(column="same_class", ax=axis, cmap="YlGnBu", legend=True, edgecolor="#465c69", linewidth=0.25)
    axis.set_axis_off()
    figure.tight_layout()
    directory = store.project_dir / "results" / "previews"
    directory.mkdir(exist_ok=True)
    target = directory / (source_id(source) + "-" + uuid4().hex[:8] + ".png")
    figure.savefig(target)
    return {"path": str(target), "url": "https://same-results.local/previews/" + target.name, "breaks": breaks}


def vector_preview(store, task):
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    source = selected_sources(store, task.get("dataIds", []))[0]
    if not is_vector_source(source):
        raise ValueError("请选择带几何信息的属性数据或 Shapefile 以生成矢量预览")
    frame = read_vector_frame(source.path)
    frame = frame[frame.geometry.notna() & ~frame.geometry.is_empty]
    if frame.empty:
        raise ValueError("矢量数据没有可绘制的几何要素")
    if len(frame) > 5000:
        frame = frame.sample(n=5000, random_state=0)
    figure = Figure(figsize=(7, 6), dpi=140)
    FigureCanvasAgg(figure)
    axis = figure.add_subplot(111)
    frame.plot(ax=axis, color="#75bbba", edgecolor="#315f63", linewidth=0.45, markersize=9)
    axis.set_axis_off()
    figure.tight_layout(pad=0)
    directory = store.project_dir / "results" / "previews"
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / (source_id(source) + ".png")
    figure.savefig(target, transparent=True, dpi=140, bbox_inches="tight", pad_inches=0.08)
    return {"path": str(target), "url": "https://same-results.local/previews/" + target.name}


def report(store, task, result, config, directory):
    rows = []
    groups = result.get("metrics_by_pair") or result.get("pairwise_metrics") or {"Summary": result.get("metrics", {})}
    metric_labels = {
        "samples": "有效样本数", "dropped": "剔除样本数", "me": "ME · 平均误差",
        "mae": "MAE · 平均绝对误差", "mse": "MSE · 均方误差", "rmse": "RMSE · 均方根误差",
        "mre": "MRE · 平均相对误差", "pearson": "Pearson 相关系数", "spearman": "Spearman 秩相关系数",
        "r2": "R² 决定系数", "aicc": "AICc · 模型诊断量", "lme": "局部 ME",
        "lmae": "局部 MAE", "lmse": "局部 MSE", "lrmse": "局部 RMSE",
        "gwr_r2": "GWR R²", "local_r2_median": "局部 R² 中位数", "local_corr_median": "局部相关系数中位数",
        "coefficient_median": "局部回归系数中位数", "lme_median": "局部 ME 中位数",
        "lmae_median": "局部 MAE 中位数", "lmre_median": "局部 MRE 中位数", "lrmse_median": "局部 RMSE 中位数",
    }
    selected_metrics = set(config.get("selected_metrics") or ())
    always_display = {"samples", "dropped"}
    for label, metrics in groups.items():
        if not isinstance(metrics, dict):
            continue
        rows.append("<h2>" + html.escape(label) + "</h2><table><tr><th>评价指标</th><th>结果</th></tr>")
        for name, value in metrics.items():
            if selected_metrics and name.removesuffix("_median") not in selected_metrics and name not in always_display:
                continue
            if value is None or value == {} or value == []:
                continue
            display = format(value, ".7g") if isinstance(value, float) else str(value)
            rows.append("<tr><td>" + html.escape(metric_labels.get(name, name.replace("_", " "))) + "</td><td>" + html.escape(display) + "</td></tr>")
        rows.append("</table>")
    def configuration_rows(value, parent=""):
        output = []
        if isinstance(value, dict):
            for key, child in value.items():
                if child is None or child == "" or child == [] or child == {}:
                    continue
                output.extend(configuration_rows(child, key))
        elif isinstance(value, (list, tuple)):
            if value:
                output.append((parent, "、".join(map(str, value))))
        else:
            output.append((parent, "是" if value is True else "否" if value is False else str(value)))
        return output

    config_labels = {
        "data_names": "参与比较的数据", "data_ids": "数据记录", "fields": "比较字段",
        "join_keys": "空间单元配对字段", "selected_metrics": "计算指标", "outputs": "生成图件",
        "analysis_type": "分析类型", "gwr_enabled": "局部分析", "bandwidth": "带宽设置",
        "window_size": "局部窗口", "window": "局部窗口", "strategy": "带宽策略",
        "min": "带宽下限", "max": "带宽上限", "step": "搜索步长", "kernel": "核函数",
        "adaptive": "自适应带宽", "crs": "坐标系", "nodata": "NoData 处理",
        "resampling": "重采样方法", "output_dir": "结果目录", "bandwidth_strategy": "带宽策略",
        "bandwidth_mode": "邻域类型", "bandwidth_approach": "自动选择准则",
        "gwr_bandwidth_used": "实际使用带宽", "gwr_projection_method": "投影选择方式",
        "gwr_valid_samples": "GWR 有效样本数", "gwr_distinct_locations": "不同空间位置数",
    }
    display_config = dict(config)
    if config.get("gwr_enabled"):
        for axis in ("coordinate_x", "coordinate_y"):
            if display_config.get(axis) == "coord_":
                display_config.pop(axis)
        if not (display_config.get("coordinate_x") and display_config.get("coordinate_y")):
            display_config.pop("coordinate_crs", None)
        unit = {"距离（米）": "米", "最近邻个数": "个邻居"}.get(config.get("bandwidth_mode"))
        for key in ("bandwidth", "gwr_bandwidth_used"):
            value = display_config.get(key)
            if unit and value is not None:
                try:
                    number = float(value)
                except (TypeError, ValueError):
                    continue
                precision = 0 if unit == "个邻居" else 2
                display_config[key] = f"{number:,.{precision}f} {unit}"
    config_entries = configuration_rows(display_config)
    config_html = "<p>本次运行没有需要展示的额外参数。</p>" if not config_entries else "<table><tr><th>配置项</th><th>内容</th></tr>" + "".join(
        "<tr><th>" + html.escape(config_labels.get(key, key.replace("_", " "))) + "</th><td>" + html.escape(value) + "</td></tr>"
        for key, value in config_entries
    ) + "</table>"
    target = directory / "report.html"
    target.write_text('<!doctype html><meta charset="utf-8"><title>SAME 报告</title><style>body{font:15px/1.65 "Microsoft YaHei",Segoe UI,sans-serif;max-width:1000px;margin:40px auto;padding:0 22px;color:#172c32;background:#f7f9f8}h1,h2{color:#103d42}h1{font-size:28px}h2{margin-top:30px;font-size:19px}table{border-collapse:collapse;width:100%;margin:12px 0 22px;background:white;border-radius:8px;overflow:hidden}td,th{border:1px solid #d8e1df;padding:10px 12px;text-align:left}th{background:#edf3f1;font-weight:650}p{color:#405550}</style><h1>' + html.escape(task["name"]) + '</h1><p>项目：' + html.escape(store.project_name) + '</p><p>' + html.escape(result.get("message", "")) + '</p>' + "".join(rows) + '<h2>运行参数</h2>' + config_html, encoding="utf-8")
    result.setdefault("artifacts", {})["report"] = str(target)


ATTRIBUTE_BANDWIDTH_METRICS = {
    "local_r2", "coefficient", "local_corr", "lme", "lmae", "lmre", "lrmse"
}
RASTER_BANDWIDTH_METRICS = {
    "lme", "lmae", "lmse", "lrmse", "lmre", "local_corr", "coefficient_origin", "local_r2_origin"
}


def bandwidth_candidates(task, kind):
    bandwidth = task.get("bandwidth", {})
    start_key = "windowStart" if kind == "raster" else "exploreMin"
    end_key = "windowEnd" if kind == "raster" else "exploreMax"
    step_key = "windowStep" if kind == "raster" else "exploreStep"
    lower = positive(bandwidth.get(start_key, bandwidth.get("min", 5 if kind == "raster" else 100)), "bandwidth start")
    upper = positive(bandwidth.get(end_key, bandwidth.get("max", 25 if kind == "raster" else 1000)), "bandwidth end")
    step = positive(bandwidth.get(step_key, bandwidth.get("step", 2 if kind == "raster" else 100)), "bandwidth step")
    if lower > upper:
        raise ValueError("带宽起始值不能大于结束值 / Bandwidth start must not exceed end")
    if kind == "attribute":
        lower, upper, step = int(lower), int(upper), int(step)
        if lower <= 0 or upper <= 0 or step <= 0:
            raise ValueError("属性带宽必须是正整数米数 / Attribute bandwidths must be positive integer metres")
        candidates = list(range(lower, upper + 1, step))
    else:
        lower, upper, step = int(lower), int(upper), int(step)
        if lower < 3 or upper < 3 or lower % 2 == 0 or upper % 2 == 0 or step <= 0 or step % 2:
            raise ValueError("栅格带宽区间的起止值必须是不小于 3 的奇数，步长必须为正偶数 / Raster window bounds must be odd integers >= 3 and the step must be a positive even integer")
        candidates = list(range(lower, upper + 1, step))
    if not candidates or len(candidates) > 101:
        raise ValueError("带宽区间至少需要一个候选值且不能超过 101 个 / Bandwidth range must contain 1 to 101 candidates")
    return candidates


def bandwidth_metric(task, kind):
    allowed = ATTRIBUTE_BANDWIDTH_METRICS if kind == "attribute" else RASTER_BANDWIDTH_METRICS
    metric = task.get("bandwidth", {}).get("metric", "")
    if metric not in allowed:
        metric = next((key for key in task.get("selected", []) if key in allowed), "")
    if not metric:
        raise ValueError("请先选择一个局部指标作为带宽动画指标 / Select a local metric for the bandwidth animation")
    return metric


def artifact_for_metric(result, metric):
    for name, path in (result.get("artifacts") or {}).items():
        if not path or Path(path).suffix.lower() not in {".tif", ".tiff"}:
            continue
        if name.endswith("__" + metric) or Path(path).stem.endswith("_" + metric):
            return str(path)
    raise ValueError(f"未找到局部指标 {metric} 的 GeoTIFF 产物 / Local metric GeoTIFF not found: {metric}")


def compact_raster_preview(source_path, target_path, maximum_dimension=1200):
    import numpy as np
    import rasterio
    from rasterio.enums import Resampling

    with rasterio.open(source_path) as source:
        scale = min(1.0, maximum_dimension / max(source.width, source.height))
        width = max(1, round(source.width * scale))
        height = max(1, round(source.height * scale))
        values = source.read(1, out_shape=(height, width), resampling=Resampling.nearest, masked=True)
        nodata = source.nodata if source.nodata is not None else -9999.0
        data = np.asarray(values.filled(nodata), dtype="float32")
        profile = source.profile.copy()
        profile.update(driver="GTiff", width=width, height=height,
                       transform=source.transform * source.transform.scale(source.width / width, source.height / height),
                       count=1, dtype="float32", nodata=nodata, compress="LZW")
    target_path = Path(target_path)
    target_path.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(target_path, "w", **profile) as target:
        target.write(data, 1)
    return str(target_path)


def run_bandwidth_gif(store, task, configured_rscript):
    from core.bandwidth_visualization import METRIC_LABELS, create_bandwidth_gif

    kind = task.get("kind")
    if kind not in {"attribute", "raster"}:
        raise ValueError("带宽区间动画目前仅支持属性和栅格任务 / Bandwidth animation supports attribute and raster tasks only")
    candidates = bandwidth_candidates(task, kind)
    metric = bandwidth_metric(task, kind)
    run_id = datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid4().hex[:6]
    directory = store.project_dir / "results" / "bandwidth_gifs" / f"{task.get('id', 'task')}-{run_id}"
    directory.mkdir(parents=True, exist_ok=True)
    rscript = rscript_path(configured_rscript)
    metadata = {"task_name": task.get("name", kind), "metric_label": METRIC_LABELS.get(metric, metric)}

    if kind == "attribute":
        config = build_config(store, task, directory)
        config["bandwidth_mode"] = "距离（米）"
        config["auto_bandwidth"] = False
        config["bandwidth"] = candidates[0]
        runner = RRunner(ROOT / "core/algorithms/scripts/attribute/gwr_bandwidth.R", rscript)
        curve = runner.run({**config, "bandwidths": candidates}, directory / "bandwidth_search.json")
        if curve.get("status") != "success":
            raise ValueError(curve.get("message", "属性带宽探索失败 / Attribute bandwidth exploration failed"))
        source_path = config.get("data_path") or config.get("shp_path")
        metadata.update(coordinate_x=config.get("coordinate_x", ""), coordinate_y=config.get("coordinate_y", ""), coordinate_crs=config.get("coordinate_crs", ""))
        output = directory / f"{metric}.gif"
        frames = create_bandwidth_gif(curve, kind, metric, source_path, output, metadata)
        result = {"status": "success", "mode": kind, "metric": metric, "bandwidths": candidates, "frames": frames,
                  "path": str(output), "url": "https://same-results.local/" + output.relative_to(store.project_dir / "results").as_posix(),
                  "bandwidth_search": str(directory / "bandwidth_search.json")}
    else:
        config = build_config(store, task, directory)
        config.update(selected_metrics=[metric], write_scatter_plot=False, write_difference=False, write_local_rasters=True)
        previews = []
        for candidate in candidates:
            frame_directory = directory / f"window-{candidate}"
            frame_directory.mkdir(parents=True, exist_ok=True)
            frame_config = {**config, "output_dir": str(frame_directory), "window_size": candidate}
            frame_result = asdict(AnalysisEngine(frame_directory, rscript).run(frame_config))
            if frame_result.get("status") != "success":
                raise ValueError(frame_result.get("message", f"栅格窗口 {candidate} 像元计算失败 / Raster window {candidate} failed"))
            source_preview = artifact_for_metric(frame_result, metric)
            compact_preview = directory / "previews" / f"window-{candidate}.tif"
            previews.append(compact_raster_preview(source_preview, compact_preview))
            resolved_frame_directory = frame_directory.resolve()
            if resolved_frame_directory.is_relative_to(directory.resolve()) and resolved_frame_directory != directory.resolve():
                shutil.rmtree(resolved_frame_directory)
        output = directory / f"{metric}.gif"
        frames = create_bandwidth_gif({"bandwidths": candidates, "previews": previews}, kind, metric, "", output, metadata)
        result = {"status": "success", "mode": kind, "metric": metric, "bandwidths": candidates, "frames": frames,
                  "path": str(output), "url": "https://same-results.local/" + output.relative_to(store.project_dir / "results").as_posix(),
                  "previews": previews}
    write_json(directory / "metadata.json", result)
    result["metadata"] = str(directory / "metadata.json")
    return result


def run_task(store, task, configured_rscript):
    run_id = datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid4().hex[:6]
    directory = None
    config = {}
    try:
        task_id = task["id"]
        if not isinstance(task_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", task_id) or Path(task_id).is_reserved():
            raise ValueError("无效的任务 ID / Invalid task ID")
        results_root = store.project_dir / "results"
        directory = results_root / task_id / run_id
        if not directory.resolve().is_relative_to(results_root.resolve()):
            directory = None
            raise ValueError("结果目录超出项目范围 / Invalid results directory")
        directory.mkdir(parents=True)
        config = build_config(store, task, directory)
        rscript = rscript_path(configured_rscript)
        curve = None
        if config.get("gwr_enabled"):
            from core.attribute_gwr import check_gwr_input, validate_adaptive_bandwidth
            from core.validation import prepare_gwr_parameters

            config = prepare_gwr_parameters(config, directory)
            sample_count = check_gwr_input(config)
            if config["bandwidth_mode"] == "最近邻个数" and config["bandwidth_strategy"] == "指定单值":
                validate_adaptive_bandwidth(config["bandwidth"], sample_count)
        if config.get("gwr_enabled") and config["bandwidth_strategy"] == "搜索区间":
            import numpy as np
            lower = positive(task["bandwidth"]["min"], "lower bandwidth")
            upper = positive(task["bandwidth"]["max"], "upper bandwidth")
            step = positive(task["bandwidth"].get("step", 5), "bandwidth step")
            if upper < lower or (upper - lower) / step > 100:
                raise ValueError("带宽区间无效或超过 101 个候选值 / Invalid range or more than 101 candidates")
            candidates = np.arange(lower, upper + step * 0.001, step).tolist()
            if config["bandwidth_mode"] == "最近邻个数":
                for value in (lower, upper, step):
                    if not value.is_integer():
                        raise ValueError("自适应带宽的区间与步长须为整数。")
                for value in candidates:
                    validate_adaptive_bandwidth(value, sample_count)
                validate_adaptive_bandwidth(upper, sample_count)
            runner = RRunner(ROOT / "core/algorithms/scripts/attribute/gwr_bandwidth.R", rscript)
            curve = runner.run({**config, "bandwidths": candidates}, directory / "bandwidth_search.json")
            if curve.get("status") != "success":
                raise ValueError(curve.get("message", "Bandwidth search failed"))
            valid = [row for row in curve["curve"] if row.get("aicc") is not None and math.isfinite(float(row["aicc"]))]
            if not valid:
                raise ValueError("区间中没有有效模型，请检查带宽和字段 / No valid model in the interval")
            best = min(valid, key=lambda row: float(row["aicc"]))
            config.update(bandwidth=best["bandwidth"], auto_bandwidth=False)
        engine = AnalysisEngine(directory, rscript)
        result = asdict(engine.run(config))
        if result["status"] != "success":
            raise AlgorithmExecutionError(result.get("message", "Algorithm failed"), result.get("diagnostics", {}))
        if config.get("gwr_enabled") and result["metrics"].get("bandwidth") is not None:
            config["gwr_bandwidth_used"] = result["metrics"]["bandwidth"]
        result["configuration"] = config
        if curve:
            result["bandwidth_search"] = curve
            result["artifacts"]["bandwidth_search"] = str(directory / "bandwidth_search.json")
        report(store, task, result, config, directory)
        write_json(directory / "result.json", result)
        return {"id": run_id, "taskId": task["id"], "taskName": task["name"], "kind": task["kind"],
                "dataNames": [Path(path).name for path in config.get("raster_paths", [])] or [source.name for source in selected_sources(store, task["dataIds"])],
                "selected": task["selected"], "createdAt": datetime.now().isoformat(timespec="seconds"),
                "preview": False, "status": "success", "configuration": config, "result": result}
    except Exception as error:
        diagnostics = exception_diagnostics(error, "交叉验证运行")
        result = {"status": "error", "engine": config.get("backend", "分析算法"), "message": str(error), "diagnostics": diagnostics}
        failed_run = {
            "id": run_id,
            "taskId": task.get("id", ""),
            "taskName": task.get("name", "未命名任务"),
            "kind": task.get("kind", ""),
            "dataNames": [Path(path).name for path in config.get("raster_paths", [])],
            "selected": task.get("selected", []),
            "createdAt": datetime.now().isoformat(timespec="seconds"),
            "preview": False,
            "status": "failed",
            "error": str(error),
            "diagnostics": diagnostics,
            "configuration": config or {"task": task},
            "result": result,
        }
        try:
            if directory is not None and directory.is_dir():
                write_json(directory / "result.json", {**result, "configuration": config or {"task": task}})
        except OSError:
            pass
        return failed_run


def dispatch(operation, payload):
    project = Path(payload["project"]).resolve()
    if operation == "create":
        return load_project(ProjectStore.create_project(project, payload["name"]))
    if not (project / ProjectStore.MANIFEST_NAME).is_file():
        raise ValueError("SAME 项目文件不存在 / SAME project manifest not found")
    store = ProjectStore(project, cleanup_on_open=False)
    if operation == "load":
        return load_project(store)
    if operation == "dataPreviewPage":
        sources = selected_sources(store, [payload["id"]])
        source = sources[0]
        if Path(source.path).suffix.lower() != ".csv" and not is_vector_source(source):
            raise ValueError("属性表分页支持 CSV 和矢量图层。")
        return read_attribute_page(source.path, int(payload.get("offset", 0)),
                                   int(payload.get("pageSize", 50)))
    if operation == "vectorPreview":
        return vector_preview(store, payload.get("task", {}))
    if operation == "mapPreview":
        from core.swipe import render_map
        task = payload.get("task", {})
        sources = selected_sources(store, task.get("dataIds", []))
        return render_map(sources, store.project_dir / "results" / "previews" / "map", task)
    if operation == "swipePreview":
        from core.swipe import render_swipe
        task = payload.get("task", {})
        sources = selected_sources(store, task.get("dataIds", []))
        return render_swipe(sources, store.project_dir / "results" / "previews" / "swipe", task)
    if operation == "import":
        imported, errors = [], []
        for path in payload["paths"]:
            try:
                if Path(path).suffix.lower() == ".shp":
                    for extension in (".dbf", ".shx", ".prj"):
                        if not any(item.suffix.lower() == extension for item in Path(path).parent.glob(Path(path).stem + ".*")):
                            raise ValueError("Shapefile 缺少 " + extension)
                source = store.import_source(path)
                if source.reader == "fallback":
                    raise ValueError("; ".join(source.warnings) or "无法读取 / Could not read file")
                imported.append(source_payload(source))
            except Exception as error:
                errors.append(Path(path).name + ": " + str(error))
        return {"data": imported, "errors": errors}
    if operation == "remove":
        identifier = payload.get("id", "")
        source = next((item for item in store.sources if source_id(item) == identifier), None)
        if source is None:
            raise ValueError("项目中找不到该数据 / Dataset not found in this project")
        source_path = Path(source.path).resolve()
        if not source_path.is_relative_to(store.project_dir):
            raise ValueError("拒绝删除项目目录以外的数据 / Refusing to delete data outside the project")
        if source.data_type == "几何数据" and source_path.suffix.lower() == ".shp":
            for sidecar in source_path.parent.glob(source_path.stem + ".*"):
                if sidecar.is_file():
                    sidecar.unlink()
        elif source_path.suffix.lower() == ".gml":
            for extension in (".xsd", ".gfs"):
                sidecar = source_path.with_suffix(extension)
                if sidecar.is_file():
                    sidecar.unlink()
            if source_path.is_file():
                source_path.unlink()
        elif source_path.is_file():
            source_path.unlink()
        if not store.remove_source(str(source_path)):
            raise ValueError("数据已不存在 / Dataset is already removed")
        return {"removed": identifier}
    if operation == "save":
        current = json.loads(store.manifest_path.read_text(encoding="utf-8"))
        current["client_state"] = {key: value for key, value in payload["state"].items() if key in {"tasks", "runs", "bandwidthGifs", "preprocessHistory", "activeTaskId", "currentDataId", "activeReportId"}}
        write_json(store.manifest_path, current)
        return {"saved": True}
    if operation == "run":
        return run_task(store, payload["task"], payload.get("rscript", ""))
    if operation == "bandwidthGif":
        return run_bandwidth_gif(store, payload["task"], payload.get("rscript", ""))
    if operation == "agent":
        request = payload.get("task", payload)
        from core.agent.orchestrator import route_agent_request

        return route_agent_request(store.project_dir, request, payload.get("rscript", ""))
    if operation == "categories":
        task = payload["task"]
        sources = selected_sources(store, task["dataIds"])
        return {"values": [sorted(read_table(source.path)[field].dropna().astype(str).unique().tolist()) for source, field in zip(sources, task["fields"])]}
    if operation == "map":
        return map_preview(store, payload["task"])
    if operation == "preprocess":
        from core.raster_processing import RasterPreprocessor
        task = payload["task"]
        tool = task.get("tool", "")
        sources = selected_sources(store, task.get("dataIds", []))
        if tool == "栅格对齐":
            if len(sources) < 2 or any(source.data_type != "栅格数据" for source in sources):
                raise ValueError("请选择至少两份栅格数据 / Select at least two raster datasets")
            reference_id = task.get("referenceId", "")
            reference = next((source for source in sources if source_id(source) == reference_id), sources[0])
            output_prefix = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", str(task.get("outputName") or "aligned")).strip(" .") or "aligned"
            processor = RasterPreprocessor(project)
            result = processor.preprocess(
                sources,
                reference_path=reference.path,
                resampling_method=task.get("resampling", "bilinear"),
                output_prefix=output_prefix,
            )
            if result.status != "success":
                raise ValueError(result.message)
            derived = []
            for item in result.processed or []:
                derived.append(source_payload(store.import_source(item["aligned_path"])))
            return {"message": result.message, "message_en": f"Raster alignment complete: {len(derived)} datasets resampled to the reference grid.", "data": derived, "details": result.to_dict()}
        if tool == "连接属性表与边界":
            return preprocess_boundary_join(store, sources, task)
        if tool == "字段与空间单元匹配":
            return preprocess_attribute_match(store, sources, task)
        if tool == "表格结构整理":
            if len(sources) != 1:
                raise ValueError("请选择一份 Excel 工作簿 / Select one Excel workbook")
            return preprocess_excel_table(store, sources[0], task)
        if tool == "缺失值筛选":
            if len(sources) != 1 or sources[0].data_type == "栅格数据":
                raise ValueError("请选择一份属性表或矢量属性数据 / Select one attribute table or vector attribute dataset")
            return preprocess_missing_values(store, sources[0], task)
        if tool == "坐标系转换":
            if len(sources) != 1:
                raise ValueError("请选择一份矢量数据 / Select one vector dataset")
            return preprocess_vector_crs(store, sources[0], task)
        if tool == "矢量修复":
            if len(sources) != 1:
                raise ValueError("请选择一份矢量数据 / Select one vector dataset")
            return preprocess_vector_repair(store, sources[0], task)
        raise ValueError("未知的预处理操作 / Unsupported preprocessing operation")
    raise ValueError("Unsupported operation")


def main():
    operation = sys.argv[1] if len(sys.argv) > 1 else ""
    try:
        payload = json.load(sys.stdin)
        with contextlib.redirect_stdout(sys.stderr):
            result = dispatch(operation, payload)
        print(json.dumps(result, ensure_ascii=False, allow_nan=False, default=str))
    except Exception as error:
        if operation == "agent":
            try:
                log_path = ROOT / ".runtime" / "logs" / "agent-errors.log"
                log_path.parent.mkdir(parents=True, exist_ok=True)
                with log_path.open("a", encoding="utf-8") as log:
                    log.write(f"\n[{datetime.now().isoformat(timespec='seconds')}] {type(error).__name__}: {error}\n")
                    log.write(traceback.format_exc())
            except OSError:
                pass
        print(json.dumps({"error": str(error)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
