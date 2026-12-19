"""Domestic statistics pilot acquisition and bounded ReAct dispatch."""

from __future__ import annotations

import csv
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from ..registry import RuntimeTool, RuntimeToolRegistry, run_tool_loop
from .adapters import china_economic_net, national_statistics
from ..datasets import build_dataset_envelope
from .domestic_gdp_query import parse_domestic_gdp_request
from .provincial_gdp import FIELD, JOIN_KEY, PROVINCES, UNIT, note_for_year
from .parsers.html_parser import parse_statistics_html, parse_statistics_html_articles
from .parsers.image_table_parser import read_yearbook_jpg


def domestic_query(raw):
    return parse_domestic_gdp_request(raw)


def _read_source(source):
    fetchers = {
        national_statistics.PROVIDER_ID: national_statistics.fetch_table_image,
        china_economic_net.PROVIDER_ID: china_economic_net.acquire,
    }
    provider = source.get("provider_id")
    fetch = fetchers.get(provider)
    if fetch is None:
        raise ValueError(f"未注册门户适配器：{provider}")
    return fetch(source)


def _parsed(parsed, observation_year):
    values, trace = parsed
    return {"status": "success", "rows": len(values), "values": values, "trace": trace,
            "year": observation_year, "unit": UNIT}


def _parse_with_tools(source, raw, model, observation_year, expected_regions):
    tools = [
        RuntimeTool("read_yearbook_jpg", "读取年鉴图片中的省级 GDP 表", "jpg",
                    {"type": "object", "properties": {}, "additionalProperties": False},
                    lambda _arguments: _parsed(read_yearbook_jpg(
                        raw, model, observation_year, int(source["publication_year"]), expected_regions), observation_year)),
        RuntimeTool("parse_statistics_html", "解析网页中的省级 GDP 数据", "html",
                    {"type": "object", "properties": {}, "additionalProperties": False},
                    lambda _arguments: _parsed(parse_statistics_html(raw, observation_year, expected_regions), observation_year)),
        RuntimeTool("parse_statistics_html_articles", "解析门户按省发布的 GDP 页面集合", "html_articles",
                    {"type": "object", "properties": {}, "additionalProperties": False},
                    lambda _arguments: _parsed(parse_statistics_html_articles(raw, observation_year, expected_regions), observation_year)),
    ]
    registry = RuntimeToolRegistry(tools)
    messages = [
        {"role": "system", "content": "根据实际文件格式调用一个解析工具。读取工具返回值后，成功则回复完成；格式不匹配则改用正确工具。不要编造数据，不要自行更改数值。"},
        {"role": "user", "content": json.dumps({"source": source["title"], "file_type": source["media"]}, ensure_ascii=False)},
    ]
    result = run_tool_loop(model, messages, registry, expected_media_type=source["media"])
    if result["status"] != "success":
        raise ValueError(result.get("message") or "模型没有成功调用表格解析工具。")
    successful = [item for item in result["observations"] if item.get("status") == "success"]
    if not successful:
        raise ValueError("工具调用没有返回解析结果。")
    observation = successful[-1]
    values = observation.get("values")
    if not isinstance(values, dict):
        raise ValueError("解析工具没有返回结构化记录。")
    trace = list(result["trace"])
    trace.extend({"tool_result": result["trace"][-1]["tool"], **item}
                 for item in observation.get("trace", []))
    return values, trace


def archive_domestic_gdp(project: Path, candidates, previous, model, observation_year: int,
                         expected_regions=None):
    from client_bridge import ProjectStore, source_id, source_payload, write_json

    store = ProjectStore(project, cleanup_on_open=False)
    expected_regions = list(expected_regions or candidates[0].get("province_names", PROVINCES))
    completed = {item["candidate_id"]: item for item in previous if item["status"] == "success"}
    downloads = []
    for candidate in candidates:
        source = candidate
        identity = {"candidate_id": source["id"], "portal": source["portal"], "title": source["title"]}
        cached = completed.get(source["id"])
        if cached:
            csv_path = Path(cached["data"]["path"])
            if (csv_path.is_file() and hashlib.sha256(csv_path.read_bytes()).hexdigest() == cached["sha256"]
                    and Path(cached["metadataPath"]).is_file() and Path(cached["rawPath"]).exists()):
                downloads.append(cached)
                continue
        try:
            raw = _read_source(source)
            if int(source.get("observation_year", -1)) != observation_year:
                raise ValueError("候选来源的数据年份与当前需求不一致。")
            if source["media"] == "html_articles":
                raw_digest = hashlib.sha256()
                for article, content in raw:
                    raw_digest.update(article["url"].encode("utf-8"))
                    raw_digest.update(content)
                raw_sha = raw_digest.hexdigest()
                raw_path = project / "data" / "original" / f"{source['id']}_{observation_year}_{raw_sha[:12]}_articles"
                raw_path.mkdir(parents=True, exist_ok=True)
                for article, content in raw:
                    (raw_path / f"{article['region']}.html").write_bytes(content)
            else:
                raw_sha = hashlib.sha256(raw).hexdigest()
                extension = "jpg" if source["media"] == "jpg" else "html"
                raw_path = project / "data" / "original" / f"{source['id']}_{observation_year}_{raw_sha[:12]}.{extension}"
                raw_path.write_bytes(raw)
            stem = f"{source['id']}_{observation_year}_{raw_sha[:12]}"
            source_regions = list(source.get("province_names", expected_regions))
            if set(source_regions) != set(expected_regions):
                raise ValueError("候选来源的空间单元与本次确认范围不一致。")
            values, trace = _parse_with_tools(source, raw, model, observation_year, expected_regions)
            with TemporaryDirectory(dir=project / ".runtime") as temporary:
                table = Path(temporary) / f"{stem}.csv"
                with table.open("w", encoding="utf-8-sig", newline="") as stream:
                    writer = csv.writer(stream)
                    writer.writerow([JOIN_KEY, "region_code", "region_name", "year", FIELD])
                    for name in expected_regions:
                        code = PROVINCES[name]
                        writer.writerow([f"{code}-{observation_year}", code, name, observation_year, values[name]])
                registered = store.import_source(str(table))
            registered.source = source["portal"]
            store._persist()
            csv_path = Path(registered.path)
            digest = hashlib.sha256(csv_path.read_bytes()).hexdigest()
            meta_path = project / "data" / "metadata" / (csv_path.stem + ".json")
            source_urls = source.get("url") or [article["url"] for article in source.get("articles", [])]
            format_label = source.get("format", "HTML → CSV")
            write_json(meta_path, {"source": source["portal"], "dataset": source["title"], "definition": source["description"],
                                   "url": source_urls, "unit": UNIT, "year": observation_year,
                                   "publication_year": source.get("publication_year"), "rows": len(values),
                                   "retrieved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                   "raw_path": raw_path.relative_to(project).as_posix(), "raw_sha256": raw_sha,
                                   "relative_path": csv_path.relative_to(project).as_posix(), "sha256": digest,
                                   "internal_dataset": build_dataset_envelope(
                                       "attribute", "attribute.gdp", source["title"],
                                       dataset_id=source_id(registered),
                                       source={"provider_id": source["provider_id"], "provider_name": source["portal"],
                                               "dataset_name": source["title"], "source_url": source_urls,
                                               "retrieved_at": datetime.now(timezone.utc).isoformat(timespec="seconds")},
                                       temporal={"observation_start": str(observation_year), "observation_end": str(observation_year),
                                                 "time_reference": "observation",
                                                 "publication_date": str(source.get("publication_year") or "unknown")},
                                       spatial={"unit_level": "省级", "unit_system": "GB行政区划代码", "crs": None},
                                       storage={"original_path": raw_path.relative_to(project).as_posix(),
                                                "normalized_path": csv_path.relative_to(project).as_posix(),
                                                "format": format_label, "checksum": digest},
                                    normalization={"status": "validated", "steps": ["门户数据读取", "字段映射", "省级编码关联", f"{len(expected_regions)} 条记录校验"], "warnings": []},
                                       definition={"indicator": "gdp", "gdp_type": "总量", "price_basis": "现价",
                                                    "currency": "CNY", "unit": UNIT, "spatial_key": "region_code",
                                                    "observation_key": ["region_code", "year"], "value_field": FIELD}),
                                   "parser": trace, "vision_model": model.model if source["media"] == "jpg" else None})
            downloads.append({**identity, "status": "success", "data": source_payload(registered), "bytes": csv_path.stat().st_size,
                              "sha256": digest, "metadataPath": str(meta_path), "rawPath": str(raw_path)})
        except (OSError, ValueError, KeyError, TypeError, RuntimeError) as error:
            downloads.append({**identity, "status": "error", "message": str(error)[:350]})
    return downloads
