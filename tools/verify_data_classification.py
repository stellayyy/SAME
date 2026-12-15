"""Verify attribute routing, legacy projects, and real vector GWR after reclassification."""
from __future__ import annotations

import json
import math
from datetime import datetime
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tools'))

import client_bridge as bridge
import numpy as np
from core.project import ProjectStore
from verify_preprocessing import FORMATS, Verification, require


class ClassificationVerification(Verification):
    def statistics(self, fmt):
        source = self.filtering(fmt)['output']
        result = self.cli('run', {'task': {
            'id': 'attribute_' + fmt, 'name': fmt + ' numerical attributes', 'kind': 'attribute',
            'dataIds': [source['id'], source['id']], 'fields': ['value_a', 'value_b'],
            'selected': ['r2', 'pearson', 'me', 'mae', 'mse', 'rmse', 'slope', 'intercept'], 'outputs': ['scatter']}})
        require(result['status'] == 'success', str(result))
        frame = bridge.read_table(source['path'])
        values = frame[['value_a', 'value_b']].astype(float).to_numpy()
        values = values[np.isfinite(values).all(axis=1)]
        reference, comparison = values.T
        errors = reference - comparison
        slope, intercept = np.polyfit(comparison, reference, 1)
        correlation = np.corrcoef(reference, comparison)[0, 1]
        expected = {'samples': len(values), 'me': errors.mean(), 'mae': abs(errors).mean(),
                    'mse': (errors ** 2).mean(), 'rmse': np.sqrt((errors ** 2).mean()),
                    'r2': correlation ** 2, 'pearson': correlation, 'slope': slope, 'intercept': intercept}
        metrics = result['result']['metrics']
        for key, value in expected.items():
            require(np.isclose(float(metrics[key]), value, rtol=1e-8, atol=1e-9), key + ' differs from NumPy oracle')
        require(Path(result['result']['artifacts']['report']).is_file(), 'Missing analysis report')
        return {'run': result['id'], 'metrics': metrics, 'configuration': result['configuration']}

    def reject_geometry(self, fmt):
        source = self.sources[fmt]
        store = ProjectStore(self.project, cleanup_on_open=False)
        try:
            bridge.build_config(store, {'kind': 'geometry', 'dataIds': [source['id'], source['id']]}, self.output)
        except ValueError as error:
            require('Shapefile' in str(error), 'Unexpected geometry rejection: ' + str(error))
            return {'expected_error': str(error)}
        raise AssertionError('Non-SHP input accepted by geometry task')

    def legacy(self, fallback=False):
        runtime = self.project / '.runtime' / 'sources.json'
        manifest = self.project / 'project.same.json'
        original_runtime, original_manifest = runtime.read_bytes(), manifest.read_bytes()
        sources = json.loads(original_runtime)
        for source in sources:
            if Path(source['path']).suffix.lower() in {'.gpkg', '.geojson', '.json', '.kml', '.kmz', '.gml'}:
                source.update(data_type='几何数据', icon='◫')
        data = json.loads(original_manifest)
        history = {'tasks': [{'id': 'legacy', 'kind': 'geometry', 'dataIds': [self.sources['kml']['id']]}],
                   'runs': [{'id': 'historic_result', 'kind': 'geometry'}]}
        data.update(sources=sources, client_state=history)
        try:
            runtime.write_text('[]' if fallback else json.dumps(sources, ensure_ascii=False), encoding='utf-8')
            if fallback:
                runtime.write_text('invalid JSON', encoding='utf-8')
            manifest.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
            restored = bridge.load_project(ProjectStore(self.project, cleanup_on_open=False))
            for fmt, source in self.sources.items():
                current = next(item for item in restored['data'] if item['id'] == source['id'])
                require(current['kind'] == ('geometry' if fmt == 'shp' else 'attribute'), 'Legacy classification incorrect')
                require(current['path'] == source['path'], 'Legacy data moved or identity changed')
            require(restored['tasks'] == history['tasks'] and restored['runs'] == history['runs'], 'Historical semantics changed')
            return {'restored_sources': len(restored['data']), 'fallback': fallback, 'history_unchanged': True}
        finally:
            runtime.write_bytes(original_runtime)
            manifest.write_bytes(original_manifest)

    def real_vectors(self):
        sources = []
        for fmt in ['geojson', 'kml']:
            original = ROOT / 'docs' / 'real-data-verification' / 'original' / 'atlanta_hom' / ('atl_hom.' + fmt)
            source = self.import_file(original, cli=True)
            require(source['kind'] == 'attribute' and source['hasGeometry'], 'Real vector classification wrong')
            sources.append(self.cli('preprocess', {'task': self.task(source, '缺失值筛选', fields=['HR7983', 'HR8995'])})['data'][0])
        task = {'id': 'real_cross_format_gwr', 'name': 'GeoJSON + KML attribute GWR', 'kind': 'attribute',
                'dataIds': [source['id'] for source in sources], 'fields': ['HR7983', 'HR8995'],
                'joinKeys': ['FIPS', 'FIPS'], 'selected': ['r2', 'pearson', 'local_r2', 'coefficient', 'local_corr', 'lrmse'],
                'outputs': ['local_r2_hist', 'coefficient_hist', 'local_maps'],
                'bandwidth': {'strategy': '指定单值', 'kernel': '双平方核', 'neighborhood': '自适应邻居数',
                              'single': 35, 'crs': 'EPSG:26916', 'p': 2, 'theta': 0}}
        result = self.cli('run', {'task': task})
        require(result['status'] == 'success', str(result))
        require(math.isfinite(float(result['result']['metrics']['local_r2_median'])), 'Missing local R2')
        paired = bridge.read_table(result['configuration']['data_path'])
        require(len(paired) == 90 and hasattr(paired, 'geometry') and paired.crs is not None, 'Pairing lost geometry or CRS')
        reference, comparison = paired[['reference_Y', 'comparison_X']].to_numpy(float).T
        require(np.isclose(float(result['result']['metrics']['r2']), np.corrcoef(reference, comparison)[0, 1] ** 2), 'Real global R2 incorrect')
        for path in result['result']['artifacts'].values():
            if path:
                require(Path(path).is_file() and Path(path).stat().st_size > 0, 'Missing GWR artifact: ' + str(path))
        return {'run': result['id'], 'rows': len(paired), 'metrics': result['result']['metrics'], 'artifacts': result['result']['artifacts']}

    def run(self):
        super().run()
        for fmt in FORMATS:
            if fmt not in self.sources:
                continue
            self.check(fmt, 'attribute_statistics_numpy_oracle', lambda fmt=fmt: self.statistics(fmt))
            if FORMATS[fmt] and fmt != 'shp':
                self.check(fmt, 'reject_geometry_task', lambda fmt=fmt: self.reject_geometry(fmt))
        self.check('legacy', 'runtime_reclassification', self.legacy)
        self.check('legacy', 'manifest_fallback_reclassification', lambda: self.legacy(fallback=True))
        self.check('real', 'geojson_kml_paired_attribute_gwr', self.real_vectors)
        self.save()
        return int(any(row['status'] == 'FAIL' for row in self.rows))


if __name__ == '__main__':
    output = ROOT / 'docs' / 'classification-verification' / datetime.now().strftime('run-%Y%m%d-%H%M%S')
    output.mkdir(parents=True, exist_ok=False)
    raise SystemExit(ClassificationVerification(output).run())
