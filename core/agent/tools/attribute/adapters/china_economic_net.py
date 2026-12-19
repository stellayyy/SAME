from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from threading import Lock
from time import monotonic
from urllib.parse import urljoin, urlsplit

from ...providers.http import fetch_registered_url
from ..provincial_gdp import PROVINCES


PROVIDER_ID = 'china_economic_net'
ALLOWED_HOSTS = ("district.ce.cn",)
INDEX_URL = "http://district.ce.cn/zg/index{suffix}.shtml"
INDEX_CACHE_TTL = 300
_INDEX_CACHE = {}
_INDEX_CACHE_LOCK = Lock()


VERIFIED_SUMMARY_SOURCES = {
    2023: {
        "id": "ce_summary", "portal": "中国经济网", "provider_id": PROVIDER_ID,
        "format": "HTML → CSV", "media": "html", "period": "2023", "observation_year": 2023,
        "publication_year": 2024, "title": "31 省区市 2023 年经济“成绩单”汇总",
        "description": "汇总各省统计局公布的经济运行数据，亿元人民币",
        "product_id": "2024-02-04 汇总页", "resolution": "省级",
        "url": "http://district.ce.cn/zg/202402/04/t20240204_38892695.shtml",
    }
}


class _ArticleLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self._href = ""
        self._title = ""
        self._active = False
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self._active = True
            self._href = dict(attrs).get("href", "")
            self._title = ""

    def handle_data(self, data):
        if self._active:
            self._title += data

    def handle_endtag(self, tag):
        if tag == "a" and self._active:
            self.links.append((self._title.strip(), self._href))
            self._active = False


def _fetch_index(page: int) -> bytes:
    now = monotonic()
    with _INDEX_CACHE_LOCK:
        cached = _INDEX_CACHE.get(page)
        if cached and now - cached[0] < INDEX_CACHE_TTL:
            return cached[1]
    suffix = "" if page == 0 else f"_{page}"
    url = INDEX_URL.format(suffix=suffix)
    try:
        content = fetch_registered_url(url, ALLOWED_HOSTS, timeout=12, max_bytes=150_000)
    except (OSError, ValueError):
        return b""
    with _INDEX_CACHE_LOCK:
        _INDEX_CACHE[page] = (now, content)
    return content


def find_provincial_gdp_articles(observation_year: int, province_names: list[str]) -> tuple[list[dict], list[str]]:
    """Search the public CE district-news archive pages for year-labelled provincial GDP stories."""
    with ThreadPoolExecutor(max_workers=10) as pool:
        pages = list(pool.map(_fetch_index, range(100)))

    region_pattern = "|".join(re.escape(name) for name in sorted(province_names, key=len, reverse=True))
    title_pattern = re.compile(
        rf"{observation_year}年\s*({region_pattern}).{{0,40}}?GDP",
        re.IGNORECASE,
    )
    found = {}
    for page_bytes in pages:
        if not page_bytes:
            continue
        parser = _ArticleLinks()
        parser.feed(page_bytes.decode("utf-8", "replace"))
        for title, href in parser.links:
            if not title or not href:
                continue
            match = title_pattern.search(title)
            if not match:
                continue
            url = urljoin("http://district.ce.cn/zg/", href)
            if (urlsplit(url).hostname or "").lower() not in ALLOWED_HOSTS:
                continue
            found[match.group(1)] = {"region": match.group(1), "title": title, "url": url,
                                     "observation_year": observation_year}

    missing = sorted(set(province_names) - set(found))
    notices = []
    if missing:
        notices.append(f"中国经济网公开栏目中检索到 {len(found)}/{len(province_names)} 个所需省级 GDP 页面，缺少：" + "、".join(missing))
    return [found[name] for name in province_names if name in found], notices


def fetch_page(source: dict | str) -> bytes:
    """Fetch a registered statistics summary page from China Economic Net."""
    url = source["url"] if isinstance(source, dict) else source
    return fetch_registered_url(url, ALLOWED_HOSTS, max_bytes=3_000_000)


def supports(query: dict) -> bool:
    return (query.get("indicator") == "nominal_gdp"
            and query.get("countries") == ["CHN"]
            and query.get("spatial_level") == "省级")


def discover(query: dict, reader=None) -> dict:
    year = query["year"]
    summary = VERIFIED_SUMMARY_SOURCES.get(year)
    if summary is not None:
        candidate = dict(summary, coverage_regions=list(PROVINCES))
        return {"candidates": [candidate], "notices": []}

    regions = list(PROVINCES) if query.get("selection_mode") == "count" else query["province_names"]
    articles, notices = find_provincial_gdp_articles(year, regions)
    if not articles:
        return {"candidates": [], "notices": notices or [
            f"中国经济网公开栏目未找到 {year} 年省级 GDP 页面。",
        ]}
    candidate = {
        "id": "ce_summary", "portal": "中国经济网", "provider_id": PROVIDER_ID,
        "format": "HTML → CSV", "media": "html_articles", "period": str(year),
        "observation_year": year, "publication_year": year + 1,
        "title": f"中国经济网 · {year} 年 {len(articles)} 个省级 GDP 页面",
        "description": "通过门户新闻列表发现的省级 GDP 公布信息，数据由获取后解析核验",
        "product_id": "省级 GDP 新闻列表检索", "resolution": "省级",
        "articles": articles, "coverage_regions": [article["region"] for article in articles],
    }
    return {"candidates": [candidate], "notices": notices}


def acquire(source: dict):
    if not source.get("articles"):
        return fetch_page(source)
    regions = set(source["province_names"]) if "province_names" in source else None
    articles = [article for article in source["articles"]
                if regions is None or article["region"] in regions]
    with ThreadPoolExecutor(max_workers=8) as pool:
        pages = list(pool.map(lambda article: fetch_page(article["url"]), articles))
    return list(zip(articles, pages, strict=True))
