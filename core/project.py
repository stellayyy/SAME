import json
import shutil
import filecmp
from datetime import datetime, timezone
from dataclasses import asdict
from pathlib import Path
from uuid import uuid4

from .models import AnalysisResult, AnalysisRun, DataSource
from .io.readers import read_metadata


def _classify(suffix: str) -> tuple[str, str]:
    """按扩展名归类数据类型并返回对应图标。"""
    if suffix in {".csv", ".xlsx", ".xls", ".xlsm", ".gpkg", ".geojson", ".json", ".kml", ".kmz", ".gml"}:
        return "属性数据", "▤"
    if suffix in {".tif", ".tiff", ".img", ".asc"}:
        return "栅格数据", "▦"
    if suffix == ".shp":
        return "几何数据", "◫"
    return "其他数据", "•"


def _status_for(metadata: dict) -> str:
    reader = metadata.get("reader", "")
    if reader == "fallback":
        return "读取失败"
    if any(("未安装" in w) or ("需安装" in w) for w in metadata.get("warnings", [])):
        return "需依赖"
    return "已读取"


class ProjectStore:
    """项目元数据服务。数据源列表持久化到项目内的 .runtime/sources.json。"""

    MANIFEST_NAME = "project.same.json"

    def __init__(self, project_dir: Path | None = None, cleanup_on_open=True):
        is_default_workspace = project_dir is None
        self.project_dir = Path(project_dir or Path(__file__).resolve().parents[1]).resolve()
        self.manifest_path = self.project_dir / self.MANIFEST_NAME
        self.project_name = "默认工作区" if is_default_workspace else self.project_dir.name
        self.project_metadata = {}
        if self.manifest_path.is_file():
            try:
                self.project_metadata = json.loads(self.manifest_path.read_text(encoding="utf-8"))
                if not isinstance(self.project_metadata, dict) or not self.project_metadata.get("name"):
                    raise ValueError("项目清单格式无效或缺少项目名称")
                self.project_name = self.project_metadata.get("name") or self.project_name
            except (OSError, json.JSONDecodeError) as exc:
                raise ValueError(f"无法读取 SAME 项目清单：{exc}") from exc
        self.runtime_dir = self.project_dir / ".runtime"
        self.runtime_dir.mkdir(parents=True, exist_ok=True)
        self._sources_file = self.runtime_dir / "sources.json"
        self.sources = self._load_sources()
        self.tasks = self.project_metadata.get("tasks", [])
        if not isinstance(self.tasks, list):
            raise ValueError("项目任务清单应为列表")
        if cleanup_on_open:
            self.cleanup_runtime()

    @classmethod
    def create_project(cls, project_dir: Path, name: str, description=""):
        """创建 SAME 项目目录结构与清单；目标目录必须尚不存在。"""
        name = name.strip()
        if not name or name in {".", ".."} or name.endswith((".", " ")) or any(
            character in '<>:/\\|?*"' or ord(character) < 32 for character in name
        ):
            raise ValueError("请输入有效的项目名称")
        if name.split(".")[0].upper() in {"CON", "PRN", "AUX", "NUL", *[f"COM{number}" for number in range(1, 10)], *[f"LPT{number}" for number in range(1, 10)]}:
            raise ValueError("项目名称不能使用系统保留名称")
        project_dir = Path(project_dir).resolve()
        project_dir.mkdir(parents=True, exist_ok=False)
        for relative in (
            "data/original",
            "data/attributes",
            "data/rasters",
            "data/geometry",
            "data/derived",
            "data/metadata",
            "tasks",
            "results",
            "reports",
        ):
            (project_dir / relative).mkdir(parents=True, exist_ok=True)
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        manifest = {
            "schema_version": 1,
            "project_id": str(uuid4()),
            "name": name,
            "description": description.strip(),
            "created_at": now,
            "updated_at": now,
            "sources": [],
            "tasks": [],
        }
        (project_dir / cls.MANIFEST_NAME).write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return cls(project_dir, cleanup_on_open=False)

    def _load_sources(self) -> list[DataSource]:
        if self._sources_file.exists():
            try:
                data = json.loads(self._sources_file.read_text(encoding="utf-8"))
                # 过滤掉旧的演示数据条目（reader 为空的占位项），只保留真实读取过的数据源
                sources = []
                for item in data:
                    if not item.get("reader"):
                        continue
                    payload = dict(item)
                    source_path = Path(payload["path"])
                    if not source_path.is_absolute():
                        payload["path"] = str(self.project_dir / source_path)
                    payload["data_type"], payload["icon"] = _classify(source_path.suffix.lower())
                    sources.append(DataSource(**payload))
                return sources
            except (OSError, json.JSONDecodeError, TypeError, KeyError):
                pass
        archived_sources = self.project_metadata.get("sources", [])
        if archived_sources:
            sources = []
            for item in archived_sources:
                try:
                    payload = dict(item)
                    source_path = Path(payload["path"])
                    if not source_path.is_absolute():
                        payload["path"] = str(self.project_dir / source_path)
                    payload["data_type"], payload["icon"] = _classify(source_path.suffix.lower())
                    sources.append(DataSource(**payload))
                except (TypeError, KeyError, ValueError):
                    continue
            return sources
        return []

    def _persist(self) -> None:
        try:
            payload = [asdict(source) for source in self.sources]
            stored_payload = []
            for item in payload:
                value = dict(item)
                try:
                    value["path"] = str(Path(value["path"]).relative_to(self.project_dir))
                except ValueError:
                    pass
                stored_payload.append(value)
            self._sources_file.write_text(json.dumps(stored_payload, ensure_ascii=False, indent=2), encoding="utf-8")
            if self.manifest_path.is_file():
                manifest = dict(self.project_metadata)
                manifest["sources"] = payload
                for item in manifest["sources"]:
                    try:
                        item["path"] = str(Path(item["path"]).relative_to(self.project_dir))
                    except ValueError:
                        pass
                manifest["tasks"] = self.tasks
                manifest["updated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
                self.manifest_path.write_text(
                    json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
                )
                self.project_metadata = manifest
        except OSError:
            pass

    def save_tasks(self, tasks):
        self.tasks = list(tasks)
        self._persist()

    def load_runs(self):
        target = self.project_dir / "tasks" / "runs.json"
        if not target.is_file():
            return []
        try:
            payload = json.loads(target.read_text(encoding="utf-8"))
            runs = []
            for entry in payload:
                values = dict(entry)
                values["result"] = AnalysisResult(**values.get("result", {}))
                runs.append(AnalysisRun(**values))
            return runs
        except (OSError, ValueError, TypeError):
            return []

    def save_runs(self, runs):
        if not self.manifest_path.is_file():
            return
        target = self.project_dir / "tasks" / "runs.json"
        target.parent.mkdir(exist_ok=True)
        temporary = target.with_suffix(".tmp")
        temporary.write_text(
            json.dumps([asdict(run) for run in runs], ensure_ascii=False, indent=2), encoding="utf-8"
        )
        temporary.replace(target)

    def add_source(self, path: str) -> DataSource:
        file_path = Path(path)
        # 已登记过同一路径则直接返回，避免重复登记（例如对齐结果被多次登记）。
        existing = next((s for s in self.sources if s.path == str(file_path)), None)
        if existing is not None:
            return existing
        data_type, icon = _classify(file_path.suffix.lower())
        metadata = read_metadata(str(file_path))
        source = DataSource(
            name=file_path.stem,
            data_type=data_type,
            path=str(file_path),
            extent=metadata.get("extent", "待读取"),
            crs=metadata.get("crs", "待识别"),
            status=_status_for(metadata),
            records=metadata.get("records", "-"),
            icon=icon,
            fields=metadata.get("fields", []),
            geometry_type=metadata.get("geometry_type", ""),
            warnings=metadata.get("warnings", []),
            reader=metadata.get("reader", ""),
            geometry_checks=metadata.get("geometry_checks", {}),
        )
        self.sources.append(source)
        self._persist()
        return source

    def import_source(self, path: str) -> DataSource:
        """Copy supported inputs into the matching project folder, including shapefile sidecars."""
        source_path = Path(path).resolve()
        categories = {
            ".csv": "attributes", ".xlsx": "attributes", ".xls": "attributes", ".xlsm": "attributes",
            ".tif": "rasters", ".tiff": "rasters", ".img": "rasters", ".asc": "rasters",
            ".shp": "geometry", ".gpkg": "attributes", ".geojson": "attributes", ".json": "attributes",
            ".kml": "attributes", ".kmz": "attributes", ".gml": "attributes",
        }
        category = categories.get(source_path.suffix.lower())
        if category is None:
            raise ValueError(f"暂不支持导入此格式：{source_path.suffix or '无扩展名'}")
        if not source_path.is_file():
            raise FileNotFoundError(f"数据文件不存在：{source_path}")
        target_dir = self.project_dir / "data" / category
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / source_path.name
        suffix_number = 2
        sidecar_extensions = {".shp", ".shx", ".dbf", ".prj", ".cpg", ".qix", ".sbn", ".sbx", ".shp.xml"}
        sidecars = [
            path for path in source_path.parent.glob(f"{source_path.stem}.*")
            if path.is_file() and path.name[len(source_path.stem):].lower() in sidecar_extensions
        ] if source_path.suffix.lower() == ".shp" else (
            [source_path, *[
                related for extension in (".xsd", ".gfs")
                if (related := source_path.with_suffix(extension)).is_file()
            ]]
            if source_path.suffix.lower() == ".gml" else [source_path]
        )

        def same_dataset(candidate):
            return all(
                (related := candidate.parent / (candidate.stem + path.name[len(source_path.stem):])).is_file()
                and filecmp.cmp(path, related, shallow=False)
                for path in sidecars
            )

        while target.exists() and not same_dataset(target):
            target = target_dir / f"{source_path.stem}_{suffix_number}{source_path.suffix}"
            suffix_number += 1
        if not target.exists():
            if source_path.suffix.lower() in {".shp", ".gml"}:
                for sidecar in sidecars:
                    related = target.parent / (target.stem + sidecar.name[len(source_path.stem):])
                    if not related.exists():
                        shutil.copy2(sidecar, related)
            else:
                shutil.copy2(source_path, target)
        return self.add_source(str(target))

    def remove_source(self, path: str) -> bool:
        """按路径删除一个数据源，返回是否删除成功。"""
        before = len(self.sources)
        self.sources = [s for s in self.sources if s.path != path]
        if len(self.sources) != before:
            self._persist()
            return True
        return False

    def save_config(self, payload: dict) -> Path:
        target = self.runtime_dir / "last_project.json"
        target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return target

    def cleanup_runtime(self) -> None:
        """清理运行时临时产物，避免软件体积随使用持续膨胀。

        删除 .runtime 下的一次性临时文件/目录，但保留：
        - sources.json、last_project.json（持久配置）
        - raster_preprocess/（栅格对齐结果，供空间分析复用，避免每次重新预处理）

        并移除 path 指向这些临时产物的数据源登记。
        """
        import shutil

        runtime = self.runtime_dir
        if not runtime.exists():
            return
        # 1) 移除指向 .runtime 一次性临时产物的数据源登记（保留 raster_preprocess 对齐结果）
        try:
            root = runtime.resolve()
        except OSError:
            root = runtime.absolute()
        keep_dir = root / "raster_preprocess"
        before = len(self.sources)
        self.sources = [
            s for s in self.sources
            if not (_is_under(Path(s.path), root) and not _is_under(Path(s.path), keep_dir))
        ]
        if len(self.sources) != before:
            self._persist()
        # 2) 删除临时文件，保留持久配置与栅格对齐结果
        keep = {"sources.json", "last_project.json", "raster_preprocess"}
        for child in runtime.iterdir():
            if child.name in keep:
                continue
            try:
                if child.is_dir():
                    shutil.rmtree(child, ignore_errors=True)
                else:
                    child.unlink()
            except OSError:
                continue


def _is_under(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root)
        return True
    except (OSError, ValueError):
        return False
