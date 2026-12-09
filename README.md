# SAME.Client

SAME（Spatial Assessment of Multi-source Equivalence）桌面客户端源码。Windows 客户端使用 WinForms 与 WebView2，项目、界面和算法代码分别位于 `host`、`wwwroot` 和 `core`。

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

## 项目数据

每个 SAME 项目有独立文件夹和 `project.same.json` 清单。客户端会在项目下创建原始数据、属性数据、栅格数据、几何数据、派生数据、任务、结果和报告目录。打开项目时，直接选择包含该清单的项目根文件夹。

## 多格式导入与预处理

矢量支持 `.shp`、`.gpkg`、`.geojson`、`.kml`、`.kmz` 和 `.gml`；属性表支持 `.csv`、`.xlsx`、`.xls` 和 `.xlsm`。Shapefile 需要保留配套文件。矢量预处理可执行缺失值筛选、几何修复、坐标转换和唯一键匹配，并输出 GPKG 与预览；表格预处理输出 UTF-8 BOM CSV。

复杂 Excel 可使用“表格结构整理”指定工作表、表头行、数据范围和列。XLSM 以只读方式提取数据，不执行宏或重算公式。KML 数值文本和三维几何已加入 GWR 读取处理；二维建模副本不使用高程，Z 型 SHP 输出保留高程，导出失败会报告错误。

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
