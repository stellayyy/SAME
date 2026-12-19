"""Capability-based catalog for attribute data sources.

The catalog resolves sources by indicator and coverage. It does not encode a
fixed number of spatial units or a fixed indicator for the whole attribute
branch. Individual adapters expose their supported capabilities here.
"""

from __future__ import annotations

from .adapters import china_economic_net, eurostat, national_statistics, worldbank


# 已登记门户支持人口等新指标时，在该门户的适配器中补充能力和检索规则。
# 接入新门户时，将实现相同接口的适配器注册到下面。
# 每个适配器统一提供 supports(query) 和 discover(query, reader) 接口。
ADAPTERS = (national_statistics, china_economic_net, worldbank, eurostat)


def search_attribute_sources(query: dict, reader=None) -> dict:
    candidates, notices = [], []
    resolved_units = []
    for adapter in ADAPTERS:
        if not adapter.supports(query):
            continue
        try:
            result = adapter.discover(query, reader)
        except (OSError, ValueError, TypeError, KeyError) as error:
            notices.append(f"{adapter.PROVIDER_ID} 查询失败：{error}")
            continue
        candidates.extend(result.get("candidates", []))
        notices.extend(result.get("notices", []))
        if not resolved_units and result.get("resolved_units"):
            resolved_units = list(result["resolved_units"])
    return {"candidates": candidates, "notices": notices,
            "resolved_units": resolved_units,
            "status": "interrupted" if len(candidates) >= 2 else "no_results"}
