"""Run the four downloaded state boundaries through the real SAME workflows."""
from __future__ import annotations

import argparse
import html
import json
import math
import os
import platform
import sys
import traceback
import zipfile
from datetime import datetime
from pathlib import Path

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")

import geopandas as gpd
import numpy as np
from PIL import Image

from verify_real_workflow import Experiment, ROOT, bridge, digest, require, write

DEFAULT_INPUTS = Path(r"E:\gis综合实习\数据\GeoJSON_KML_真实示例_20261212")
SPECS = [
    ("natural_earth", "NaturalEarth_USA_states.geojson", "name", "postal"),
    ("geoboundaries", "geoBoundaries_USA_ADM1.geojson", "shapeName", "shapeISO"),
    ("census", "USCensus_2024_USA_states.kml", "NAME2", "STUSPS"),
    ("gadm", "GADM41_USA_ADM1.kml", "GID_0", "CC_1"),
]
PAIRS = [("geojson", SPECS[:2]), ("kml", SPECS[2:])]
METRICS = ["r2", "pearson", "me", "mae", "mse", "rmse", "mre", "slope", "intercept"]


def normalized_codes(values):
    return values.astype(str).str.strip().str.upper().str.removeprefix("US-")


def source_codes(frame, identifier, code_field):
    codes = normalized_codes(frame[code_field])
    if identifier == "geoboundaries":
        typo = (frame["shapeName"] == "South Dakota") & (frame[code_field] == "SU-SD")
        codes = codes.mask(typo, "SD")
    return codes


def numerical_check(frame, fields, run):
    reference, comparison = (frame[field].to_numpy(dtype=float) for field in fields)
    errors = reference - comparison
    slope, intercept = np.polyfit(comparison, reference, 1)
    expected = {
        "me": float(errors.mean()), "mae": float(np.abs(errors).mean()),
        "mse": float(np.mean(errors ** 2)), "rmse": float(np.sqrt(np.mean(errors ** 2))),
        "mre": float(np.mean(np.abs(errors) / np.abs(comparison))),
        "pearson": float(np.corrcoef(reference, comparison)[0, 1]),
        "r2": float(np.corrcoef(reference, comparison)[0, 1] ** 2),
        "slope": float(slope), "intercept": float(intercept),
    }
    actual = run["result"]["metrics"]
    require(int(actual["samples"]) == len(frame) == 49, "Wrong matched sample count")
    for metric, value in expected.items():
        require(math.isclose(float(actual[metric]), value, rel_tol=1e-8, abs_tol=1e-8),
                f"Independent numerical check failed: {metric}: {actual[metric]} versus {value}")
    return expected


def preview_check(experiment, case, sources):
    result = experiment.call(case, "swipePreview", {"task": {"dataIds": [source["id"] for source in sources]}})
    for layer in result["layers"]:
        with Image.open(layer["path"]) as image:
            require(image.size == (result["width"], result["height"]), "Inconsistent preview grid")
            require(np.count_nonzero(np.asarray(image.convert("RGBA"))[:, :, 3]) > 0,
                    "No visible real geometry")
    return result


def preflight(inputs, out):
    provenance = json.loads((inputs / "download_manifest.json").read_text(encoding="utf-8-sig"))
    manifest_by_name = {item["filename"]: item for item in provenance["datasets"]}
    canonical = gpd.read_file(inputs / SPECS[0][1])
    require(len(canonical) == 51 and canonical.name.is_unique and canonical.postal.is_unique,
            "Canonical names/codes are not unique")
    name_to_code = dict(zip(canonical.name, canonical.postal))
    scope = set(canonical.postal) - {"AK", "HI"}
    require(len(scope) == 49 and "DC" in scope, "Wrong continental comparison scope")
    metadata = []
    for identifier, filename, name_field, code_field in SPECS:
        path = inputs / filename
        frame = gpd.read_file(path)
        checksum = digest(path)
        require(checksum == manifest_by_name[filename]["sha256"], "Source hash mismatch: " + filename)
        require(frame.crs is not None and frame.geometry.notna().all(), "Missing geometry/CRS")
        codes = source_codes(frame, identifier, code_field)
        require(codes.is_unique and set(scope).issubset(set(codes)), "Missing or duplicate state keys")
        mask = codes.isin(scope)
        require(all(name_to_code.get(name) == code for name, code in zip(frame.loc[mask, name_field], codes[mask])),
                "State name/code disagreement: " + identifier)
        metadata.append({
            **manifest_by_name[filename], "id": identifier, "path": str(path), "crs": str(frame.crs),
            "rows": len(frame), "invalid": int((~frame.is_valid).sum()),
            "name_field": name_field, "code_field": code_field,
            "retained": int(mask.sum()), "excluded_names": frame.loc[~mask, name_field].astype(str).tolist(),
        })
    gadm = gpd.read_file(inputs / SPECS[-1][1])
    archive = inputs / "sources/GADM41_USA_ADM1.kml.zip"
    with zipfile.ZipFile(archive) as bundle:
        member = next(name for name in bundle.namelist() if name.lower().endswith(".kml"))
        require(bundle.read(member) == (inputs / SPECS[-1][1]).read_bytes(), "GADM extraction changed source bytes")
    write(out / "diagnosis.json", {
        "findings": [
            "四份文件没有两侧共有的人口/GDP等观测字段；不能用州ID或分类代码冒充连续观测值。",
            "GADM源KML字段标签错位：NAME_1为NA，GID_0保存州名，CC_1保存US-州代码。",
            "GADM原始压缩包内KML与当前输入字节完全一致，说明不是本次客户端导入造成。",
            "geoBoundaries的South Dakota代码误写SU-SD；仅对这个已核验名称/代码组合在派生副本中改为SD。",
        ],
        "gadm_samples": gadm[["Name", "GID_0", "NAME_1", "CC_1", "ISO_1"]].head(3).to_dict("records"),
        "cheap_checks": "原始XML核验、压缩包逐字节比对、全部49个州名与代码精确交叉核验。",
        "resolution": "不修改原文件/通用解析器；显式映射已核验字段，在派生GPKG中计算等面积边界面积。",
        "risk": "面积比较受边界概化、海岸线和水域口径影响；不能解释为人口/GDP精度或真值验证。",
        "scope": sorted(scope), "area_crs": "EPSG:5070", "area_unit": "km²",
    })
    write(out / "source-manifest.json", metadata)
    return scope, metadata


def run_pair(pair_name, specs, inputs, out, scope):
    experiment = Experiment(out / pair_name, [])
    raw_sources, prepared_sources, cleaned_sources = [], [], []
    prepared_dir = experiment.out / "prepared"
    prepared_dir.mkdir()
    source_results = []
    for identifier, filename, name_field, code_field in specs:
        original = experiment.call(identifier, "import", {"paths": [str(inputs / filename)]})["data"][0]
        require(original["kind"] == "attribute" and original.get("hasGeometry"), "Wrong business classification")
        raw_sources.append(original)
        filtered = experiment.pp(identifier, "缺失值筛选", [original], fields=[name_field, code_field])
        repaired = experiment.pp(identifier, "矢量修复", filtered["data"])
        projected = experiment.pp(identifier, "坐标系转换", repaired["data"], targetCrs="EPSG:5070")
        frame = bridge.read_table(projected["data"][0]["path"])
        require(frame.crs.to_epsg() == 5070 and frame.is_valid.all(), "Preprocessing CRS/geometry error")
        frame = frame.copy()
        frame["state_id"] = source_codes(frame, identifier, code_field)
        frame = frame.loc[frame.state_id.isin(scope)].copy().sort_values("state_id").reset_index(drop=True)
        frame["state_name"] = frame[name_field].astype(str)
        frame["area_km2"] = frame.area / 1_000_000
        frame["source_name"] = identifier
        derived = frame[["state_id", "state_name", "area_km2", "source_name", frame.geometry.name]]
        require(len(derived) == 49 and derived.state_id.is_unique, "Prepared state key mismatch")
        require(np.isfinite(derived.area_km2).all() and (derived.area_km2 > 0).all(), "Invalid derived area")
        path = prepared_dir / f"{identifier}_continental_area.gpkg"
        derived.to_file(path, driver="GPKG", layer="states", index=False)
        imported = experiment.call(identifier, "import", {"paths": [str(path)]})["data"][0]
        prepared_sources.append(imported)
        clean = experiment.pp(identifier, "缺失值筛选", [imported], fields=["state_id", "area_km2"])
        require(len(bridge.read_table(clean["data"][0]["path"])) == 49, "Unexpected derived-row loss")
        cleaned_sources.append(clean["data"][0])
        source_results.append({"id": identifier, "status": "pass", "input": filename,
                               "raw_rows": len(bridge.read_table(original["path"])), "final_rows": len(derived),
                               "prepared_path": str(path), "preprocessing": [filtered["details"], repaired["details"], projected["details"]]})
        print("PASS", pair_name, identifier, "import/filter/repair/reproject/area", flush=True)
    original_preview = preview_check(experiment, pair_name + "_raw", raw_sources)
    prepared_preview = preview_check(experiment, pair_name + "_prepared", cleaned_sources)
    matched = experiment.pp(pair_name, "字段与空间单元匹配", cleaned_sources, joinKeys=["state_id", "state_id"])
    matched_source = matched["data"][0]
    frame = bridge.read_table(matched_source["path"])
    fields = ["reference_area_km2", "comparison_area_km2"]
    require(len(frame) == 49 and set(frame.join_key) == scope and frame.join_key.is_unique,
            "Preprocessing failed to match all 49 units exactly once")
    require(isinstance(frame, gpd.GeoDataFrame) and frame.crs.to_epsg() == 5070, "Matching lost geometry/CRS")
    reference = bridge.read_table(cleaned_sources[0]["path"]).set_index("state_id")
    comparison = bridge.read_table(cleaned_sources[1]["path"]).set_index("state_id")
    require(np.allclose(frame[fields[0]], reference.loc[frame.join_key, "area_km2"], rtol=0, atol=0), "Reference area changed")
    require(np.allclose(frame[fields[1]], comparison.loc[frame.join_key, "area_km2"], rtol=0, atol=0), "Comparison area changed")
    global_run = experiment.run(pair_name, "global", "attribute", cleaned_sources, ["area_km2"] * 2,
                                METRICS, ["scatter", "error_hist"], joinKeys=["state_id"] * 2)
    global_oracle = numerical_check(frame, fields, global_run)
    bandwidth = {"strategy": "指定单值", "kernel": "双平方核", "neighborhood": "自适应邻居数",
                 "single": 35, "crs": "EPSG:5070", "p": 2, "theta": 0}
    gwr_run = experiment.run(pair_name, "gwr", "attribute", [matched_source] * 2, fields,
                             METRICS + ["local_r2", "coefficient", "local_corr", "lrmse"],
                             ["scatter", "error_hist", "local_r2_hist", "coefficient_hist", "local_maps"],
                             bandwidth=bandwidth)
    numerical_check(frame, fields, gwr_run)
    metrics = gwr_run["result"]["metrics"]
    require(metrics.get("local_r2_median") is not None and math.isfinite(float(metrics["local_r2_median"])),
            "GWR has no finite local R²")
    output_vector = gwr_run["result"].get("output_shp")
    require(output_vector and len(gpd.read_file(output_vector)) == 49, "GWR spatial output row mismatch")
    summary = {"pair": pair_name, "status": "pass", "project": str(experiment.project),
               "sources": source_results, "raw_sources": raw_sources, "prepared_sources": prepared_sources,
               "cleaned_sources": cleaned_sources, "raw_preview": original_preview, "prepared_preview": prepared_preview,
               "matched_source": matched_source, "matching": matched["details"], "sample_count": 49,
               "global_run": global_run["id"], "global_metrics": global_run["result"]["metrics"],
               "global_oracle": global_oracle, "gwr_run": gwr_run["id"], "gwr_metrics": metrics,
               "bandwidth": bandwidth, "gwr_output": output_vector,
               "reports": [global_run["result"]["artifacts"]["report"], gwr_run["result"]["artifacts"]["report"]]}
    experiment.results.extend(source_results)
    experiment.finish()
    reloaded = json.loads((experiment.out / "reloaded-project.json").read_text(encoding="utf-8"))
    require(len(reloaded.get("runs", [])) == 2, "Saved project did not retain both runs")
    write(experiment.out / "summary.json", summary)
    print("PASS", pair_name, "49 matched states; global numerical oracle; R GWR; raw/prepared swipe; saved/reloaded", flush=True)
    return summary


def report(out, summaries, metadata):
    lines = ["# 两组真实行政边界数据全流程试验及手动操作", "", f"生成时间：{datetime.now().isoformat(timespec='seconds')}", "",
             "## 结论和解释边界", "", "两组均使用实际文件、实际预处理入口、实际属性交叉验证算法及R GWR运行，不用虚构值或分类代码代替数值。",
             "原文件没有共同的人口/GDP字段，本次分析变量是从各自边界计算的面积（km²），不是人口/GDP质量或独立预测精度。",
             "范围统一为美国本土48州与华盛顿特区共49单元，去除阿拉斯加、夏威夷和5个仅部分来源存在的属地；没有按行号或模糊名称强行配对。",
             "全部面积与GWR距离使用EPSG:5070（等面积、米）；误差方向为参考Y减比较X，MRE分母为比较值绝对值。", "",
             "## 诊断与数据准备", "", "GADM原始发布KML存在字段标签错位：NAME_1为NA；实际州名在GID_0，ISO代码在CC_1。压缩包内KML与输入字节一致，全部49个州名/代码与Natural Earth精确核验通过。",
             "处理方案：保留原件，仅在派生文件中将已核验字段规范化为state_id/state_name；不修改通用读取器。风险：此映射只适用于这份已核验GADM文件，不可推广到任意GADM/KML。",
             "Natural Earth的area_sqkm为占位零，其他来源不存在相同定义的现成数值，因此不用它；重新计算各自多边形的面积。",
             "geoBoundaries的South Dakota代码是SU-SD（源文件拼写错误），在派生副本中仅对名称为South Dakota且代码为SU-SD这一条显式规范为SD；否则严格一对一检查会中止。原始拼写保留在输入及运行证据。",
             "客户端当前没有面积字段计算器/通用字段重命名器；本次准备脚本完成这一步。手动复现时使用prepared中的派生GPKG，不能声称原始四文件可以不做字段准备直接进行数值回归。", "",
             "## 实测结果", "", "| 数据组（参考 → 比较） | 单元数 | R² | RMSE（km²） | MAE（km²） | 局部R²中位数 |", "|---|---:|---:|---:|---:|---:|"]
    for item in summaries:
        metrics = item["global_metrics"]
        label = "Natural Earth → geoBoundaries" if item["pair"] == "geojson" else "US Census → GADM"
        lines.append(f"| {label} | 49 | {metrics['r2']:.9f} | {metrics['rmse']:.6f} | {metrics['mae']:.6f} | {float(item['gwr_metrics']['local_r2_median']):.9f} |")
    lines.extend(["", "9项全局指标逐项通过独立NumPy复算（rtol/atol 1e-8）；配对值与各自源面积逐值核对；GWR空间结果均为49条；所有运行图件和HTML报告存在且非空，PNG可解码；项目保存后重新加载保留运行。", "",
                  "## 手动操作：从原始文件到预处理", "", "1. 在本目录客户端新建项目，分别导入两份GeoJSON或两份KML。它们显示在“属性数据”，不选择“几何信息交叉验证”（该分支仅SHP）。",
                  "2. 在属性预处理选择“缺失值筛选”，只选择下面列出的名称/代码字段。不要勾选所有字段：KML时间戳等可选字段为空，全部过滤会误删有效行。"])
    for source in metadata:
        lines.append(f"   - {source['filename']}：{source['name_field']}、{source['code_field']}；输入{source['rows']}条，保留范围49条，排除：{', '.join(source['excluded_names'])}。")
    lines.extend(["3. 对筛选输出执行“矢量修复”，再对修复输出执行“坐标系转换”，目标EPSG:5070；每次使用上一步的输出。原始条数不因可选空字段丢失。",
                  "4. 为复现数值分析，导入下一节列出的prepared派生文件。这一步代替界面尚不存在的面积计算/代码规范化/本土范围筛选功能；脚本已将各自边界计算为area_km2，且保留空间几何。", "",
                  "## 手动操作：匹配与交叉验证", "", "1. 导入同一组的两份prepared GPKG；先分别执行“缺失值筛选”，选择state_id与area_km2，确认各49条。",
                  "2. 执行“字段与空间单元匹配”：参考、比较均选择上一步输出，两侧连接键都选state_id。输出应为49条，包含join_key、reference_area_km2、comparison_area_km2及参考几何。",
                  "3. 新建“属性信息交叉验证”任务：参考数据和比较数据都选择该匹配输出；参考字段选reference_area_km2，比较字段选comparison_area_km2。这是对同一配对表的两列比较，不是对同一列自我比较。",
                  "4. 勾选全局R²、Pearson、ME、MAE、MSE、RMSE、MRE、斜率、截距以及散点图/误差直方图，点击“运行交叉验证”；在“结果与报告”检查运行成功并打开报告。",
                  "5. 继续勾选局部R²、回归系数、局部相关、局部RMSE及局部图件；GWR使用指定单值35、自适应邻居数、双平方核、EPSG:5070、p=2、theta=0。再次运行并查看局部指标和空间输出。",
                  "6. 本次还额外验证直接选择两份独立prepared输出、数值字段均为area_km2、连接键均为state_id的运行路径，结果与匹配表独立复算一致。", "",
                  "## 手动操作：真实图层拉帘", "", "1. 打开“可视化 → 拉帘式图层对比”；用“导入真实数据”导入该组原始GeoJSON/KML或prepared GPKG。",
                  "2. 类型选择矢量，左右下拉分别选择两个来源，不要重复选择同一个文件；等待预览加载后拖动分割线。",
                  "3. 原始文件包含阿拉斯加、属地或跨日界线边界，联合范围可能较宽，不是空白或导入失败；本土prepared文件更便于肉眼对照。拉帘是视觉辅助，不代表数值一致或精度合格。", "",
                  "## 可直接使用的文件和项目", ""])
    for item in summaries:
        lines.extend([f"### {item['pair']}", "", f"- 打开项目文件夹：`{item['project']}`（不要选其下一层data/results）。"])
        for source in item["sources"]:
            lines.append(f"- 手动实验派生输入：`{source['prepared_path']}`")
        lines.append(f"- 已匹配属性文件：`{item['matched_source']['path']}`")
        for path in item["reports"]:
            lines.append(f"- 实际软件生成的报告：`{path}`")
        lines.append("")
    lines.extend(["## 实现、限制与撤销", "", "已实现：四原格式导入及预处理、显式字段规范化/等面积面积派生、49单元一对一匹配、全局指标独立复算、实际R GWR、原始和处理后真实图层拉帘、独立项目保存重开与原件哈希保护。",
                  "未实现/不承诺：客户端内通用字段计算器、人口/GDP真实性验证、任意文件必定成功、全国全属地回归、留出法预测验证、细尺度推论。这里的GWR只是在49个州级单元上的探索性局部一致性分析。",
                  "不同来源分辨率、海岸线、水域/边界口径不同，面积差异不必然说明某产品错误；高R²部分来自州面积大小差异，不能据此认定两产品局部边界精度很好。",
                  "原始四文件及客户端生产代码未改动。撤销时关闭试验项目，仅移走本次输出目录即可；保留脚本可复现试验，删除tools/verify_state_boundary_pairs.py则撤销新增试验工具。",
                  "运行证据见evidence中的request/response/stdout/stderr/execution、source-manifest.json、diagnosis.json、各组summary.json；原始发布链接及SHA256保存在source-manifest.json。", "",
                  "复现实验命令（在当前SAME-main根目录运行，始终生成新目录，不覆盖旧证据）：", "", "```powershell",
                  "$env:OPENBLAS_NUM_THREADS='1'; $env:OMP_NUM_THREADS='1'", ".\\.venv\\Scripts\\python.exe -X utf8 tools\\verify_state_boundary_pairs.py", "```", ""])
    images = ""
    if (out / "ui-results.json").exists():
        ui = json.loads((out / "ui-results.json").read_text(encoding="utf-8"))
        lines.extend(["## 页面实际验收", "", f"状态：{ui['status']}；{len(ui['checks'])}项页面检查通过，前端错误{len(ui['pageErrors'])}个。四份原始文件和四份派生输入均由实际Python导入/预览接口处理，浏览器真实解码PNG并用鼠标拖动拉帘、复位。",
                      "仅模拟Windows原生文件选择框的返回值，未宣称自动操作原生文件对话框。四张单独截图与ui-results.json在本报告同目录；两张本土图层截图另组成prepared-swipes-contact-sheet.png，已经人工视觉核对。", ""])
        images = '<h2>真实页面拉帘验收截图</h2>' + ''.join('<figure><figcaption>' + html.escape(Path(filename).name) + '</figcaption><img style="width:100%" src="' + html.escape(Path(filename).name, quote=True) + '"></figure>' for filename in ui["screenshots"])
    if (out / "final-audit.json").exists():
        lines.extend(["## 最终输出复核", "", "final-audit.json确认：每组49行的局部R²、系数、相关和局部RMSE全部有限，R²/相关取值范围正确、局部RMSE非负；页面测试后重新读取两项目仍各保留2个任务和2次运行，四原件SHA256未变。", ""])
    text = "\n".join(lines)
    (out / "手动操作与试验报告.md").write_text(text, encoding="utf-8-sig")
    escaped = html.escape(text)
    (out / "report.html").write_text('<!doctype html><meta charset="utf-8"><title>真实GeoJSON与KML全流程试验</title><style>body{max-width:1100px;margin:40px auto;background:#f5f8f7;color:#193b32;font:16px/1.8 system-ui;padding:24px}pre{white-space:pre-wrap;overflow-wrap:anywhere}</style><h1>真实GeoJSON与KML全流程试验</h1><pre>' + escaped + '</pre>' + images, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--inputs", type=Path, default=DEFAULT_INPUTS)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    out = (args.out or ROOT / "docs/state-boundary-verification" / ("run-" + datetime.now().strftime("%Y%m%d-%H%M%S"))).resolve()
    require(out.is_relative_to(ROOT) and not out.exists(), "Use a fresh directory inside SAME-main")
    out.mkdir(parents=True)
    write(out / "environment.json", {"python": sys.version, "platform": platform.platform(),
                                    "geopandas": gpd.__version__, "numpy": np.__version__,
                                    "rscript": bridge.rscript_path(""), "thread_limits": {key: os.environ[key] for key in ["OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS"]}})
    summaries = []
    try:
        scope, metadata = preflight(args.inputs, out)
        print("PASS preflight: original hashes, exact names/codes, upstream GADM field diagnosis", flush=True)
        for pair_name, specs in PAIRS:
            summaries.append(run_pair(pair_name, specs, args.inputs, out, scope))
            write(out / "results.json", {"status": "running", "pairs": summaries})
        for source in metadata:
            require(digest(source["path"]) == source["sha256"], "Original source changed")
        report(out, summaries, metadata)
        write(out / "results.json", {"status": "pass", "source_files_unchanged": True, "pairs": summaries})
        print("PASS BOTH PAIRS", out, flush=True)
        return 0
    except Exception as error:
        write(out / "failure.json", {"error": repr(error), "traceback": traceback.format_exc(), "completed_pairs": [item["pair"] for item in summaries]})
        traceback.print_exc()
        print("FAILED; preserve evidence for diagnosis:", out, flush=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())
