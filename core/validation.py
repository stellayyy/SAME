from pathlib import Path
from itertools import combinations
import json

import numpy as np

from .io.readers import read_attributes
from .models import attribute_pairs, pair_key, pair_label


GLOBAL_GROUPS = {
    "errors": ("全局误差指标", [("me", "ME · 平均误差"), ("mae", "MAE · 平均绝对误差"),
                                  ("mse", "MSE · 均方误差"), ("rmse", "RMSE · 均方根误差"),
                                  ("mre", "MRE · 平均相对误差")]),
    "regression": ("回归指标 · Regression", [("r2", "OLS R²"), ("slope", "回归斜率"), ("intercept", "截距")]),
    "correlation": ("相关性指标 · Correlation", [("pearson", "Pearson 相关系数"), ("spearman", "Spearman 秩相关系数")]),
}
GWR_METRICS = [("local_r2", "局部 R²"), ("coefficient", "局部回归系数"), ("gwr_r2", "GWR R²"),
               ("aicc", "AICc"), ("local_corr", "局部相关系数"), ("lme", "LME"),
               ("lmae", "LMAE"), ("lmre", "LMRE"), ("lrmse", "LRMSE")]
GEOMETRY_METRICS = [("matched_pairs", "匹配要素对数"), ("a_match_rate", "A 匹配率"), ("b_match_rate", "B 匹配率"),
                    ("median_polygon_iou", "多边形 IoU 中位数"), ("median_centroid_distance_m", "质心距离中位数"),
                    ("median_abs_relative_area_error", "面积相对误差中位数"),
                    ("median_abs_relative_perimeter_error", "周长相对误差中位数")]
GEOMETRY_GWR_METRICS = [("gw_relative_area_ME", "GW 面积相对误差 ME"),
                        ("gw_relative_area_MAE", "GW 面积相对误差 MAE"),
                        ("gw_relative_area_RMSE", "GW 面积相对误差 RMSE"),
                        ("gw_polygon_iou", "GW 多边形 IoU"),
                        ("gw_centroid_distance_m", "GW 质心距离"),
                        ("gw_abs_relative_perimeter_error", "GW 周长相对误差")]
RASTER_LOCAL_METRICS = [("lme", "窗口 ME"), ("lmae", "窗口 MAE"), ("lmse", "窗口 MSE"), ("lrmse", "窗口 RMSE"),
                        ("lmre", "窗口 MRE"), ("local_corr", "窗口相关系数"),
                        ("coefficient_origin", "过原点局部回归系数"), ("local_r2_origin", "过原点局部 R²")]


def default_metrics(mode="attribute"):
    if mode == "geometry":
        return [key for key, _ in GEOMETRY_METRICS]
    return [key for group in ("errors", "correlation") for key, _ in GLOBAL_GROUPS[group][1]]


def pair_statistics(reference, comparison, selected, zero_epsilon=1e-12, relative_reference=False):
    from scipy import stats

    valid = np.isfinite(reference) & np.isfinite(comparison)
    reference, comparison = reference[valid], comparison[valid]
    if len(reference) < 2:
        raise ValueError("配对后的有效数值样本不足两个；请检查字段、缺失值和数据对齐关系")
    requested = set(selected)
    result = {"samples": int(len(reference)), "dropped": int(len(valid) - valid.sum())}
    error = reference - comparison
    if "me" in requested:
        result["me"] = float(np.mean(error))
    if "mae" in requested:
        result["mae"] = float(np.mean(np.abs(error)))
    if "mse" in requested or "rmse" in requested:
        mse = float(np.mean(error ** 2))
        if "mse" in requested:
            result["mse"] = mse
        if "rmse" in requested:
            result["rmse"] = float(np.sqrt(mse))
    if "mre" in requested:
        denominator = reference if relative_reference else comparison
        nonzero = np.abs(denominator) > zero_epsilon
        result["mre"] = float(np.mean(np.abs(error[nonzero]) / np.abs(denominator[nonzero]))) if nonzero.any() else None
    if {"r2", "slope", "intercept"} & requested:
        regression = stats.linregress(comparison, reference) if np.ptp(comparison) > 0 else None
        for key, value in (("r2", regression.rvalue ** 2 if regression else None),
                           ("slope", regression.slope if regression else None),
                           ("intercept", regression.intercept if regression else None)):
            if key in requested:
                result[key] = float(value) if value is not None and np.isfinite(value) else None
    for key, function in (("pearson", stats.pearsonr), ("spearman", stats.spearmanr)):
        if key in requested:
            value = function(reference, comparison).statistic if np.ptp(reference) > 0 and np.ptp(comparison) > 0 else None
            result[key] = float(value) if value is not None and np.isfinite(value) else None
    return result


def load_numeric_table(path, variables):
    data = read_attributes(path)
    if not data["fields"] and Path(path).suffix.lower() in {".gpkg", ".geojson", ".shp"}:
        import geopandas as gpd

        frame = gpd.read_file(path)
        attributes = frame.drop(columns=[frame.geometry.name])
        data = {"fields": list(attributes.columns), "rows": attributes.values.tolist()}
    missing = [name for name in variables if name not in data["fields"]]
    if missing:
        raise ValueError("数据中找不到字段：" + "、".join(missing))
    columns = {}
    for name in variables:
        index = data["fields"].index(name)
        values = []
        for row in data["rows"]:
            try:
                values.append(float(row[index]))
            except (ValueError, TypeError, IndexError):
                values.append(float("nan"))
        columns[name] = np.array(values, dtype=float)
    return columns


def prepare_gwr_parameters(parameters, directory):
    config = dict(parameters)
    source = config.get("shp_path") or config.get("data_path") or ""
    config["shp_path"] = source
    suffix = Path(source).suffix.lower()
    if suffix not in {".csv", ".xlsx", ".xls", ".xlsm"}:
        return config
    import geopandas as gpd
    import pandas as pd

    if suffix == ".csv":
        data = read_attributes(source)
        frame = pd.DataFrame(data["rows"], columns=data["fields"])
    else:
        frame = pd.read_excel(source)
    coordinate_x, coordinate_y = config.get("coordinate_x", ""), config.get("coordinate_y", "")
    if not coordinate_x or not coordinate_y or coordinate_x == coordinate_y:
        raise ValueError("表格 GWR 分析需要两个不同的坐标字段，并指定输入坐标系")
    if not config.get("coordinate_crs"):
        raise ValueError("请指定坐标字段对应的坐标系")
    for name in set(config.get("variables", []) + [coordinate_x, coordinate_y]):
        if name not in frame:
            raise ValueError(f"表格中找不到字段：{name}")
        frame[name] = pd.to_numeric(frame[name], errors="coerce")
    if not np.isfinite(frame[[coordinate_x, coordinate_y]].to_numpy(dtype=float)).all():
        raise ValueError("CSV 坐标字段包含空值或非有限数值，请先清理坐标；不会按行号假造空间位置")
    spatial = gpd.GeoDataFrame(frame, geometry=gpd.points_from_xy(frame[coordinate_x], frame[coordinate_y]),
                               crs=config["coordinate_crs"])
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / "gwr_input.gpkg"
    spatial.to_file(target, driver="GPKG")
    config["shp_path"] = str(target)
    return config


def _scatter(reference, comparison, target, label):
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    valid = np.isfinite(reference) & np.isfinite(comparison)
    reference, comparison = reference[valid], comparison[valid]
    stride = max(1, int(np.ceil(len(reference) / 50000)))
    figure = Figure(figsize=(6, 5), dpi=140)
    FigureCanvasAgg(figure)
    axis = figure.add_subplot(111)
    axis.scatter(comparison[::stride], reference[::stride], s=4, alpha=0.5, color="#126b62")
    axis.set(xlabel="Comparison (X)", ylabel="Reference (Y)", title=label)
    axis.grid(alpha=0.2)
    figure.tight_layout()
    figure.savefig(target)


def run_attribute_statistics(config, output_path):
    variables = list(dict.fromkeys(config.get("variables", [])))
    if len(variables) < 2:
        raise ValueError("属性信息交叉验证至少需要选择两个数值字段")
    source = config.get("data_path") or config.get("shp_path")
    if not source or not Path(source).is_file():
        raise ValueError("请选择已导入的属性表（CSV/Excel）或包含数值字段的空间属性数据（GPKG/GeoJSON/KML/KMZ/GML）")
    columns = load_numeric_table(source, variables)
    directory = Path(config.get("output_dir") or Path(output_path).parent / "attribute")
    directory.mkdir(parents=True, exist_ok=True)
    selected = config.get("selected_metrics", default_metrics())
    metrics_by_pair, figures_by_pair, pairs, artifacts = {}, {}, [], {}
    for index, (reference, comparison) in enumerate(attribute_pairs(variables), start=1):
        key = pair_key(reference, comparison)
        metrics_by_pair[key] = pair_statistics(columns[reference], columns[comparison], selected)
        pairs.append({"key": key, "label": pair_label(reference, comparison), "y": reference, "x": comparison})
        if config.get("write_scatter_plot", True):
            target = directory / f"scatter_{index}.png"
            _scatter(columns[reference], columns[comparison], target, f"Pair {index}")
            figures_by_pair[key] = {"scatter": str(target)}
            artifacts[f"{key}__scatter"] = str(target)
    summary = directory / "global_metrics.json"
    summary.write_text(json.dumps(metrics_by_pair, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    artifacts["global_metrics"] = str(summary)
    first = pairs[0]["key"]
    if figures_by_pair.get(first):
        artifacts["scatter"] = figures_by_pair[first]["scatter"]
    return {"status": "success", "engine": "属性信息交叉验证 / Python", "metrics": metrics_by_pair[first],
            "pairs": pairs, "metrics_by_pair": metrics_by_pair, "pairwise_metrics": metrics_by_pair,
            "figures_by_pair": figures_by_pair, "artifacts": artifacts, "output_dir": str(directory),
            "message": f"已完成 {len(pairs)} 组属性配对；未调用 GWR，不涉及带宽。"}


def run_raster_statistics(config, output_path):
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.warp import reproject
    from scipy.ndimage import uniform_filter

    paths = config.get("raster_paths", [])
    if len(paths) < 2:
        raise ValueError("栅格信息交叉验证至少需要两份栅格数据")
    directory = Path(config.get("output_dir") or Path(output_path).parent / "raster")
    directory.mkdir(parents=True, exist_ok=True)
    selected = config.get("selected_metrics", default_metrics("raster"))
    names = config.get("raster_names") or [Path(path).stem for path in paths]
    bands = config.get("raster_bands", [1] * len(paths))
    if len(bands) != len(paths):
        raise ValueError("每份栅格都需要指定一个波段 / Select a band for every raster")
    method = config.get("resampling", "bilinear")
    methods = {"near": Resampling.nearest, "bilinear": Resampling.bilinear, "cubic": Resampling.cubic, "average": Resampling.average}
    if method not in methods:
        raise ValueError("Unsupported resampling method")
    pairwise, statistics, artifacts = {}, {}, {}
    epsilon = float(config.get("zero_epsilon", 1e-12))
    for number, (first, second) in enumerate(combinations(range(len(paths)), 2), start=1):
        with rasterio.open(paths[first]) as reference_ds, rasterio.open(paths[second]) as comparison_ds:
            if not reference_ds.crs or not comparison_ds.crs:
                raise ValueError("栅格缺少坐标系 / Raster CRS is missing")
            reference = reference_ds.read(bands[first], masked=True).astype("float64").filled(np.nan)
            comparison = comparison_ds.read(bands[second], masked=True).astype("float64").filled(np.nan)
            aligned = reference_ds.crs == comparison_ds.crs and reference_ds.shape == comparison_ds.shape and reference_ds.transform.almost_equals(comparison_ds.transform)
            if not aligned:
                if not config.get("align_rasters", False):
                    raise ValueError("栅格网格不一致，请启用对齐或先预处理 / Raster grids differ; enable alignment first")
                destination = np.full(reference_ds.shape, np.nan, dtype="float64")
                reproject(comparison, destination, src_transform=comparison_ds.transform, src_crs=comparison_ds.crs,
                          src_nodata=np.nan, dst_transform=reference_ds.transform, dst_crs=reference_ds.crs,
                          dst_nodata=np.nan, resampling=methods[method])
                comparison = destination
            profile = reference_ds.profile.copy()
        key = pair_key(names[first], names[second])
        pairwise[key] = pair_statistics(reference.ravel(), comparison.ravel(), selected, zero_epsilon=epsilon, relative_reference=True)
        if config.get("write_scatter_plot", True):
            target = directory / f"scatter_{number}.png"
            _scatter(reference.ravel(), comparison.ravel(), target, f"Raster pair {number}")
            artifacts[f"{key}__scatter"] = str(target)
        valid = np.isfinite(reference) & np.isfinite(comparison)
        error = np.where(valid, reference - comparison, 0)
        local_requested = set(selected) & {metric for metric, _ in RASTER_LOCAL_METRICS}
        if config.get("write_difference", False):
            target = directory / f"pair_{number}_difference.tif"
            profile.update(driver="GTiff", dtype="float32", count=1, nodata=-9999.0)
            with rasterio.open(target, "w", **profile) as target_ds:
                target_ds.write(np.where(valid, error, -9999).astype("float32"), 1)
            artifacts[f"{key}__difference"] = str(target)
        if not local_requested:
            continue
        window = int(config.get("window_size", 5))
        if window < 3 or window % 2 == 0:
            raise ValueError("栅格局部窗口必须是大于等于 3 的奇数")

        def focal(values):
            return uniform_filter(values, size=window, mode="constant", cval=0)

        def divide(numerator, denominator):
            return np.divide(numerator, denominator, out=np.full_like(numerator, np.nan), where=np.isfinite(denominator) & (np.abs(denominator) > 0) & valid)

        counts = focal(valid.astype(float))
        layers = {}
        if "lme" in local_requested:
            layers["lme"] = divide(focal(error), counts)
        if "lmae" in local_requested:
            layers["lmae"] = divide(focal(np.abs(error)), counts)
        if {"lmse", "lrmse"} & local_requested:
            squared_error = divide(focal(error ** 2), counts)
            layers["lmse"] = squared_error
            layers["lrmse"] = np.sqrt(np.maximum(squared_error, 0))
        if "lmre" in local_requested:
            nonzero = valid & (np.abs(reference) > epsilon)
            relative = np.divide(np.abs(error), np.abs(reference), out=np.zeros_like(error), where=nonzero)
            layers["lmre"] = divide(focal(relative), focal(nonzero.astype(float)))
        if {"local_corr", "coefficient_origin", "local_r2_origin"} & local_requested:
            reference_valid = np.where(valid, reference, 0)
            comparison_valid = np.where(valid, comparison, 0)
            sum_y = focal(reference_valid)
            sum_x = focal(comparison_valid)
            sum_xy = focal(reference_valid * comparison_valid)
            sum_xx = focal(comparison_valid ** 2)
            sum_yy = focal(reference_valid ** 2)
            if "local_corr" in local_requested:
                covariance = sum_xy - divide(sum_x * sum_y, counts)
                variance_x = np.maximum(sum_xx - divide(sum_x ** 2, counts), 0)
                variance_y = np.maximum(sum_yy - divide(sum_y ** 2, counts), 0)
                layers["local_corr"] = np.clip(divide(covariance, np.sqrt(variance_x * variance_y)), -1, 1)
            layers["coefficient_origin"] = divide(sum_xy, sum_xx)
            layers["local_r2_origin"] = np.clip(divide(sum_xy ** 2, sum_xx * sum_yy), 0, 1)
        statistics[key] = {}
        for metric in sorted(local_requested):
            averaged = layers[metric]
            finite = averaged[np.isfinite(averaged)]
            statistics[key][metric] = {"count": int(len(finite))}
            if finite.size:
                statistics[key][metric].update({"min": float(finite.min()), "max": float(finite.max()),
                    "mean": float(finite.mean()), "sd": float(finite.std()),
                    **dict(zip(("q1", "median", "q3"), map(float, np.quantile(finite, [0.25, 0.5, 0.75]))))})
            if config.get("write_local_rasters", True):
                target = directory / f"pair_{number}_{metric}.tif"
                profile.update(driver="GTiff", dtype="float32", count=1, nodata=-9999.0)
                with rasterio.open(target, "w", **profile) as target_ds:
                    target_ds.write(np.where(np.isfinite(averaged), averaged, -9999).astype("float32"), 1)
                artifacts[f"{key}__{metric}"] = str(target)
    summary = directory / "global_metrics.json"
    summary.write_text(json.dumps(pairwise, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    artifacts["global_metrics"] = str(summary)
    return {"status": "success", "engine": "栅格信息交叉验证 / Python", "metrics": next(iter(pairwise.values())),
            "pairwise_metrics": pairwise, "raster_names": names, "raster_display_names": names,
            "local_statistics": statistics, "output_dir": str(directory), "artifacts": artifacts,
            "message": f"已完成 {len(pairwise)} 组栅格配对；局部窗口不是 GWR 带宽。MRE/LMRE 为相对参考栅格的绝对误差。"}
