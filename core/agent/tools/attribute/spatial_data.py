"""Prepare a project map layer from a CSV and local or DataV boundaries."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from core.io.readers import read_vector_frame
from core.spatial_join import join_attributes_to_boundaries, join_keys


def prepare_spatial_dataset(csv_path, table_key, *, fields=None, boundary_path=None,
                            boundary_key="adcode", cache_dir=None, text_fields=()):
    """Keep CSV values local and request only administrative codes from DataV."""
    csv_path = Path(csv_path)
    if csv_path.suffix.lower() != ".csv":
        raise ValueError("请选择 CSV 属性表。")
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            table = pd.read_csv(csv_path, encoding=encoding, converters={key: str for key in (table_key, *text_fields)})
            break
        except UnicodeDecodeError:
            if encoding == "gb18030":
                raise ValueError("CSV 编码无法读取，请另存为 UTF-8 后重试。") from None
    if table_key not in table:
        raise ValueError("CSV 中找不到所选连接字段。")
    return prepare_spatial_frame(table, table_key, fields=fields, boundary_path=boundary_path,
                                 boundary_key=boundary_key, cache_dir=cache_dir,
                                 table_path=str(csv_path))


def prepare_spatial_frame(table, table_key, *, fields=None, boundary_path=None,
                          boundary_key="adcode", cache_dir=None, table_path=None):
    if boundary_path is not None:
        boundaries = read_vector_frame(boundary_path)
        evidence = {"kind": "project", "path": str(boundary_path)}
    else:
        from core.agent.tools.providers.datav_boundaries import fetch_boundaries

        codes = join_keys(table[table_key], "属性表").tolist()
        boundaries, downloads = fetch_boundaries(codes, cache_dir)
        evidence = {"kind": "datav", "downloads": downloads}
        boundary_key = "adcode"
    output, details = join_attributes_to_boundaries(table, boundaries, table_key, boundary_key, fields)
    return output, {**details, "table": table_path, "table_key": table_key,
                    "boundary_key": boundary_key, "boundary": evidence, "crs": str(output.crs)}
