"""Download the requested Chinese administrative boundaries from DataV."""
from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.error import URLError

from .http import fetch_registered_url


HOST = "geo.datav.aliyun.com"
BASE_URL = f"https://{HOST}/areas_v3/bound"


def _download_collection(resource, cache_dir):
    url = f"{BASE_URL}/{resource}.json"
    cache = cache_dir / f"{resource}.geojson"
    try:
        raw = cache.read_bytes() if cache.is_file() else fetch_registered_url(
            url, (HOST,), max_bytes=20_000_000
        )
        collection = json.loads(raw)
    except (OSError, URLError, ValueError) as error:
        raise ValueError(f"DataV 边界读取失败（{resource}）：{error}") from error
    if (not isinstance(collection, dict) or collection.get("type") != "FeatureCollection"
            or not isinstance(collection.get("features"), list) or not collection["features"]
            or any(not isinstance(feature, dict) or not isinstance(feature.get("properties"), dict)
                   for feature in collection["features"])):
        raise ValueError(f"DataV 返回的边界文件格式无效（{resource}）。")
    if not cache.is_file():
        with NamedTemporaryFile(dir=cache_dir, suffix=".tmp", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(raw)
        try:
            temporary.replace(cache)
        finally:
            temporary.unlink(missing_ok=True)
    return collection["features"], url, cache


def fetch_boundaries(codes, cache_dir):
    """Fetch the requested codes, using the national collection for province batches."""
    import geopandas as gpd

    requested = list(dict.fromkeys(codes))
    if not requested or any(not re.fullmatch(r"[0-9]{6}", code) for code in requested):
        raise ValueError("DataV 需要六位行政区划代码。自定义编码请选择项目内的边界。")
    cache_dir = Path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    features, evidence = [], []

    def accept(result, wanted):
        records, url, cache = result
        matched = [feature for feature in records if str(feature["properties"].get("adcode")) in wanted]
        features.extend(matched)
        evidence.append({"url": url, "cache": str(cache)})
        return {str(feature["properties"]["adcode"]) for feature in matched}

    provinces = {code for code in requested if code.endswith("0000") and code != "100000"}
    covered = set()
    if len(provinces) > 1:
        covered = accept(_download_collection("100000_full", cache_dir), provinces)
    remaining = [code for code in requested if code not in covered]
    if remaining:
        with ThreadPoolExecutor(max_workers=4) as pool:
            downloads = pool.map(lambda code: _download_collection(code, cache_dir), remaining)
            for code, result in zip(remaining, downloads):
                if not accept(result, {code}):
                    raise ValueError(f"DataV 未返回行政区划代码 {code} 的边界。")
    return gpd.GeoDataFrame.from_features(features, crs="EPSG:4326"), evidence
