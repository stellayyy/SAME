from __future__ import annotations

import json
import hashlib
import io
import math
import os
import re
import ssl
import socket
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import TypedDict
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen
from uuid import UUID, uuid4

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from client_bridge import ProjectStore, source_id, source_payload
from ...deepseek import DeepSeekClient
from ...raster_workflow import invoke_agent
from ..datasets import build_dataset_envelope

# 数据门户
STAC = "https://planetarycomputer.microsoft.com/api/stac/v1"
USGS_PRODUCTS = "https://tnmaccess.nationalmap.gov/api/v1/products"
USGS_ELEVATION = "https://elevation.nationalmap.gov/arcgis/rest/services/3DEPElevation/ImageServer"
NASA_CMR = "https://cmr.earthdata.nasa.gov/search/granules.json"
NASA_DEM_PRODUCTS = (("NASADEM_HGT", "001", "NASADEM HGT"), ("SRTMGL1", "003", "SRTM 1 Arc-Second Global"))
NASA_TRUSTED_HOSTS = ("nasa.gov", "usgs.gov")

# 检索状态
class DiscoveryState(TypedDict, total=False):
    request: str
    previous: dict
    query: dict
    candidates: list[dict]
    notices: list[str]
    status: str
    selected_ids: list[str]


def _get_json(url: str, params: dict) -> dict:
    request = Request(f"{url}?{urlencode(params)}", headers={"Accept": "application/json"})
    for attempt in range(2):
        try:
            with urlopen(request, timeout=12) as response:
                return json.load(response)
        except HTTPError as error:
            if attempt or (error.code != 429 and error.code < 500):
                raise
        except (OSError, json.JSONDecodeError):
            if attempt:
                raise

# Earthdata api
def _earthdata_token() -> str:
    token = os.environ.get("NASA_EARTHDATA_TOKEN", "").strip()
    if token:
        return token.removeprefix("Bearer ").removeprefix("bearer ").strip()
    env_path = Path(__file__).resolve().parents[4] / ".env"
    if env_path.is_file():
        for line in env_path.read_text(encoding="utf-8-sig").splitlines():
            entry = line.strip()
            if not entry or entry.startswith("#") or "=" not in entry:
                continue
            name, value = entry.split("=", 1)
            if name.strip() == "NASA_EARTHDATA_TOKEN":
                token = value.strip().strip("\"'")
                if token:
                    token = token.removeprefix("Bearer ").removeprefix("bearer ").strip()
                    os.environ["NASA_EARTHDATA_TOKEN"] = token
                    return token
    return ""


class _EarthdataRedirectHandler(HTTPRedirectHandler):
    def __init__(self, token: str):
        super().__init__()
        self.token = token

    def redirect_request(self, request, response, code, message, headers, new_url):
        if urlsplit(new_url).scheme != "https":
            raise ValueError("NASA Earthdata 下载要求 HTTPS。")
        redirected = super().redirect_request(request, response, code, message, headers, new_url)
        if redirected is None:
            return None
        redirected.remove_header("Authorization")
        if _is_earthdata_url(new_url):
            redirected.add_unredirected_header("Authorization", f"Bearer {self.token}")
        return redirected


def _is_earthdata_url(url: str) -> bool:
    parts = urlsplit(url)
    host = parts.hostname or ""
    return parts.scheme == "https" and any(
        host == domain or host.endswith("." + domain) for domain in NASA_TRUSTED_HOSTS
    )


def _earthdata_opener(token: str):
    return build_opener(_EarthdataRedirectHandler(token))


# 将模型传回来的规整成内部查询结构
def _parse_query(raw: dict) -> dict:
    area = str(raw.get("area") or "")[:160]
    period = str(raw.get("period") or "")[:120]
    theme = str(raw.get("data_theme") or "").strip()[:100]
    data_kind = "elevation" if raw.get("data_kind") == "elevation" else "unsupported"
    bbox = raw.get("bbox")
    valid_bbox = (
        isinstance(bbox, list) and len(bbox) == 4
        and all(type(value) in (int, float) and math.isfinite(value) for value in bbox)
        and -180 <= bbox[0] < bbox[2] <= 180 and -90 <= bbox[1] < bbox[3] <= 90
    )
    question = ""
    if raw.get("needs_clarification"):
        question = str(raw.get("clarification_question") or "请补充栅格数据主题和研究区。")
    elif data_kind == "unsupported":
        question = "已提取栅格数据主题，但当前门户适配器仅接入高程产品。该主题的检索接口尚待接入。"
    elif not valid_bbox:
        question = "请补充明确地名，或提供研究区的西、南、东、北经纬度边界。"
    return {
        "area": area, "bbox": bbox if valid_bbox else None,
        "extent_kind": "explicit" if raw.get("extent_kind") == "explicit" else "approximate",
        "period": period, "question": question,
        "data_kind": data_kind, "data_theme": theme,
        "product_name": str(raw.get("product_name") or "")[:160],
        "time_range": raw.get("time_range"), "resolution": raw.get("resolution"),
        "format": raw.get("format"), "other_constraints": raw.get("other_constraints", []),
    }

# copernicus的数据检索
def _copernicus(bbox: list[float]) -> tuple[list[dict], list[str]]:
    params = {"collections": "cop-dem-glo-30", "bbox": ",".join(map(str, bbox)), "limit": 6}
    result = _get_json(f"{STAC}/search", params)
    candidates = []
    for item in result["features"]:
        asset = item.get("assets", {}).get("data", {}).get("href")
        if not asset:
            continue
        properties = item.get("properties", {})
        candidates.append({
            "id": f"copernicus:{item['id']}", "product_id": item["id"],
            "portal": "Microsoft Planetary Computer", "title": "Copernicus DEM GLO-30",
            "description": "数字表面模型（DSM）", "resolution": "约 30 米",
            "period": f"STAC 目录日期 {properties['datetime'][:10]}" if properties.get("datetime") else "STAC 目录未提供日期",
            "bbox": item.get("bbox"), "format": "GeoTIFF（COG 瓦片）",
            "source_url": f"{STAC}/collections/cop-dem-glo-30/items/{item['id']}",
            "asset_url": asset,
        })
    more = any(link.get("rel") == "next" for link in result.get("links", []))
    return candidates, ["Microsoft 目录还有后续瓦片。可缩小研究区继续检索。"] if more else []

# usgs的数据检索
def _usgs(bbox: list[float]) -> tuple[list[dict], list[str]]:
    result = _get_json(USGS_PRODUCTS, {
        "datasets": "National Elevation Dataset (NED) 1/3 arc-second",
        "bbox": ",".join(map(str, bbox)), "max": 8,
    })
    matches = result["items"]
    if not matches:
        return [], ["USGS The National Map 未返回与研究区相交的 3DEP 目录条目。"]
    service = _get_json(USGS_ELEVATION, {"f": "json"})
    if service.get("name") != "3DEPElevation":
        raise ValueError("3DEP 影像服务不可用")
    mid_latitude = math.radians((bbox[1] + bbox[3]) / 2)
    width_m = (bbox[2] - bbox[0]) * 111_320 * max(math.cos(mid_latitude), 0.01)
    height_m = (bbox[3] - bbox[1]) * 111_132
    scale = min(1.0, 2048 / max(width_m / 10, height_m / 10, 1))
    image_size = [
        max(1, math.ceil(width_m / 10 * scale)),
        max(1, math.ceil(height_m / 10 * scale)),
    ]
    return [{
        "id": "usgs:3DEPElevation", "product_id": "3DEPElevation",
        "portal": "USGS The National Map", "title": "USGS 3DEP 裸地高程",
        "description": f"多分辨率裸地高程影像服务。目录查询返回 {len(matches)} 条相关记录。",
        "resolution": "源分辨率随覆盖区域变化", "period": "服务未提供导出像元的统一观测时段",
        "bbox": bbox, "format": "GeoTIFF（按研究区导出）",
        "size": image_size,
        "source_url": USGS_ELEVATION, "asset_url": f"{USGS_ELEVATION}/exportImage",
    }], []

# nasa的数据检索
def _nasa_dem(bbox: list[float]) -> tuple[list[dict], list[str]]:
    candidates = []
    notices = []
    earthdata_token = _earthdata_token()
    if not earthdata_token:
        notices.append("NASA Earthdata 数据可检索。下载前请在客户端目录的 .env 文件中填写 NASA_EARTHDATA_TOKEN。")
    for short_name, version, product_name in NASA_DEM_PRODUCTS:
        result = _get_json(NASA_CMR, {
            "short_name": short_name,
            "version": version,
            "bounding_box": ",".join(map(str, bbox)),
            "page_size": 4,
            "sort_key": "-start_date",
        })
        entries = result.get("feed", {}).get("entry", [])
        for entry in entries:
            links = entry.get("links", [])
            data_links = [
                link for link in links
                if _is_earthdata_url(link.get("href", ""))
                and urlsplit(link["href"]).path.lower().endswith((".zip", ".hgt"))
                and "data" in link.get("rel", "").lower()
                and not link.get("inherited")
                and not any(term in link.get("title", "").lower() for term in ("opendap", "metadata", "browse"))
            ]
            if not data_links:
                continue
            asset = next(
                (link for link in data_links if urlsplit(link["href"]).path.lower().endswith((".hgt", ".hgt.zip"))),
                data_links[0],
            )
            box = None
            if entry.get("boxes"):
                try:
                    south, west, north, east = map(float, entry["boxes"][0].split())
                    box = [west, south, east, north]
                except (ValueError, TypeError):
                    pass
            granule_id = str(entry.get("id") or entry.get("producer_granule_id") or asset["href"].rsplit("/", 1)[-1])
            candidates.append({
                "id": f"nasa:{short_name}:{granule_id}",
                "product_id": f"{short_name}_{granule_id}",
                "portal": "NASA Earthdata",
                "title": f"{product_name} · {entry.get('producer_granule_id') or granule_id}",
                "description": f"NASA Earthdata 地形高程产品（{short_name}，版本 {version}）。下载后转换为研究区 GeoTIFF。",
                "resolution": "约 30 米",
                "period": entry.get("time_start") or "目录未提供时间信息",
                "bbox": box,
                "format": "HGT（归档下载后裁剪为 GeoTIFF）",
                "source_url": entry.get("links", [{}])[0].get("href", "https://search.earthdata.nasa.gov/"),
                "asset_url": asset["href"],
                "short_name": short_name,
            })
    return candidates, notices

# 检索节点
# 数据门户并行检索
def _search(state: DiscoveryState) -> dict:
    query = state["query"]
    if query["question"]:
        return {"status": "needs_input"}
    candidates = []
    notices = []
    if query["period"]:
        notices.append(f"需求指定了“{query['period']}”。可用目录未按观测期筛选，请核对候选时间口径。")
    portals = (
        ("Microsoft Planetary Computer", _copernicus),
        ("USGS The National Map", _usgs),
        ("NASA Earthdata", _nasa_dem),
    )
    with ThreadPoolExecutor(max_workers=len(portals)) as pool:
        searches = [(name, pool.submit(search, query["bbox"])) for name, search in portals]
        for name, future in searches:
            try:
                hits, warnings = future.result()
                candidates.extend(hits)
                notices.extend(warnings)
            except (OSError, ValueError, TypeError, KeyError) as error:
                reason = f"HTTP {error.code}" if isinstance(error, HTTPError) else "连接或响应异常"
                notices.append(f"{name} 查询未成功（{reason}）。可以稍后重试。")
    return {"candidates": candidates, "notices": notices, "status": "interrupted" if candidates else "no_results"}

# 审核节点
def _review(state: DiscoveryState) -> dict:
    decision = interrupt({"type": "confirm_candidates"})
    return {
        "status": "confirmed" if decision["action"] == "confirm" else "cancelled",
        "selected_ids": decision.get("selected_ids", []),
    }

# 流式下载
def _download_stream(url: str, target: Path, on_progress=None, headers: dict | None = None, opener=None) -> tuple[int, str]:
    temporary = target.with_suffix(target.suffix + ".part")
    temporary.unlink(missing_ok=True)
    last_error = None
    for attempt in range(4):
        digest = hashlib.sha256()
        total = 0
        try:
            request_headers = {
                "User-Agent": "SAME-Research-Prototype/1.0",
                "Accept": "image/tiff,application/octet-stream,*/*",
                "Connection": "close",
            }
            request_headers.update(headers or {})
            request = Request(url, headers=request_headers)
            response_context = opener.open(request, timeout=20) if opener else urlopen(request, timeout=20)
            with response_context as response, temporary.open("wb") as output:
                announced = int(response.headers.get("Content-Length") or 0)
                if announced > 2 * 1024**3:
                    raise ValueError("数据文件超过本原型单文件 2 GiB 限制，请缩小研究区。")
                while chunk := response.read(512 * 1024):
                    total += len(chunk)
                    if total > 2 * 1024**3:
                        raise ValueError("数据文件超过本原型单文件 2 GiB 限制，请缩小研究区。")
                    output.write(chunk)
                    digest.update(chunk)
                    if on_progress:
                        on_progress(total, announced)
                output.flush()
            if total < 1024:
                raise ValueError("门户返回的文件为空或不是有效 GeoTIFF。")
            temporary.replace(target)
            return total, digest.hexdigest()
        except (URLError, TimeoutError, socket.timeout, ssl.SSLError, ConnectionError, HTTPError) as error:
            last_error = error
            temporary.unlink(missing_ok=True)
            if attempt == 3:
                break
            time.sleep(0.4 * (2 ** attempt))
        except Exception:
            temporary.unlink(missing_ok=True)
            raise
    raise RuntimeError(f"网络连接连续失败，已重试 4 次。最后错误：{last_error}") from last_error

# nasa数据的hgt裁剪
def _clip_nasa_hgt(archive_path: Path, bbox: list[float], target: Path, asset_name: str) -> dict:
    import numpy as np
    import rasterio
    from affine import Affine
    from rasterio.windows import Window, from_bounds

    valid_sizes = {2 * side ** 2 for side in (1201, 3601)}

    if zipfile.is_zipfile(archive_path):
        with zipfile.ZipFile(archive_path) as archive:
            member = next((name for name in archive.namelist() if name.lower().endswith(".hgt")), None)
            if not member:
                raise ValueError("NASA 下载压缩包中没有 HGT 高程栅格。")
            if archive.getinfo(member).file_size not in valid_sizes:
                raise ValueError("NASA 压缩包中的 HGT 栅格尺寸无效。")
            raw = archive.read(member)
            tile_name = Path(member).name
    else:
        if archive_path.stat().st_size not in valid_sizes:
            raise ValueError("NASA 下载内容不是支持的 HGT 栅格。")
        raw = archive_path.read_bytes()
        tile_name = asset_name

    values = np.frombuffer(raw, dtype=">i2")
    side = math.isqrt(values.size)
    match = re.search(r"([NS])(\d{2})([EW])(\d{3})", tile_name, re.IGNORECASE)
    if not match:
        raise ValueError("NASA HGT 文件名未包含可识别的经纬度瓦片编号。")
    latitude = int(match.group(2)) * (1 if match.group(1).upper() == "N" else -1)
    longitude = int(match.group(4)) * (1 if match.group(3).upper() == "E" else -1)
    resolution = 1.0 / (side - 1)
    # HGT samples lie on grid nodes, including the integer-degree tile edges.
    half_pixel = resolution / 2
    transform = Affine(resolution, 0, longitude - half_pixel, 0, -resolution, latitude + 1 + half_pixel)
    values = values.reshape((side, side)).astype("int16", copy=False)
    requested = from_bounds(*bbox, transform=transform)
    window = requested.intersection(Window(0, 0, side, side)).round_offsets().round_lengths()
    if window.width < 1 or window.height < 1:
        raise ValueError("NASA 高程瓦片与研究区没有相交像元。")
    window_transform = rasterio.windows.transform(window, transform)
    cropped = values[
        int(window.row_off):int(window.row_off + window.height),
        int(window.col_off):int(window.col_off + window.width),
    ]
    profile = {
        "driver": "GTiff", "width": int(window.width), "height": int(window.height),
        "count": 1, "dtype": "int16", "crs": "EPSG:4326", "transform": window_transform,
        "nodata": -32768, "compress": "lzw",
    }
    with rasterio.open(target, "w", **profile) as output:
        output.write(cropped, 1)
    with rasterio.open(target) as output:
        return {
            "crs": str(output.crs), "width": output.width, "height": output.height,
            "bands": output.count, "dtype": list(output.dtypes),
            "bounds": list(output.bounds), "resolution": list(output.res),
            "nodata": _metadata_value(output.nodata),
        }


def _open_with_retry(request: Request, timeout: int = 25, attempts: int = 4):
    last_error = None
    for attempt in range(attempts):
        try:
            return urlopen(request, timeout=timeout)
        except (URLError, TimeoutError, socket.timeout, ssl.SSLError, ConnectionError, HTTPError) as error:
            last_error = error
            if attempt + 1 == attempts:
                break
            time.sleep(0.4 * (2 ** attempt))
    raise RuntimeError(f"网络连接连续失败，已重试 {attempts} 次。最后错误：{last_error}") from last_error


def _asset_download_url(candidate: dict) -> str:
    asset_url = candidate["asset_url"]
    if candidate["id"].startswith("usgs:"):
        size = candidate.get("size")
        if not size:
            bbox = candidate["bbox"]
            mid_latitude = math.radians((bbox[1] + bbox[3]) / 2)
            width_m = (bbox[2] - bbox[0]) * 111_320 * max(math.cos(mid_latitude), 0.01)
            height_m = (bbox[3] - bbox[1]) * 111_132
            scale = min(1.0, 2048 / max(width_m / 10, height_m / 10, 1))
            size = [max(1, math.ceil(width_m / 10 * scale)), max(1, math.ceil(height_m / 10 * scale))]
        return asset_url + "?" + urlencode({
            "bbox": ",".join(map(str, candidate["bbox"])),
            "bboxSR": 4326,
            "imageSR": 4326,
            "size": ",".join(map(str, size)),
            "format": "tiff",
            "pixelType": "F32",
            "interpolation": "RSP_BilinearInterpolation",
            "f": "image",
        })

    parsed = urlsplit(asset_url)
    segments = parsed.path.lstrip("/").split("/")
    if len(segments) < 2 or not parsed.hostname or not parsed.hostname.endswith(".blob.core.windows.net"):
        raise ValueError("Copernicus 目录资产不是支持的 Planetary Computer Blob 地址。")
    account = parsed.hostname.split(".", 1)[0]
    container = segments[0]
    token_result = _get_json(
        f"https://planetarycomputer.microsoft.com/api/sas/v1/token/{account}/{container}", {}
    )
    sas = str(token_result.get("token") or "").lstrip("?")
    if not sas:
        raise ValueError("Planetary Computer 未返回临时资产签名，无法下载数据。")
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, sas, ""))


class _HttpRangeReader(io.RawIOBase):
    block_size = 512 * 1024

    def __init__(self, url: str, length: int, blocks: dict[int, bytes], on_progress=None):
        self.url = url
        self.length = length
        self.blocks = blocks
        self.on_progress = on_progress
        self.position = 0

    def read(self, size: int = -1) -> bytes:
        end = self.length if size is None or size < 0 else min(self.position + size, self.length)
        output = bytearray()
        while self.position < end:
            start = (self.position // self.block_size) * self.block_size
            if start not in self.blocks:
                finish = min(start + self.block_size, self.length) - 1
                request = Request(self.url, headers={"Range": f"bytes={start}-{finish}"})
                error = None
                for attempt in range(3):
                    try:
                        with _open_with_retry(request, timeout=20, attempts=2) as response:
                            expected = f"bytes {start}-{finish}/{self.length}"
                            if response.status != 206 or response.headers.get("Content-Range") != expected:
                                raise OSError("云端资产未按要求返回 GeoTIFF 字节范围。")
                            block = response.read()
                        if len(block) != finish - start + 1:
                            raise OSError("云端 GeoTIFF 字节范围返回不完整。")
                        self.blocks[start] = block
                        if self.on_progress:
                            self.on_progress(sum(len(value) for value in self.blocks.values()), self.length)
                        error = None
                        break
                    except (OSError, HTTPError) as caught:
                        error = caught
                if error is not None:
                    raise error
            offset = self.position - start
            chunk = self.blocks[start][offset:offset + end - self.position]
            if not chunk:
                break
            output.extend(chunk)
            self.position += len(chunk)
        return bytes(output)

    def seek(self, offset: int, whence: int = 0) -> int:
        base = 0 if whence == 0 else self.position if whence == 1 else self.length
        position = base + offset
        if position < 0:
            raise ValueError("GeoTIFF 字节偏移不能小于零。")
        self.position = position
        return self.position

    def tell(self) -> int:
        return self.position

    def seekable(self) -> bool:
        return True

    def readable(self) -> bool:
        return True

# Copernicus COG 按研究区裁剪
def _clip_copernicus_asset(candidate: dict, bbox: list[float], target: Path, on_progress=None) -> dict:
    import rasterio
    from rasterio.windows import Window, from_bounds
    from rasterio.warp import transform_bounds

    signed_url = _asset_download_url(candidate)
    with _open_with_retry(Request(signed_url, method="HEAD"), timeout=20) as response:
        length = int(response.headers.get("Content-Length") or 0)
    if length < 1024 or length > 2 * 1024**3:
        raise ValueError("Copernicus 瓦片大小异常，无法安全读取。")
    blocks: dict[int, bytes] = {}
    opener = lambda _path, mode="rb": _HttpRangeReader(signed_url, length, blocks, on_progress)
    with rasterio.open(candidate["product_id"] + ".tif", opener=opener) as source:
        if source.crs is None:
            raise ValueError("Copernicus 瓦片缺少 CRS，无法按研究区读取。")
        bounds = transform_bounds("EPSG:4326", source.crs, *bbox, densify_pts=21)
        requested = from_bounds(*bounds, transform=source.transform)
        window = requested.intersection(Window(0, 0, source.width, source.height))
        window = window.round_offsets().round_lengths()
        if window.width < 1 or window.height < 1:
            raise ValueError("研究区与所选 Copernicus 瓦片没有相交像元。")
        profile = source.profile.copy()
        profile.update(
            driver="GTiff", width=int(window.width), height=int(window.height),
            count=1, transform=source.window_transform(window), compress="lzw",
        )
        values = source.read(1, window=window)
        with rasterio.open(target, "w", **profile) as output:
            output.write(values, 1)
        metadata = {
            "crs": str(source.crs), "width": int(window.width), "height": int(window.height),
            "bands": 1, "dtype": [source.dtypes[0]],
            "bounds": list(source.window_bounds(window)), "resolution": list(source.res),
            "nodata": _metadata_value(source.nodata),
            "asset_bounds": list(source.bounds),
        }
    transferred_bytes = sum(len(block) for block in blocks.values())
    raw_target = target.parents[3] / "data" / "original" / f"{candidate['product_id']}.tif"
    raw_path = ""
    raw_digest = ""
    if transferred_bytes == length and all(
        offset in blocks for offset in range(0, length, _HttpRangeReader.block_size)
    ):
        raw_target.parent.mkdir(parents=True, exist_ok=True)
        raw_temporary = raw_target.with_suffix(raw_target.suffix + ".part")
        digest = hashlib.sha256()
        with raw_temporary.open("wb") as output:
            for offset in range(0, length, _HttpRangeReader.block_size):
                chunk = blocks[offset]
                output.write(chunk)
                digest.update(chunk)
            output.flush()
        raw_temporary.replace(raw_target)
        raw_path = str(raw_target)
        raw_digest = digest.hexdigest()
    return {
        **metadata, "transferred_bytes": transferred_bytes,
        "acquisition": "从 Planetary Computer COG 按研究区读取；同时归档原始瓦片（如果读取覆盖完整资产）",
        "raw_asset_path": raw_path, "raw_asset_bytes": length if raw_path else 0,
        "raw_asset_sha256": raw_digest,
    }

# 元数据值处理
def _metadata_value(value):
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def _write_download_progress(project: Path, progress_id: str, items: list[dict], status: str = "downloading") -> None:
    if not progress_id:
        return
    directory = project / ".runtime" / "agent"
    target = directory / "download-progress.json"
    temporary = target.with_suffix(".tmp")
    try:
        directory.mkdir(parents=True, exist_ok=True)
        temporary.write_text(json.dumps({
            "progressId": progress_id,
            "status": status,
            "items": items,
            "updatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }, ensure_ascii=False, allow_nan=False), encoding="utf-8")
        for attempt in range(4):
            try:
                temporary.replace(target)
                return
            except PermissionError:
                if attempt == 3:
                    break
                time.sleep(0.025 * (attempt + 1))
    except OSError:
        pass
    finally:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass


def _download_selected(
    project: Path, state: dict, selected_ids: list[str], thread_id: str, progress_id: str = ""
) -> dict:
    import rasterio

    candidate_by_id = {item["id"]: item for item in state["candidates"]}
    if not selected_ids or any(item not in candidate_by_id for item in selected_ids):
        raise ValueError("检索候选已失效，请重新检索后确认。")
    store = ProjectStore(project, cleanup_on_open=False)
    staging = project / ".runtime" / "agent" / "downloads"
    staging.mkdir(parents=True, exist_ok=True)
    results = []
    progress_items = [{
        "candidateId": identifier,
        "title": candidate_by_id[identifier]["title"],
        "portal": candidate_by_id[identifier]["portal"],
        "status": "queued",
        "transferredBytes": 0,
        "totalBytes": 0,
        "percent": None,
        "message": "等待下载",
    } for identifier in selected_ids]
    _write_download_progress(project, progress_id, progress_items, "starting")

    for index, identifier in enumerate(selected_ids):
        raster_metadata = None
        candidate = candidate_by_id[identifier]
        current_progress = progress_items[index]

        def report_progress(transferred: int, total: int) -> None:
            current_progress.update({
                "status": "downloading",
                "transferredBytes": transferred,
                "totalBytes": total,
                "percent": round(transferred * 100 / total, 1) if total > 0 else None,
                "message": "正在接收数据",
            })
            _write_download_progress(project, progress_id, progress_items)

        safe_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", candidate["product_id"]).strip("._")[:120]
        extent_id = hashlib.sha256(json.dumps(state["query"]["bbox"]).encode()).hexdigest()[:12]
        if identifier.startswith("copernicus:"):
            filename = f"copernicus_{safe_stem}_{extent_id}_aoi.tif"
        elif identifier.startswith("nasa:"):
            filename = f"nasa_{safe_stem}_{extent_id}_aoi.tif"
        else:
            filename = "usgs_3dep_" + (safe_stem or hashlib.sha256(identifier.encode()).hexdigest()[:16]) + ".tif"
        temporary_file = staging / filename
        destination = project / "data" / "rasters" / filename
        try:
            current_progress.update({"status": "downloading", "message": "连接数据门户"})
            _write_download_progress(project, progress_id, progress_items)
            temporary_file.unlink(missing_ok=True)
            if destination.is_file():
                byte_count = destination.stat().st_size
                digest = hashlib.sha256(destination.read_bytes()).hexdigest()
                with rasterio.open(destination) as raster:
                    if raster.driver != "GTiff" or raster.count < 1 or raster.width < 1 or raster.height < 1:
                        raise ValueError("项目中同名文件已存在，但不是有效 GeoTIFF。")
                    raster_metadata = {
                        "crs": str(raster.crs) if raster.crs else "",
                        "width": raster.width, "height": raster.height, "bands": raster.count,
                        "dtype": list(raster.dtypes), "bounds": list(raster.bounds),
                        "resolution": list(raster.res), "nodata": _metadata_value(raster.nodata),
                    }
            else:
                if identifier.startswith("copernicus:"):
                    raster_metadata = _clip_copernicus_asset(
                        candidate, state["query"]["bbox"], temporary_file, report_progress
                    )
                    byte_count = temporary_file.stat().st_size
                    digest = hashlib.sha256(temporary_file.read_bytes()).hexdigest()
                elif identifier.startswith("nasa:"):
                    asset_url = candidate["asset_url"]
                    if not _is_earthdata_url(asset_url):
                        raise ValueError("NASA 下载地址无效，请重新检索数据。")
                    token = _earthdata_token()
                    if not token:
                        raise ValueError("NASA Earthdata 下载需要 Bearer Token。请在 SAME 客户端目录的 .env 文件中设置 NASA_EARTHDATA_TOKEN。")
                    asset_name = urlsplit(asset_url).path.rsplit("/", 1)[-1]
                    suffix = ".zip" if asset_name.lower().endswith(".zip") else ".hgt"
                    archive_file = temporary_file.with_suffix(suffix)
                    try:
                        transferred_bytes, _ = _download_stream(
                            asset_url, archive_file, report_progress,
                            headers={"Authorization": f"Bearer {token}"},
                            opener=_earthdata_opener(token),
                        )
                        raster_metadata = _clip_nasa_hgt(archive_file, state["query"]["bbox"], temporary_file, asset_name)
                        raster_metadata["transferred_bytes"] = transferred_bytes
                        byte_count = temporary_file.stat().st_size
                        digest = hashlib.sha256(temporary_file.read_bytes()).hexdigest()
                    finally:
                        archive_file.unlink(missing_ok=True)
                else:
                    signed_url = _asset_download_url(candidate)
                    byte_count, digest = _download_stream(signed_url, temporary_file, report_progress)
                    with rasterio.open(temporary_file) as raster:
                        if raster.driver != "GTiff" or raster.count < 1 or raster.width < 1 or raster.height < 1:
                            raise ValueError("门户返回的文件无法识别为有效栅格。")
                        raster_metadata = {
                            "crs": str(raster.crs) if raster.crs else "",
                            "width": raster.width, "height": raster.height, "bands": raster.count,
                            "dtype": list(raster.dtypes), "bounds": list(raster.bounds),
                            "resolution": list(raster.res), "nodata": _metadata_value(raster.nodata),
                        }
                registered = store.import_source(str(temporary_file))
                registered.source = candidate["portal"]
                store._persist()
                temporary_file.unlink(missing_ok=True)
            registered = next(
                (source for source in store.sources if Path(source.path).name == filename), None
            )
            if registered is None:
                registered = store.add_source(str(destination))
            registered.source = candidate["portal"]
            store._persist()
            if raster_metadata is None:
                with rasterio.open(registered.path) as raster:
                    raster_metadata = {
                        "crs": str(raster.crs) if raster.crs else "",
                        "width": raster.width, "height": raster.height, "bands": raster.count,
                        "dtype": list(raster.dtypes), "bounds": list(raster.bounds),
                        "resolution": list(raster.res), "nodata": _metadata_value(raster.nodata),
                    }
            results.append({
                "candidate_id": identifier, "title": candidate["title"],
                "portal": candidate["portal"], "status": "success",
                "data": source_payload(registered), "bytes": byte_count, "sha256": digest,
                "transferred_bytes": raster_metadata.get("transferred_bytes", byte_count),
                "file_metadata": raster_metadata,
            })
            current_progress.update({
                "status": "complete",
                "transferredBytes": byte_count,
                "totalBytes": byte_count,
                "percent": 100,
                "message": "下载并通过 GeoTIFF 校验",
            })
            _write_download_progress(project, progress_id, progress_items)
        except Exception as error:
            temporary_file.unlink(missing_ok=True)
            detail = str(error)
            message = (
                "数据门户在建立 HTTPS 安全连接时中断了连接，文件没有完整下载。"
                "原始错误：" + detail[:350]
                if "SSLEOFError" in detail or "UNEXPECTED_EOF_WHILE_READING" in detail
                else detail[:500]
            )
            results.append({
                "candidate_id": identifier, "title": candidate["title"],
                "portal": candidate["portal"], "status": "error",
                "message": message,
            })
            current_progress.update({"status": "error", "percent": None, "message": message})
            _write_download_progress(project, progress_id, progress_items)

    successful = [item for item in results if item["status"] == "success"]
    metadata_path = project / "data" / "metadata" / "public_raster_sources.json"
    existing = []
    if metadata_path.is_file():
        try:
            existing = json.loads(metadata_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            existing = []
    by_path = {item["relative_path"]: item for item in existing if item.get("relative_path")}
    for item in successful:
        candidate = candidate_by_id[item["candidate_id"]]
        record = {
            "candidate_id": item["candidate_id"], "product_id": candidate["product_id"],
            "portal": candidate["portal"], "title": candidate["title"],
            "description": candidate["description"], "nominal_resolution": candidate["resolution"],
            "catalog_period": candidate["period"], "catalog_bbox": candidate["bbox"],
            "source_url": candidate["source_url"],
            "asset_url": urlunsplit((*urlsplit(candidate["asset_url"])[:3], "", "")),
            "study_bbox_wgs84": state["query"]["bbox"],
            "downloaded_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "relative_path": Path(item["data"]["path"]).relative_to(project).as_posix(),
            "bytes": item["bytes"], "sha256": item["sha256"],
            "transferred_bytes": item.get("transferred_bytes", item["bytes"]),
            "raw_asset_relative_path": (
                Path(item["file_metadata"]["raw_asset_path"]).relative_to(project).as_posix()
                if item["file_metadata"].get("raw_asset_path") else ""
            ),
            "raw_asset_bytes": item["file_metadata"].get("raw_asset_bytes", 0),
            "raw_asset_sha256": item["file_metadata"].get("raw_asset_sha256", ""),
            "internal_dataset": build_dataset_envelope(
                "raster", "raster.dem", candidate["title"], dataset_id=item["data"]["id"],
                source={"provider_id": candidate["portal"], "provider_name": candidate["portal"],
                        "dataset_name": candidate["title"], "source_url": candidate["source_url"],
                        "retrieved_at": datetime.now(timezone.utc).isoformat(timespec="seconds")},
                temporal={"observation_start": None, "observation_end": None,
                          "time_reference": "acquisition", "publication_date": candidate["period"]},
                spatial={"unit_level": "栅格像元", "unit_system": None,
                         "extent": state["query"]["bbox"], "crs": item["file_metadata"].get("crs")},
                storage={"original_path": item.get("file_metadata", {}).get("raw_asset_path"),
                         "normalized_path": Path(item["data"]["path"]).relative_to(project).as_posix(),
                         "format": item["data"].get("format", "GeoTIFF"), "checksum": item["sha256"]},
                normalization={"status": "validated", "steps": ["下载", "GeoTIFF 校验", "研究区裁剪"], "warnings": []},
                definition={"product_type": "DEM", "surface_type": candidate.get("description", "source_defined"),
                            "value_semantics": "高程", "horizontal_crs": item["file_metadata"].get("crs"),
                            "vertical_datum": None, "vertical_unit": None,
                            "grid": {"width": item["file_metadata"].get("width"),
                                     "height": item["file_metadata"].get("height"),
                                     "resolution_x": (item["file_metadata"].get("resolution") or [None, None])[0],
                                     "resolution_y": (item["file_metadata"].get("resolution") or [None, None])[1],
                                     "band_count": item["file_metadata"].get("bands")},
                            "nodata": item["file_metadata"].get("nodata"),
                            "acquisition_time": {"source_text": candidate["period"]}},
            ),
            **item["file_metadata"],
        }
        by_path[record["relative_path"]] = record
    if successful:
        metadata_path.parent.mkdir(parents=True, exist_ok=True)
        temporary_metadata = metadata_path.with_suffix(".tmp")
        temporary_metadata.write_text(
            json.dumps(list(by_path.values()), ensure_ascii=False, indent=2, allow_nan=False),
            encoding="utf-8",
        )
        temporary_metadata.replace(metadata_path)
    _write_download_progress(
        project,
        progress_id,
        progress_items,
        "complete" if len(successful) == len(selected_ids) else "partial",
    )
    return {
        "status": "downloaded" if len(successful) == len(selected_ids) else "download_partial",
        "threadId": thread_id, "query": state["query"],
        "candidates": state["candidates"], "notices": state.get("notices", []),
        "selectedIds": selected_ids, "downloads": results,
        "data": [item["data"] for item in successful],
        "metadataPath": str(metadata_path) if successful else "",
    }

# 准备栅格分析
def prepare_raster_analysis(project: Path, result: dict, request: str, project_task: dict | None = None) -> dict:
    """Align confirmed rasters and create the next human-confirmed analysis plan."""
    from client_bridge import dispatch, source_payload

    successful = result.get("data", [])
    if len(successful) < 2:
        result["analysis_status"] = "needs_more_data"
        result["analysis_message"] = "至少确认两份栅格后才能进入交叉验证分析。"
        return result
    preprocess = result.get("preprocess")
    if len((preprocess or {}).get("data", [])) < 2:
        identifiers = [item["id"] for item in successful]
        try:
            preprocess = dispatch("preprocess", {
                "project": str(project),
                "task": {
                    "tool": "栅格对齐", "dataIds": identifiers, "referenceId": identifiers[0],
                    "resampling": "bilinear", "outputName": "agent_aligned",
                },
            })
        except Exception as error:
            result.update(analysis_status="preprocess_failed", analysis_message=f"栅格对齐失败：{str(error)[:400]}")
            return result
    aligned = preprocess.get("data", [])
    if len(aligned) < 2:
        result["analysis_status"] = "preprocess_failed"
        result["analysis_message"] = "栅格对齐没有生成至少两份有效结果。"
        result["preprocess"] = preprocess
        return result
    result["preprocess"] = preprocess
    project_task = project_task or {}
    analysis_task = {
        "id": project_task.get("id") or "agent-public-raster-" + uuid4().hex[:10],
        "name": project_task.get("name") or "公开数据栅格交叉验证",

        "kind": "raster",
        "dataIds": [item["id"] for item in aligned],
        "dataNames": [item["name"] for item in aligned],
        "fields": ["1"] * len(aligned),
        "selected": project_task.get("selected") or ["samples", "me", "mae", "rmse", "pearson", "lme", "lmae"],
        "outputs": project_task.get("outputs") or ["scatter", "difference"],
        "bandwidth": {
            "window": 5, "align": False, "resampling": "bilinear",
            "localRasters": True, "backend": "Python / NumPy",
            **project_task.get("bandwidth", {}),
        },
    }
    result.update({
        "preprocess": preprocess,
        "analysis_task": analysis_task,
        "analysis_status": "preparing",
    })
    from core.validation import GLOBAL_GROUPS, RASTER_LOCAL_METRICS
    allowed_metrics = {
        "samples", *(key for group in GLOBAL_GROUPS.values() for key, _ in group[1]),
        *(key for key, _ in RASTER_LOCAL_METRICS),
    }
    datasets = []
    store = ProjectStore(project, cleanup_on_open=False)
    known = {source_id(source): source for source in store.sources}
    for item in aligned:
        source = known.get(item["id"])
        if source is None or not Path(source.path).is_file():
            result.pop("preprocess", None)
            result.update(analysis_status="preprocess_failed", analysis_message="对齐后的栅格已缺失。请重试预处理。")
            return result
        datasets.append(source_payload(source))
    plan = invoke_agent(
        str(project), "plan", {
            "request": request or "请完成已下载栅格的交叉验证并生成报告。",
            "task": {
                "task": analysis_task, "rscript": "",
                "allowed_metrics": sorted(allowed_metrics),
                "allowed_outputs": ["scatter", "difference"],
                "selected": analysis_task["selected"],
                "outputs": analysis_task["outputs"],
                "window_size": 5,
                "current_data_ids": analysis_task["dataIds"],
                "current_data_names": analysis_task["dataNames"],
            },
            "datasets": [{
                key: item[key] for key in
                ("id", "name", "kind", "format", "extent", "crs", "records", "fields")
            } for item in datasets],
        },
    )
    result.update({
        "analysis_status": plan["status"],
        "analysis_thread_id": plan["threadId"],
        "analysis_plan": plan.get("plan"),
        "analysis_interrupt": plan.get("interrupt"),
    })
    if plan["status"] != "interrupted" or not result["analysis_plan"]:
        result.update(analysis_status="plan_failed", analysis_message=plan.get("error") or "分析计划未能进入待确认状态。")
        result.pop("analysis_task", None)
        return result
    result.pop("analysis_message", None)
    return result


def _prepare_downloaded_result(project: Path, result: dict, payload: dict, request: str) -> dict:
    try:
        return prepare_raster_analysis(
            project, result, str(payload.get("analysisRequest") or request),
            payload.get("projectTask"),
        )
    except Exception as error:
        result["analysis_status"] = "plan_failed"
        result["analysis_message"] = f"分析计划生成失败：{str(error)[:400]}"
        return result

# graph构建
def _build_graph(saver, extractor):
    graph = StateGraph(DiscoveryState)
    graph.add_node("requirements", lambda state: {
        "query": _parse_query(extractor(state["request"], state.get("previous"))),
    })
    graph.add_node("search", _search)
    graph.add_node("candidate_review", _review)
    graph.add_edge(START, "requirements")
    graph.add_edge("requirements", "search")
    graph.add_conditional_edges("search", lambda state: state["status"], {
        "interrupted": "candidate_review", "needs_input": END, "no_results": END,
    })
    graph.add_edge("candidate_review", END)
    return graph.compile(checkpointer=saver)


def discover(project: Path, payload: dict, extractor=None) -> dict:
    action = payload["action"]
    runtime = project / ".runtime" / "agent"
    runtime.mkdir(parents=True, exist_ok=True)
    previous_id = payload.get("threadId")
    previous_config = {"configurable": {"thread_id": str(UUID(previous_id))}} if previous_id else None
    with SqliteSaver.from_conn_string(str(runtime / "discovery.sqlite")) as saver:
        graph = _build_graph(saver, extractor or DeepSeekClient().raster_query)
        previous = graph.get_state(previous_config) if previous_config else None
        if action == "discover":
            request = str(payload.get("request", "")).strip()
            if not request:
                raise ValueError("请描述需要检索的数据。")
            thread_id = str(uuid4())
            config = {"configurable": {"thread_id": thread_id}}
            state = graph.invoke({"request": request, "previous": previous.values.get("query") if previous else None}, config)
        elif action == "retry_analysis":
            if not previous or previous.values.get("status") != "confirmed":
                raise ValueError("找不到本次已确认的检索记录。")
            result = payload.get("downloadResult") or {}
            if (result.get("threadId") != previous_id or result.get("status") != "downloaded"
                    or result.get("analysis_status") not in {"plan_failed", "preprocess_failed"}):
                raise ValueError("当前没有可继续的分析计划。")
            return _prepare_downloaded_result(project, result, payload, previous.values.get("request", ""))
        elif action == "retry_download":
            if not previous or not previous.values:
                raise ValueError("此项目的候选记录已失效，请重新发起检索。")
            thread_id = previous_config["configurable"]["thread_id"]
            state = previous.values
            if state.get("status") not in {"confirmed", "download_partial", "downloaded"}:
                raise ValueError("当前没有待下载的已确认候选。")
            requested_ids = state.get("selected_ids", [])
        else:
            if not previous or not previous.values:
                raise ValueError("此项目的候选记录已失效，请重新发起检索。")
            thread_id = previous_config["configurable"]["thread_id"]
            state = previous.values
            if "candidate_review" in previous.next:
                decision = {"action": "confirm" if action == "confirm_candidates" else "cancel"}
                if action == "confirm_candidates":
                    ids = payload.get("selectedIds", [])
                    known = {candidate["id"] for candidate in state["candidates"]}
                    if not isinstance(ids, list) or not ids or any(not isinstance(i, str) or i not in known for i in ids):
                        raise ValueError("请选择当前检索中的至少一个候选。")
                    decision["selected_ids"] = list(dict.fromkeys(ids))
                state = graph.invoke(Command(resume=decision), previous_config)
            requested_ids = state.get("selected_ids", [])
            if action == "cancel_candidates":
                return {
                    "threadId": thread_id, "status": state["status"], "query": state["query"],
                    "candidates": state.get("candidates", []), "notices": state.get("notices", []),
                    "selectedIds": [],
                }
        if action in {"confirm_candidates", "retry_download"}:
            result = _download_selected(
                project, state, requested_ids, thread_id, str(payload.get("progressId") or "")
            )
            if result.get("status") == "downloaded":
                result = _prepare_downloaded_result(project, result, payload, state.get("request", ""))
            return result
        return {
            "threadId": thread_id, "status": state["status"], "query": state["query"],
            "candidates": state.get("candidates", []), "notices": state.get("notices", []),
            "selectedIds": state.get("selected_ids", []),
        }
