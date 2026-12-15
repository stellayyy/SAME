const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {pathToFileURL} = require('node:url');
const {chromium} = require(process.env.SAME_PLAYWRIGHT_MODULE || 'playwright');

async function main() {
  const root = path.resolve(__dirname, '..');
  const output = path.join(root, '.runtime', 'classification-ui');
  fs.mkdirSync(output, {recursive: true});
  const browser = await chromium.launch({channel: 'chrome', headless: true});
  const page = await browser.newPage({viewport: {width: 1440, height: 1000}});
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  const checks = [];
  try {
    await page.goto(pathToFileURL(path.join(root, 'wwwroot', '工作台预览.html')).href);
    await page.waitForFunction(() => typeof loadProjectState === 'function');
    const sources = ['SHP', 'GPKG', 'GEOJSON', 'JSON', 'KML', 'KMZ', 'GML', 'CSV', 'XLSX', 'XLS', 'XLSM', 'TIF'].map(format => ({
      id: format, name: 'test.' + format.toLowerCase(), path: 'test.' + format.toLowerCase(), format,
      kind: format === 'SHP' ? 'geometry' : format === 'TIF' ? 'raster' : 'attribute',
      hasGeometry: ['SHP', 'GPKG', 'GEOJSON', 'JSON', 'KML', 'KMZ', 'GML'].includes(format),
      fields: ['id', 'value_a', 'value_b'], records: '8', source: 'UI regression',
      preview: [{id: 'U001', value_a: 10, value_b: 12}], crs: 'EPSG:4326', unit: 'EPSG:4326'
    }));
    await page.evaluate(sources => loadProjectState({project: '分类回归', projectLocation: '', data: sources}), sources);
    for (const source of sources) {
      await page.evaluate(id => openData(id), source.id);
      assert.equal(await page.locator('#data-table').isVisible(), source.kind === 'attribute', source.format + ' table');
      assert.equal(await page.locator('.map-workspace').isVisible(), source.hasGeometry || source.kind === 'raster', source.format + ' map');
      checks.push({format: source.format, operation: 'table_and_map_visibility', status: 'PASS'});
    }
    const routing = await page.evaluate(() => {
      const formats = values => values.map(item => item.format).sort();
      const result = {geometry: formats(taskDataSources('geometry')), attribute: formats(taskDataSources('attribute'))};
      selectProcessTool('表格结构整理', 'attribute'); result.excel = formats(processSources());
      selectProcessTool('坐标系转换', 'attribute'); result.crs = formats(processSources());
      selectProcessTool('矢量修复', 'attribute'); result.repair = formats(processSources());
      selectProcessTool('缺失值筛选', 'attribute'); result.missing = formats(processSources());
      result.legacyIssue = issueForTask({kind: 'geometry', dataIds: ['KML', 'GEOJSON']});
      return result;
    });
    assert.deepEqual(routing.geometry, ['SHP']);
    assert.deepEqual(routing.excel, ['XLS', 'XLSM', 'XLSX']);
    assert.deepEqual(routing.crs, ['GEOJSON', 'GML', 'GPKG', 'JSON', 'KML', 'KMZ']);
    assert.deepEqual(routing.repair, routing.crs);
    assert(!routing.missing.includes('SHP') && !routing.missing.includes('TIF'));
    assert(routing.attribute.includes('KML') && routing.attribute.includes('GEOJSON'));
    assert(routing.legacyIssue.includes('属性数据任务'));
    checks.push({operation: 'task_and_preprocessing_routing', status: 'PASS', evidence: routing});
    await page.evaluate(() => openData('GEOJSON'));
    await page.screenshot({path: path.join(output, 'attribute-vector.png'), fullPage: true});
    assert.deepEqual(errors, [], 'Browser runtime errors');
    const result = {status: 'PASS', browser: await browser.version(), checks, errors};
    fs.writeFileSync(path.join(output, 'results.json'), JSON.stringify(result, null, 2));
    console.log(JSON.stringify(result, null, 2));
  } finally {
    await browser.close();
  }
}

main().catch(error => {console.error(error); process.exitCode = 1;});
