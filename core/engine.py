import json
from pathlib import Path
from typing import Any

from .algorithms.python_runner import PythonRunner
from .algorithms.r_runner import RRunner
from .algorithms.raster_runner import RasterTerraRunner
from .models import AnalysisResult
from .diagnostics import exception_diagnostics
from .validation import prepare_gwr_parameters, run_attribute_statistics, run_raster_statistics


def _attribute_artifacts(payload: dict) -> dict:
    """属性 GWR 的产物清单：结果 SHP + 各类图表路径。

    多字段时算法为每个配对各写一份结果 SHP 与一套图，这里按「配对键__名称」
    展平成一张表；第一对的产物同时保留旧的无前缀键名，供既有界面逻辑使用。
    """
    artifacts = {}
    shp_by_pair = payload.get("shp_by_pair") or {}
    for key, path in shp_by_pair.items():
        if path:
            artifacts[f"result_shp__{key}"] = path
    if payload.get("output_shp"):
        artifacts["result_shp"] = payload["output_shp"]
    figures_by_pair = payload.get("figures_by_pair") or {}
    for key, figures in figures_by_pair.items():
        for name, path in (figures or {}).items():
            if path:
                artifacts[f"{key}__{name}"] = path
    if not figures_by_pair:
        # 单配对（旧版算法输出）没有 figures_by_pair，按无前缀的旧键名收
        for name, path in (payload.get("figures") or {}).items():
            if path:
                artifacts[name] = path
    return artifacts


class AnalysisEngine:
    """Language-neutral task dispatcher. Add more runners without changing the UI."""

    def __init__(self, project_dir: Path | None = None, rscript_path: str = ""):
        root = Path(__file__).resolve().parents[1]
        self.project_dir = Path(project_dir or root)
        attribute_scripts = root / "core" / "algorithms" / "scripts" / "attribute"
        self.python_runner = PythonRunner(attribute_scripts / "gwr_placeholder.py")
        self.r_runner = RRunner(attribute_scripts / "gwr_placeholder.R", rscript_path)
        self.r_gwr_runner = RRunner(attribute_scripts / "gwr_attribute.R", rscript_path)
        raster_script = root / "core" / "algorithms" / "scripts" / "raster" / "desktop_raster_terra_analysis.R"
        self.raster_runner = RasterTerraRunner(raster_script, rscript_path)
        self.geometry_runner = PythonRunner(root / "core" / "algorithms" / "scripts" / "geometry" / "geometry_validation.py")

    def run(self, parameters: dict[str, Any]) -> AnalysisResult:
        output_path = self.project_dir / ".runtime" / "analysis_result.json"
        output_path.parent.mkdir(exist_ok=True)
        backend = parameters.get("backend", "R 属性 GWR")
        try:
            if "selected_metrics" in parameters and parameters.get("analysis_type") in {"attribute", "raster"}:
                payload = (
                    self._run_selected_attribute(parameters, output_path)
                    if parameters.get("analysis_type") == "attribute"
                    else self._run_selected_raster(parameters, output_path)
                )
                output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
                return AnalysisResult(
                    status=payload.get("status", "success"), engine=payload["engine"],
                    metrics=payload.get("metrics", {}), message=payload.get("message", ""),
                    output_path=str(output_path), output_dir=payload.get("output_dir", ""),
                    artifacts=payload.get("artifacts", {}), pairs=payload.get("pairs", []),
                    pairwise_metrics=payload.get("pairwise_metrics", {}),
                    metrics_by_pair=payload.get("metrics_by_pair", {}),
                    figures_by_pair=payload.get("figures_by_pair", {}),
                    shp_by_pair=payload.get("shp_by_pair", {}), output_shp=payload.get("output_shp", ""),
                    local_columns=payload.get("columns", {}), local_values=payload.get("local_values", []),
                    local_statistics=payload.get("local_statistics", {}),
                    raster_names=payload.get("raster_names", []),
                    raster_display_names=payload.get("raster_display_names", []),
                )
            if parameters.get("analysis_type") == "geometry":
                payload = self.geometry_runner.run(parameters, output_path)
                return AnalysisResult(status=payload.get("status", "success"), engine=payload.get("engine", "外接矩形法"), metrics=payload.get("metrics", {}), message=payload.get("message", ""), output_path=str(output_path), output_dir=payload.get("output_dir", ""), artifacts=payload.get("artifacts", {}))
            if parameters.get("analysis_type") == "raster" or backend.startswith("栅格"):
                payload = self._run_selected_raster(parameters, output_path)
                return AnalysisResult(
                    status=payload.get("status", "success"),
                    engine=payload.get("engine", "R / terra"),
                    metrics={k: str(v) for k, v in payload.get("metrics", {}).items()},
                    message=payload.get("message", "栅格分析完成"),
                    output_path=str(output_path),
                    local_values=payload.get("local_values", []),
                    pairwise_metrics=payload.get("pairwise_metrics", {}),
                    raster_names=payload.get("raster_names", []),
                    raster_display_names=payload.get("raster_display_names", []),
                    local_statistics=payload.get("local_statistics", {}),
                    output_dir=payload.get("output_dir", ""),
                    artifacts=payload.get("artifacts", {}),
                )
            if backend.startswith("混合"):
                return AnalysisResult(
                    status="ready",
                    engine="混合调度接口",
                    message="混合调度接口已预留。后续可在此处串联 Python 预处理、R 建模和统一结果汇总。",
                    output_path=str(output_path),
                )
            if backend == "R 属性 GWR":
                payload = self.r_gwr_runner.run(parameters, output_path)
            elif backend.startswith("R"):
                payload = self.r_runner.run(parameters, output_path)
            else:
                payload = self.python_runner.run(parameters, output_path)
            return AnalysisResult(
                status=payload.get("status", "success"),
                engine=payload.get("engine", backend),
                metrics=payload.get("metrics", {}),
                message=payload.get("message", "分析完成"),
                output_path=str(output_path),
                local_values=payload.get("local_values", []),
                local_columns=payload.get("columns", {}),
                output_shp=payload.get("output_shp") or "",
                # 属性 GWR 会把结果 SHP 写到这个目录，结果页据此显示/打开
                output_dir=payload.get("output_dir") or str(output_path.parent),
                # 结果 SHP 与四张图都算产物：前者列为「输出文件」，后者填进图表页签
                artifacts=_attribute_artifacts(payload),
                # 每个配对的全局指标与局部指标统计：「总体对比」表与逐配对统计页签要用
                pairwise_metrics=payload.get("pairwise_metrics", {}),
                local_statistics=payload.get("local_statistics", {}),
                # 多字段两两配对的产出（单字段时代为空列表/空表，界面按单配对处理）
                pairs=payload.get("pairs", []),
                metrics_by_pair=payload.get("metrics_by_pair", {}),
                shp_by_pair=payload.get("shp_by_pair", {}),
                figures_by_pair=payload.get("figures_by_pair", {}),
            )
        except Exception as exc:
            return AnalysisResult(
                status="error",
                engine=backend,
                message=str(exc),
                diagnostics=exception_diagnostics(exc, "执行分析算法"),
                output_path=str(output_path),
            )

    def _run_selected_attribute(self, parameters, output_path):
        payload = run_attribute_statistics(parameters, output_path)
        if not parameters.get("gwr_enabled", False):
            return payload
        config = prepare_gwr_parameters(parameters, payload["output_dir"])
        local_result = self.r_gwr_runner.run(config, output_path)
        if local_result.get("status") == "error":
            raise RuntimeError(local_result.get("message", "GWR 运行失败"))
        selected = set(parameters["selected_metrics"])
        local_keys = {"local_r2", "coefficient", "local_corr", "lme", "lmae", "lmre", "lrmse"}
        local_pairs = local_result.get("pairs", [])
        for index, pair in enumerate(payload["pairs"]):
            local_key = local_pairs[index]["key"] if index < len(local_pairs) else pair["key"]
            metrics = local_result.get("metrics_by_pair", {}).get(local_key, {})
            destination = payload["metrics_by_pair"][pair["key"]]
            for metric in selected & local_keys:
                if f"{metric}_median" in metrics:
                    destination[f"{metric}_median"] = metrics[f"{metric}_median"]
            destination["bandwidth"] = metrics.get("bandwidth")
            if "gwr_r2" in selected:
                destination["gwr_r2"] = metrics.get("r2")
            if "aicc" in selected:
                destination["aicc"] = metrics.get("aicc")
            payload.setdefault("local_statistics", {})[pair["key"]] = {
                key: value for key, value in local_result.get("local_statistics", {}).get(local_key, {}).items()
                if key in selected
            }
            shp = (local_result.get("shp_by_pair") or {}).get(local_key)
            if shp:
                payload.setdefault("shp_by_pair", {})[pair["key"]] = shp
                payload["artifacts"][f"result_shp__{pair['key']}"] = shp
            figures = (local_result.get("figures_by_pair") or {}).get(local_key) or {}
            payload.setdefault("figures_by_pair", {}).setdefault(pair["key"], {}).update(figures)
            for name, path in figures.items():
                payload["artifacts"][f"{pair['key']}__{name}"] = path
        payload["metrics"] = payload["metrics_by_pair"][payload["pairs"][0]["key"]]
        payload["columns"] = {key: value for key, value in local_result.get("columns", {}).items() if key in selected}
        payload["output_shp"] = local_result.get("output_shp", "")
        payload["engine"] = "属性信息交叉验证 / Python + R GWR"
        payload["message"] = "所选全局指标及 GWR 指标计算完成。" + local_result.get("message", "")
        Path(payload["artifacts"]["global_metrics"]).write_text(
            json.dumps(payload["metrics_by_pair"], ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return payload

    def _run_selected_raster(self, parameters, output_path):
        backend = str(parameters.get("raster_backend", parameters.get("backend", "Python / NumPy")))
        if "terra" in backend.lower():
            return self.raster_runner.run(parameters, output_path)
        return run_raster_statistics(parameters, output_path)
