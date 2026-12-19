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

    def _chat(self, messages, **options):
        if not self.api_key:
            raise RuntimeError("当前原型的本地开发联调尚未配置 DEEPSEEK_API_KEY。正式客户端应连接由 SAME 管理模型凭据的服务端，用户无需配置个人密钥。")
        body = {
            "model": self.model,
            "messages": messages,
            "max_tokens": 4096,
            "temperature": 0.1,
            **options,
        }
        request_obj = urllib.request.Request(
            "https://api.deepseek.com/chat/completions",
            data=json.dumps(body).encode("utf-8"),
            headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
            method="POST",
        )
        payload = self._request_completion(request_obj)
        choices = payload.get("choices")
        if not isinstance(choices, list) or not choices:
            raise RuntimeError("DeepSeek API 没有返回候选内容，请检查模型名称、账号额度和 API 响应。")
        return choices[0]

    def _complete_json(self, system: str, user_payload, **options) -> dict:
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False) if isinstance(user_payload, dict) else user_payload},
        ]
        for attempt in range(2):
            choice = self._chat(messages, response_format={"type": "json_object"}, **options)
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

    def raster_query(self, request: str, previous: dict | None = None) -> dict:
        system = (
            "你是 SAME 平台的栅格数据需求解析器。提取用户要求的数据主题、产品、研究区、时间范围、"
            "空间分辨率、格式和其他约束。高程、夜光、降水、温度、土地覆盖等只是示例，不是封闭类别。"
            "保留用户表达的主题，不要把未知主题改成 DEM。你只解析需求，不搜索门户、不判断数据是否存在或承诺可下载。"
            "仅当用户明确给出坐标时填写 bbox，顺序为西、南、东、北，采用 WGS84，西经和南纬为负。"
            "地名近似范围只有在可靠识别时才能提出，并标为 approximate，否则 bbox 为 null。"
            "区分观测时间与产品发布时间。未提供的信息用 null 或空字符串，不自行补齐。"
            "用户补充时沿用 previous 中未修改的条件。仅返回 JSON 对象，字段为 data_theme、product_name、area、bbox、"
            "extent_kind、time_range、period、resolution、format、other_constraints、needs_clarification、"
            "clarification_question、data_kind。为兼容当前目录，明确高程主题时 data_kind 为 elevation，"
            "其他主题为 unsupported。"
        )
        previous_conditions = {key: value for key, value in (previous or {}).items() if key != "question"}
        return self._complete_json(system, {"request": request, "previous": previous_conditions or None})

    def attribute_query(self, request: str, previous: dict | None = None) -> dict:
        system = (
            "你是 SAME 平台的属性数据需求解析器。仅把用户自然语言整理为结构化需求，不搜索门户、不判断数据是否存在，"
            "不把尚未接入的来源或指标说成可用。人口、GDP、就业、收入只是示例，指标类别、空间层级和数量均不设固定范围。"
            "保留用户写出的指标名、定义、单位、地区、空间单元、时间和格式要求，不把未识别指标改写成其他指标。"
            "区分观测年份与出版年份。年份或口径存在会影响数据匹配的歧义时，设置 needs_clarification=true 并提出简短问题。"
            "未提供单位或统计口径时用 null 表示，不推断币种、价格基准、换算关系或指标定义。"
            "空间范围中，countries 使用可识别时的 ISO 3166-1 alpha-3 国家代码；spatial_units 原样列出用户指定的空间单元。"
            "requested_unit_count 仅记录用户明确提出的任意数量，可为任意大于等于 2 的整数；没有数量要求时为 null。"
            "scope 取 all、explicit_units、count_from_available、unspecified 之一。用户明确要求某范围内全部单元时用 all；"
            "逐个列出单元时用 explicit_units；只提出数量而没有列名称时用 count_from_available。"
            "例如用户说中国大陆31个省份而没有逐一列出名称，requested_unit_count 填 31、scope 填 count_from_available、"
            "spatial_units 返回空数组。不得把‘中国大陆各省级行政区’这类范围描述当成一个空间单元名称。"
            "数量和单元名称都给出时，两者都保留。两者不一致或范围表述含糊时请求澄清。"
            "不能自行增删用户列出的单元，也不能虚构数量型请求的空间单元。后续工具可根据来源共同覆盖返回明确标注的候选单元，"
            "这些候选须展示给用户确认后才作为最终范围。是否具备所需门户和空间覆盖由后续工具检查。"
            "用户补充时沿用 previous 中未修改的条件。只返回 JSON，包含 indicator、indicator_definition、countries、"
            "spatial_units、requested_unit_count、spatial_level、scope、year、time_value、time_reference、unit、measurement_basis、"
            "format_preference、other_constraints、needs_clarification、clarification_question。"
            "time_reference 为 observation_year、publication_year、unspecified 之一。year 仅在明确的数据所属年份时填整数，"
            "否则为 null；不得将 publication_year 填入 year。"
        )
        return self._complete_json(system, {"request": request, "previous": previous or None})

    def request_tool_calls(self, messages, tools):
        return self._chat(messages, tools=tools, tool_choice="auto", max_tokens=768, thinking={"type": "disabled"})

    def read_table_image(self, images, context: dict):
        content = [{"type": "text", "text": (
            "根据调用上下文读取图片中实际可见的表格。先识别表头和单位，再按要求提取记录。"
            "只读取指定字段，不使用外部知识补值，不猜测模糊内容。无法辨认的值返回 null，保留原始精度和文字。"
            "返回 JSON 对象，记录数组统一放在 rows 字段中，每行字段名采用上下文指定的 fields_to_extract。"
            "年份和单位使用 year 与 unit 字段。"
        )}, {"type": "text", "text": json.dumps(context, ensure_ascii=False)}]
        content.extend({"type": "image_url", "image_url": {"url": image}} for image in images)
        result = self._complete_json("你负责从图片中提取结构化表格内容，只返回 JSON。", content,
                                     thinking={"type": "disabled"})
        if not isinstance(result.get("rows"), list) and isinstance(result.get("records"), list):
            result["rows"] = result["records"]
        return result

    def verify_table_image(self, images, rows, context: dict):
        content = [{
            "type": "text",
            "text": (
                "独立复核图片表格转录。依据上下文指定字段逐项核对图片与候选记录。"
                "不要推测或自行修正数值。返回 JSON，包含 verified_count 整数和 mismatches 数组。"
                "每项差异包含 record_key、image_value、transcribed_value。"
            ),
        }, {"type": "text", "text": json.dumps(context, ensure_ascii=False)},
           {"type": "text", "text": json.dumps(rows, ensure_ascii=False)}]
        content.extend({"type": "image_url", "image_url": {"url": image}} for image in images)
        return self._complete_json("你负责独立复核图片表格转录，只返回 JSON。", content, thinking={"type": "disabled"})

    def attribute_plan(self, request: str, revision: str, context: dict) -> dict:
        system = (
            "为 SAME 属性数据交叉验证任务形成待确认方案，仅返回 JSON：selected_metrics、outputs、summary、bandwidth、show_map。"
            "用户明确要求地图查看、地图图层或属性数据空间可视化时，show_map 为 true；明确取消时为 false；"
            "修订没有提及地图时沿用 previous_map_requested。散点图不等同于地图。"
            "不要指定边界来源、下载地址或匹配字段，这些由程序校验。"
            "selected_metrics 只能使用 allowed_metrics 中的代码。用户要求的指标不受支持时，不得替换成其他指标。"
            "outputs 只放 allowed_outputs 中的分析图件代码。未指定图件时沿用 defaults.outputs，明确不要图件时返回空数组。"
            "地图通过 show_map 控制，报告由工作流生成，两者都不放进 outputs。用户明确指定保留或排除的项目优先执行。"
            "对话中明确说不要计算、排除或不需要的指标必须从 selected_metrics 中移除；不得因默认全部指标而重新加入。"
            "未提出指标或图件变动时使用 defaults 中的选择。summary 应简洁说明配置，并请用户确认。"
            "用户可以用自然语言指出仅保留或排除哪些。数据、字段和空间配对由程序确定。"
            "仅在计划使用 GWR 指标且用户提出参数变动时调整 bandwidth，其他字段沿用 defaults.bandwidth。"
            "属性智能体每次拟合使用一个带宽。用户指定单值时填写 strategy 为指定单值并填写 single。"
            "自适应邻居数使用近邻个数，固定距离使用米。未指定带宽时使用 defaults.bandwidth。"
            "不要声称已执行算法，不给出计算结果。summary 为简短中文。"
        )
        return self._complete_json(system, {"request": request, "revision": revision, **context})

    def raster_plan(self, request: str, datasets: list[dict], task: dict) -> dict:
        system = (
            "你是 SAME 空间数据交叉检验平台的栅格分析规划器。只为当前已登记栅格任务生成待确认计划。"
            "栅格数据可表示连续或分类空间变量，按数据描述和现有算法能力规划，不默认都是 DEM。"
            "依照任务提供的指标和输出白名单选择，不虚构数据。用户明确要求的指标、窗口和输出优先采用。"
            "用户没有表达指标取舍时，默认选择 available_metrics 中全部指标，并在 summary 中询问用户是否全部计算。"
            "用户可通过自然语言删减指标或调整局部窗口。窗口必须为 3 到 101 之间的奇数。summary 使用简短中文。"
            "保留上下文中的局部窗口设置，只有用户明确要求调整时才修改。"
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
            "ME 定义为参考数据减比较数据，负值表示共同有效样本上的平均差值方向为负。"
            "ME、MAE 和 RMSE 使用输入数据注明的单位。依据 data_provenance 的 unit 或明确的输入单位；"
            "单位无法确定时不推断币种。共同空间单元有限或来源可能相关时，注明比较范围与来源局限。"
            "相关性不等于一致性，不能把 Pearson 高相关直接称为数据等价。"
            "局部统计的范围不能定位具体地区，未收到空间位置时不得描述具体区域。"
            "请用中文返回 JSON 对象，包含 summary 字符串、observations 字符串数组、limitations 字符串数组。"
            "结论须简洁、审慎，明确 AI 解读仅供参考，最终以算法指标和空间图件为准。"
        )
        payload = {
            "request": request,
            "data_names": data_names,
            "result_message": result.get("message", ""),
            "metrics_by_pair": result.get("metrics_by_pair") or result.get("pairwise_metrics", {}),
            "data_provenance": result.get("data_provenance"),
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
