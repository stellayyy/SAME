"""Join table records to polygon boundaries for project map layers."""
from __future__ import annotations

import pandas as pd


def join_keys(values, label):
    """Normalize whitespace while preserving textual IDs and leading zeroes."""
    keys = values.astype("string").str.strip()
    if keys.isna().any() or keys.eq("").any():
        raise ValueError(f"{label}连接键存在空值。")
    duplicates = keys[keys.duplicated()].unique().tolist()
    if duplicates:
        raise ValueError(f"{label}连接键重复，请先筛选年份或整理记录：{', '.join(duplicates[:8])}")
    return keys


def _polygon_parts(geometry):
    if geometry.geom_type == "Polygon":
        return [geometry]
    if geometry.geom_type in {"MultiPolygon", "GeometryCollection"}:
        return [polygon for part in geometry.geoms for polygon in _polygon_parts(part)]
    return []


def repair_polygon_boundaries(frame, keys):
    """Repair only the selected polygon features without dropping any keys."""
    from shapely import make_valid, union_all

    result = frame.copy()
    repaired = []
    for index, geometry in result.geometry.items():
        key = keys.at[index]
        if geometry is None or geometry.is_empty or geometry.geom_type not in {"Polygon", "MultiPolygon"}:
            raise ValueError(f"边界 {key} 缺少可用的面几何。")
        if not geometry.is_valid:
            fixed = union_all(_polygon_parts(make_valid(geometry)))
            if fixed.is_empty or not fixed.is_valid or fixed.geom_type not in {"Polygon", "MultiPolygon"}:
                raise ValueError(f"边界 {key} 修复后仍无有效面几何，请更换或检查边界数据。")
            result.at[index, result.geometry.name] = fixed
            repaired.append(str(key))
    return result.geometry, repaired


def join_attributes_to_boundaries(table, boundaries, table_key, boundary_key, fields=None):
    """Match the requested table units one-to-one and keep one geometry per row."""
    import geopandas as gpd

    if table.empty:
        raise ValueError("属性表没有数据记录。")
    if not isinstance(boundaries, gpd.GeoDataFrame) or boundaries.crs is None:
        raise ValueError("边界数据需要面几何和已知坐标系。")
    if table_key not in table or boundary_key not in boundaries:
        raise ValueError("所选连接字段不存在。")
    requested = join_keys(table[table_key], "属性表")
    boundary_keys = boundaries[boundary_key].astype("string").str.strip()
    selected = boundaries.loc[boundary_keys.isin(requested)].reset_index(drop=True)
    selected_keys = join_keys(selected[boundary_key], "所选边界")
    missing = requested[~requested.isin(selected_keys)].tolist()
    if missing:
        examples = ", ".join(missing[:12])
        raise ValueError(f"有 {len(missing)} 条属性记录缺少对应边界：{examples}。请核对连接字段或补充边界。")

    columns = list(table.columns) if fields is None else list(dict.fromkeys([table_key, *fields]))
    if any(column not in table for column in columns):
        raise ValueError("要保留的属性字段不存在。")
    shapes, repaired = repair_polygon_boundaries(selected, selected_keys)
    shapes.index = selected_keys
    shapes = shapes.reindex(requested)
    # GeoPackage reserves its feature ID and geometry column names.
    reserved = {"fid", "geom", "geometry"}
    used = reserved | {column.casefold() for column in columns}
    field_mapping = {}
    for column in columns:
        if column.casefold() not in reserved:
            continue
        renamed = f"attribute_{column}"
        while renamed.casefold() in used:
            renamed = f"attribute_{renamed}"
        field_mapping[column] = renamed
        used.add(renamed.casefold())
    attributes = table.loc[:, columns].reset_index(drop=True).rename(columns=field_mapping)
    output = gpd.GeoDataFrame(attributes, geometry=shapes.reset_index(drop=True).rename("geometry"),
                              crs=boundaries.crs)
    return output, {"matched_rows": len(output), "repaired_codes": repaired,
                    "field_mapping": {column: field_mapping.get(column, column) for column in columns},
                    "unused_boundary_features": len(boundaries) - len(selected)}
