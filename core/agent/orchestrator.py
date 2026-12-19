"""Shared Agent route into the existing type-specific workflows."""

from __future__ import annotations

from pathlib import Path


DISCOVERY_ACTIONS = {
    "discover", "confirm_candidates", "cancel_candidates", "retry_download",
    "retry_analysis", "retry_candidates",
}


def _task_kind(request):
    task = request.get("projectTask") or request.get("task") or {}
    return task.get("kind") or request.get("kind")


def _invoke_raster(project: Path, request, rscript: str):
    from .tools.raster.discovery import discover
    from .raster_workflow import invoke_agent

    action = request.get("action", "plan")
    if action in DISCOVERY_ACTIONS:
        return discover(project, request)
    if action not in {"plan", "revise", "confirm", "cancel"}:
        raise ValueError(f"栅格 Agent 暂不支持此操作：{action}")
    if action in {"confirm", "cancel"}:
        return invoke_agent(str(project), action, {
            "threadId": request.get("threadId", ""),
            "request": request.get("request", ""),
        })
    task = request.get("task")
    if not isinstance(task, dict) or task.get("kind") != "raster":
        raise ValueError("请选择一个栅格交叉验证任务。")
    try:
        import rasterio  # noqa: F401
    except ImportError as error:
        raise RuntimeError("当前 SAME 客户端 Python 环境缺少 rasterio。请关闭客户端并运行 setup_client.bat。") from error

    from client_bridge import ProjectStore, source_payload
    from core.validation import GLOBAL_GROUPS, RASTER_LOCAL_METRICS

    store = ProjectStore(project, cleanup_on_open=False)
    datasets = [source_payload(source) for source in store.sources if source.data_type == "栅格数据"]
    if len(datasets) < 2:
        raise ValueError("项目内至少需要两份已登记栅格数据。")
    allowed_metrics = {
        "samples",
        *(key for group in GLOBAL_GROUPS.values() for key, _ in group[1]),
        *(key for key, _ in RASTER_LOCAL_METRICS),
    }
    task_spec = {
        "task": task,
        "rscript": rscript,
        "allowed_metrics": sorted(allowed_metrics),
        "allowed_outputs": ["difference", "scatter"],
        "selected": task.get("selected", []),
        "outputs": task.get("outputs", []),
        "window_size": int(task.get("bandwidth", {}).get("window", 5)),
        "current_data_ids": task.get("dataIds", []),
        "current_data_names": task.get("dataNames", []),
    }
    planner_payload = {
        "request": request.get("request", ""),
        "threadId": request.get("threadId", ""),
        "task": task_spec,
        "datasets": [{key: data[key] for key in (
            "id", "name", "kind", "format", "extent", "crs", "records", "fields"
        )} for data in datasets],
    }
    return invoke_agent(str(project), action, planner_payload)


def route_agent_request(project: Path, request, rscript=""):
    """Select the workflow from the SAME task kind without merging its algorithms."""
    if not isinstance(request, dict):
        raise ValueError("Agent 请求格式无效。")
    # Older bridge callers omit action for a new analysis request. Preserve
    # their previous behavior by treating that request as plan generation.
    request = {**request, "action": request.get("action") or "plan"}
    kind = _task_kind(request)
    if kind == "attribute":
        from .attribute_workflow import invoke_attribute

        return invoke_attribute(project, request, rscript)
    if kind == "raster":
        return _invoke_raster(project, request, rscript)
    if kind == "geometry":
        raise NotImplementedError(
            "几何 Agent 路由接口已预留。几何算法适配器接入前，不会把几何任务转交属性或栅格算法。"
        )
    raise ValueError("请在当前项目中选择属性、栅格或几何交叉验证任务。")
