import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from .base import AlgorithmRunner
from ..diagnostics import AlgorithmExecutionError, process_diagnostics


class PythonRunner(AlgorithmRunner):
    name = "Python"

    def __init__(self, script_path: Path):
        self.script_path = script_path

    def run(self, config: dict[str, Any], output_path: Path) -> dict[str, Any]:
        config_path = output_path.with_name("python_task.json")
        config_path.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
        command = [sys.executable, str(self.script_path), str(config_path), str(output_path)]
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        if completed.returncode != 0:
            raise AlgorithmExecutionError(completed.stderr.strip() or "Python 算法执行失败", process_diagnostics(self.script_path, command, completed))
        result = json.loads(output_path.read_text(encoding="utf-8"))
        if result.get("status") == "error":
            raise AlgorithmExecutionError(result.get("message", "Python 算法执行失败"), process_diagnostics(self.script_path, command, completed, result))
        return result
