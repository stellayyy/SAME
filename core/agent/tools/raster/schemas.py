from __future__ import annotations


RASTER_SCHEMA_KEYS = {"raster.dem"}

DEM_DEFINITION = {
    "product_type": "DEM",
    "required_metadata": ["surface_type", "horizontal_crs", "vertical_datum", "vertical_unit", "grid", "nodata"],
    "grid_fields": ["width", "height", "resolution_x", "resolution_y", "transform", "band_count"],
}


def definition_schema(schema_key: str) -> dict:
    if schema_key != "raster.dem":
        raise ValueError(f"尚未登记栅格产品结构：{schema_key}")
    return DEM_DEFINITION
