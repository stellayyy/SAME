"""Resolve imported attribute inputs for dialogue-driven planning."""
from pathlib import Path
import re

import pandas as pd

from .spatial_plan import ADMIN_KEYS, MAP_TERMS


ANALYSIS_TERMS = re.compile(
    r"比较|对比|交叉(?:验证|检验)|计算|分析|(?<![a-z0-9_])(?:GWR|OLS|RMSE|MAE|MSE|ME|Pearson|Spearman)(?![a-z0-9_])"
    r"|地理加权|回归|相关系数|误差|散点图|报告|(?:compare|analy[sz]e|report)", re.I,
)
TECHNICAL_FIELDS = {"year", "年份", "年度", "date", "time", "日期", "月份", "month", "index", "fid", "objectid",
                    "id", "code", "longitude", "latitude", "lon", "lat", "x", "y", *[name.casefold() for name in ADMIN_KEYS]}
KEY_HINT = re.compile(r"(?:^|_)(?:code|id|year)$|编码$|代码$|编号$", re.I)


def map_only_request(state):
    original = state["request"]
    revision = state.get("revision", "")
    text = revision if revision and re.search(MAP_TERMS, revision, re.I) else original
    if revision and ANALYSIS_TERMS.search(revision) and not re.search(r"(?:只|仅).{0,6}(?:地图|可视化)", revision):
        return False
    if not re.search(MAP_TERMS, text, re.I):
        return bool(state.get("followup_map")) and not ANALYSIS_TERMS.search(text)
    if re.search(r"(?:不要|不用|无需|不需要|取消|不做|不生成|不展示|不显示).{0,8}" + MAP_TERMS, text, re.I):
        return False
    if re.search(r"(?:只|仅).{0,6}(?:地图|可视化)|(?:不做|不需要|不用|无需).{0,6}(?:分析|计算|回归|交叉验证)", text):
        return True
    if revision and state.get("plan"):
        return bool(state["plan"].get("map_only"))
    return not ANALYSIS_TERMS.search(text)


def _named_sources(text, sources):
    from client_bridge import source_id

    matches = []
    for source in sources:
        name = Path(source.path).name.casefold()
        index = text.casefold().find(name)
        if index >= 0:
            matches.append((index, source_id(source)))
    return [identifier for _, identifier in sorted(matches)]


def resolve_imported_ids(store, state):
    from client_bridge import source_id

    task = state["task"]
    sources = [source for source in store.sources if source.data_type in {"属性数据", "几何数据"}
               and Path(source.path).is_file()
               and Path(source.path).resolve().is_relative_to(store.project_dir)]
    current = state.get("revision") or state["request"]
    named = _named_sources(current, sources)
    if named:
        if len(named) != 2:
            raise ValueError("请提供两份已导入数据的文件名，或在当前任务选择两份数据。")
        return named
    if re.search(r"\.(?:csv|gpkg|geojson|xlsx)\b", current, re.I):
        raise ValueError("没有找到对话中指定的项目文件。请核对文件名或在当前任务选择数据。")

    known = {source_id(source) for source in sources}
    configured = task.get("dataIds", [])
    if len(configured) == 2 and all(identifier in known for identifier in configured):
        return configured
    for message in reversed(state.get("local_requests", [])):
        named = _named_sources(message, sources)
        if len(named) == 2:
            return named
    tables = [source for source in sources if Path(source.path).suffix.lower() in {".csv", ".xlsx", ".xls", ".xlsm"}]
    expected_csv = bool(re.search(r"csv", current, re.I))
    candidates = [source for source in tables if Path(source.path).suffix.lower() == ".csv"] if expected_csv else tables
    if len(candidates) == 2:
        return [source_id(source) for source in candidates]
    raise ValueError("请给出两份已导入数据的完整文件名，或在当前属性交叉验证任务中选择参考表与比较表。")


def resolve_join_keys(frames, configured, text):
    from client_bridge import infer_unique_join_keys, validate_unique_join_key

    available = []
    for field in frames[0].columns.intersection(frames[1].columns):
        if not isinstance(field, str) or not KEY_HINT.search(field):
            continue
        try:
            for frame in frames:
                validate_unique_join_key(frame, field, "属性表")
        except ValueError:
            continue
        if set(frames[0][field].astype(str)) & set(frames[1][field].astype(str)):
            available.append(field)
    named = [field for field in available if re.search(r"(?<![A-Za-z0-9_])" + re.escape(field) + r"(?![A-Za-z0-9_])", text, re.I)]
    if len(named) == 1:
        return named * 2
    supplied = list(configured[:2]) + [""] * max(0, 2 - len(configured))
    if all(isinstance(key, str) and key.strip() for key in supplied):
        for frame, key, label in zip(frames, supplied, ("参考表", "比较表")):
            validate_unique_join_key(frame, key, label)
        return supplied
    present = next((key for key in supplied if key), None)
    if present and present in available:
        return [present, present]
    inferred = infer_unique_join_keys(*frames)
    if inferred and inferred[0] in available and not present:
        return inferred
    if len(available) == 1 and not present:
        return available * 2
    raise ValueError("未能确认两表的唯一连接键。请在「比较数据与字段」中选择两侧的空间单元字段。")


def resolve_value_fields(frames, configured, keys, text, same_table):
    def candidates(frame, key):
        available = []
        geometry = frame.geometry.name if hasattr(frame, "geometry") else None
        for name in frame:
            if name in {geometry, key} or name.casefold() in TECHNICAL_FIELDS or KEY_HINT.search(name):
                continue
            numeric = pd.to_numeric(frame[name], errors="coerce").replace([float("inf"), float("-inf")], float("nan"))
            if numeric.notna().any():
                available.append(name)
        return available

    options = [candidates(frame, keys[i] if keys else None) for i, frame in enumerate(frames)]
    explicit = [[field for field in available
                 if re.search(r"(?<![A-Za-z0-9_])" + re.escape(field) + r"(?![A-Za-z0-9_])", text, re.I)]
                for available in options]
    if same_table and len(explicit[0]) == 2:
        return sorted(explicit[0], key=lambda field: text.casefold().find(field.casefold()))
    shared = set(options[0]) & set(options[1])
    fields = []
    for i, (frame, available, named) in enumerate(zip(frames, options, explicit)):
        supplied = configured[i] if i < len(configured) else ""
        if len(named) == 1:
            fields.append(named[0])
        elif supplied in frame and (supplied in available or (same_table and not named
                                  and pd.to_numeric(frame[supplied], errors="coerce").notna().any())):
            fields.append(supplied)
        elif not same_table and len(shared) == 1:
            fields.append(next(iter(shared)))
        elif len(available) == 1:
            fields.append(available[0])
        else:
            label = "参考表" if i == 0 else "比较表"
            raise ValueError(f"{label}有多个可用数值字段或没有可识别字段。请在任务里选择用于地图或分析的数值字段。")
    if same_table and fields[0] == fields[1]:
        raise ValueError("请在同一份空间数据中选择两个不同的数值字段。")
    return fields
