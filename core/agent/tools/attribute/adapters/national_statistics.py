from __future__ import annotations

from ssl import SSLCertVerificationError
from urllib.error import HTTPError, URLError

from ...providers.http import fetch_registered_url, probe_registered_url
from ..provincial_gdp import PROVINCES


PROVIDER_ID = 'national_statistics'
ALLOWED_HOSTS = ("www.stats.gov.cn",)
YEARBOOK_URL = "https://www.stats.gov.cn/sj/ndsj/{publication_year}/html/C03-09.jpg"


def find_yearbook(observation_year: int) -> dict | None:
    publication_year = observation_year + 1
    url = YEARBOOK_URL.format(publication_year=publication_year)
    try:
        metadata = probe_registered_url(url, ALLOWED_HOSTS)
    except HTTPError as error:
        if error.code in (404, 410):
            return None
        raise
    if metadata["content_type"] != "image/jpeg" or metadata["content_length"] > 3_000_000:
        return None
    return {
        "id": "nbs_yearbook", "portal": "国家统计局", "provider_id": PROVIDER_ID,
        "title": f"中国统计年鉴 {publication_year} · 地区生产总值（{observation_year} 年）",
        "description": "省级地区生产总值表，来源年份与统计口径以表头及原文为准",
        "product_id": "表 3-9", "resolution": "省级", "period": str(observation_year),
        "observation_year": observation_year, "publication_year": publication_year,
        "url": url, "media": "jpg", "format": "JPG → CSV",
        "source_url": url, "content_length": metadata["content_length"],
    }


def fetch_table_image(source: dict) -> bytes:
    """Fetch a registered table image from China's National Bureau of Statistics site."""
    return fetch_registered_url(source["url"], ALLOWED_HOSTS, max_bytes=3_000_000)


def supports(query: dict) -> bool:
    return (query.get("indicator") == "nominal_gdp"
            and query.get("countries") == ["CHN"]
            and query.get("spatial_level") == "省级")


def discover(query: dict, reader=None) -> dict:
    year = query["year"]
    try:
        candidate = find_yearbook(year)
    except HTTPError as error:
        return {"candidates": [], "notices": [f"国家统计局连接失败，服务器返回 HTTP {error.code}。"]}
    except (OSError, ValueError) as error:
        reason = error.reason if isinstance(error, URLError) else error
        if isinstance(reason, SSLCertVerificationError):
            notice = "国家统计局连接失败，HTTPS 证书验证未通过。请检查系统证书信任和网络代理。"
        elif isinstance(reason, TimeoutError):
            notice = "国家统计局连接超时。请检查网络后重试。"
        elif isinstance(error, ValueError):
            notice = "国家统计局年鉴返回的地址或文件信息未通过校验。"
        else:
            notice = "国家统计局连接失败。请检查网络或代理后重试。"
        return {"candidates": [], "notices": [notice]}
    if candidate is None:
        return {"candidates": [], "notices": [f"国家统计局未找到可验证的 {year} 年省级 GDP 年鉴表。"]}
    return {"candidates": [dict(candidate, coverage_regions=list(PROVINCES))], "notices": []}
