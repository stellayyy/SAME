from pathlib import Path

import numpy as np


METRIC_LABELS = {
    "local_r2": "局部 R²",
    "coefficient": "局部回归系数",
    "local_corr": "局部相关系数",
    "lme": "局部 ME",
    "lmae": "局部 MAE",
    "lmse": "局部 MSE",
    "lmre": "局部 MRE",
    "lrmse": "局部 RMSE",
    "coefficient_origin": "过原点局部回归系数",
    "local_r2_origin": "过原点局部 R²",
}


def _as_list(value):
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return list(value)
    return [value]


def _numeric_array(values):
    return np.asarray([np.nan if value is None else value for value in _as_list(values)], dtype=float)


def _load_attribute_geodata(source_path, coordinate_x="", coordinate_y="", coordinate_crs=""):
    import geopandas as gpd
    import pandas as pd

    path = Path(source_path)
    if path.suffix.lower() == ".csv":
        from .io.readers import read_attributes

        payload = read_attributes(str(path))
        frame = pd.DataFrame(payload["rows"], columns=payload["fields"])
        if not coordinate_x or not coordinate_y or coordinate_x == coordinate_y:
            raise ValueError("CSV 带宽可视化需要选择不同的坐标 X/Y 字段")
        if coordinate_x not in frame or coordinate_y not in frame:
            raise ValueError("CSV 坐标字段在原始表中不存在")
        if not coordinate_crs:
            raise ValueError("CSV 带宽可视化需要设置坐标字段对应的坐标系")
        x_values = pd.to_numeric(frame[coordinate_x], errors="coerce")
        y_values = pd.to_numeric(frame[coordinate_y], errors="coerce")
        if not np.isfinite(x_values.to_numpy()).all() or not np.isfinite(y_values.to_numpy()).all():
            raise ValueError("CSV 坐标字段含空值或非数值，无法绘制空间带宽结果")
        return gpd.GeoDataFrame(frame, geometry=gpd.points_from_xy(x_values, y_values), crs=coordinate_crs)
    if not path.is_file():
        raise FileNotFoundError(f"属性数据文件不存在：{path}")
    frame = gpd.read_file(path)
    if frame.empty or frame.geometry.isna().all():
        raise ValueError("属性数据没有可用于带宽可视化的几何位置")
    return frame


def _metric_scale(values, metric):
    finite_arrays = [array[np.isfinite(array)] for array in values if np.isfinite(array).any()]
    if not finite_arrays:
        raise ValueError("所选指标在所有带宽下均无有效值")
    finite = np.concatenate(finite_arrays)
    low, high = float(finite.min()), float(finite.max())
    if low == high:
        padding = max(abs(low) * 0.05, 1e-9)
        low -= padding
        high += padding
    if metric in {"lme", "lmae", "lmse", "lmre", "lrmse"} and low < 0 < high:
        from matplotlib.colors import TwoSlopeNorm

        return TwoSlopeNorm(vmin=low, vcenter=0.0, vmax=high), "coolwarm"
    from matplotlib.colors import Normalize

    return Normalize(vmin=low, vmax=high), "viridis"


def _figure_frame(draw, title, norm, cmap, label):
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.cm import ScalarMappable
    from matplotlib import font_manager
    from matplotlib.figure import Figure
    from PIL import Image

    figure = Figure(figsize=(9, 6), dpi=100, facecolor="white")
    canvas = FigureCanvasAgg(figure)
    axis = figure.add_axes((0.04, 0.08, 0.82, 0.82))
    draw(axis)
    font_path = next((path for path in (Path("C:/Windows/Fonts/msyh.ttc"),
                                        Path("C:/Windows/Fonts/simhei.ttf")) if path.is_file()), None)
    font_properties = font_manager.FontProperties(fname=str(font_path)) if font_path else None
    axis.set_title(title, fontsize=13, pad=12, fontproperties=font_properties)
    axis.set_axis_off()
    color_axis = figure.add_axes((0.89, 0.18, 0.025, 0.62))
    colorbar = figure.colorbar(ScalarMappable(norm=norm, cmap=cmap), cax=color_axis)
    colorbar.set_label(label, rotation=90, fontproperties=font_properties)
    canvas.draw()
    return Image.fromarray(np.asarray(canvas.buffer_rgba())).convert("RGB").quantize(
        colors=128, method=Image.Quantize.MEDIANCUT)


def _render_attribute_gif(result, metric, source_path, output_path, metadata):
    bandwidths = _as_list(result.get("bandwidths"))
    by_pair = result.get("by_pair") or {}
    if not isinstance(by_pair, dict) or not by_pair:
        raise ValueError("属性带宽结果缺少配对数据")
    pair = next(iter(by_pair.values()))
    series = _as_list(pair.get(metric))
    if len(series) != len(bandwidths):
        raise ValueError(f"属性带宽结果的 {metric} 指标档数与带宽数不一致")
    geodata = _load_attribute_geodata(
        source_path,
        metadata.get("coordinate_x", ""),
        metadata.get("coordinate_y", ""),
        metadata.get("coordinate_crs", ""),
    )
    values_by_bandwidth = [_numeric_array(values) for values in series]
    if any(len(values) != len(geodata) for values in values_by_bandwidth):
        raise ValueError("属性局部指标长度与输入要素数不一致，无法安全生成 GIF")
    norm, cmap = _metric_scale(values_by_bandwidth, metric)
    frames = []
    metric_label = metadata.get("metric_label") or METRIC_LABELS.get(metric, metric)
    task_name = metadata.get("task_name", "属性数据")
    for bandwidth, values in zip(bandwidths, values_by_bandwidth):
        frame_data = geodata.copy()
        frame_data["__bandwidth_metric"] = values

        def draw(axis, frame_data=frame_data):
            geometry_types = set(frame_data.geometry.geom_type.dropna())
            point_data = geometry_types.issubset({"Point", "MultiPoint"})
            frame_data.plot(
                column="__bandwidth_metric", ax=axis, cmap=cmap,
                vmin=norm.vmin, vmax=norm.vmax,
                markersize=9 if point_data else None,
                linewidth=0.2, edgecolor="#555555" if not point_data else "none",
                missing_kwds={"color": "#d9dee3"},
            )

        frames.append(_figure_frame(
            draw, f"{task_name} · {metric_label} · 带宽 {bandwidth} m",
            norm, cmap, metric_label,
        ))
    frames[0].save(output_path, save_all=True, append_images=frames[1:], duration=500, loop=0,
                   optimize=True, disposal=2)
    return len(frames)


def _render_raster_gif(result, metric, output_path, metadata):
    import rasterio
    from matplotlib.colors import Normalize

    bandwidths = _as_list(result.get("bandwidths"))
    preview_paths = _as_list(result.get("previews"))
    if len(preview_paths) != len(bandwidths) or not preview_paths:
        raise ValueError("栅格带宽结果缺少逐窗口预览栅格")
    arrays = []
    bounds = None
    minimum, maximum = np.inf, -np.inf
    for path in preview_paths:
        with rasterio.open(path) as dataset:
            values = dataset.read(1).astype(float)
            if dataset.nodata is not None:
                values[values == dataset.nodata] = np.nan
            values[~np.isfinite(values)] = np.nan
            finite = values[np.isfinite(values)]
            if finite.size:
                minimum = min(minimum, float(finite.min()))
                maximum = max(maximum, float(finite.max()))
            arrays.append(values)
            if bounds is None:
                bounds = dataset.bounds
    if not np.isfinite(minimum) or not np.isfinite(maximum):
        raise ValueError("栅格局部指标预览没有有效像元")
    if minimum == maximum:
        padding = max(abs(minimum) * 0.05, 1e-9)
        minimum -= padding
        maximum += padding
    norm = Normalize(vmin=minimum, vmax=maximum)
    cmap = "coolwarm" if minimum < 0 < maximum else "viridis"
    extent = (bounds.left, bounds.right, bounds.bottom, bounds.top)
    metric_label = metadata.get("metric_label") or METRIC_LABELS.get(metric, metric)
    task_name = metadata.get("task_name", "栅格数据")
    frames = []
    for bandwidth, values in zip(bandwidths, arrays):
        frames.append(_figure_frame(
            lambda axis, values=values: axis.imshow(
                np.ma.masked_invalid(values), extent=extent, origin="upper", cmap=cmap, norm=norm,
            ),
            f"{task_name} · {metric_label} · 窗口 {bandwidth} 像元",
            norm, cmap, metric_label,
        ))
    frames[0].save(output_path, save_all=True, append_images=frames[1:], duration=500, loop=0,
                   optimize=True, disposal=2)
    return len(frames)


def create_bandwidth_gif(result, mode, metric, source_path, output_path, metadata=None):
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    metadata = dict(metadata or {})
    if mode == "attribute":
        count = _render_attribute_gif(result, metric, source_path, output_path, metadata)
    elif mode == "raster":
        count = _render_raster_gif(result, metric, output_path, metadata)
    else:
        raise ValueError(f"不支持生成 {mode} 类型的带宽动画")
    if not output_path.is_file() or output_path.stat().st_size == 0:
        raise RuntimeError("GIF 文件未成功写入")
    return count

