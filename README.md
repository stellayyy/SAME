# SAME.Client

SAME（Spatial Assessment of Multi-source Equivalence）桌面客户端源码。Windows 客户端使用 WinForms 与 WebView2，项目、界面和算法代码分别位于 `host`、`wwwroot` 和 `core`。

## 运行客户端

解压或克隆仓库后，在 Windows 上双击 `SAME.Client.exe`。需要安装 Microsoft Edge WebView2 Runtime。项目和 CSV/TIFF/SHP 的导入、项目内数据管理可使用系统 Python 的标准库完成。运行空间算法和预处理前运行 `setup_client.bat` 安装 Python 依赖。属性 GWR 和部分栅格算法还需要相应的 R 包，详见 `使用说明.txt`。

## 开发与构建

- `host/Program.cs`：Windows 桌面宿主、原生文件/文件夹选择器、项目管理和 WebView2 通信。
- `wwwroot/`：工作台界面。
- `core/`：项目存储、数据读写与分析算法。
- `client_bridge.py`：桌面端与 Python 算法服务之间的 JSON 桥接。
- `docs/algorithm-reference/`：算法开发原型和栅格调试样例，不由客户端运行时直接调用。正式接入的算法位于 `core/algorithms/`。

安装 .NET 9 SDK 后运行 `build-client.ps1` 重新构建根目录中的 `SAME.Client.exe`。构建脚本可使用 `.venv` 中的 Python，也可使用系统 Python。算法依赖由 `setup_client.bat` 单独安装。

项目创建和打开项目清单不依赖 Python 算法环境。栅格图像预览使用 Windows TIFF 解码，并在项目 `results/previews/` 中缓存 PNG。安装 `rasterio` 后，导入过程也会生成带波段元数据的栅格预览。

若构建时 `SAME.Client.exe` 正在运行，更新程序会将新版本输出为 `SAME.Client.next.exe`。关闭客户端后再次构建即可更新常规文件名。

## 项目数据

每个 SAME 项目有独立文件夹和 `project.same.json` 清单。客户端会在项目下创建原始数据、属性数据、栅格数据、几何数据、派生数据、任务、结果和报告目录。
