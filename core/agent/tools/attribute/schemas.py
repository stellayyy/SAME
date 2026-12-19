from __future__ import annotations


ATTRIBUTE_SCHEMA_KEYS = {"attribute.population", "attribute.gdp"}

POPULATION_DEFINITION = {
    "indicator": "population",
    "fields": {"value": "数值字段", "time": "统计时点字段", "name": "空间单元名称字段"},
    "required_metadata": ["population_concept", "unit", "spatial_key", "observation_key"],
}

GDP_DEFINITION = {
    "indicator": "gdp",
    "fields": {"value": "数值字段", "time": "统计年份字段", "name": "空间单元名称字段"},
    "required_metadata": ["gdp_type", "price_basis", "currency", "unit", "spatial_key", "observation_key"],
}


def definition_schema(schema_key: str) -> dict:
    schemas = {"attribute.population": POPULATION_DEFINITION, "attribute.gdp": GDP_DEFINITION}
    if schema_key not in schemas:
        raise ValueError(f"尚未登记属性数据结构：{schema_key}")
    return schemas[schema_key]
