"""World Bank adapter for the connected cross-country GDP demo."""

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from urllib.parse import urlencode

from ..gdp_demo import COUNTRIES, SOURCES
from ..parsers.json_parser import read_json_url


PROVIDER_ID = "worldbank"
PORTAL_NAME = "世界银行"


def supports(query: dict) -> bool:
    return query.get("indicator") in {"nominal_gdp", "gdp"} and all(
        code in COUNTRIES for code in query.get("countries", [])
    )


def fetch(query: dict, reader=None) -> list[dict]:
    reader = reader or read_json_url
    year, codes = query["year"], query["countries"]

    def fetch_country(code):
        url = f"https://api.worldbank.org/v2/country/{code}/indicator/NY.GDP.MKTP.CN?" + urlencode(
            {"date": year, "format": "json"}
        )
        payload = reader(url)
        rows = payload[1] if isinstance(payload, list) and len(payload) == 2 else None
        row = next((item for item in rows or []
                    if item.get("countryiso3code") == code and item.get("date") == str(year)), {})
        value, flag = row.get("value"), row.get("obs_status", "")
        if value is None:
            raise ValueError(f"{SOURCES[PROVIDER_ID][0]} 缺少 {code} {year} 年 GDP。")
        amount = Decimal(str(value))
        if not amount.is_finite() or amount <= 0:
            raise ValueError(f"{SOURCES[PROVIDER_ID][0]} 返回无效的 GDP：{code} / {year}")
        return {"country_code": code, "country": COUNTRIES[code][1], "year": year,
                "gdp_eur": format(amount, "f"), "published_value": format(amount, "f"),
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
