from __future__ import annotations

import html
import json
import re
from itertools import combinations
from pathlib import Path
from typing import TypedDict
from uuid import uuid4

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from .deepseek import DeepSeekClient


class RasterAgentState(TypedDict, total=False):
    project: str
    request: str
    task: dict
    datasets: list[dict]
    plan: dict
    decision: dict
    run: dict
    error: str | None
    message: str
    status: str


def _has_explicit_metric_selection(text, available):
    text = str(text or "").lower()
    if any((bool(re.search(rf"(?<![a-z0-9_]){re.escape(token.lower())}(?![a-z0-9_])", text))
            if token.isascii() and token.replace("_", "").isalnum() else token.lower() in text)
           for token in available):
        return True
    return any(token in text for token in ("只算", "仅算", "只计算", "仅计算", "保留", "排除", "不要算", "不计算",
                                             "相关指标", "误差指标", "回归指标", "局部指标"))


def _make_plan(state: RasterAgentState, planner=None) -> dict:
    task = state["task"]
    plan = (planner or DeepSeekClient().raster_plan)(state["request"], state["datasets"], {
        "allowed_metrics": task["allowed_metrics"],
        "available_metrics": task["allowed_metrics"],
        "allowed_outputs": task["allowed_outputs"],
        "selected": task.get("selected", []),
        "outputs": task.get("outputs", []),
        "window_size": task.get("window_size", 5),
        "bandwidth_options": task.get("bandwidth_options", {}),
        "default_all_metrics": True,
        "current_data_ids": task.get("task", {}).get("dataIds", []),
        "current_data_names": task.get("task", {}).get("dataNames", []),
    })
    if not _has_explicit_metric_selection(state["request"], task["allowed_metrics"]):
        plan["selected_metrics"] = list(task["allowed_metrics"])
        plan["summary"] = (f"当前算法支持 {len(task['allowed_metrics'])} 项指标，已默认全部纳入。是否同意全部计算？"
                            "你可以直接说明需要排除或保留的指标。 " + str(plan.get("summary") or "")).strip()
    return {"plan": plan}


def _validate_plan(state: RasterAgentState) -> dict:
    plan, task = state["plan"], state["task"]
    known_ids = {item["id"] for item in state["datasets"]}
    ids = plan.get("data_ids")
    metrics = plan.get("selected_metrics")
    outputs = plan.get("outputs")
    window = plan.get("window_size")
    if not isinstance(ids, list) or len(ids) < 2 or len(ids) != len(set(ids)) or not set(ids) <= known_ids:
        raise ValueError("计划中的栅格数据选择无效")
    if not isinstance(metrics, list) or not set(metrics) <= set(task["allowed_metrics"]):
        raise ValueError("计划包含不支持的分析指标")
    if not isinstance(outputs, list) or not set(outputs) <= set(task["allowed_outputs"]):
        raise ValueError("计划包含不支持的输出项")
    if not metrics and not outputs:
        raise ValueError("计划至少需要一个指标或输出项")
    if not metrics:
        raise ValueError("计划必须至少选择一项当前可用指标")
    if not isinstance(window, int) or window < 3 or window % 2 == 0:
        raise ValueError("局部窗口必须是大于等于 3 的奇数")
    dataset_names = {item["id"]: item["name"] for item in state["datasets"]}
    comparison_pairs = [
        {"data_ids": [first, second], "names": [dataset_names[first], dataset_names[second]]}
        for first, second in combinations(ids, 2)
    ]
    return {"plan": {**plan, "window_size": window, "comparison_pairs": comparison_pairs}}


def _human_review(state: RasterAgentState) -> dict:
    decision = interrupt({"type": "confirm_plan", "plan": state["plan"]})
    decision = decision if isinstance(decision, dict) else {"action": "cancel"}
    update = {"decision": decision}
    if decision.get("action") == "revise":
        request = str(decision.get("request", "")).strip()
        if request:
            update["request"] = request
    return update


def _route_decision(state: RasterAgentState) -> str:
    decision = state.get("decision", {})
    if decision.get("approved") is True or decision.get("action") == "confirm":
        return "run"
    if decision.get("action") == "revise":
        return "plan"
    return "cancel"


def _run_analysis(state: RasterAgentState) -> dict:
    from client_bridge import ProjectStore, run_task

    store = ProjectStore(Path(state["project"]), cleanup_on_open=False)
    plan = state["plan"]
    task = dict(state["task"]["task"])
    current_fields = dict(zip(task.get("dataIds", []), task.get("fields", [])))
    task["dataIds"] = plan["data_ids"]
    task["fields"] = [current_fields.get(identifier, "1") for identifier in plan["data_ids"]]
    task["selected"] = plan["selected_metrics"]
    task["outputs"] = plan["outputs"]
    task["bandwidth"] = {**task.get("bandwidth", {}), "window": plan["window_size"]}
    run = run_task(store, task, state["task"].get("rscript", ""))
    result = run.get("result", {})
    if run.get("status") != "success" or not (Path(result.get("output_path", "")).is_file()):
        raise RuntimeError(run.get("error") or "算法返回状态异常或结果文件未生成")
    report = Path(result.get("artifacts", {}).get("report", ""))
    if not report.is_file():
        raise RuntimeError("基础报告未生成")
    return {"run": run}


def _interpret_report(state: RasterAgentState, interpreter=None) -> dict:
    from client_bridge import write_json

    run = state["run"]
    result = run["result"]
    report_path = Path(result["artifacts"]["report"])
    output_dir = Path(result["output_dir"])
    data_names = run.get("dataNames", [])
    try:
        interpretation = (interpreter or DeepSeekClient().interpret)(state.get("request", ""), data_names, result)
        interpretation["status"] = "success"
        section = [
            '<section id="same-ai-interpretation"><h2>AI 结果解读</h2>',
            '<p><strong>AI 辅助解读，仅供参考。</strong> 请结合算法指标、局部统计和空间图件进行判断。</p>',
            "<h3>摘要</h3><p>" + html.escape(interpretation["summary"]) + "</p>",
        ]
        if interpretation["observations"]:
            section.append("<h3>结果观察</h3><ul>" + "".join("<li>" + html.escape(item) + "</li>" for item in interpretation["observations"]) + "</ul>")
        if interpretation["limitations"]:
            section.append("<h3>解释边界</h3><ul>" + "".join("<li>" + html.escape(item) + "</li>" for item in interpretation["limitations"]) + "</ul>")
        section.append("<p>生成模型：" + html.escape(interpretation["model"]) + "</p></section>")
        report_html = report_path.read_text(encoding="utf-8")
        report_html += "\n<!-- SAME_AI_INTERPRETATION_START -->\n" + "".join(section) + "\n<!-- SAME_AI_INTERPRETATION_END -->\n"
    except Exception as error:
        interpretation = {"status": "unavailable", "message": str(error)[:500]}
        report_html = report_path.read_text(encoding="utf-8")
        report_html += (
            "\n<section id=\"same-ai-interpretation\"><h2>AI 结果解读</h2>"
            "<p>本次未能生成 AI 解读。算法计算结果与基础报告仍可使用。</p></section>\n"
        )

    result["ai_interpretation"] = interpretation
    interpretation_path = output_dir / "ai_interpretation.json"
    result["artifacts"]["ai_interpretation"] = str(interpretation_path)
    report_path.write_text(report_html, encoding="utf-8")
    write_json(interpretation_path, interpretation)
    write_json(output_dir / "result.json", result)
    if result.get("output_path"):
        write_json(Path(result["output_path"]), result)
    return {"run": run}


def _cancel(state: RasterAgentState) -> dict:
    return {"status": "cancelled", "message": "用户已取消计划，算法未运行。", "error": None}


def _complete(state: RasterAgentState) -> dict:
    return {"status": "completed"}

# 图构建
def build_graph(checkpointer, planner=None, interpreter=None):
    graph = StateGraph(RasterAgentState)
    graph.add_node("plan", lambda state: _make_plan(state, planner))
    graph.add_node("validate", _validate_plan)
    graph.add_node("human_review", _human_review)
    graph.add_node("run", _run_analysis)
    graph.add_node("interpret", lambda state: _interpret_report(state, interpreter))
    graph.add_node("cancel", _cancel)
    graph.add_node("complete", _complete)
    graph.add_edge(START, "plan")
    graph.add_edge("plan", "validate")
    graph.add_edge("validate", "human_review")
    graph.add_conditional_edges("human_review", _route_decision, {"run": "run", "plan": "plan", "cancel": "cancel"})
    graph.add_edge("run", "interpret")
    graph.add_edge("interpret", "complete")
    graph.add_edge("complete", END)
    graph.add_edge("cancel", END)
    return graph.compile(checkpointer=checkpointer)


def invoke_agent(project: str, action: str, payload: dict, planner=None, interpreter=None) -> dict:
    runtime = Path(project) / ".runtime" / "agent"
    runtime.mkdir(parents=True, exist_ok=True)
    thread_id = payload.get("threadId") or str(uuid4())
    config = {"configurable": {"thread_id": thread_id}}
    with SqliteSaver.from_conn_string(str(runtime / "checkpoints.sqlite")) as saver:
        graph = build_graph(saver, planner, interpreter)
        if action == "plan":
            state = graph.invoke({
                "project": project,
                "request": str(payload.get("request", "")).strip(),
                "task": payload["task"],
                "datasets": payload["datasets"],
            }, config)
        elif action in {"confirm", "cancel", "revise"}:
            snapshot = graph.get_state(config)
            awaiting_review = bool(snapshot.tasks and snapshot.tasks[0].interrupts)
            if action == "revise" and not awaiting_review:
                request = str(payload.get("request", "")).strip()
                if not request:
                    raise ValueError("请先补充希望调整的内容")
                if "task" not in payload or "datasets" not in payload:
                    raise ValueError("当前计划已结束，请重新提交任务信息")
                thread_id = str(uuid4())
                config = {"configurable": {"thread_id": thread_id}}
                state = graph.invoke({
                    "project": project,
                    "request": request,
                    "task": payload["task"],
                    "datasets": payload["datasets"],
                }, config)
            elif awaiting_review:
                decision = {"action": action, "approved": action == "confirm"}
                if action == "revise":
                    decision["request"] = str(payload.get("request", "")).strip()
                    if not decision["request"]:
                        raise ValueError("请先补充希望调整的内容")
                state = graph.invoke(Command(resume=decision), config)
            elif action == "confirm" and snapshot.next and snapshot.values.get("decision", {}).get("approved") is True:
                state = graph.invoke(None, config)
            else:
                state = dict(snapshot.values)
                state["status"] = "completed" if state.get("run") else "cancelled"
                if action == "cancel" and not state.get("run"):
                    state.pop("error", None)
                    state["message"] = "当前计划已结束，算法未运行。"
        else:
            raise ValueError("不支持的 Agent 操作")
        snapshot = graph.get_state(config)
        interrupt_value = None
        if snapshot.tasks and snapshot.tasks[0].interrupts:
            interrupt_value = snapshot.tasks[0].interrupts[0].value
        response = {
            "threadId": thread_id,
            "status": "interrupted" if interrupt_value else state.get("status", "completed"),
            "interrupt": interrupt_value,
            "plan": state.get("plan"),
            "run": state.get("run"),
        }
        if state.get("error"):
            response["error"] = state["error"]
        if state.get("message"):
            response["message"] = state["message"]
        return response
