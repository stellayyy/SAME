"""Shared query definitions for the currently connected cross-country GDP demo."""

from __future__ import annotations

from datetime import datetime, timezone


COUNTRIES = {
    "DEU": ("DE", "德国"),
    "FRA": ("FR", "法国"),
    "ITA": ("IT", "意大利"),
    "ESP": ("ES", "西班牙"),
}

SOURCES = {
    "worldbank": ("世界银行", "NY.GDP.MKTP.CN", "当年价格 GDP（本币，当前四国样例使用欧元）"),
    "eurostat": ("Eurostat", "nama_10_gdp / B1GQ / CP_MEUR", "市场价格 GDP（当年价格，百万欧元）"),
}


def query_gdp(raw: dict) -> dict:
    """Validate the current cross-country GDP demo query."""
    if raw.get("indicator") != "nominal_gdp":
        raise ValueError("此属性 Demo 支持以欧元计的名义 GDP，请明确比较指标。")
    countries = raw.get("countries")
    year = raw.get("year")
    if type(year) is not int or not 2002 <= year <= datetime.now(timezone.utc).year:
        raise ValueError("请提供 2002 年起的一个有效数据年份。")
    if not isinstance(countries, list) or any(
        type(code) is not str or code not in COUNTRIES for code in countries
    ):
        raise ValueError("此 Demo 支持德国、法国、意大利和西班牙的名义 GDP。请补充样例国家。")
    codes = list(dict.fromkeys(countries))
    if len(codes) < 2:
        raise ValueError("请指定至少两个样例国家作为共同空间单元。")
    return {"year": year, "countries": codes, "indicator": "nominal_gdp"}
