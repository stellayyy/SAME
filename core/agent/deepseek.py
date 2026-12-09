from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path


def _load_local_env(path: Path) -> None:
    """Load simple KEY=VALUE entries without overriding the parent environment."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        entry = line.strip()
        if not entry or entry.startswith("#") or "=" not in entry:
            continue
        name, value = entry.split("=", 1)
        name = name.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        if name and name.replace("_", "").isalnum():
            os.environ.setdefault(name, value)


class DeepSeekClient:
    """Small Chat Completions client with local .env support for development."""

    def __init__(self):
        _load_local_env(Path(__file__).resolve().parents[2] / ".env")
        self.api_key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
        self.model = os.environ.get("DEEPSEEK_MODEL", "deepseek-chat").strip() or "deepseek-chat"

    def _complete_json(self, system: str, user_payload: dict) -> dict:
        if not self.api_key:
            raise RuntimeError("当前原型的本地开发联调尚未配置 DEEPSEEK_API_KEY。正式客户端应连接由 SAME 管理模型凭据的服务端，用户无需配置个人密钥。")
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
            "response_format": {"type": "json_object"},
            "max_tokens": 4096,
            "temperature": 0.1,
        }
        request_obj = urllib.request.Request(
            "https://api.deepseek.com/chat/completions",
            data=json.dumps(body).encode("utf-8"),
            headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
            method="POST",
        )
        for attempt in range(2):
            payload = self._request_completion(request_obj)
            choices = payload.get("choices")
            if not isinstance(choices, list) or not choices:
                raise RuntimeError("DeepSeek API 没有返回候选内容，请检查模型名称、账号额度和 API 响应。")
            choice = choices[0]
            content = choice.get("message", {}).get("content")
            if isinstance(content, str) and choice.get("finish_reason") != "length":
                content = re.sub(r"\A```(?:json)?\s*(.*?)\s*```\Z", r"\1", content.strip(), flags=re.IGNORECASE | re.DOTALL)
                try:
                    result = json.loads(content)
                except json.JSONDecodeError:
                    result = None
                if isinstance(result, dict):
                    return result
            if attempt:
                raise RuntimeError("DeepSeek 两次返回的内容均无法解析为完整 JSON，请重试。")

    def _request_completion(self, request_obj: urllib.request.Request) -> dict:
        try:
            with urllib.request.urlopen(request_obj, timeout=90) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            message = error.read().decode("utf-8", errors="replace")[:1000]
            raise RuntimeError(f"DeepSeek API 请求失败（HTTP {error.code}）：{message}") from error
        except (urllib.error.URLError, TimeoutError) as error:
            raise RuntimeError(f"DeepSeek API 连接失败：{error}") from error
        if payload.get("error"):
            detail = payload["error"].get("message", "未知 API 错误") if isinstance(payload["error"], dict) else str(payload["error"])
            raise RuntimeError(f"DeepSeek API 返回错误：{detail}")
        return payload

    def discovery_query(self, request: str, previous: dict | None = None) -> dict:
        system = (
            "你为 SAME 提取公开高程栅格的检索条件。平台会根据研究区查询实际数据目录，由目录结果确定有哪些候选。"
            "只提取需求，不判断门户覆盖、候选数量或是否能完成交叉验证。"
            "返回 JSON，字段为 area（地名字符串）、bbox（经度西界、纬度南界、经度东界、纬度北界，或 null）、"
            "extent_kind（explicit 或 approximate）、period（用户明确要求的观测时段，或空字符串）、"
            "data_kind（elevation；仅在用户明确要求检索非高程数据时填 unsupported）。"
            "坐标统一为 WGS84，西经和南纬为负。明确给出经纬度范围时照实提取。"
            "唯一且熟悉的地名允许提出合理的近似包络范围并标 approximate。"
            "无法确定研究区时返回 bbox=null。仅有一个数据源或候选可能不足等推测不能作为省略 bbox 的理由。"
            "用户补充或修改时沿用 previous 中未修改的条件。响应仅返回 JSON 对象。"
        )
        previous_conditions = {key: value for key, value in (previous or {}).items() if key != "question"}
        return self._complete_json(system, {"request": request, "previous": previous_conditions or None})

    def plan(self, request: str, datasets: list[dict], task: dict) -> dict:
        system = (
            "你是 SAME 空间数据交叉检验平台的需求规划器。只为当前栅格任务生成计划。"
            "依照任务提供的指标和输出白名单选择，不要虚构数据。用户明确要求的指标和窗口优先采用；"
            "用户未指定时沿用任务当前指标、图件和窗口设置。局部窗口必须为 3 到 101 之间的奇数。summary 用中文简短说明。"
            "用户说继续处理已导入的数据时，直接基于输入 datasets 规划，不要要求从检索或下载开始。"
            "栅格算法支持一次提交两份或更多栅格，并自动对所选数据生成全部两两组合。"
            "用户要求全部、逐一、分别比较或两两比较时，data_ids 应包含所有相关数据，不能只挑两份。"
            "用户只指定部分数据时选择所有被指定的数据。未指定数据且没有多数据比较要求时，沿用当前任务数据；当前任务不足两份时，从 datasets 中选择全部栅格。"
            "如果 task.current_data_ids 非空且用户没有明确改选数据，必须优先沿用这些 ID，不要从项目中其他栅格替换。"
            "data_ids 中每项都必须从输入 datasets 数组中逐字复制 id 值，不得用数据名称代替 id，至少返回两项。"
            "响应必须是仅包含所需字段的合法 JSON 对象，不要输出 Markdown 代码围栏或 JSON 之外的文字。"
        )
        plan = self._complete_json(system, {"request": request, "datasets": datasets, "task": task})
        aliases = {
            "data_ids": ("dataIds", "dataset_ids"),
            "selected_metrics": ("metrics", "selectedMetrics"),
            "outputs": ("requested_outputs",),
            "window_size": ("windowSize",),
        }
        for canonical, alternatives in aliases.items():
            if canonical not in plan:
                for alternative in alternatives:
                    if alternative in plan:
                        plan[canonical] = plan[alternative]
                        break
        if re.search(r"全部|所有|两两|每两份|逐一比较|全部组合", request):
            plan["data_ids"] = [dataset["id"] for dataset in datasets]
        return plan

    def interpret(self, request: str, data_names: list[str], result: dict) -> dict:
        system = (
            "你是 SAME 空间数据交叉检验平台的分析报告辅助解读器。"
            "只能解读输入 JSON 中真实计算出的结果，不得编造数值、空间位置、原因或显著性。"
            "ME 定义为参考数据减比较数据，负值表示共同有效像元上的平均差值方向为负。"
            "相关性不等于一致性，不能把 Pearson 高相关直接称为数据等价。"
            "局部统计的范围不能定位具体地区，未收到空间位置时不得描述具体区域。"
            "请用中文返回 JSON 对象，包含 summary 字符串、observations 字符串数组、limitations 字符串数组。"
            "结论须简洁、审慎，明确 AI 解读仅供参考，最终以算法指标和空间图件为准。"
        )
        payload = {
            "request": request,
            "data_names": data_names,
            "result_message": result.get("message", ""),
            "metrics_by_pair": result.get("pairwise_metrics", {}),
            "local_statistics": result.get("local_statistics", {}),
            "selected_metrics": result.get("configuration", {}).get("selected_metrics", []),
            "window_size": result.get("configuration", {}).get("window_size"),
        }
        response = self._complete_json(system, payload)
        summary = response.get("summary")
        observations = response.get("observations")
        limitations = response.get("limitations")
        if not isinstance(summary, str) or not isinstance(observations, list) or not isinstance(limitations, list):
            raise ValueError("AI 解读返回格式无效")
        return {
            "provider": "DeepSeek",
            "model": self.model,
            "summary": summary[:1200],
            "observations": [item[:600] for item in observations if isinstance(item, str)][:6],
            "limitations": [item[:600] for item in limitations if isinstance(item, str)][:6],
        }
