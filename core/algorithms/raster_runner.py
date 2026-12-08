import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from .base import AlgorithmRunner
from ..diagnostics import AlgorithmExecutionError, process_diagnostics


class RasterTerraRunner(AlgorithmRunner):
    name = "R / terra"

    def __init__(self, script_path: Path, rscript_path: str = ""):
        self.script_path = script_path
        self.rscript_path = rscript_path or self._find_rscript()

    @staticmethod
    def _find_rscript() -> str:
        found = shutil.which("Rscript")
        if found:
            return found
        candidates = []
        for root in (Path("C:/Program Files/R"), Path("C:/Program Files (x86)/R")):
            if root.exists():
                candidates.extend(root.glob("R-*/bin/x64/Rscript.exe"))
                candidates.extend(root.glob("R-*/bin/Rscript.exe"))
        return str(sorted(candidates, reverse=True)[0]) if candidates else ""

    def _command(self) -> list[str]:
        if self.rscript_path:
            return [self.rscript_path]
        python_path = Path(sys.executable).resolve()
        if python_path.parent.name == "gdal":
            conda = python_path.parents[2] / "Scripts" / "conda.exe"
            if conda.exists():
                return [str(conda), "run", "--no-capture-output", "-p", str(python_path.parent), "Rscript"]
        raise FileNotFoundError("未找到 Rscript.exe，请在系统设置中配置 Rscript 路径")

    def run(self, config: dict[str, Any], output_path: Path) -> dict[str, Any]:
        raster_paths = config.get("raster_paths") or [config.get("reference_path"), config.get("comparison_path")]
        raster_paths = [Path(path).resolve() for path in raster_paths if path]
        if len(raster_paths) < 2:
            raise ValueError("栅格异源同质分析至少需要两个栅格数据集")
        if any(not path.is_file() for path in raster_paths):
            raise FileNotFoundError("栅格输入文件不存在")
        result_dir = Path(config.get("output_dir") or output_path.parent / "raster_analysis").resolve()
        result_dir.mkdir(parents=True, exist_ok=True)
        temp_dir = Path(tempfile.mkdtemp(prefix="same_raster_"))
        try:
            temp_inputs = temp_dir / "inputs"
            temp_inputs.mkdir()
            safe_inputs = []
            for index, source in enumerate(raster_paths, start=1):
                target = temp_inputs / f"input_{index}{source.suffix.lower()}"
                shutil.copy2(source, target)
                safe_inputs.append(target)
            task_config = dict(config)
            names = config.get("raster_names") or [path.stem for path in raster_paths]
            task_config.update({
                "reference_path": str(safe_inputs[0]),
                "comparison_path": str(safe_inputs[1]),
                "raster_paths": [str(path) for path in safe_inputs],
                "raster_names": names,
                "raster_bands": config.get("raster_bands", [1] * len(safe_inputs)),
                "output_dir": str(temp_dir),
                "python_scatter_plot": True,
            })
            config_path = temp_dir / "raster_task.json"
            result_file = temp_dir / "result.json"
            config_path.write_text(json.dumps(task_config, ensure_ascii=False, indent=2), encoding="utf-8")
            runtime_environment = dict(__import__("os").environ)
            if sys.platform == "win32":
                for name in list(runtime_environment):
                    if (name == "LANG" or name.startswith("LC_")) and runtime_environment[name].lower() in {"c.utf-8", "c.utf8"}:
                        runtime_environment.pop(name)
            command = [*self._command(), str(self.script_path), str(config_path), str(result_file)]
            completed = subprocess.run(
                command,
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                env=runtime_environment, check=False,
            )
            if completed.returncode != 0:
                raise AlgorithmExecutionError(completed.stderr.strip() or completed.stdout.strip() or "栅格 R 算法执行失败", process_diagnostics(self.script_path, command, completed))
            if not result_file.is_file():
                raise AlgorithmExecutionError("栅格 R 算法未生成 result.json", process_diagnostics(self.script_path, command, completed))
            result = json.loads(result_file.read_text(encoding="utf-8"))
            if result.get("status") == "error":
                raise AlgorithmExecutionError(result.get("message", "栅格 R 算法执行失败"), process_diagnostics(self.script_path, command, completed, result))
            if config.get("write_scatter_plot"):
                scatter_data = temp_dir / "raster_scatter_data.csv"
                if scatter_data.is_file():
                    from ..raster_plotting import plot_scatter_matrix
                    scatter_png = temp_dir / "raster_scatter_matrix.png"
                    if plot_scatter_matrix(scatter_data, scatter_png, result.get("raster_display_names", names)):
                        result.setdefault("artifacts", {})["raster_scatter_matrix"] = str(scatter_png)
            artifacts = {}
            for key, original in (result.get("artifacts") or {}).items():
                source = Path(original)
                if not source.is_file():
                    continue
                target = result_dir / source.name
                if source.resolve() != target.resolve():
                    shutil.copy2(source, target)
                artifacts[key] = str(target)
            result["output_dir"] = str(result_dir)
            result["artifacts"] = artifacts
            result["stdout"] = completed.stdout[-2000:]
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
            return result
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)
