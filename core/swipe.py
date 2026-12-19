"""Render spatial sources onto one bounded, georeferenced preview grid."""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

import numpy as np

from .io.readers import read_vector_frame


def render_swipe(sources, directory, options):
    if len(sources) != 2:
        raise ValueError("请选择两份空间数据用于拉帘对比 / Select two spatial datasets for swipe comparison")
    if Path(sources[0].path).resolve() == Path(sources[1].path).resolve():
        raise ValueError("请选择两份不同的空间数据 / Select two different spatial datasets")
    return render_spatial(sources, directory, options, "swipe")


def render_map(sources, directory, options):
    if not sources:
        raise ValueError("请选择至少一个空间图层 / Select at least one spatial layer")
    return render_spatial(sources, directory, options, "map")


def _graduated_style(frame, style):
    import pandas as pd

    from .symbology import classify, sequential_colors

    field = style["field"]
    method = style.get("method", "分位数")
    count = style.get("classes", 5)
    if method not in {"自然间断点", "等间隔", "分位数"} or type(count) is not int or not 2 <= count <= 9:
        raise ValueError("分层设色需要有效的分级方法和 2–9 个等级。")
    if field not in frame.columns or field == frame.geometry.name:
        raise ValueError(f"图层中找不到属性字段「{field}」。")
    if pd.api.types.is_bool_dtype(frame[field]):
        raise ValueError(f"字段「{field}」需要数值。")
    numeric = pd.to_numeric(frame[field], errors="coerce")
    values = [float(value) if pd.notna(value) and math.isfinite(value) else None for value in numeric]
    breaks, indices = classify(values, method, count)
    if not breaks:
        raise ValueError(f"字段「{field}」没有可用于分层设色的数值。")
    colors = sequential_colors(len(breaks) - 1) if len(breaks) > 2 else ["#41b6c4"]
    legend = [{"color": color, "min": low, "max": high}
              for color, low, high in zip(colors, breaks, breaks[1:])]
    missing_color = "#cbd5d8"
    return ([missing_color if index is None else colors[index] for index in indices],
            {"field": field, "classes": legend, "missingColor": missing_color if None in indices else None})


def render_spatial(sources, directory, options, view):
    from matplotlib import colormaps
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    from PIL import Image
    from pyproj import CRS
    import rasterio
    from rasterio.transform import from_bounds
    from rasterio.warp import Resampling, reproject, transform_bounds

    crs = CRS.from_user_input(options.get("crs") or "EPSG:4326")
    width = max(128, min(1600, int(options.get("width", 1024))))
    height = max(128, min(1200, int(options.get("height", 700))))
    bands = options.get("bands") or [1] * len(sources)
    if len(bands) != len(sources):
        raise ValueError("请为每份数据指定预览波段 / Specify a preview band for each dataset")
    styles = (options.get("styles") or [None] * len(sources)) if view == "map" else [None] * len(sources)
    if not isinstance(styles, list) or len(styles) != len(sources) or any(
        style is not None and (not isinstance(style, dict) or not isinstance(style.get("field"), str))
        for style in styles
    ):
        raise ValueError("图层设色参数无效。")
    fingerprints = []
    for source in sources:
        path = Path(source.path).resolve()
        if not path.is_file():
            raise ValueError(f"拉帘数据文件不存在：{path.name}")
        files = [path]
        if path.suffix.lower() == ".shp":
            files += [related for related in path.parent.glob(path.stem + ".*") if related.is_file() and related != path]
        fingerprints.append([(str(item), item.stat().st_mtime_ns, item.stat().st_size) for item in sorted(files)])
    cache_options = [3, view, fingerprints, crs.to_string(), width, height, bands]
    if any(styles):
        cache_options.append(styles)
    key = hashlib.sha256(json.dumps(cache_options, sort_keys=True).encode()).hexdigest()[:24]
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    manifest = directory / (key + ".json")
    if manifest.is_file():
        cached = json.loads(manifest.read_text(encoding="utf-8"))
        if all(Path(layer["path"]).is_file() for layer in cached["layers"]):
            return cached

    layers = []
    for index, source in enumerate(sources):
        path = Path(source.path)
        raster = path.suffix.lower() in {".tif", ".tiff", ".img", ".asc"}
        frame = None
        if raster:
            with rasterio.open(path) as dataset:
                if dataset.crs is None:
                    raise ValueError(f"{path.name} 缺少坐标系，不能进行可信的空间拉帘对比；请先指定正确 CRS")
                band = int(bands[index])
                if band < 1 or band > dataset.count:
                    raise ValueError(f"{path.name} 预览波段超出范围")
                bounds = transform_bounds(dataset.crs, crs, *dataset.bounds, densify_pts=21)
        else:
            if path.suffix.lower() not in {".shp", ".gpkg", ".geojson", ".json", ".kml", ".kmz", ".gml"}:
                raise ValueError(f"{path.name} 没有可绘制的空间几何；CSV/Excel 不能直接用作拉帘图层")
            frame = read_vector_frame(path)
            if frame.crs is None:
                raise ValueError(f"{path.name} 缺少坐标系，不能进行可信的空间拉帘对比；请先指定正确 CRS")
            frame = frame[frame.geometry.notna() & ~frame.geometry.is_empty].to_crs(crs)
            if frame.empty:
                raise ValueError(f"{path.name} 没有可绘制的几何要素")
            bounds = frame.total_bounds.tolist()
        if not all(math.isfinite(float(value)) for value in bounds) or bounds[0] > bounds[2] or bounds[1] > bounds[3]:
            raise ValueError(f"{path.name} 转换后的空间范围无效，请检查 CRS 与坐标值")
        layers.append({"source": source, "raster": raster, "frame": frame, "bounds": bounds})

    left = min(layer["bounds"][0] for layer in layers)
    bottom = min(layer["bounds"][1] for layer in layers)
    right = max(layer["bounds"][2] for layer in layers)
    top = max(layer["bounds"][3] for layer in layers)
    span_x, span_y = max(right - left, 1e-6), max(top - bottom, 1e-6)
    span_x = max(span_x, span_y * width / height) * 1.04
    span_y = span_x * height / width
    center_x, center_y = (left + right) / 2, (bottom + top) / 2
    bounds = [center_x - span_x / 2, center_y - span_y / 2, center_x + span_x / 2, center_y + span_y / 2]
    transform = from_bounds(*bounds, width, height)
    finite_values = []
    for index, layer in enumerate(layers):
        if not layer["raster"]:
            continue
        values = np.full((height, width), np.nan, dtype="float32")
        with rasterio.open(layer["source"].path) as dataset:
            reproject(source=rasterio.band(dataset, int(bands[index])), destination=values,
                      src_transform=dataset.transform, src_crs=dataset.crs, src_nodata=dataset.nodata,
                      dst_transform=transform, dst_crs=crs, dst_nodata=np.nan,
                      resampling=Resampling.bilinear, num_threads=1, warp_mem_limit=64)
        valid = values[np.isfinite(values)]
        if not valid.size:
            raise ValueError(f"{Path(layer['source'].path).name} 在共同范围内没有有效像元")
        finite_values.append(valid)
        layer["values"] = values
    stretch = None
    if finite_values:
        low, high = np.percentile(np.concatenate(finite_values), [2, 98])
        if high <= low:
            high = low + 1
        stretch = [float(low), float(high)]

    outputs = []
    for index, layer in enumerate(layers):
        name = key + ("-a.png" if index == 0 else "-b.png") if view == "swipe" else f"{key}-{index}.png"
        target = directory / name
        result = {"name": Path(layer["source"].path).name, "path": str(target),
                  "url": f"https://same-results.local/previews/{view}/" + name,
                  "bounds": [float(value) for value in layer["bounds"]]}
        if layer["raster"]:
            values = layer["values"]
            normalized = np.clip((values - stretch[0]) / (stretch[1] - stretch[0]), 0, 1)
            pixels = colormaps["viridis"](np.nan_to_num(normalized), bytes=True)
            pixels[~np.isfinite(values), 3] = 0
            Image.fromarray(pixels).save(target)
            result["band"] = int(bands[index])
        else:
            frame = layer["frame"]
            result.update(featureCount=len(frame), displayedCount=min(len(frame), 5000))
            colors = "#6eb6ad"
            if styles[index]:
                try:
                    colors, legend = _graduated_style(frame, styles[index])
                    colors = np.asarray(colors)
                    result["legend"] = legend
                except ValueError as error:
                    result["styleError"] = str(error)
            if len(frame) > 5000:
                sample = np.sort(np.random.default_rng(0).choice(len(frame), 5000, replace=False))
                frame = frame.iloc[sample]
                if isinstance(colors, np.ndarray):
                    colors = colors[sample]
            figure = Figure(figsize=(width / 100, height / 100), dpi=100)
            FigureCanvasAgg(figure)
            axis = figure.add_axes([0, 0, 1, 1])
            frame.plot(ax=axis, color=colors, edgecolor="#225957", linewidth=0.6, markersize=12)
            axis.set_xlim(bounds[0], bounds[2])
            axis.set_ylim(bounds[1], bounds[3])
            axis.set_aspect("auto")
            axis.set_axis_off()
            figure.savefig(target, transparent=True, dpi=100)
            figure.clear()
        outputs.append(result)
    overlap = (max(layer["bounds"][0] for layer in layers) < min(layer["bounds"][2] for layer in layers)
               and max(layer["bounds"][1] for layer in layers) < min(layer["bounds"][3] for layer in layers))
    result = {"key": key, "crs": crs.to_string(), "bounds": bounds, "width": width, "height": height,
              "layers": outputs, "stretch": stretch, "overlap": overlap,
              "note": "可见图层统一坐标系和联合范围；栅格默认第 1 波段、共用 2%–98% 拉伸；矢量最多显示 5000 要素。",
              "note_en": "Visible layers share one CRS and union extent. Rasters use band 1 with a shared 2%–98% stretch; vectors display up to 5,000 features."}
    manifest.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result
