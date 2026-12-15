"""Check real swipe previews, spatial alignment, rejection paths and real local data."""
from __future__ import annotations

from datetime import datetime
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import traceback

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import client_bridge as bridge
import geopandas as gpd
import numpy as np
from PIL import Image
import rasterio
from rasterio.transform import from_bounds
from rasterio.warp import Resampling, reproject, transform_bounds
from shapely.geometry import box


def require(value, message):
    if not value:
        raise AssertionError(message)


class Verification:
    def __init__(self):
        self.output = ROOT / 'docs' / 'swipe-verification' / datetime.now().strftime('run-%Y%m%d-%H%M%S')
        self.fixtures = self.output / 'fixtures'
        self.fixtures.mkdir(parents=True)
        self.project = self.output / 'project'
        self.rows = []
        self.evidence = {}
        bridge.dispatch('create', {'project': str(self.project), 'name': '真实拉帘验收'})

    def check(self, name, function):
        try:
            evidence = function()
            row = {'name': name, 'status': 'PASS', 'evidence': evidence}
        except Exception as error:
            row = {'name': name, 'status': 'FAIL', 'error': str(error), 'traceback': traceback.format_exc()}
        self.rows.append(row)
        print(row['status'], name, row.get('error', ''), flush=True)

    def call(self, operation, **payload):
        return bridge.dispatch(operation, {'project': str(self.project), **payload})

    def load(self, path):
        result = self.call('import', paths=[str(path)])
        require(not result['errors'], str(result['errors']))
        return result['data'][0]

    def preview(self, sources):
        result = self.call('swipePreview', task={'dataIds': [source['id'] for source in sources]})
        for layer in result['layers']:
            with Image.open(layer['path']) as image:
                require(image.size == (result['width'], result['height']), 'Image is not on the common grid')
                mask = np.array(image.convert('RGBA'))[:, :, 3]
                require(np.any(mask > 0) and np.any(mask == 0), 'Preview lacks content or nodata transparency')
        return result

    def aligned(self, result):
        masks = [np.array(Image.open(layer['path']).convert('RGBA'))[:, :, 3] > 0 for layer in result['layers']]
        centers = [np.argwhere(mask).mean(axis=0) for mask in masks]
        require(np.linalg.norm(centers[0] - centers[1]) < 3, 'Different-CRS sources do not align on the same pixels')
        require((masks[0] & masks[1]).sum() / (masks[0] | masks[1]).sum() > .96, 'Reprojected footprint changed excessively')
        return {'centers': [center.tolist() for center in centers], 'preview': result}

    def raster_alignment(self):
        values = np.full((80, 80), -9999, dtype='float32')
        values[20:60, 15:55] = np.arange(1600, dtype='float32').reshape(40, 40)
        bounds = [114, 30, 115, 31]
        transform = from_bounds(*bounds, 80, 80)
        first = self.fixtures / 'marker-wgs84.tif'
        second = self.fixtures / 'marker-mercator.tif'
        with rasterio.open(first, 'w', driver='GTiff', width=80, height=80, count=1,
                           dtype='float32', crs='EPSG:4326', transform=transform, nodata=-9999) as dataset:
            dataset.write(values, 1)
        projected = transform_bounds('EPSG:4326', 'EPSG:3857', *bounds)
        target_transform = from_bounds(*projected, 80, 80)
        converted = np.full((80, 80), -9999, dtype='float32')
        reproject(values, converted, src_transform=transform, src_crs='EPSG:4326', src_nodata=-9999,
                  dst_transform=target_transform, dst_crs='EPSG:3857', dst_nodata=-9999, resampling=Resampling.nearest)
        with rasterio.open(second, 'w', driver='GTiff', width=80, height=80, count=1,
                           dtype='float32', crs='EPSG:3857', transform=target_transform, nodata=-9999) as dataset:
            dataset.write(converted, 1)
        self.rasters = [self.load(first), self.load(second)]
        result = self.preview(self.rasters)
        require(result['stretch'] is not None and result['crs'] == 'EPSG:4326', 'No shared raster stretch/CRS')
        return self.aligned(result)

    def vector_alignment(self):
        frame = gpd.GeoDataFrame({'id': ['test'], 'number': [10.]}, geometry=[box(114.2, 30.2, 114.6, 30.7)], crs=4326)
        first = self.fixtures / 'polygon.geojson'
        second = self.fixtures / 'polygon.gpkg'
        frame.to_file(first, driver='GeoJSON', index=False)
        frame.to_crs(3857).to_file(second, driver='GPKG', index=False)
        self.vectors = [self.load(first), self.load(second)]
        require(all(source['kind'] == 'attribute' for source in self.vectors), 'Attribute vector classification changed')
        return self.aligned(self.preview(self.vectors))

    def rejection(self, paths, message):
        sources = [self.load(path) for path in paths]
        try:
            self.preview(sources)
        except ValueError as error:
            require(message in str(error), 'Unexpected error: ' + str(error))
            return str(error)
        raise AssertionError('Invalid swipe input was accepted')

    def missing_crs(self):
        path = self.fixtures / 'missing-crs.tif'
        with rasterio.open(path, 'w', driver='GTiff', count=1, width=10, height=10, dtype='float32',
                           transform=from_bounds(114, 30, 115, 31, 10, 10)) as dataset:
            dataset.write(np.ones((10, 10), dtype='float32'), 1)
        return self.rejection([path, Path(self.rasters[0]['path'])], '缺少坐标系')

    def table_rejection(self):
        path = self.fixtures / 'plain.csv'
        path.write_text('id,value\n1,10\n2,20\n', encoding='utf-8')
        return self.rejection([path, Path(self.vectors[0]['path'])], 'CSV/Excel')

    def same_rejection(self):
        path = Path(self.rasters[0]['path'])
        return self.rejection([path, path], '不同')

    def disjoint(self):
        frame = gpd.GeoDataFrame({'id': ['far']}, geometry=[box(130, 40, 131, 41)], crs=4326)
        path = self.fixtures / 'disjoint.geojson'
        frame.to_file(path, driver='GeoJSON', index=False)
        result = self.preview([self.vectors[0], self.load(path)])
        require(not result['overlap'], 'Disjoint bounds not reported')
        return result

    def cache(self):
        first = self.preview(self.vectors)
        second = self.preview(self.vectors)
        require(first == second, 'Stable source cache changed')
        path = Path(self.vectors[1]['path'])
        frame = gpd.read_file(path)
        frame['number'] = 20.
        frame.to_file(path, driver='GPKG', index=False)
        changed = self.preview(self.vectors)
        require(changed['key'] != first['key'], 'Modified source reused stale image cache')
        return {'before': first['key'], 'after': changed['key']}

    def real(self, label, paths):
        hashes = {str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}
        sources = [self.load(path) for path in paths]
        process = subprocess.run([sys.executable, '-X', 'utf8', str(ROOT / 'client_bridge.py'), 'swipePreview'],
                                 input=json.dumps({'project': str(self.project), 'task': {'dataIds': [source['id'] for source in sources]}}),
                                 text=True, encoding='utf-8', capture_output=True, cwd=ROOT, timeout=120)
        require(process.returncode == 0, process.stderr)
        result = json.loads(process.stdout)
        require('layers' in result, str(result))
        self.preview(sources)
        require(all(hashlib.sha256(path.read_bytes()).hexdigest() == hashes[str(path)] for path in paths), 'Original input was changed')
        self.evidence[label] = {'sources': sources, 'preview': result, 'original_sha256': hashes}
        return self.evidence[label]

    def run(self):
        self.check('different_crs_raster_common_grid', self.raster_alignment)
        self.check('different_crs_vector_common_grid', self.vector_alignment)
        self.check('reject_missing_crs', self.missing_crs)
        self.check('reject_plain_table', self.table_rejection)
        self.check('reject_same_source', self.same_rejection)
        self.check('disjoint_extent_notice', self.disjoint)
        self.check('source_change_invalidates_cache', self.cache)
        data = Path('E:/gis综合实习/数据/武汉夜光遥感')
        self.check('real_wuhan_geotiff_cli', lambda: self.real('raster', [data / 'wh_cnviirs.tif', data / 'wh_eog-vnl.tif']))
        original = ROOT / 'docs/real-data-verification/original/atlanta_hom'
        self.check('real_geojson_kml_cli', lambda: self.real('vector', [original / 'atl_hom.geojson', original / 'atl_hom.kml']))
        result = {'project': str(self.project), 'checks': self.rows, 'fixtures': self.evidence,
                  'pass': sum(row['status'] == 'PASS' for row in self.rows), 'fail': sum(row['status'] == 'FAIL' for row in self.rows)}
        (self.output / 'results.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
        print(json.dumps({'output': str(self.output), 'pass': result['pass'], 'fail': result['fail']}), flush=True)
        return int(result['fail'] > 0)


if __name__ == '__main__':
    raise SystemExit(Verification().run())
