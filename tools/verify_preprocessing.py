"""Repeatable preprocessing acceptance checks against the real SAME client bridge.

Run from SAME-main with .venv/Scripts/python.exe -X utf8 tools/verify_preprocessing.py.
Only the optional .xls fixture writer needs xlwt; the client itself does not.
"""
from __future__ import annotations

import argparse
from datetime import datetime
import hashlib
import importlib.metadata
import json
from pathlib import Path
import subprocess
import sys
import time
import traceback
import warnings
import xml.etree.ElementTree as ET
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / '.runtime' / 'preprocess-verification-deps'))

import client_bridge as bridge
import geopandas as gpd
import numpy as np
import pandas as pd
import pyogrio
from pyproj import Transformer
from shapely.geometry import Polygon

FORMATS = {
    'shp': 'ESRI Shapefile', 'gpkg': 'GPKG', 'geojson': 'GeoJSON', 'json': 'GeoJSON',
    'kml': 'LIBKML', 'kmz': 'LIBKML', 'gml': 'GML',
    'csv': None, 'xlsx': None, 'xlsm': None, 'xls': None,
}
FIELDS = ['unit_id', 'label', 'value_a', 'value_b']
IDS = [f'U{i:03}' for i in range(1, 9)]
KEPT = ['U001', 'U002', 'U005', 'U006', 'U007', 'U008']
MATCHED = ['U001', 'U002', 'U008']


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def strict_loads(text):
    def reject(value):
        raise ValueError('Non-standard JSON number: ' + value)
    return json.loads(text, parse_constant=reject)


def fixture_frame():
    geometries = []
    for i in range(8):
        x, y = 116 + i * .01, 39 + (i % 2) * .01
        geometries.append(Polygon([(x, y), (x+.006, y), (x+.006, y+.006), (x, y+.006)]))
    # A self-intersecting bow-tie, deliberately preserved in every input format.
    x, y = 116.01, 39.01
    geometries[1] = Polygon([(x,y), (x+.006,y+.006), (x+.006,y), (x,y+.006), (x,y)])
    return gpd.GeoDataFrame({
        'unit_id': IDS,
        'label': ['单元甲', '单元乙', '单元丙', '   ', '单元戊', '单元己', '单元庚', '单元辛'],
        'value_a': [10.,20.,None,40.,50.,60.,70.,80.],
        'value_b': [12.,22.,32.,42.,52.,62.,72.,82.],
    }, geometry=geometries, crs='EPSG:4326')


def write_fixture(frame, path, fmt):
    if FORMATS[fmt]:
        kwargs = {'driver': FORMATS[fmt], 'index': False}
        if fmt == 'shp':
            kwargs['encoding'] = 'UTF-8'
        if fmt == 'gpkg':
            kwargs['layer'] = 'units'
        if fmt in {'kml', 'kmz'}:
            # LIBKML rejects invalid polygons while writing. Serialize valid
            # geometry first, then inject the deliberate bow-tie into the XML.
            invalid = [(i, geometry) for i, geometry in enumerate(frame.geometry)
                       if geometry is not None and not geometry.is_empty and not geometry.is_valid]
            serializable = frame.copy()
            # A KML Placemark with no geometry represents an empty feature.
            serializable.loc[serializable.geometry.is_empty, serializable.geometry.name] = None
            for index, geometry in invalid:
                serializable.iloc[index, serializable.columns.get_loc(serializable.geometry.name)] = geometry.envelope
            serializable.to_file(path, **kwargs)
            namespace = {'k': 'http://www.opengis.net/kml/2.2'}
            ET.register_namespace('', namespace['k'])

            def inject(data):
                root = ET.fromstring(data)
                placemarks = root.findall('.//k:Placemark', namespace)
                if not placemarks:
                    return data
                require(len(placemarks) == len(frame), 'KML fixture placemark count changed')
                for index, geometry in invalid:
                    coordinates = placemarks[index].find('.//k:outerBoundaryIs/k:LinearRing/k:coordinates', namespace)
                    require(coordinates is not None, 'No KML polygon coordinates to inject')
                    coordinates.text = ' '.join(f'{x},{y},0' for x,y in geometry.exterior.coords)
                return ET.tostring(root, encoding='utf-8', xml_declaration=True)

            if fmt == 'kml':
                path.write_bytes(inject(path.read_bytes()))
            else:
                with zipfile.ZipFile(path) as archive:
                    members = [(member, archive.read(member.filename)) for member in archive.infolist()]
                with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as archive:
                    for member, data in members:
                        archive.writestr(member, inject(data) if member.filename.endswith('.kml') else data)
        else:
            frame.to_file(path, **kwargs)
        return
    table = pd.DataFrame(frame.drop(columns='geometry')) if isinstance(frame, gpd.GeoDataFrame) else frame
    if fmt == 'csv':
        table.to_csv(path, index=False, encoding='utf-8-sig')
    elif fmt == 'xls':
        import xlwt
        book = xlwt.Workbook(encoding='utf-8')
        sheet = book.add_sheet('units')
        for col, value in enumerate(table.columns):
            sheet.write(0, col, value)
        for row, values in enumerate(table.itertuples(index=False, name=None), 1):
            for col, value in enumerate(values):
                if value is not None and not pd.isna(value):
                    sheet.write(row, col, value)
        book.save(str(path))
    else:
        # A real macro-enabled OOXML workbook for .xlsm, without executable macros.
        if fmt == 'xlsx':
            table.to_excel(path, index=False, engine='openpyxl', sheet_name='units')
        else:
            import io
            buffer = io.BytesIO()
            table.to_excel(buffer, index=False, engine='openpyxl', sheet_name='units')
            with zipfile.ZipFile(buffer) as source, zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as target:
                for member in source.infolist():
                    data = source.read(member.filename)
                    if member.filename == '[Content_Types].xml':
                        data = data.replace(
                            b'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml',
                            b'application/vnd.ms-excel.sheet.macroEnabled.main+xml')
                    target.writestr(member, data)


class Verification:
    def __init__(self, output):
        self.output = output
        self.fixtures = output / 'fixtures'
        self.fixtures.mkdir(parents=True)
        self.project = output / 'project'
        self.rows = []
        self.sources = {}
        self.paths = {}
        self.snapshots = {}
        self.code_hashes = {p: digest(ROOT / p) for p in [
            'client_bridge.py', 'core/project.py', 'core/io/readers.py', 'wwwroot/preview.js']}
        bridge.dispatch('create', {'project': str(self.project), 'name': '多格式预处理验证'})

    def check(self, fmt, operation, fn):
        start = time.perf_counter()
        row = {'format': fmt, 'operation': operation}
        with warnings.catch_warnings(record=True) as captured:
            warnings.simplefilter('always')
            try:
                row['evidence'] = fn()
                row['status'] = 'PASS'
            except Exception as exc:
                row.update(status='FAIL', error=str(exc), traceback=traceback.format_exc())
            row['warnings'] = list(dict.fromkeys(str(w.message) for w in captured))
        row['seconds'] = round(time.perf_counter() - start, 3)
        self.rows.append(row)
        print(f"{row['status']:4} {fmt:8} {operation}" + (': ' + row['error'] if row['status'] == 'FAIL' else ''), flush=True)
        return row.get('evidence') if row['status'] == 'PASS' else None

    def rpc(self, operation, task):
        result = bridge.dispatch(operation, {'project': str(self.project), 'task': task})
        strict_loads(json.dumps(result, ensure_ascii=False, allow_nan=False))
        return result

    def cli(self, operation, payload):
        completed = subprocess.run(
            [sys.executable, '-X', 'utf8', str(ROOT / 'client_bridge.py'), operation],
            input=json.dumps({'project': str(self.project), **payload}, ensure_ascii=False),
            text=True, encoding='utf-8', capture_output=True, cwd=ROOT, timeout=60)
        require(completed.returncode == 0, completed.stderr)
        result = strict_loads(completed.stdout)
        require('error' not in result, result.get('error', ''))
        return result

    def import_file(self, path, cli=False):
        payload = {'project': str(self.project), 'paths': [str(path)]}
        result = self.cli('import', {'paths': [str(path)]}) if cli else bridge.dispatch('import', payload)
        require(not result['errors'], str(result['errors']))
        require(len(result['data']) == 1, 'Expected exactly one imported dataset')
        return result['data'][0]

    def output_frame(self, result, vector, suffix=None):
        require(len(result['data']) == 1, 'Expected one output')
        source = result['data'][0]
        require(Path(source['path']).is_relative_to(self.project), 'Output escaped test project')
        expected_suffix = suffix or ('.gpkg' if vector else '.csv')
        require(Path(source['path']).suffix == expected_suffix, 'Unexpected output format')
        frame = bridge.read_table(source['path'])
        require(source['kind'] == ('geometry' if expected_suffix == '.shp' else 'attribute'), 'Output classification incorrect')
        require(source['hasGeometry'] == vector, 'Spatial preview capability incorrect')
        return frame

    def task(self, source, tool, **kwargs):
        return {'tool': tool, 'dataIds': [source['id']], **kwargs}

    def baseline(self, fmt):
        path = self.fixtures / f'units.{fmt}'
        write_fixture(fixture_frame(), path, fmt)
        self.paths[fmt] = path
        source = self.import_file(path, cli=True)
        self.sources[fmt] = source
        require(source['kind'] == ('geometry' if fmt == 'shp' else 'attribute'), 'Input classification incorrect')
        require(source['hasGeometry'] == bool(FORMATS[fmt]), 'Input geometry capability incorrect')
        frame = bridge.read_table(source['path'])
        require(len(frame) == 8, f'Expected 8 input records, got {len(frame)}')
        require(frame['unit_id'].tolist() == IDS, 'Input IDs changed')
        require(set(FIELDS).issubset(source['fields']), f'Missing metadata fields: {source["fields"]}')
        require(frame.iloc[0]['label'] == '单元甲', 'UTF-8 Chinese text changed')
        require(pd.to_numeric(frame['value_b']).tolist() == [12.,22.,32.,42.,52.,62.,72.,82.], 'Numeric values changed')
        require(bool(pd.isna(frame.iloc[2]['value_a'])) or frame.iloc[2]['value_a'] == '', 'Null fixture lost')
        require(pd.isna(frame.iloc[3]['label']) or str(frame.iloc[3]['label']).strip() == '', 'Blank fixture lost')
        imported = Path(source['path'])
        expected_sidecars = [path]
        if fmt == 'shp':
            expected_sidecars = [path.with_suffix(ext) for ext in ['.shp','.shx','.dbf','.prj','.cpg']]
        elif fmt == 'gml':
            expected_sidecars += [path.with_suffix('.xsd')]
        for original in expected_sidecars:
            copied = imported.parent / original.name
            require(copied.is_file() and digest(copied) == digest(original), 'Sidecar copy changed: ' + original.name)
        if FORMATS[fmt]:
            require(frame.crs.to_epsg() == 4326, 'Input CRS incorrect')
            require(int((~frame.geometry.is_valid).sum()) == 1, 'Expected one invalid polygon')
        elif fmt == 'xls':
            require(path.read_bytes().startswith(bytes.fromhex('d0cf11e0a1b11ae1')), 'Not a genuine BIFF/OLE .xls file')
        elif fmt == 'xlsm':
            with zipfile.ZipFile(path) as archive:
                require(b'macroEnabled' in archive.read('[Content_Types].xml'), 'Not an XLSM package')
        self.snapshots.update({str(p): digest(p) for p in expected_sidecars})
        return {'input': str(path), 'imported': source['path'], 'rows': len(frame), 'fields': source['fields'],
                'sidecars': [p.name for p in expected_sidecars]}

    def filtering(self, fmt, cli=False, source=None):
        source = source or self.sources[fmt]
        task = self.task(source, '缺失值筛选', fields=['value_a','label'], outputName=fmt+'_complete')
        result = self.cli('preprocess', {'task': task}) if cli else self.rpc('preprocess', task)
        frame = self.output_frame(result, bool(FORMATS[fmt]), '.shp' if fmt == 'shp' else None)
        require(frame['unit_id'].tolist() == KEPT, f'Wrong retained IDs: {frame["unit_id"].tolist()}')
        require(result['details']['input_rows'] == 8 and result['details']['removed_rows'] == 2, 'Wrong removal counts')
        require(pd.to_numeric(frame['value_a']).tolist() == [10.,20.,50.,60.,70.,80.], 'Retained numbers changed')
        require(frame.iloc[0]['label'] == '单元甲', 'Chinese text changed in output')
        if FORMATS[fmt]:
            original = bridge.read_table(source['path']).set_index('unit_id')
            require(frame.crs == original.crs, 'CRS changed during filtering')
            for row in frame.itertuples():
                require(row.geometry.equals(original.loc[row.unit_id].geometry), 'Filtering changed geometry')
        return {'retained_ids': KEPT, 'details': result['details'], 'output': result['data'][0]}

    def matching(self, fmt, source=None):
        source = source or self.sources[fmt]
        result = self.rpc('preprocess', {'tool': '字段与空间单元匹配',
            'dataIds': [source['id'], self.comparison['id']], 'joinKeys': ['unit_id','unit_id']})
        frame = self.output_frame(result, bool(FORMATS[fmt]))
        require(frame['join_key'].tolist() == MATCHED, f'Wrong join result: {frame["join_key"].tolist()}')
        require(pd.to_numeric(frame['comparison_external']).tolist() == [100.,200.,800.], 'Matched by wrong keys or row order')
        require(pd.to_numeric(frame['reference_value_a']).tolist() == [10.,20.,80.], 'Reference values changed')
        require(result['details']['matched_rows'] == 3, 'Matched count incorrect')
        if FORMATS[fmt]:
            original = bridge.read_table(source['path']).set_index('unit_id')
            require(frame.crs == original.crs, 'Join changed CRS')
            for row in frame.itertuples():
                require(row.geometry.equals(original.loc[row.join_key].geometry), 'Join changed reference geometry')
        return {'matched_ids': MATCHED, 'details': result['details'], 'output': result['data'][0]}

    def repair(self, fmt, empty=False):
        source = self.sources[fmt]
        if empty:
            frame = fixture_frame()
            frame.at[6,'geometry'] = None
            frame.at[7,'geometry'] = Polygon()
            path = self.fixtures / f'empty_{fmt}.{fmt}'
            write_fixture(frame, path, fmt)
            source = self.import_file(path)
        before = bridge.read_table(source['path'])
        null_empty = before.geometry.isna() | before.geometry.is_empty
        require(int((~before.geometry.is_valid & ~null_empty).sum()) == 1, 'Invalid fixture not preserved')
        require(int(null_empty.sum()) == (2 if empty else 0), 'Empty fixture not preserved by format driver')
        result = self.rpc('preprocess', self.task(source, '矢量修复'))
        frame = self.output_frame(result, True, '.shp' if fmt == 'shp' else None)
        require(len(frame) == (6 if empty else 8), 'Repair feature count incorrect')
        require(frame.geometry.is_valid.all() and not frame.geometry.is_empty.any() and not frame.geometry.isna().any(), 'Invalid/null geometry remains')
        require(frame['unit_id'].tolist() == (IDS[:6] if empty else IDS), 'Repair removed wrong IDs')
        require(frame.crs == before.crs, 'Repair changed CRS')
        require(result['details']['repaired_geometries'] == 1, 'Repair count incorrect')
        require(result['details']['removed_features'] == (2 if empty else 0), 'Empty removal count incorrect')
        require(set(frame.loc[frame.unit_id == 'U002'].geometry.geom_type) == {'MultiPolygon'}, 'Bow-tie did not split into two polygon parts')
        return {'details': result['details'], 'output': result['data'][0]}

    def reproject(self, fmt):
        source = self.sources[fmt]
        result = self.rpc('preprocess', self.task(source, '坐标系转换', targetCrs='EPSG:32650'))
        frame = self.output_frame(result, True, '.shp' if fmt == 'shp' else None)
        require(len(frame) == 8 and frame.crs.to_epsg() == 32650, 'Output CRS/count incorrect')
        expected = Transformer.from_crs(4326,32650,always_xy=True).transform(116.,39.)
        actual = list(frame.iloc[0].geometry.exterior.coords)[0][:2]
        require(np.allclose(actual, expected, rtol=0, atol=1e-5), f'Projected coordinate wrong: {actual} != {expected}')
        restored = frame.to_crs(4326)
        original = bridge.read_table(source['path'])
        error = max(a.hausdorff_distance(b) for a,b in zip(restored.geometry,original.geometry))
        require(error < 1e-8, f'Reprojection round-trip error too high: {error}')
        require(frame['unit_id'].tolist() == IDS, 'Reprojection changed attributes')
        return {'target_epsg': 32650, 'known_point_xy': actual, 'roundtrip_error_degrees': error, 'output': result['data'][0]}

    def rejection(self, fmt, kind):
        frame = fixture_frame()
        if kind == 'duplicate_key':
            frame.at[1,'unit_id'] = 'U001'
        else:
            frame.at[1,'unit_id'] = None
        path = self.fixtures / f'{kind}_{fmt}.{fmt}'
        write_fixture(frame,path,fmt)
        source = self.import_file(path)
        try:
            self.rpc('preprocess', {'tool': '字段与空间单元匹配', 'dataIds': [source['id'],self.comparison['id']],
                                    'joinKeys': ['unit_id','unit_id']})
        except ValueError as exc:
            require('连接键含空值或重复值' in str(exc), 'Unexpected error: '+str(exc))
            return {'expected_error': str(exc)}
        raise AssertionError('Unsafe join key was accepted')

    def chain(self, fmt):
        source = self.sources[fmt]
        if FORMATS[fmt]:
            repaired = self.rpc('preprocess', self.task(source,'矢量修复'))['data'][0]
            source = self.rpc('preprocess', self.task(repaired,'坐标系转换',targetCrs='EPSG:32650'))['data'][0]
        filtered = self.filtering(fmt, source=source)['output']
        matched = self.matching(fmt, source=filtered)['output']
        evidence = {'filtered_output': filtered['path'], 'matched_output': matched['path']}
        if FORMATS[fmt]:
            frame = bridge.read_table(matched['path'])
            require(frame.geometry.is_valid.all() and frame.crs.to_epsg() == 32650, 'Chain lost valid geometry/CRS')
            preview = self.rpc('vectorPreview', {'dataIds': [matched['id']]})
            from PIL import Image
            with Image.open(preview['path']) as image:
                image.load()
                require(image.width > 100 and image.height > 100, 'Invalid preview image')
                require(image.convert('RGB').getextrema()[0][0] != image.convert('RGB').getextrema()[0][1], 'Blank preview')
            evidence['preview'] = preview['path']
        loaded = self.cli('load', {})
        require(any(item['id'] == matched['id'] for item in loaded['data']), 'Output not persisted/reloadable')
        return evidence

    def unchanged(self, fmt):
        files = {p:h for p,h in self.snapshots.items() if Path(p).stem == 'units' and Path(p).suffix.lstrip('.') in (
            [fmt] if fmt not in {'shp','gml'} else (['shp','shx','dbf','prj','cpg'] if fmt == 'shp' else ['gml','xsd']))}
        require(all(digest(p) == h for p,h in files.items()), 'Original fixture file modified')
        return {'source_files_unchanged': list(files)}

    def run(self):
        comparison_path = self.fixtures / 'comparison.xlsx'
        pd.DataFrame({'unit_id':['U008','U002','U009','U001'], 'external':[800.,200.,900.,100.]}).to_excel(comparison_path,index=False)
        self.comparison = self.import_file(comparison_path)
        for fmt in FORMATS:
            if self.check(fmt, 'import_cli_and_metadata', lambda f=fmt:self.baseline(f)) is None:
                continue
            self.check(fmt, 'missing_values_cli', lambda f=fmt:self.filtering(f,cli=True))
            self.check(fmt, 'unique_key_match', lambda f=fmt:self.matching(f))
            if FORMATS[fmt]:
                self.check(fmt, 'repair_self_intersection', lambda f=fmt:self.repair(f))
                self.check(fmt, 'repair_null_empty_geometries', lambda f=fmt:self.repair(f,empty=True))
                self.check(fmt, 'crs_reprojection', lambda f=fmt:self.reproject(f))
            self.check(fmt, 'reject_duplicate_key', lambda f=fmt:self.rejection(f,'duplicate_key'))
            self.check(fmt, 'reject_missing_key', lambda f=fmt:self.rejection(f,'missing_key'))
            self.check(fmt, 'full_chain_and_project_reload', lambda f=fmt:self.chain(f))
            self.check(fmt, 'source_files_unchanged', lambda f=fmt:self.unchanged(f))
        self.check('all', 'production_code_unchanged', lambda: self.check_code())
        self.save()
        return 1 if any(r['status']=='FAIL' for r in self.rows) else 0

    def check_code(self):
        require(all(digest(ROOT / p) == h for p,h in self.code_hashes.items()), 'Production code modified during verification')
        return self.code_hashes

    def save(self):
        environment = {}
        for name in ['geopandas','pyogrio','shapely','pandas','numpy','pyproj','openpyxl','xlrd']:
            environment[name] = importlib.metadata.version(name)
        environment.update(python=sys.version, python_executable=sys.executable, gdal=pyogrio.__gdal_version_string__,
                           vector_drivers={name:pyogrio.list_drivers().get(name) for name in set(FORMATS.values()) if name})
        counts = {s:sum(r['status']==s for r in self.rows) for s in ['PASS','FAIL']}
        payload = {'generated_at':datetime.now().astimezone().isoformat(), 'root':str(ROOT), 'project':str(self.project),
                   'counts':counts, 'environment':environment, 'production_code_sha256':self.code_hashes, 'checks':self.rows}
        (self.output/'results.json').write_text(json.dumps(payload,ensure_ascii=False,indent=2,allow_nan=False,default=str),encoding='utf-8')
        pd.DataFrame([{k:v for k,v in r.items() if k in ['format','operation','status','error','seconds']} for r in self.rows]).to_csv(self.output/'results.csv',index=False,encoding='utf-8-sig')
        operations = ['import_cli_and_metadata','missing_values_cli','unique_key_match','repair_self_intersection',
                      'repair_null_empty_geometries','crs_reprojection','reject_duplicate_key','reject_missing_key','full_chain_and_project_reload','source_files_unchanged']
        labels = ['导入/元数据','缺失值','按键匹配','自交修复','空几何清理','坐标转换','拒绝重复键','拒绝空键','连续处理/重载','原文件保护']
        lines = ['# 多格式预处理实测报告','',f'生成时间：{payload["generated_at"]}',
                 f'结果：{counts["PASS"]} 项通过，{counts["FAIL"]} 项失败。','',
                 '测试范围为 SAME-main 真实 Python 桥接接口、独立项目导入、预处理输出重新读取与项目重载；未操作客户端按钮或验证页面布局。', '',
                 '## 每种格式结果','', '| 格式 | '+' | '.join(labels)+' |','| --- | '+' | '.join(['---']*len(labels))+' |']
        for fmt in FORMATS:
            cells = []
            for operation in operations:
                row = next((r for r in self.rows if r['format']==fmt and r['operation']==operation),None)
                cells.append(row['status'] if row else ('不适用' if not FORMATS[fmt] and operation in operations[3:6] else '未执行'))
            lines.append('| .'+fmt+' | '+' | '.join(cells)+' |')
        lines += ['', '## 试验数据与判定标准','',
                  '- 所有格式由同一份 8 条记录生成，包含中文、8 个唯一编号、两列数值、1 个数值空值和 1 个空白文本。',
                  '- 缺失值筛选 value_a 与 label，必须删除 U003/U004，并准确保留 U001/U002/U005/U006/U007/U008 及原数值。',
                  '- 比较 Excel 表按 U008/U002/U009/U001 排序，匹配必须得到 U001/U002/U008，并对应 100/200/800，验证不按行号配对。',
                  '- 所有矢量都包含 1 个蝴蝶结自交面；修复后要素有效且编号/CRS 保留。额外样例包含 null 和空 Polygon，必须清理 2 条并保留正确的 6 条。',
                  '- EPSG:4326 转 EPSG:32650，核对已知点坐标及回转误差小于 1e-8 度。',
                  '- 每种格式都验证重复键和空键被明确拒绝，保护一对一连接关系；预期拒绝计为通过。',
                  '- 每种格式执行连续预处理后重新加载项目；矢量再生成实际 PNG 预览并解码检查。',
                  '- .xls 由 xlwt 生成真实 BIFF/OLE 文件；.xlsm 使用宏启用 OOXML 内容类型，不包含或执行宏。',
                  '- 每个导入和缺失值操作通过客户端同样的 client_bridge.py JSON 子进程执行，拒绝 NaN/Infinity 等非法 JSON。',
                  '- 核对 Shapefile 伴随文件与 GML .xsd 的导入复制、输入文件 SHA256，以及正式代码未被试验修改。','',
                  '## 环境','', '```json',json.dumps(environment,ensure_ascii=False,indent=2),'```','',
                  '## 限制','',
                  '- 结论针对本报告记录的依赖版本和这些可控样例，不代表任意外部文件、驱动组合、大文件或损坏文件均受支持。',
                  '- SHP 筛选、修复及坐标转换保留 SHP；其他空间属性数据和矢量键匹配输出属性 GPKG，普通属性表输出 UTF-8 BOM CSV；不承诺原格式往返或保留 Excel 格式/公式/宏、KML 样式、字段别名等附加信息。',
                  '- 使用单图层矢量和首工作表；未覆盖多图层选择、多个工作表、三维/曲线几何、远程链接或复杂 GML 应用模式。',
                  '- 样例使用 Polygon；几何修复可能将其变为 MultiPolygon。不同驱动可能将空 Polygon 序列化为 null，按总清理数及保留编号判断。',
                  '- KML/KMZ 写入驱动拒绝写出自交面，因此先生成正常文件，再在 KML XML 坐标中注入已知自交面；客户端仍读取真实格式文件。',
                  '- 本次不验证 GWR/交叉验证计算、栅格处理、桌面界面交互或性能上限。','',
                  '## 文件与撤销','',
                  '- fixtures/：原始格式样例和异常键样例。project/project.same.json：可用客户端打开的独立验证项目。',
                  '- results.json：逐项细节、输出路径、警告及失败堆栈；results.csv：便于筛选的结果清单。',
                  '- 验证输出位于独立目录，正式业务代码和用户项目未修改。删除本次输出目录即可移除试验数据。',
                  '- 可选的 xlwt 仅写入 SAME-main/.runtime/preprocess-verification-deps，用于生成 .xls，不是产品运行依赖。']
        failures = [r for r in self.rows if r['status']=='FAIL']
        if failures:
            lines += ['', '## 失败证据','']
            for row in failures:
                lines += [f'### {row["format"]} / {row["operation"]}', '',row['error'],'','```',row['traceback'],'```','']
        (self.output/'report.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
        print(f'RESULT {counts} OUTPUT {self.output}',flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,help='A new, non-existing output directory')
    args = parser.parse_args()
    output = args.output or ROOT / 'docs' / 'preprocessing-verification' / datetime.now().strftime('run-%Y%m%d-%H%M%S')
    output = output.resolve()
    require(output.is_relative_to(ROOT), 'Keep verification outputs inside SAME-main')
    output.mkdir(parents=True,exist_ok=False)
    return Verification(output).run()


if __name__ == '__main__':
    raise SystemExit(main())
