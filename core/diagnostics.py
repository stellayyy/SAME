import re
import traceback
from pathlib import Path


class AlgorithmExecutionError(RuntimeError):
    def __init__(self, message, diagnostics):
        super().__init__(message)
        self.diagnostics = diagnostics


def exception_diagnostics(error, stage=""):
    frames = traceback.extract_tb(error.__traceback__)
    location = next((frame for frame in reversed(frames) if Path(frame.filename).is_file()), frames[-1] if frames else None)
    details = {
        "stage": stage,
        "exception_type": type(error).__name__,
        "message": str(error),
        "traceback": "".join(traceback.format_exception(type(error), error, error.__traceback__)),
    }
    if location:
        details.update(file=location.filename, line=location.lineno, function=location.name, code=location.line)
    process_details = getattr(error, "diagnostics", {})
    details.update(process_details)
    if process_details.get("script") and "line" not in process_details:
        details.pop("line", None)
        details.pop("function", None)
        details.pop("code", None)
    return details


def process_diagnostics(script, command, completed, result=None):
    details = {
        "script": str(script),
        "file": str(script),
        "command": [str(argument) for argument in command],
        "returncode": completed.returncode,
        "stdout": (completed.stdout or "")[-20000:],
        "stderr": (completed.stderr or "")[-20000:],
    }
    locations = re.findall(r'File "([^"]+)", line (\d+)(?:, in ([^\n]+))?', details["stderr"])
    if locations:
        filename, line, function = locations[-1]
        details.update(file=filename, line=int(line), function=function)
    details.update((result or {}).get("diagnostics") or {})
    return details
