"""Validate common spatial observations and resolve attribute GWR parameters."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
from pyproj import CRS

from .io.readers import read_vector_frame

# The current model fits one explanatory variable and an intercept per pair.
MIN_GWR_SAMPLES = 4
# The installed GWmodel adaptive bw.gwr searches from 20 neighbors.
MIN_AUTO_ADAPTIVE_SAMPLES = 20


def validate_adaptive_bandwidth(value, sample_count):
    if not math.isfinite(value) or int(value) != value or not MIN_GWR_SAMPLES <= value <= sample_count:
        raise ValueError(f"当前有 {sample_count} 条有效配对。自适应带宽须为 {MIN_GWR_SAMPLES}–{sample_count} 之间的整数。")


def _working_projection(spatial, requested):
    geographic = spatial.to_crs(4326)
    positions = geographic.geometry.representative_point()
    lon, lat = positions.x.to_numpy(), positions.y.to_numpy()
    if not (np.isfinite(lon).all() and np.isfinite(lat).all() and (np.abs(lat) <= 90).all()):
        raise ValueError("输入坐标无法转换为有效的经纬度，请核对原始坐标系。")

    if requested:
        projected = CRS.from_user_input(requested)
        if not projected.is_projected or any(axis.unit_conversion_factor != 1 for axis in projected.axis_info):
            raise ValueError("GWR 需要以米为单位的投影坐标系。")
        area = projected.area_of_use
        if area is not None:
            west, south, east, north = area.bounds
            within_longitude = (lon >= west) & (lon <= east) if west <= east else (lon >= west) | (lon <= east)
            if not (within_longitude & (lat >= south) & (lat <= north)).all():
                raise ValueError("当前 GWR 投影的适用范围未覆盖全部有效样本。请将投影 CRS 留空以按范围自动选择，或填写适用的米制投影。")
        return projected, projected.to_string(), "指定"

    # A spherical mean places the center on the correct side of the antimeridian.
    x, y = np.radians(lon), np.radians(lat)
    vectors = np.column_stack((np.cos(y) * np.cos(x), np.cos(y) * np.sin(x), np.sin(y)))
    center = vectors.mean(axis=0)
    length = np.linalg.norm(center)
    if length < 1e-8 or (vectors @ (center / length) <= 0).any():
        raise ValueError("样本分布过广，无法为 GWR 自动选择局部投影。请按分析范围拆分数据，或指定合适的米制投影。")
    lon0 = math.degrees(math.atan2(center[1], center[0]))
    lat0 = math.degrees(math.atan2(center[2], math.hypot(center[0], center[1])))
    definition = f"+proj=aeqd +lat_0={lat0:.8f} +lon_0={lon0:.8f} +datum=WGS84 +units=m +no_defs"
    return CRS(definition), definition, "按有效样本范围自动选择"


def check_gwr_input(config):
    """Validate the exact vector layer and complete cases that R will receive."""
    spatial = read_vector_frame(config["shp_path"])
    fields = config["variables"]
    values = spatial[fields].apply(pd.to_numeric, errors="coerce").to_numpy(dtype=float)
    mask = np.isfinite(values).all(axis=1)
    count = int(mask.sum())
    if count < MIN_GWR_SAMPLES:
        raise ValueError(f"GWR 至少需要 {MIN_GWR_SAMPLES} 条有效配对，目前只有 {count} 条。")
    if (config.get("auto_bandwidth") and config.get("bandwidth_mode") == "最近邻个数"
            and count < MIN_AUTO_ADAPTIVE_SAMPLES):
        raise ValueError(
            f"当前有 {count} 条有效配对，自适应自动带宽需要至少 {MIN_AUTO_ADAPTIVE_SAMPLES} 条。"
            f"请在 {MIN_GWR_SAMPLES}–{count} 个近邻内指定带宽，或设置搜索区间。"
        )
    if any(len(np.unique(values[mask, i])) < 2 for i in range(len(fields))):
        raise ValueError("参与 GWR 的字段在有效样本中为常量，无法评估回归。")
    usable = spatial.loc[mask]
    geometry = usable.geometry
    if (usable.crs is None
            or not (geometry.notna() & ~geometry.is_empty & geometry.is_valid
                    & geometry.geom_type.isin(["Point", "Polygon", "MultiPolygon"])).all()):
        raise ValueError("GWR 有效记录需要已知坐标系和有效点或面几何，请检查或修复输入。")
    requested = str(config.get("crs") or "").strip()
    projected, definition, method = _working_projection(usable, requested)
    locations = usable.to_crs(projected).geometry.centroid
    positions = np.column_stack((locations.x, locations.y))
    if not np.isfinite(positions).all():
        raise ValueError("GWR 投影后存在无效位置，请核对输入坐标系或更换投影。")
    distinct = len(np.unique(positions, axis=0))
    if distinct < MIN_GWR_SAMPLES:
        raise ValueError(f"GWR 至少需要 {MIN_GWR_SAMPLES} 个独立空间位置，目前只有 {distinct} 个。")
    config.update(crs=definition, gwr_projection_method=method, gwr_valid_samples=count, gwr_distinct_locations=distinct)
    return count
