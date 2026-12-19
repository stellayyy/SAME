# SAME.Client

SAME（Spatial Assessment of Multi-source Equivalence）桌面客户端源码。Windows 客户端使用 WinForms 与 WebView2，项目、界面和算法代码分别位于 `host`、`wwwroot` 和 `core`。

## 最新发布与精简仓库（2026-12-18）

已同步属性/栅格带宽区间 GIF、可视化页面与最新预处理排版。当前软件构建及本次实际验证见 [发布说明](docs/releases/20261218/README.md)，保留材料见 [文档索引](docs/README.md)，移出文件与回退方式见 [归档说明](docs/repository-audit/archive-20261218.md)。

最新工作树已移出重复完整试验工程、旧 EXE、大型下载副本和非软件学术报告；真实验证结论、来源许可、失败根因和小样例保留。旧历史没有重写。只需最新版时可下载 ZIP，或使用 `git clone --depth 1 https://github.com/stellayyy/SAME.git`；已有完整克隆的 `.git` 占用不会随普通删除提交自动缩小。

## 运行客户端

解压或克隆仓库后，在 Windows 上双击 `SAME.Client.exe`。需要安装 Microsoft Edge WebView2 Runtime。导入数据、运行算法和预处理需要先运行 `setup_client.bat` 安装 Python 依赖。属性 GWR 和部分栅格算法还需要相应的 R 包，详见 `使用说明.txt`。

## 开发与构建

- `host/Program.cs`：Windows 桌面宿主、原生文件/文件夹选择器、项目管理和 WebView2 通信。
- `wwwroot/`：工作台界面。
- `core/`：项目存储、数据读写与分析算法。
- `client_bridge.py`：桌面端与 Python 算法服务之间的 JSON 桥接。
- `docs/algorithm-reference/`：算法开发原型和栅格调试样例，不由客户端运行时直接调用。正式接入的算法位于 `core/algorithms/`。

安装 .NET 9 SDK 后运行 `build-client.ps1` 重新构建根目录中的 `SAME.Client.exe`。构建脚本可使用 `.venv` 中的 Python，也可使用系统 Python。算法依赖由 `setup_client.bat` 单独安装。

项目创建和打开项目清单不依赖 Python 算法环境。导入数据、预处理和运行算法时需要配置相应依赖。

本地联调可使用 Python 3.11 运行 `setup_client.bat`。属性 GWR 和 R 栅格算法使用客户端「设置 → 算法运行环境」所选的 Rscript，请用同一个 Rscript 运行 `requirements.R` 安装依赖。

属性 Agent 使用本地 `.env` 中的 DeepSeek 配置。DataV 行政边界无需令牌。Agent 从数据、对话和自身默认值生成待确认的指标、图件及单次 GWR 带宽，手动工作台的指标和带宽 GIF 设置继续在任务面板管理。

## 项目数据

每个 SAME 项目有独立文件夹和 `project.same.json` 清单。客户端会在项目下创建原始数据、属性数据、栅格数据、几何数据、派生数据、任务、结果和报告目录。打开项目时，直接选择包含该清单的项目根文件夹。

## 多格式导入与预处理

本平台的业务分类：几何数据仅为 Shapefile（`.shp`，需保留配套文件）；属性数据包括 `.csv`、`.xlsx`、`.xls`、`.xlsm` 以及 `.gpkg`、`.geojson`、`.json`、`.kml`、`.kmz`、`.gml`。后六类在文件格式上仍是矢量，但在本平台按属性数据预处理和交叉验证，不改变其实际几何信息。

属性数据支持缺失值筛选、唯一键匹配；Excel 另有表格结构整理，带几何信息的属性数据另可做几何修复和坐标转换，并保留地图预览与 GWR 所需空间信息。普通属性表输出 UTF-8 BOM CSV，空间属性数据输出 GPKG。SHP 的筛选、修复、坐标转换仍输出 SHP；唯一键匹配输出属性 GPKG，避免新增长字段名被 SHP 截断。几何交叉验证仅接收 SHP；其他矢量格式请在属性任务中选择真实数值字段，按唯一空间单元键匹配，不要将类别代码当作连续观测值。

旧项目打开时按扩展名重新分类，不移动原文件、不改变数据 ID、不转换历史任务或结果。旧的非 SHP 几何任务不能直接重跑，需新建属性任务并重新选择指标及数值字段。属性任务兼容读取 SHP 的数值属性，保留已有能力。

复杂 Excel 可使用“表格结构整理”指定工作表、表头行、数据范围和列。XLSM 以只读方式提取数据，不执行宏或重算公式。KML 数值文本和三维几何已加入 GWR 读取处理；二维建模副本不使用高程，Z 型 SHP 输出保留高程，导出失败会报告错误。

## 真实图层拉帘对比（2026-12-12）

在“可视化 → 拉帘对比”点击“导入真实数据”，或选择项目内已有的两份栅格/空间矢量数据。GPKG、GeoJSON、KML/KMZ、GML 虽归类为属性数据，只要带有几何信息也可选择；普通 CSV/Excel 不作为地图图层。

属性或栅格任务勾选局部指标后，任务页“指标与图件”下方会显示带宽区间参数。属性带宽使用米，栅格带宽使用不小于 3 的奇数像元窗口；点击“生成带宽变化 GIF”，可在“可视化 → 带宽变化”查看统一色标的逐档动画。该功能不适用于几何任务。

双图层经过统一 CRS、联合范围和同尺寸网格渲染后，再按左右互补区域裁剪，不使用示例多边形或独立拉伸的截图。默认共同 CRS 为 EPSG:4326；栅格第 1 波段共用 2%–98% 拉伸并保留 NoData 透明区；矢量使用统一描边，最多显示 5000 个要素。缺少 CRS 会明确报错，不静默猜测；图层加载失败可“重新加载”，切换选择不会被旧请求覆盖。

已用本机武汉 CNVIIRS/EOG 夜光 GeoTIFF 和 Atlanta GeoJSON/KML 实测。详见 `docs/swipe-verification/README.md`。该功能是视觉对照，不代替定量验证；不承诺 12GB 文件性能、RGB 合成、任意属性设色或跨日期变更线的正确显示。

## 地图定位、英文显示与透明背景（2026-12-15）

普通地图视图与拉帘视图均按共同 EPSG:4326、联合范围和同尺寸 PNG 网格显示空间图层，避免不同国家的数据按各自范围居中后错误叠加。只渲染勾选图层；缺少 CRS 明确报错，失败可刷新重试，迟到请求不能覆盖新选择。

两种视图的画布背景均为透明，移除装饰道路与网格，透出当前软件主题背景；保留真实图层填色、边界、透明 NoData 区和工具栏，不改变原始文件。英文界面修复词组碎片替换、动态文字回退和指标标签，数据名与字段标识符保留原样。

2026-12-14 的地图、语言与既有功能回归共 51 项通过；2026-12-15 使用真实 GeoJSON/KML、三种主题追加 11 项透明背景检查通过。页面验收使用 Chrome 和实际 Python 预览接口，不是原生 WebView2 窗口自动化。发布时将已验证的 `SAME.Client.updated.exe` 作为仓库根目录的 `SAME.Client.exe`，与源码和 `wwwroot` 一同使用。

- [地图定位与英文修复报告](docs/map-language-verification/README.md)
- [透明背景验证与恢复说明](docs/map-language-verification/transparent-background-20261215.md)

## 真实数据全流程验证（2026-12-08）

10 种格式各两份公开真实文件，20 个案例全部通过，共完成 36 次分析任务；最终证据审计 317 项通过，预处理回归 89 项通过。结论仅适用于报告记录的数据、参数与环境；本轮未验证 12GB 大文件和局部 GeoTIFF 输出。软件中的交叉验证在本次试验中指数据一致性比较与局部回归，未执行预测模型的留出或 K 折验证。

- [完整试验报告](docs/real-data-verification/report.md)
- [HTML 报告（下载后用浏览器打开）](docs/real-data-verification/report.html)
- [逐项结果](docs/real-data-verification/experiment-results.csv)
- [数据来源、校验值及许可说明](docs/real-data-verification/sources.csv)
- [预处理回归验证](docs/preprocessing-verification/README.md)

复验脚本位于 `tools/verify_real_workflow.py`、`tools/verify_real_supplement.py` 和 `tools/verify_gwr_text_fields.py`。运行参数及依赖见完整报告。历史证据中的项目清单含验证机器的绝对路径，移动或克隆后请重新导入或在新的输出目录重跑。`tools/apply_real_data_fixes.py` 等一次性修复/诊断脚本用于保留过程证据，不应作为日常启动或复验命令运行。

## 仓库内容与本地文件

仓库包含客户端源码、最新 `SAME.Client.exe`、构建和安装脚本，以及验证报告、样例和诊断证据。Python 虚拟环境、运行缓存、构建中间文件与本地用户项目 `12.7/` 通过 `.gitignore` 排除；这些文件继续保留在本机。依赖按安装脚本重建，自己的项目数据另行保存。公开示例数据的来源许可说明随试验资料保留，不代表对这些数据重新授权。
