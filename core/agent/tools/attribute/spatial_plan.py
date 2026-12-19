"""Prepare and archive the spatial inputs selected in an attribute Agent plan."""
from __future__ import annotations

import re
from pathlib import Path

import geopandas as gpd

from core.spatial_join import join_keys
from .spatial_data import prepare_spatial_dataset, prepare_spatial_frame


ADMIN_KEYS = ("adcode", "region_code", "admin_code", "area_code", "行政区划代码")
MAP_TERMS = r"(?:地图(?:图层)?|空间可视化|可视化|map\s+layer|on\s+(?:the\s+)?map)"


def map_preference(state, spec):
    text = state.get("revision") or state["request"]
    if re.search(r"(?:不要|不用|无需|不需要|取消|不做|不生成|不展示|不显示).{0,8}" + MAP_TERMS, text, re.I):
        return False
    if re.search(MAP_TERMS, text, re.I):
        return True
    if spec.get("show_map") is True:
        return True
    return bool(state.get("revision") and (state.get("plan") or {}).get("map_requested"))


def has_geometry(frame):
    return (isinstance(frame, gpd.GeoDataFrame) and frame.crs is not None and not frame.empty
            and bool((frame.geometry.notna() & ~frame.geometry.is_empty & frame.geometry.is_valid).all()))


def spatial_plan(store, sources, frames, keys, *, required):
    """Plan each layer against its own records and boundary key."""
    from client_bridge import source_id

    input_paths = {Path(source.path).resolve() for source in sources}
    layers = {}
    for index, (source, frame) in enumerate(zip(sources, frames)):
        identifier = source_id(source)
        if identifier not in layers:
            layer = _layer_plan(store, frame, keys[index] if index < len(keys) else "", input_paths)
            layers[identifier] = {"source_id": identifier, "name": Path(source.path).name, **layer}
    return {"layers": list(layers.values()), "required": required,
            "description": "各数据源独立匹配边界，保留各自的记录和字段。"}


def _layer_plan(store, reference, key_hint, input_paths):
    from client_bridge import is_vector_source, read_table, source_id

    if has_geometry(reference):
        return {"mode": "existing", "description": "直接使用现有空间图层。"}

    columns = [column for column in reference
               if not isinstance(reference, gpd.GeoDataFrame) or column != reference.geometry.name]
    boundaries = []
    matches = []
    possible = {}
    for key in dict.fromkeys([*ADMIN_KEYS, key_hint, *columns]):
        if key in columns:
            try:
                possible[key] = join_keys(reference[key], "属性表")
            except ValueError:
                continue
    for source in store.sources:
        path = Path(source.path).resolve()
        if not is_vector_source(source) or path in input_paths or not path.is_relative_to(store.project_dir):
            continue
        identifier = source_id(source)
        try:
            boundary = read_table(path)
        except (OSError, ValueError, RuntimeError):
            continue
        if not isinstance(boundary, gpd.GeoDataFrame) or boundary.crs is None:
            continue
        polygon = boundary.geometry.geom_type.isin(["Polygon", "MultiPolygon"])
        if not polygon.any():
            continue
        boundaries.append({"id": identifier, "name": path.name, "fields": source.fields})
        suggestions = []
        for key in dict.fromkeys([*ADMIN_KEYS, key_hint]):
            if key not in possible:
                continue
            for boundary_key in (key, "adcode") if key in ADMIN_KEYS and key != "adcode" else (key,):
                if boundary_key not in boundary:
                    continue
                values = boundary[boundary_key].astype("string").str.strip()
                rows = values.isin(possible[key])
                if (int(rows.sum()) == len(reference) and values[rows].nunique() == len(reference)
                        and polygon[rows].all()):
                    suggestions.append((identifier, path.name, key, boundary_key))
        if suggestions:
            matches.append(suggestions[0])

    primary = next((key for key in (*ADMIN_KEYS, key_hint) if key in possible), "")
    plan = {"mode": "manual", "table_key": primary, "has_matching_boundaries": bool(matches),
            "table_fields": [key for key in columns if key in possible], "boundaries": boundaries,
            "description": "请选择边界来源和连接字段。"}
    if len(matches) == 1:
        identifier, name, key, boundary_key = matches[0]
        plan.update(mode="project", table_key=key, boundary_key=boundary_key, boundary_id=identifier,
                    description=f"使用项目边界 {name}，以 {key} 对应 {boundary_key}。")
    elif matches:
        plan["description"] = "有多个项目边界可配对，请在确认前选择边界来源和连接字段。"
    else:
        key = next((key for key in ADMIN_KEYS if key in possible
                    and possible[key].str.fullmatch(r"[0-9]{6}").all()), None)
        if key:
            plan.update(mode="datav", table_key=key,
                        description=f"按 {key} 中的行政区划代码从 DataV 获取边界。")
    return plan


def archive_spatial_plan(store, plan, overrides=None, previous=None):
    from client_bridge import archive_boundary_join, read_table, selected_sources

    workspace = plan["spatial"]
    if "layers" not in workspace:
        raise ValueError("这张计划使用旧版合并图层设置。请重新生成计划，再分别创建图层。")
    overrides = overrides if isinstance(overrides, dict) else {}
    previous = (previous or {}).get("outputs", {})
    outputs, errors = {}, []
    for layer in workspace["layers"]:
        identifier = layer["source_id"]
        options = overrides.get(identifier) or {}
        settings = {key: options.get(key, layer.get(key)) for key in
                    ("mode", "table_key", "boundary_key", "boundary_id")}
        try:
            source = selected_sources(store, [identifier])[0]
            if layer["mode"] == "existing":
                outputs[identifier] = {"layer_id": identifier, "field_mapping": {}}
                continue
            if settings["mode"] not in {"datav", "project"}:
                raise ValueError("请选择边界来源和两侧连接字段。")
            if settings["table_key"] not in layer["table_fields"]:
                raise ValueError("请选择有效且唯一的属性连接字段。")
            boundary_path = None
            if settings["mode"] == "project":
                allowed = {item["id"] for item in layer["boundaries"]}
                if settings["boundary_id"] not in allowed:
                    raise ValueError("请选择计划中列出的项目面边界。")
                boundary = selected_sources(store, [settings["boundary_id"]])[0]
                if settings["boundary_key"] not in boundary.fields:
                    raise ValueError("请选择有效的边界连接字段。")
                boundary_path = boundary.path

            timestamps = [Path(path).stat().st_mtime_ns for path in (source.path, boundary_path) if path]
            saved = previous.get(identifier)
            if saved and saved["settings"] == settings and saved["timestamps"] == timestamps:
                if any(Path(item.path).is_file() and item.path == saved["data"]["path"] for item in store.sources):
                    outputs[identifier] = saved
                    continue
            keys = [key for sid, key in zip(plan["data_ids"], plan["join_keys"]) if sid == identifier]
            kwargs = {"boundary_path": boundary_path, "boundary_key": settings["boundary_key"] or "adcode",
                      "cache_dir": store.project_dir / "data" / "original" / "datav_boundaries"}
            if Path(source.path).suffix.lower() == ".csv":
                joined, details = prepare_spatial_dataset(
                    source.path, settings["table_key"], text_fields=keys, **kwargs)
            else:
                frame = read_table(source.path)
                fields = [field for field in frame if not isinstance(frame, gpd.GeoDataFrame)
                          or field != frame.geometry.name]
                joined, details = prepare_spatial_frame(frame, settings["table_key"], fields=fields,
                                                         table_path=source.path, **kwargs)
            archived = archive_boundary_join(store, joined, details, f"{Path(source.path).stem}_boundaries")
            data = archived["data"][0]
            outputs[identifier] = {"layer_id": data["id"], "data": data, "settings": settings,
                                   "timestamps": timestamps, "field_mapping": details["field_mapping"]}
        except (OSError, KeyError, ValueError, RuntimeError) as error:
            errors.append(f"{layer['name']}：{error}")

    ordered = list(outputs.values())
    return {"outputs": outputs, "layer_ids": [item["layer_id"] for item in ordered],
            "data": [item["data"] for item in ordered if "data" in item],
            "error": "；".join(errors), "blocked": bool(errors and workspace["required"])}
