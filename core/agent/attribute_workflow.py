from __future__ import annotations

import html
import json
import math
import re
from pathlib import Path
from typing import TypedDict
from uuid import UUID, uuid4

import pandas as pd
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from core.attribute_gwr import MIN_AUTO_ADAPTIVE_SAMPLES, MIN_GWR_SAMPLES, validate_adaptive_bandwidth
from core.validation import GWR_METRICS as ATTRIBUTE_GWR_METRICS

from .deepseek import DeepSeekClient
from .tools.attribute import domestic_gdp_acquisition as domestic
from .tools.attribute.api_gdp_acquisition import archive_gdp
from .tools.attribute.catalog import search_attribute_sources
from .tools.attribute.domestic_gdp_coverage import match_provincial_gdp_coverage
from .tools.attribute.gdp_demo import COUNTRIES, query_gdp
from .tools.attribute.parsers.json_parser import read_json_url
from .tools.attribute.imported_inputs import map_only_request, resolve_imported_ids, resolve_join_keys, resolve_value_fields
from .tools.attribute.spatial_plan import archive_spatial_plan, has_geometry, map_preference, spatial_plan
from .raster_workflow import _interpret_report

BASE_METRICS = ("me", "mae", "mse", "rmse", "mre", "pearson", "spearman", "r2", "slope", "intercept")
GWR_METRICS = tuple(metric for metric, _ in ATTRIBUTE_GWR_METRICS)
METRICS = BASE_METRICS
OUTPUT_ALIASES = {"scatter": ("scatterplot", "scatter plot", "scatter_plot", "散点图")}
DEFAULT_GWR_BANDWIDTH = {
    "kernel": "双平方核", "neighborhood": "自适应邻居数", "strategy": "自动选择",
    "approach": "AICc（修正 AIC）", "p": "2", "theta": "0", "crs": "",
}
GWR_PARAMETER_REQUEST = re.compile(
    r"带宽|邻居|近邻|核函数|投影|固定距离|自动选择|AICc?|CRS|bandwidth|neighbors?", re.I
)
OUTPUT_REQUEST = re.compile(r"散点图|图件|图表|scatter|plots?|charts?", re.I)
GDP_NOTE = "年度市场价格名义 GDP，单位和价格口径见数据来源元数据。"
METRIC_ALIASES = {
    "pearson": ("pearson", "皮尔逊"),
    "spearman": ("spearman", "斯皮尔曼"),
    "me": ("me", "平均误差", "均值误差"),
    "mae": ("mae", "平均绝对误差"),
    "mse": ("mse", "均方误差"),
    "rmse": ("rmse", "均方根误差"),
    "mre": ("mre", "平均相对误差"),
    "r2": ("r2", "r²", "ols r2", "ols r²", "决定系数"),
    "slope": ("slope", "回归斜率"),
    "intercept": ("intercept", "截距"),
}


def _supported_choices(value, allowed, aliases):
    items = [value] if isinstance(value, str) else value if isinstance(value, list) else []
    proposed = {item.strip().casefold() for item in items if isinstance(item, str)}
    return [key for key in allowed
            if proposed.intersection(name.casefold() for name in (key, *aliases.get(key, ())))]


def _metric_preferences(text, available):
    text = str(text or "").lower()
    mentioned, excluded, include_only = set(), set(), set()
    for metric in available:
        aliases = METRIC_ALIASES.get(metric, (metric,))
        for alias in aliases:
            pattern = (rf"(?<![a-z0-9_]){re.escape(alias)}(?![a-z0-9_])"
                       if alias.isascii() and alias.replace("_", "").isalnum()
                       else re.escape(alias))
            for match in re.finditer(pattern, text):
                mentioned.add(metric)
                before = text[max(0, match.start() - 24):match.start()]
                if re.search(r"(?:不需要|不必|不用|不要|排除|去掉|取消|不计算|不算)(?:再)?(?:计算|算|包含|纳入|使用|选择)?\s*$", before):
                    excluded.add(metric)
                elif re.search(r"(?:只|仅)(?:需|要)?\s*(?:计算|算|保留|包含|纳入)?\s*$", before):
                    include_only.add(metric)
    selection_words = ("只算", "仅算", "只计算", "仅计算", "不要算", "不计算",
                       "不用计算", "不需要计算", "不必计算", "相关指标", "误差指标", "回归指标",
                       "局部指标", "gwr", "地理加权回归")
    explicit = bool(mentioned or any(word in text for word in selection_words))
    return explicit, excluded, include_only


def _gwr_intent(text):
    if re.search(r"(?:只|仅)(?:需|要)?\s*(?:做|算|计算|进行)?\s*全局"
                 r"|(?:不需要|不必|不做|不算|不计算|不要|取消|不用|排除|去掉|跳过)"
                 r"\s*(?:运行|计算|做|进行)?\s*(?:GWR|地理加权回归|局部(?:回归|分析|指标))", text, re.I):
        return False
    if re.search(r"(?<![a-z0-9_])gwr(?![a-z0-9_])|地理加权回归|局部回归", text, re.I):
        return True
    return None


def _validated_bandwidth(proposed, defaults, use_gwr):
    if not use_gwr:
        return dict(defaults)
    proposed = proposed if isinstance(proposed, dict) else {}
    bandwidth = dict(defaults)
    allowed = {
        "kernel": {"双平方核", "高斯核", "指数核", "三次核", "盒状核"},
        "neighborhood": {"自适应邻居数", "固定距离"},
        "strategy": {"自动选择", "指定单值"},
        "approach": {"AIC（赤池信息量准则）", "AICc（修正 AIC）", "CV（交叉验证）", "AIC", "AICc", "CV"},
    }
    for key, values in allowed.items():
        if isinstance(proposed.get(key), str) and proposed[key] in values:
            bandwidth[key] = proposed[key]
    for key in ("single", "p", "theta"):
        if key not in proposed:
            continue
        try:
            value = float(proposed[key])
        except (TypeError, ValueError):
            continue
        if math.isfinite(value) and (key == "theta" or value > 0):
            bandwidth[key] = str(value)
    if isinstance(proposed.get("crs"), str):
        crs = proposed["crs"].strip()
        bandwidth["crs"] = "" if crs in {"自动", "自动选择"} else crs[:240]
    if bandwidth["strategy"] == "指定单值" and not bandwidth.get("single"):
        raise ValueError("请指定一个有效的 GWR 带宽。")
    return bandwidth


class AttributeState(TypedDict, total=False):
    project: str
    request: str
    revision: str
    previous: dict
    query: dict
    task: dict
    status: str
    candidates: list
    notices: list
    downloads: list
    selectedIds: list
    decision: dict
    plan: dict
    run: dict
    analysis_status: str
    analysis_message: str
    spatial_result: dict
    local_requests: list[str]
    followup_map: bool


def _optional_question_fields(question):
    if re.search(r"年份|时间|范围|层级|地区|行政区|空间|全国|省级|国家|指标|year|period|region|scope|indicator", question, re.I):
        return set()
    options = {"measurement_basis": r"口径|现价|不变价|名义|实际|basis", "unit": r"单位|币种|unit|currency"}
    return {key for key, pattern in options.items() if re.search(pattern, question, re.I)}


def _requirements(state, model):
    previous = state.get("previous") or {}
    prior = previous.get("requirements", previous)
    request = state["request"]
    answer = request.rsplit("\n补充：", 1)[-1]
    parsed = model.attribute_query(request, prior)
    # Keep established conditions even when the parser returns only the new fields.
    raw = {key: value for key, value in prior.items()
           if key not in {"question", "needs_clarification", "clarification_question", "flexible_fields"}}
    for key, value in parsed.items():
        if value not in (None, "", [], "unspecified") or key not in raw:
            raw[key] = value
    if parsed.get("scope") in {"all", "count_from_available"} and parsed.get("scope") != prior.get("scope"):
        raw["spatial_units"] = parsed.get("spatial_units") or []
    if parsed.get("scope") in {"all", "explicit_units"} and parsed.get("requested_unit_count") is None:
        raw.pop("requested_unit_count", None)

    flexible = set(prior.get("flexible_fields", []))
    flexibility = r"(?:都可以|没关系|不限|均可|无偏好)"
    for key, terms in (("measurement_basis", r"口径|价格基准"), ("unit", r"单位|币种")):
        if re.search(rf"(?:{terms})\s*{flexibility}", answer):
            flexible.add(key)
        elif parsed.get(key) and parsed[key] != prior.get(key):
            flexible.discard(key)
    if re.fullmatch(rf"\s*{flexibility}\s*[。.]?\s*", answer):
        flexible.update(_optional_question_fields(previous.get("question", "")))
    for key in flexible:
        raw[key] = None
    raw["flexible_fields"] = sorted(flexible)

    def ask(question):
        return {"query": {"question": question, "requirements": raw}, "status": "needs_input"}

    try:
        year_reply = re.fullmatch(r"\s*(\d{4})\s*年?\s*[。.]?\s*", answer)
        if year_reply and previous.get("question") and re.search(r"年份|统计年|所属年", previous["question"]):
            year = int(year_reply[1])
            raw.update(year=year, time_value=year, time_reference="observation_year")
        elif parsed.get("year") is None and parsed.get("time_reference") == "observation_year" and parsed.get("time_value") is not None:
            raw["year"] = parsed["time_value"]
        if raw.get("year") is None and raw.get("time_reference") == "observation_year":
            raw["year"] = raw.get("time_value")
        for key in ("year", "requested_unit_count"):
            value = raw.get(key)
            if isinstance(value, str) and re.fullmatch(r"[0-9]+", value.strip()):
                raw[key] = int(value)
        if raw.get("time_reference") == "publication_year":
            return ask("你提到的年份是数据所属年份还是资料出版年份？请确认数据要比较的统计年份。")
        if raw.get("needs_clarification"):
            question = str(raw.get("clarification_question") or "请补充属性数据需求的指标、空间范围或时间口径。")
            requested_options = _optional_question_fields(question)
            if not requested_options or not requested_options.issubset(flexible):
                return ask(question)
        indicator_text = str(raw.get("indicator", "")).strip().lower()
        is_gdp = indicator_text in {"nominal_gdp", "gdp", "地区生产总值", "地区生产总值(gdp)", "地区生产总值（gdp）"}
        indicator_name = str(raw.get("indicator", "地区生产总值"))
        spatial_level = str(raw.get("spatial_level", "")).strip().lower()
        provincial_level = any(token in spatial_level for token in ("省", "province", "provincial"))
        domestic_scope = "CHN" in (raw.get("countries") or []) and provincial_level
        domestic_scope = domestic_scope or (
            raw.get("scope") in {"mainland_provinces", "province_subset"}
            and ("CHN" in (raw.get("countries") or []) or provincial_level)
        )
        if domestic_scope:
            if not is_gdp:
                return ask("当前已登记的国内统计门户适配器支持 GDP 样例。该指标已完成需求解析，但尚无匹配的来源适配器。")
            raw["indicator"] = "nominal_gdp"
            query = domestic.domestic_query(raw)
            return {"query": {**query, "indicator_name": indicator_name,
                               "time_reference": raw.get("time_reference", "observation_year"),
                               "publication_year": raw.get("publication_year")}}
        if not is_gdp:
            return ask("已提取该属性数据需求，但当前登记的门户和数据解析流程尚未覆盖此指标。请先导入两份数据，或选择已接入的 GDP 样例流程。")
        raw["indicator"] = "nominal_gdp"
        query = query_gdp(raw)
    except ValueError as error:
        return ask(str(error))
    return {"query": {**query, "schema_key": "attribute.gdp", "unit": "来源定义",
                       "country_names": [COUNTRIES[code][1] for code in query["countries"]]}}


def _is_domestic(state):
    return state.get("query", {}).get("catalog") == "china_provincial_gdp"


def _search(state, reader):
    query = state["query"]
    result = search_attribute_sources(query, reader)
    if _is_domestic(state):
        candidates, notices = match_provincial_gdp_coverage(query, result["candidates"])
        result["candidates"] = candidates
        result["notices"].extend(notices)
        result["resolved_units"] = candidates[0]["province_names"] if candidates else []
        result["status"] = "interrupted" if candidates else "no_results"
        resolved_query = dict(state["query"])
        if result.get("resolved_units"):
            resolved_query["province_names"] = result["resolved_units"]
            resolved_query["province_codes"] = [domestic.PROVINCES[name] for name in result["resolved_units"]]
        resolved_query["resolved_units"] = result.get("resolved_units", [])
        result["query"] = resolved_query
        if result["candidates"] and any(candidate.get("selection_pending") for candidate in result["candidates"]):
            result["status"] = "needs_input"
            result["notices"].append("请在对话中从共同覆盖清单指定所需数量的空间单元。确认具体单元后，再选择数据来源并继续。")
    return result


def _review_candidates(state):
    decision = interrupt({"type": "confirm_candidates", "candidates": state["candidates"]})
    if decision["action"] == "cancel_candidates":
        return {"status": "cancelled", "selectedIds": []}
    return {"status": "confirmed", "selectedIds": decision["selectedIds"]}


def _acquire(state, reader, model):
    project = Path(state["project"])
    previous = state.get("downloads", [])
    if _is_domestic(state):
        selected_regions = list(state["query"]["province_names"])
        expected_count = state["query"].get("requested_unit_count")
        if expected_count is not None and len(selected_regions) != expected_count:
            raise ValueError("候选来源的空间单元数量与用户要求不一致。")
        downloads = domestic.archive_domestic_gdp(project, state["candidates"], previous, model,
                                                  int(state["query"]["year"]),
                                                  selected_regions)
    else:
        downloads = archive_gdp(project, state["query"], state["candidates"], previous, reader)
    status = "downloaded" if all(item["status"] == "success" for item in downloads) else "download_partial"
    notices = list(state.get("notices", []))
    if _is_domestic(state) and any(row["candidate_id"] == "nbs_yearbook" and row["status"] == "success" for row in downloads):
        notices.append("年鉴 JPG 已由视觉模型转录并独立复核，仍建议抽查原表；确认后将进入分析计划。")
    return {"downloads": downloads, "status": status, "notices": notices}


def _plan(state, model):
    from client_bridge import ProjectStore, read_table, selected_sources, source_payload

    store = ProjectStore(Path(state["project"]), cleanup_on_open=False)
    task = state["task"]
    public = state.get("status") == "downloaded"
    domestic_pair = public and _is_domestic(state)
    map_only = map_only_request(state)
    text = state.get("revision") or state["request"]
    try:
        if public:
            ids = [item["data"]["id"] for item in state["downloads"]]
            fields = [domestic.FIELD if domestic_pair else "gdp_eur"] * 2
            keys = [domestic.JOIN_KEY if domestic_pair else "country_year"] * 2
        else:
            ids = resolve_imported_ids(store, state)
            configured = ids == task.get("dataIds")
            fields = task.get("fields", []) if configured else []
            keys = task.get("joinKeys", []) if configured else []
        sources = selected_sources(store, ids)
        if any(source.data_type not in {"属性数据", "几何数据"} for source in sources):
            raise ValueError("属性分析需要属性表或带数值字段的空间数据。")
        frames = [read_table(source.path) for source in sources]
        same_table = ids[0] == ids[1]
        if map_only:
            spatial = spatial_plan(store, sources, frames, keys, required=True)
            plan = {"kind": "attribute", "map_only": True, "map_requested": True,
                    "data_ids": ids, "fields": [], "join_keys": [], "spatial": spatial,
                    "selected_metrics": [], "outputs": [],
                    "summary": f"请核对边界来源和连接字段。确认后将分别准备 {len(spatial['layers'])} 个地图图层。"}
            return {"plan": plan, "spatial_result": {}, "analysis_status": "interrupted", "analysis_message": ""}
        if not same_table:
            keys = resolve_join_keys(frames, keys, text)
        if not public and (len(fields) != 2 or not all(fields)):
            fields = resolve_value_fields(frames, fields, keys, text, same_table)
        if any(field not in frame for field, frame in zip(fields, frames)) or (same_table and fields[0] == fields[1]):
            raise ValueError("请选择有效的数值比较字段，同表比较需要两个不同字段。")
        values = [pd.to_numeric(frame[field], errors="coerce") for field, frame in zip(fields, frames)]
        if same_table:
            paired = pd.concat(values, axis=1)
            matched = len(paired)
        else:
            left = pd.Series(values[0].to_numpy(), index=frames[0][keys[0]].astype(str))
            right = pd.Series(values[1].to_numpy(), index=frames[1][keys[1]].astype(str))
            paired = pd.concat([left, right], axis=1, join="inner")
            matched = len(paired)
        valid = int(len(paired.replace([float("inf"), float("-inf")], float("nan")).dropna()))
        if valid < 2:
            raise ValueError("按键配对后，至少需要两个共同有效数值单元。")
        if public:
            expected = len(state["query"]["province_names"]) if domestic_pair else len(state["query"]["countries"])
            if valid != expected:
                raise ValueError("归档数据与已确认的空间范围不一致，请重新检索。")
        previous = state.get("plan") or {}
        coordinates = task.get("coordinates", {})
        axes = [coordinates.get("x"), coordinates.get("y")]
        has_coordinates = (all(axis in frames[0] for axis in axes) and axes[0] != axes[1]
                           and bool(coordinates.get("crs"))
                           and frames[0][axes].apply(pd.to_numeric, errors="coerce")
                           .replace([float("inf"), float("-inf")], float("nan")).notna().all().all())
        geometry_ready = has_geometry(frames[0])
        planning_text = state.get("request", "") + " " + state.get("revision", "")
        revision = state.get("revision") or ""
        intent = _gwr_intent(revision)
        if intent is None:
            intent = previous.get("gwr_preference", _gwr_intent(state["request"]))
        spatial = None
        gwr_note = ""
        wants_map = map_preference(state, {})
        if wants_map:
            spatial = spatial_plan(store, sources, frames, keys, required=False)
        bandwidth_defaults = {**DEFAULT_GWR_BANDWIDTH, **previous.get("bandwidth", {})}
        requests_gwr = intent if intent is not None else (
            ((has_coordinates or geometry_ready) and "带宽" in planning_text)
            or bool(set(previous.get("selected_metrics", [])) & set(GWR_METRICS)))
        if intent is None and not requests_gwr and (wants_map or geometry_ready or has_coordinates):
            auto_adaptive = (bandwidth_defaults.get("strategy", "自动选择") == "自动选择"
                             and bandwidth_defaults.get("neighborhood", "自适应邻居数") == "自适应邻居数")
            minimum = MIN_AUTO_ADAPTIVE_SAMPLES if auto_adaptive else MIN_GWR_SAMPLES
            if valid < minimum:
                gwr_note = f"当前带宽策略下 GWR 至少需要 {minimum} 条有效配对，本次有 {valid} 条。"
                if auto_adaptive and valid >= MIN_GWR_SAMPLES:
                    gwr_note += "指定邻居带宽后可加入 GWR。"
            elif not (geometry_ready or has_coordinates) and any(
                layer["mode"] == "manual" and not layer.get("has_matching_boundaries")
                for layer in spatial["layers"]
            ):
                gwr_note = "尚未能为属性数据匹配所需边界，本次先列出全局指标。补齐边界后可重新生成计划。"
            else:
                requests_gwr = True
        available_metrics = list(METRICS) + (list(GWR_METRICS) if requests_gwr else [])
        allowed_outputs = list(OUTPUT_ALIASES)
        default_outputs = previous.get("outputs", allowed_outputs)
        initial_metrics = previous.get("selected_metrics") or available_metrics
        default_metrics = [key for key in available_metrics if key in initial_metrics]
        default_metrics = default_metrics or list(available_metrics)
        defaults = {"selected_metrics": default_metrics, "outputs": default_outputs,
                    "bandwidth": bandwidth_defaults}
        spec = model.attribute_plan(state["request"], state.get("revision", ""), {
            "datasets": [source_payload(source)["name"] for source in sources],
            "fields": fields, "matched": matched, "valid": valid, "query": state.get("query"),
            "allowed_metrics": available_metrics, "available_metrics": available_metrics,
            "allowed_outputs": allowed_outputs, "products": {"map": wants_map, "report": True},
            "defaults": defaults, "bandwidth_options": defaults["bandwidth"],
            "previous_map_requested": previous.get("map_requested", False),
        })
        metric_aliases = {**METRIC_ALIASES, **{key: (label,) for key, label in ATTRIBUTE_GWR_METRICS}}
        proposed_metrics = _supported_choices(spec.get("selected_metrics"), available_metrics, metric_aliases)
        explicit_metrics, excluded_metrics, include_only_metrics = _metric_preferences(
            revision or state["request"], available_metrics)
        if include_only_metrics:
            proposed_metrics = include_only_metrics
        elif re.search(r"(?:全部|所有)(?:可用|的)*指标", revision or state["request"]):
            proposed_metrics = available_metrics
        elif not explicit_metrics or excluded_metrics or _gwr_intent(revision or state["request"]) is not None:
            proposed_metrics = default_metrics
        chosen_metrics = [key for key in available_metrics if key in proposed_metrics and key not in excluded_metrics]
        if intent is True and not include_only_metrics and not (set(chosen_metrics) & set(GWR_METRICS)):
            chosen_metrics.extend(metric for metric in GWR_METRICS if metric not in excluded_metrics)
        output_proposal = spec.get("outputs") if OUTPUT_REQUEST.search(revision or state["request"]) else None
        outputs = _supported_choices(output_proposal, allowed_outputs, OUTPUT_ALIASES)
        if not outputs and output_proposal != []:
            outputs = default_outputs
        if explicit_metrics and not chosen_metrics:
            raise ValueError("未识别到符合要求的可用属性指标。请明确要计算的指标后重试。")
        if not (chosen_metrics or outputs):
            raise ValueError("请至少选择一项属性指标或分析图件。")
        selected_all = set(chosen_metrics) == set(available_metrics)
        if excluded_metrics:
            excluded_names = "、".join(
                "斯皮尔曼秩相关系数" if key == "spearman" else key.upper()
                for key in available_metrics if key in excluded_metrics)
            selected_names = "、".join(
                "斯皮尔曼秩相关系数" if key == "spearman" else key.upper()
                for key in chosen_metrics)
            summary = f"已按要求排除{excluded_names}。本次计划计算：{selected_names}。请核对后确认。"
        elif selected_all:
            summary = f"已把本次可用的 {len(available_metrics)} 项指标纳入计划。确认前可以继续调整指标。"
            if not wants_map:
                summary = f"{summary} {spec.get('summary') or ''}".strip()
        else:
            summary = str(spec.get("summary") or "已按你的指标要求整理分析计划，请核对后确认。")
        uses_gwr = bool(set(chosen_metrics) & set(GWR_METRICS))
        proposed_bandwidth = spec.get("bandwidth") if GWR_PARAMETER_REQUEST.search(revision or state["request"]) else None
        bandwidth = _validated_bandwidth(proposed_bandwidth, bandwidth_defaults, uses_gwr)
        if uses_gwr and re.search(r"(?:投影|CRS).{0,8}(?:留空|自动)|(?:自动选择|按范围选择).{0,6}(?:投影|CRS)",
                                  state.get("revision") or state["request"], re.I):
            bandwidth["crs"] = ""
        if uses_gwr:
            adaptive = bandwidth["neighborhood"] == "自适应邻居数"
            minimum = MIN_AUTO_ADAPTIVE_SAMPLES if adaptive and bandwidth["strategy"] == "自动选择" else MIN_GWR_SAMPLES
            if valid < minimum:
                raise ValueError(f"当前带宽下 GWR 至少需要 {minimum} 条有效配对，本次有 {valid} 条。请调整带宽或仅计算全局指标。")
            if adaptive and bandwidth["strategy"] == "指定单值":
                validate_adaptive_bandwidth(float(bandwidth["single"]), valid)
        wants_map = map_preference(state, spec)
        spatial_required = uses_gwr and not (geometry_ready or has_coordinates)
        if wants_map or spatial_required:
            spatial = spatial or spatial_plan(store, sources, frames, keys, required=spatial_required)
            spatial["required"] = spatial_required
        if wants_map:
            summary += " 确认后先分别准备各数据源的地图图层，再执行交叉验证。"
        if uses_gwr:
            summary += " 本次包含地理加权回归（GWR）。"
            if spatial_required and any(layer["mode"] == "manual" for layer in spatial["layers"]):
                summary += " 请先在计划卡中选择边界来源和连接字段，再确认运行。"
        elif gwr_note:
            summary += " " + gwr_note
        plan = {"kind": "attribute", "data_ids": ids, "fields": fields, "join_keys": [] if same_table else keys,
                "matched": matched, "valid": valid, "available_metrics": available_metrics,
                "selected_metrics": chosen_metrics, "all_metrics_selected": selected_all,
                "outputs": outputs, "bandwidth": bandwidth, "summary": summary,
                "note": domestic.note_for_year(state["query"]["year"], state["query"].get("province_names"))
                if domestic_pair else GDP_NOTE if public else "",
                "query": state.get("query", {}), "spatial": spatial, "map_requested": wants_map, "uses_gwr": uses_gwr,
                "gwr_preference": intent, "gwr_note": gwr_note if not uses_gwr else ""}
        return {"plan": plan, "spatial_result": {}, "analysis_status": "interrupted", "analysis_message": ""}
    except (OSError, KeyError, ValueError, RuntimeError) as error:
        return {"analysis_status": "plan_failed", "analysis_message": str(error)[:500]}


def _review_plan(state):
    decision = interrupt({"type": "confirm_plan", "plan": state["plan"]})
    return {"decision": decision, "revision": decision.get("request", "")}


def _prepare_spatial(state):
    from client_bridge import ProjectStore

    plan = state["plan"]
    spatial = plan.get("spatial")
    if not spatial:
        return {"spatial_result": {}}
    try:
        store = ProjectStore(Path(state["project"]), cleanup_on_open=False)
        return {"spatial_result": archive_spatial_plan(
            store, plan, state.get("decision", {}).get("spatialOverride"), state.get("spatial_result"))}
    except (OSError, KeyError, ValueError, RuntimeError) as error:
        return {"spatial_result": {"error": str(error)[:500], "blocked": spatial["required"]}}


def _run(state, rscript):
    from client_bridge import ProjectStore, run_task

    store = ProjectStore(Path(state["project"]), cleanup_on_open=False)
    plan = state["plan"]
    task = {key: state["task"][key] for key in ("id", "name", "kind", "coordinates") if key in state["task"]}
    task.update(dataIds=plan["data_ids"], fields=plan["fields"], joinKeys=plan["join_keys"],
                selected=plan["selected_metrics"], outputs=plan["outputs"],
                bandwidth=plan.get("bandwidth", DEFAULT_GWR_BANDWIDTH), variables=[])
    spatial = state.get("spatial_result") or {}
    if plan.get("uses_gwr") and spatial.get("outputs") and not spatial.get("error"):
        layers = [spatial["outputs"][identifier] for identifier in plan["data_ids"]]
        if any("data" in layer for layer in layers):
            task.update(dataIds=[layer["layer_id"] for layer in layers],
                        fields=[layer["field_mapping"].get(field, field) for layer, field in zip(layers, plan["fields"])],
                        joinKeys=[layer["field_mapping"].get(key, key) for layer, key in zip(layers, plan["join_keys"])])
    run = run_task(store, task, rscript)
    if run["status"] != "success":
        raise RuntimeError(run["error"])
    if plan["note"]:
        result = run["result"]
        report = Path(result["artifacts"]["report"])
        downloads = state["downloads"]
        evidence = [json.loads(Path(item["metadataPath"]).read_text(encoding="utf-8")) for item in downloads]
        result["data_provenance"] = {"note": plan["note"], "sources": evidence, "query": state["query"],
                                     "unit": state["query"].get("unit", "欧元")}
        provenance = html.escape(json.dumps(result["data_provenance"], ensure_ascii=False, indent=2))
        report.write_text(report.read_text(encoding="utf-8") + "<h2>数据口径与来源</h2><pre>" + provenance + "</pre>", encoding="utf-8")
    return {"run": run}


def _after_spatial(state):
    if state["spatial_result"].get("blocked"):
        return "review"
    return "map" if state["plan"].get("map_only") else "analysis"


def _build_graph(saver, model, reader, entry, rscript):
    graph = StateGraph(AttributeState)
    graph.add_node("requirements", lambda state: _requirements(state, model))
    graph.add_node("search", lambda state: _search(state, reader))
    graph.add_node("candidate_review", _review_candidates)
    graph.add_node("acquire", lambda state: _acquire(state, reader, model))
    graph.add_node("plan", lambda state: _plan(state, model))
    graph.add_node("plan_review", _review_plan)
    graph.add_node("prepare_spatial", _prepare_spatial)
    graph.add_node("run", lambda state: _run(state, rscript))
    graph.add_node("interpret", lambda state: _interpret_report(state, model.interpret))
    graph.add_node("complete", lambda state: {"analysis_status": "completed"})
    graph.add_node("cancel", lambda state: {"analysis_status": "cancelled"})
    graph.add_edge(START, entry)
    graph.add_conditional_edges("requirements", lambda state: bool(state["query"].get("question")), {True: END, False: "search"})
    graph.add_conditional_edges("search", lambda state: state["status"], {
        "interrupted": "candidate_review", "needs_input": END, "no_results": END,
    })
    graph.add_conditional_edges("candidate_review", lambda state: state["status"], {"confirmed": "acquire", "cancelled": END})
    graph.add_conditional_edges("acquire", lambda state: state["status"], {"downloaded": "plan", "download_partial": END})
    graph.add_conditional_edges("plan", lambda state: state["analysis_status"], {"interrupted": "plan_review", "plan_failed": END})
    graph.add_conditional_edges("plan_review", lambda state: state["decision"]["action"], {"confirm": "prepare_spatial", "cancel": "cancel", "revise": "plan"})
    graph.add_conditional_edges("prepare_spatial", _after_spatial,
                                {"review": "plan_review", "map": "complete", "analysis": "run"})
    graph.add_edge("run", "interpret")
    graph.add_edge("interpret", "complete")
    return graph.compile(checkpointer=saver)


def invoke_attribute(project: Path, payload, rscript="", model=None, reader=read_json_url):
    action = payload["action"]
    model = model or DeepSeekClient()
    runtime = project / ".runtime" / "agent"
    runtime.mkdir(parents=True, exist_ok=True)
    old_id = str(UUID(payload["threadId"])) if payload.get("threadId") else None
    initial = action in {"discover", "plan"}
    discovery_action = action in {"discover", "confirm_candidates", "cancel_candidates", "retry_download", "retry_analysis"}
    task = payload.get("projectTask") if discovery_action else payload.get("task")
    if discovery_action and (not task or not task.get("id") or task.get("kind") != "attribute"):
        raise ValueError("请先新建或选择属性交叉验证任务。")
    thread_id = str(uuid4()) if initial else old_id
    if not thread_id:
        raise ValueError("当前属性工作流没有可恢复的计划。")
    config = {"configurable": {"thread_id": thread_id}}
    entry = {"discover": "requirements", "retry_download": "acquire"}.get(action, "plan")
    with SqliteSaver.from_conn_string(str(runtime / "attribute.sqlite")) as saver:
        graph = _build_graph(saver, model, reader, entry, rscript)
        if initial:
            request = str(payload.get("request", "")).strip()
            if not request or not task or not task.get("id") or task.get("kind") != "attribute":
                raise ValueError("请先选择属性交叉验证任务并描述需求。")
            previous = {}
            if old_id and action == "discover":
                saved = graph.get_state({"configurable": {"thread_id": old_id}}).values
                if saved.get("task", {}).get("id") == task["id"]:
                    previous = saved.get("query", {})
                    if saved.get("status") == "needs_input" and saved.get("request"):
                        request = saved["request"] + "\n补充：" + request
            state = graph.invoke({"project": str(project), "request": request, "task": task,
                                  "previous": previous,
                                  "local_requests": [text[:1500] for text in (payload.get("localRequests") or [])[-8:]
                                                     if isinstance(text, str)],
                                  "followup_map": payload.get("followupMap") is True}, config)
        else:
            saved = graph.get_state(config)
            state = saved.values
            if not state or (task and state["task"]["id"] != task.get("id")):
                raise ValueError("找不到当前任务对应的属性工作流。")
            if action in {"retry_download", "retry_analysis"}:
                allowed = state.get("status") == "download_partial" if action == "retry_download" else state.get("analysis_status") == "plan_failed"
                resumable = ("acquire", "plan") if action == "retry_download" else ("plan",)
                if not saved.interrupts and len(saved.next) == 1 and saved.next[0] in resumable:
                    state = graph.invoke(None, config)
                elif allowed and not saved.next:
                    state = graph.invoke({}, config)
                else:
                    raise ValueError("当前阶段无需重试。")
            elif saved.interrupts:
                phase = saved.interrupts[0].value["type"]
                if phase == "confirm_candidates" and action in {"confirm_candidates", "cancel_candidates"}:
                    ids = payload.get("selectedIds", [])
                    if action == "confirm_candidates" and (not isinstance(ids, list) or sorted(ids) != sorted(item["id"] for item in state["candidates"])):
                        raise ValueError("请同时选择本轮的两份候选数据。")
                    state = graph.invoke(Command(resume={"action": action, "selectedIds": ids}), config)
                elif phase == "confirm_plan" and action in {"confirm", "cancel", "revise"}:
                    decision = {"action": action, "request": str(payload.get("request", "")).strip(),
                                "spatialOverride": payload.get("spatialOverride")}
                    state = graph.invoke(Command(resume=decision), config)
                else:
                    raise ValueError("操作与当前待确认步骤不匹配。")
            elif (action == "revise" and saved.next == ("run",)
                  and state.get("decision", {}).get("action") == "confirm"):
                revision = str(payload.get("request", "")).strip()
                if not revision:
                    raise ValueError("请说明需要调整的分析要求。")
                state = graph.invoke(Command(goto="plan", update={"revision": revision}), config)
            elif action == "confirm" and saved.next and state.get("decision", {}).get("action") == "confirm":
                state = graph.invoke(None, config)
            elif action == "cancel" and not state.get("run"):
                graph.update_state(config, {"analysis_status": "cancelled", "decision": {"action": "cancel"}}, as_node="cancel")
                state = graph.get_state(config).values
            elif action not in {"confirm", "cancel"} or state.get("analysis_status") not in {"completed", "cancelled"}:
                raise ValueError("当前没有可确认的属性计划。")

    response = {"kind": "attribute", "threadId": thread_id, "query": state.get("query", {}),
                "analysis_status": state.get("analysis_status", ""), "analysis_message": state.get("analysis_message", "")}
    if discovery_action:
        downloads = state.get("downloads", [])
        response.update(status=state["status"], candidates=state.get("candidates", []), notices=state.get("notices", []),
                        selectedIds=state.get("selectedIds", []), downloads=downloads,
                        data=[item["data"] for item in downloads if item["status"] == "success"])
        if state.get("analysis_status") == "interrupted":
            plan = state["plan"]
            response.update(analysis_thread_id=thread_id, analysis_plan=plan,
                            analysis_task={
                                **{key: state["task"][key] for key in ("id", "name", "kind", "folder") if key in state["task"]},
                                "dataIds": plan["data_ids"], "fields": plan["fields"], "joinKeys": plan["join_keys"],
                            })
    else:
        spatial = state.get("spatial_result") or {}
        response.update(status=response["analysis_status"], plan=state.get("plan"), run=state.get("run"),
                        spatial=spatial)
        if spatial.get("blocked"):
            label = "地图" if (state.get("plan") or {}).get("map_only") else "GWR"
            response["error"] = f"{label}所需的空间数据尚未准备完成：" + spatial["error"]
        if response["status"] == "plan_failed":
            response["error"] = response["analysis_message"]
    return response
