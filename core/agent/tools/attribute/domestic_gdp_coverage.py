"""Validate candidate coverage for a provincial GDP comparison."""

from .provincial_gdp import PROVINCES


def match_provincial_gdp_coverage(query: dict, candidates: list[dict]) -> tuple[list[dict], list[str]]:
    observation_year = query["year"]
    selection_mode = query.get("selection_mode", "explicit")
    requested_regions = query["province_names"]
    requested_count = query.get("requested_unit_count")
    notices = []
    if len(candidates) < 2:
        notices.append(f"当前仅找到 {len(candidates)} 个候选来源，无法对 {observation_year} 年数据建立双来源交叉验证。")
        return [], notices

    common_regions = [name for name in PROVINCES
                      if all(name in candidate.get("coverage_regions", []) for candidate in candidates)]
    if selection_mode == "count":
        if type(requested_count) is not int or requested_count < 2:
            return [], notices + ["数量型空间范围需要明确至少 2 个空间单元。"]
        if len(common_regions) < requested_count:
            return [], notices + [
                f"两份来源共同覆盖 {len(common_regions)} 个省级单元，少于所需的 {requested_count} 个。"
            ]
        selected_regions = common_regions
        if requested_count == len(common_regions):
            notices.append(f"两份来源共同覆盖的 {len(common_regions)} 个单元符合本次数量要求。")
        else:
            notices.append(
                f"两份来源共同覆盖 {len(common_regions)} 个省级单元。你要求比较 {requested_count} 个，请从下方共同覆盖清单中指定具体单元后继续。"
            )
    else:
        selected_regions = requested_regions
        missing = [candidate["portal"] for candidate in candidates
                   if not set(selected_regions).issubset(set(candidate.get("coverage_regions", [])))]
        if missing:
            notices.append("以下来源未覆盖全部指定空间单元，已从本轮候选中移除：" + "、".join(missing))
            candidates = [candidate for candidate in candidates
                          if set(selected_regions).issubset(set(candidate.get("coverage_regions", [])))]
        if len(candidates) < 2:
            notices.append("没有两份来源同时覆盖用户指定的全部省级单元，无法继续交叉验证。")
            return [], notices

    return [
        dict(candidate, province_names=selected_regions, requested_unit_count=requested_count,
             unit_count=len(selected_regions),
             selection_pending=selection_mode == "count" and requested_count != len(selected_regions))
        for candidate in candidates
    ], notices
