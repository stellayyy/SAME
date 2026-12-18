# 小体积复现材料

- 全格式输入：`../classification-verification/run-20261212-104721/fixtures/`，覆盖 SHP、GPKG、GeoJSON/JSON、KML、KMZ、GML、CSV、Excel，含缺失值、坏键、无效/空几何等控制输入。
- `preprocessed/`：从正式历史批次提取的缺失值筛选 CSV/GPKG 代表性输出；原归档路径及 SHA256 见 `../repository-audit/cleanup-20261218.json`。
- 小体积真实数据：`../real-data-verification/original/`，来源与许可见同级 `sources.csv`、`source-licenses/`。这些不是完整发布工程，需新建项目重新导入。
- 真实 Atlanta GeoJSON/KML 配对 GWR 和全格式算法验证可用 `tools/verify_data_classification.py` 重新生成输入/工程；仅可选 XLS fixture 写入需要 xlwt。
- 带宽 GIF：`tools/verify_bandwidth_release.py --output .runtime/bandwidth-check`，在已安装 Python/R 算法环境运行，输出目录必须尚不存在。真实属性样例与合成小栅格分别验证三档 GIF；几何数据不提供带宽动画。

历史 JSON 的绝对路径保留原证据含义，不能直接用于其他电脑。完整历史产物审计依赖归档恢复，见 `../repository-audit/archive-20261218.md`。原型算法位于 `../algorithm-reference/`，正式运行调用 `core/algorithms/`。
