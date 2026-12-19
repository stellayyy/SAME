from __future__ import annotations

import re

from .provincial_gdp import PROVINCES, normalize_province_names


def parse_domestic_gdp_request(raw):
    indicator = str(raw.get("indicator", "")).lower().replace(" ", "_")
    if indicator not in {"nominal_gdp", "gdp", "地区生产总值", "地区生产总值(gdp)", "地区生产总值（gdp）"}:
        raise ValueError("国内检索目前要求名义 GDP 指标。")
    if raw.get("time_reference") == "publication_year":
        raise ValueError("请明确要比较的数据所属年份。出版年份不能直接当作统计数据年份。")
    requested_year = raw.get("year")
    if requested_year is None and raw.get("time_reference") == "observation_year":
        requested_year = raw.get("time_value")
    if type(requested_year) is not int or not 1900 <= requested_year <= 2100:
        raise ValueError("请指定有效的数据所属年份。")
    spatial_units = raw.get("spatial_units") or []
    scope = raw.get("scope")
    requested_count = raw.get("requested_unit_count")
    if requested_count is not None and (type(requested_count) is not int or requested_count < 2):
        raise ValueError("用于交叉验证的空间单元数量至少为 2。")
    if requested_count is not None and scope == "count_from_available":
        spatial_units = []
    elif requested_count is not None and spatial_units and all(
        isinstance(value, str) and _is_collective_province_scope(value) for value in spatial_units
    ):
        spatial_units = []
        scope = "count_from_available"
    if requested_count is not None and spatial_units and len(spatial_units) != requested_count:
        raise ValueError("指定的空间单元数量与名称列表数量不一致。")
    if scope in {"mainland_provinces", "all"} and not spatial_units:
        province_names = list(PROVINCES)
    elif scope == "count_from_available" and not spatial_units:
        province_names = list(PROVINCES)
    else:
        province_names = normalize_province_names(spatial_units)
    if requested_count is not None and spatial_units and len(province_names) != requested_count:
        raise ValueError("指定的空间单元数量与有效名称数量不一致。")
    province_codes = [PROVINCES[name] for name in province_names]
    resolved_scope = "mainland_provinces" if set(province_names) == set(PROVINCES) else "province_subset"
    return {
        "catalog": "china_provincial_gdp",
        "indicator": "nominal_gdp",
        "scope": scope or resolved_scope,
        "selection_mode": "count" if requested_count is not None and not spatial_units else "explicit" if spatial_units else "all",
        "requested_unit_count": requested_count,
        "year": requested_year,
        "countries": ["CHN"],
        "spatial_level": "省级",
        "province_names": province_names,
        "province_codes": province_codes,
        "country_names": ["中国大陆全部省级行政区" if resolved_scope == "mainland_provinces"
                           else f"中国大陆指定的 {len(province_names)} 个省级行政区"],
        "unit": "亿元人民币",
    }


def _is_collective_province_scope(value: str) -> bool:
    text = re.sub(r"\s+", "", value)
    collective_terms = ("全部", "所有", "各省", "全省级", "全域", "全国", "中国大陆", "大陆地区")
    if any(term in text for term in collective_terms) and "省" in text:
        return True
    return bool(re.fullmatch(r"\d+个省(?:份|级行政区)?", text))
