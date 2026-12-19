from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4


DATASET_SCHEMA_VERSION = "1.0"
DATA_KINDS = {"attribute", "raster", "geometry"}


def build_dataset_envelope(data_kind: str, schema_key: str, title: str, *, source=None,
                           temporal=None, spatial=None, storage=None, normalization=None,
                           definition=None, dataset_id=None) -> dict:
    """Create the shared dataset envelope while keeping indicator/product data specialized."""
    if data_kind not in DATA_KINDS:
        raise ValueError(f"Unsupported dataset kind: {data_kind}")
    return {
        "schema_version": DATASET_SCHEMA_VERSION,
        "dataset_id": dataset_id or uuid4().hex,
        "data_kind": data_kind,
        "schema_key": schema_key,
        "title": str(title),
        "source": source or {},
        "temporal": temporal or {},
        "spatial": spatial or {},
        "storage": storage or {},
        "normalization": normalization or {"status": "raw", "steps": [], "warnings": []},
        "definition": definition or {},
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def validate_dataset_envelope(dataset: dict) -> list[str]:
    """Return structural issues without imposing one indicator's schema on another."""
    issues = []
    for key in ("dataset_id", "data_kind", "schema_key", "title", "source", "temporal", "spatial", "storage", "definition"):
        if key not in dataset:
            issues.append(f"缺少共享字段：{key}")
    if dataset.get("data_kind") not in DATA_KINDS:
        issues.append("data_kind 必须为 attribute、raster 或 geometry")
    if not isinstance(dataset.get("definition", {}), dict):
        issues.append("definition 必须是对象")
    return issues
