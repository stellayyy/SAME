from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol


GEOMETRY_SCHEMA_KEY = "geometry.feature_set"
GEOMETRY_DEFINITION_SCHEMA = {
    "required_metadata": ["geometry_type", "crs", "feature_count", "geometry_field"],
    "optional_fields": ["candidate_match_fields", "category_fields", "layer"],
}


@dataclass(frozen=True)
class GeometryInput:
    data_id: str
    path: Path
    layer: str | None
    crs: str | None
    geometry_type: str
    feature_count: int
    fields: tuple[str, ...]
    source_metadata: dict[str, Any]


@dataclass(frozen=True)
class GeometryPlan:
    reference_id: str
    comparison_ids: tuple[str, ...]
    match_key: str | None
    category_mapping: dict[str, str]
    metrics: tuple[str, ...]
    parameters: dict[str, Any]


@dataclass(frozen=True)
class GeometryResult:
    status: str
    metrics: dict[str, Any]
    artifacts: dict[str, str]
    metadata: dict[str, Any]


class GeometryAlgorithmAdapter(Protocol):
    """Contract for the geometry-team algorithm once its method is finalized."""

    def validate(self, inputs: list[GeometryInput], plan: GeometryPlan) -> dict[str, Any]:
        """Return deterministic validation results or raise a user-facing error."""
        ...

    def run(self, inputs: list[GeometryInput], plan: GeometryPlan,
            output_dir: Path) -> GeometryResult:
        """Run the geometry-specific algorithm and write task-scoped artifacts."""
        ...
