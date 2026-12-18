"""Exercise both bandwidth GIF workflows using real attribute data and small raster controls."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
from datetime import datetime

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import client_bridge as bridge
import numpy as np
import rasterio
from PIL import Image
from rasterio.transform import from_origin


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / '.runtime' / 'bandwidth-verification')
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    project = output / 'project'
    bridge.dispatch('create', {'project': str(project), 'name': 'Bandwidth release verification'})
    checks = []

    def call(operation, **payload):
        result = bridge.dispatch(operation, {'project': str(project), **payload})
        assert not result.get('error'), result
        return result

    def source(path):
        imported = call('import', paths=[str(path)])
        assert not imported['errors'], imported
        return imported['data'][0]

    def verify_gif(task, expected):
        result = call('bandwidthGif', task=task)
        assert result['status'] == 'success', result
        assert result['bandwidths'] == expected, result
        with Image.open(result['path']) as image:
            assert image.format == 'GIF' and image.n_frames == len(expected)
            assert image.size == (900, 600)
            for index in range(image.n_frames):
                image.seek(index)
                image.convert('RGB').load()
        file = output / (task['kind'] + '.gif')
        file.write_bytes(Path(result['path']).read_bytes())
        checks.append({'name': task['kind'] + '_end_to_end_gif', 'status': 'PASS',
                       'bandwidths': expected, 'metric': result['metric'], 'frames': result['frames'],
                       'gif': file.name, 'sha256': hashlib.sha256(file.read_bytes()).hexdigest(),
                       'configuration': task})

    original = ROOT / 'docs/real-data-verification/original/atlanta_hom'
    attributes = []
    for extension in ['geojson', 'kml']:
        item = source(original / ('atl_hom.' + extension))
        cleaned = call('preprocess', task={'tool': '缺失值筛选', 'kind': 'attribute',
            'dataIds': [item['id']], 'fields': ['HR7983', 'HR8995'], 'outputName': extension + '_clean'})
        attributes.append(cleaned['data'][0])
    verify_gif({'id': 'attribute_bandwidth', 'name': 'Atlanta real attribute bandwidth',
        'kind': 'attribute', 'dataIds': [item['id'] for item in attributes],
        'fields': ['HR7983', 'HR8995'], 'joinKeys': ['FIPS', 'FIPS'], 'selected': ['local_r2'],
        'outputs': [], 'bandwidth': {'strategy': '指定单值', 'single': 100000, 'crs': 'EPSG:26916',
            'kernel': '双平方核', 'neighborhood': '距离（米）', 'metric': 'local_r2',
            'exploreMin': 100000, 'exploreMax': 300000, 'exploreStep': 100000}}, [100000, 200000, 300000])
    fixtures = output / 'fixtures'
    fixtures.mkdir()
    y, x = np.indices((20, 20), dtype=float)
    rasters = []
    for name, values in [('reference', x + y + 10), ('comparison', x * 1.1 + y * .8 + 12)]:
        path = fixtures / (name + '.tif')
        with rasterio.open(path, 'w', driver='GTiff', width=20, height=20, count=1,
                           dtype='float32', crs='EPSG:3857', transform=from_origin(0, 2000, 100, 100),
                           nodata=-9999) as dataset:
            dataset.write(values.astype('float32'), 1)
        rasters.append(source(path))
    verify_gif({'id': 'raster_bandwidth', 'name': 'Synthetic raster bandwidth control',
        'kind': 'raster', 'dataIds': [item['id'] for item in rasters], 'fields': ['1', '1'],
        'selected': ['lmae'], 'outputs': [], 'bandwidth': {'metric': 'lmae', 'backend': 'Python / NumPy',
            'windowStart': 3, 'windowEnd': 7, 'windowStep': 2}}, [3, 5, 7])
    from core.bandwidth_visualization import _metric_scale
    try:
        _metric_scale([np.array([np.nan])], 'local_r2')
    except ValueError as error:
        assert '无有效值' in str(error)
        checks.append({'name': 'all_invalid_values_rejected_with_reason', 'status': 'PASS'})
    else:
        raise AssertionError('All-invalid values were accepted')
    result = {'generated_at': datetime.now().astimezone().isoformat(), 'status': 'PASS', 'checks': checks,
              'counts': {'PASS': len(checks), 'FAIL': 0},
              'scope': 'Real Atlanta GeoJSON/KML attributes; synthetic 20x20 rasters; no large-file performance claim.',
              'production_sha256': {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
                  for name in ['client_bridge.py', 'core/bandwidth_visualization.py', 'wwwroot/preview.js']}}
    (output / 'results.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'counts': result['counts'], 'output': str(output)}, ensure_ascii=False))


if __name__ == '__main__':
    main()
