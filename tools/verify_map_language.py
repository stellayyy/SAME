"""Verify map registration independently of the swipe UI."""
from __future__ import annotations

import json
import os
import sys
import traceback
from datetime import datetime
from pathlib import Path

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
sys.path.insert(0, str(Path(__file__).resolve().parent))
from verify_real_workflow import Experiment, ROOT, bridge, digest, require, write
import geopandas as gpd
import numpy as np
import rasterio
from PIL import Image
from rasterio.transform import from_bounds
from shapely.geometry import box


def masks(result):
    output = []
    for layer in result["layers"]:
        with Image.open(layer["path"]) as image:
            require(image.size == (result["width"], result["height"]), "Inconsistent grid dimensions")
            mask = np.asarray(image.convert("RGBA"))[:, :, 3] > 0
            require(mask.any(), "Empty spatial layer")
            output.append(mask)
    return output


def main():
    out = ROOT / "docs/map-language-verification" / datetime.now().strftime("run-%Y%m%d-%H%M%S")
    experiment = Experiment(out, [])
    fixtures = out / "fixtures"
    fixtures.mkdir()
    checks = []
    groups = {}

    def record(name, operation):
        try:
            evidence = operation()
            row = {"name": name, "status": "pass", "evidence": evidence}
        except Exception as error:
            row = {"name": name, "status": "fail", "error": str(error), "traceback": traceback.format_exc()}
        checks.append(row)
        write(out / "checks.json", checks)
        print(row["status"].upper(), name, row.get("error", ""), flush=True)

    def load(path):
        return experiment.call("map", "import", {"paths": [str(path)]})["data"][0]

    def preview(sources):
        result = experiment.call("map", "mapPreview", {"task": {"dataIds": [source["id"] for source in sources]}})
        require(len(result["layers"]) == len(sources), "Lost a selected layer")
        masks(result)
        return result

    sources = []
    for name, bounds, projected in [("China_control", [110, 25, 120, 35], False),
                                    ("USA_control", [-120, 30, -100, 45], False),
                                    ("Europe_control", [0, 45, 10, 55], True)]:
        frame = gpd.GeoDataFrame({"state_id": [name], "area_km2": [12.]}, geometry=[box(*bounds)], crs=4326)
        path = fixtures / (name + (".gpkg" if projected else ".geojson"))
        frame = frame.to_crs(3857) if projected else frame
        frame.to_file(path, index=False)
        sources.append(load(path))

    def separated():
        result = preview(sources[:2])
        china, usa = masks(result)
        require(not (china & usa).any(), "China and USA overlap on the common geographic grid")
        require(np.argwhere(china)[:, 1].mean() > np.argwhere(usa)[:, 1].mean(), "Continents reversed")
        groups["disjoint"] = {"sources": sources[:2], "preview": result}
        return {"overlapping_pixels": int((china & usa).sum()), "bounds": result["bounds"]}

    record("china_usa_vector_footprints_are_separate", separated)
    record("three_layers_preserve_distinct_pngs", lambda: preview(sources))
    record("single_layer_and_common_crs", lambda: preview(sources[:1]))

    def projected_alignment():
        frame = gpd.read_file(fixtures / "China_control.geojson").to_crs(3857)
        path = fixtures / "China_mercator.gpkg"
        frame.to_file(path, index=False)
        pair = [sources[0], load(path)]
        result = preview(pair)
        first, second = masks(result)
        overlap = (first & second).sum() / (first | second).sum()
        require(overlap > .99, "Different CRS representations do not align")
        groups["aligned"] = {"sources": pair, "preview": result}
        return {"intersection_over_union": float(overlap)}

    record("same_region_different_crs_alignment", projected_alignment)

    def raster_layers():
        loaded = []
        for name, bounds in [("China_raster", [110, 25, 120, 35]), ("USA_raster", [-120, 30, -100, 45])]:
            path = fixtures / (name + ".tif")
            with rasterio.open(path, "w", driver="GTiff", width=64, height=64, count=1,
                               dtype="float32", crs=4326, transform=from_bounds(*bounds, 64, 64), nodata=-9999) as dataset:
                dataset.write(np.arange(4096, dtype="float32").reshape(64, 64), 1)
            loaded.append(load(path))
        result = preview(loaded)
        first, second = masks(result)
        require(not (first & second).any(), "Disjoint rasters overlap")
        require(result["stretch"] is not None, "Missing shared raster stretch")
        groups["rasters"] = {"sources": loaded, "preview": result}
        mixed = preview([sources[0], loaded[1]])
        require(not np.logical_and(*masks(mixed)).any(), "Mixed raster/vector registration error")
        return {"raster_overlapping_pixels": 0, "mixed_overlapping_pixels": 0}

    record("raster_and_mixed_layers_georegistered", raster_layers)

    def missing_crs():
        path = fixtures / "missing_crs.tif"
        with rasterio.open(path, "w", driver="GTiff", width=8, height=8, count=1, dtype="uint8",
                           transform=from_bounds(110, 25, 120, 35, 8, 8)) as dataset:
            dataset.write(np.ones((8, 8), dtype="uint8"), 1)
        source = load(path)
        groups["missing_crs"] = {"sources": [source]}
        try:
            bridge.dispatch("mapPreview", {"project": str(experiment.project), "task": {"dataIds": [source["id"]]}})
        except ValueError as error:
            require("坐标系" in str(error), "Wrong missing-CRS error")
            return {"rejected": str(error)}
        raise AssertionError("Missing CRS silently accepted")

    record("missing_crs_is_rejected_not_centered", missing_crs)

    def cache():
        original = preview(sources[:2])
        cached = preview(sources[:2])
        require(original == cached, "Identical sources missed cache")
        path = Path(sources[0]["path"])
        frame = gpd.read_file(path)
        frame["area_km2"] = 13.
        frame.to_file(path, index=False)
        changed = preview(sources[:2])
        require(original["key"] != changed["key"], "Modified source reused stale cache")
        groups["disjoint"]["preview"] = changed
        return {"before": original["key"], "after": changed["key"]}

    record("cache_and_source_change_invalidation", cache)

    def real_data():
        paths = [Path(r"E:\gis综合实习\数据\武汉夜光遥感\wh_cnviirs.tif"),
                 Path(r"E:\gis综合实习\数据\GeoJSON_KML_真实示例_20261212\NaturalEarth_USA_states.geojson")]
        hashes = {str(path): digest(path) for path in paths}
        loaded = [load(path) for path in paths]
        result = preview(loaded)
        china, usa = masks(result)
        require(not (china & usa).any(), "Real Chinese and US layers overlap")
        require(all(digest(path) == hashes[str(path)] for path in paths), "Original real data changed")
        groups["real"] = {"sources": loaded, "preview": result}
        return {"source_sha256": hashes, "overlapping_pixels": 0}

    record("real_wuhan_raster_and_us_boundaries", real_data)
    experiment.finish()
    result = {"status": "pass" if all(row["status"] == "pass" for row in checks) else "fail",
              "project": str(experiment.project), "checks": checks, "fixtures": groups,
              "note": "China/USA/Europe_control are synthetic registration controls; real-data evidence uses Wuhan nightlights and Natural Earth USA."}
    write(out / "results.json", result)
    print("OUTPUT", out, flush=True)
    return 0 if result["status"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
