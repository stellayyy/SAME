"""Eurostat adapter for the connected cross-country GDP demo."""

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from urllib.parse import urlencode

from ..gdp_demo import COUNTRIES, SOURCES
from ..parsers.json_parser import read_json_url


PROVIDER_ID = "eurostat"
PORTAL_NAME = "Eurostat"


def supports(query: dict) -> bool:
    return query.get("indicator") in {"nominal_gdp", "gdp"} and all(
        code in COUNTRIES for code in query.get("countries", [])
    )


def fetch(query: dict, reader=None) -> list[dict]:
    reader = reader or read_json_url
    year, codes = query["year"], query["countries"]

    def fetch_country(code):
        geo = COUNTRIES[code][0]
        dimensions = {"freq": "A", "unit": "CP_MEUR", "na_item": "B1GQ", "geo": geo, "time": year}
        url = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/nama_10_gdp?" + urlencode(
            {"lang": "EN", **dimensions}
        )
        payload = reader(url)
        expected = {key: (str(value) if key == "time" else value)
                    for key, value in dimensions.items()}
        if any(set(payload["dimension"][key]["category"]["index"]) != {value}
               for key, value in expected.items()):
            raise ValueError(f"Eurostat 返回了意外的统计维度：{code} / {year}")
        if any(size != 1 for size in payload["size"]):
            raise ValueError("Eurostat 返回多条无法唯一定位的记录")
        value = payload.get("value", {}).get("0")
        flag = payload.get("status", {}).get("0", "")
        if value is None:
            raise ValueError(f"{SOURCES[PROVIDER_ID][0]} 缺少 {code} {year} 年 GDP。")
        amount = Decimal(str(value))
        if not amount.is_finite() or amount <= 0:
            raise ValueError(f"{SOURCES[PROVIDER_ID][0]} 返回无效的 GDP：{code} / {year}")
        return {"country_code": code, "country": COUNTRIES[code][1], "year": year,
                "gdp_eur": format(amount * 1000000, "f"), "published_value": format(amount, "f"),
                "status_flag": flag, "url": url}

    with ThreadPoolExecutor(max_workers=4) as pool:
        return list(pool.map(fetch_country, codes))


def discover(query: dict, reader=None) -> dict:
    rows = fetch(query, reader)
    if not rows:
        return {"candidates": [], "notices": [], "resolved_units": []}
    definition = SOURCES[PROVIDER_ID]
    return {"candidates": [{
        "id": PROVIDER_ID,
        "title": f"{PORTAL_NAME} · 名义 GDP",
        "portal": PORTAL_NAME,
        "description": definition[2],
        "resolution": "国家级",
        "format": "JSON API → CSV",
        "period": str(query["year"]),
        "product_id": definition[1],
        "source_urls": [row["url"] for row in rows],
    }], "notices": [], "resolved_units": []}
