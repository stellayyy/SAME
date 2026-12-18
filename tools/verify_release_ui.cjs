const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {pathToFileURL} = require('node:url');
const {chromium} = require(process.env.SAME_PLAYWRIGHT_MODULE || 'playwright');

async function main() {
  const root = path.resolve(__dirname, '..');
  const evidence = path.resolve(process.argv[2] || path.join(root, '.runtime/release-20261218/bandwidth-verified'));
  const output = path.join(root, '.runtime/release-20261218/ui');
  fs.mkdirSync(output, {recursive: true});
  const browser = await chromium.launch({channel: 'chrome', headless: true});
  const page = await browser.newPage({viewport: {width: 1600, height: 1100}});
  const errors = [], checks = [];
  page.on('pageerror', error => errors.push(error.message));
  try {
    await page.route('https://same-results.local/**', async route => {
      const name = new URL(route.request().url()).pathname.slice(1);
      if (!['attribute.gif', 'raster.gif'].includes(name)) return route.fulfill({status: 404, body: 'missing'});
      return route.fulfill({status: 200, contentType: 'image/gif', body: fs.readFileSync(path.join(evidence, name))});
    });
    await page.goto(pathToFileURL(path.join(root, 'wwwroot/工作台预览.html')).href);
    await page.waitForFunction(() => typeof loadProjectState === 'function');
    await page.evaluate(() => {
      window.chrome.webview = {postMessage() {}};
      desktopRequest = async () => ({saved: true});
      const sources = ['A', 'B'].map(id => ({id, name: id + '.geojson', format: 'GEOJSON',
        kind: 'attribute', hasGeometry: true, fields: ['id', 'value_a', 'value_b'], crs: 'EPSG:4326'}));
      loadProjectState({project: 'Release UI verification', projectLocation: '', data: sources,
        activeTaskId: 'attribute', tasks: [{id: 'attribute', name: 'Attribute task', kind: 'attribute',
          dataIds: ['A', 'B'], fields: ['value_a', 'value_b'], selected: ['local_r2'], outputs: [],
          bandwidth: {strategy: '指定单值', single: '35', min: '100000', max: '300000', step: '100000'}}],
        bandwidthGifs: ['attribute', 'raster'].map(mode => ({id: mode, mode, metric: mode === 'attribute' ? 'local_r2' : 'lmae',
          taskName: mode, bandwidths: mode === 'attribute' ? [100000,200000,300000] : [3,5,7],
          url: 'https://same-results.local/' + mode + '.gif'}))});
      activateSection('process', true);
    });
    const layout = await page.evaluate(() => {
      const rect = category => document.querySelector(`[data-category="${category}"]`).getBoundingClientRect().toJSON();
      return {attribute: rect('attribute'), raster: rect('raster'), geometry: rect('geometry')};
    });
    assert(layout.attribute.x < layout.raster.x);
    assert(Math.abs(layout.raster.x - layout.geometry.x) < 1);
    assert(Math.abs(layout.geometry.y - layout.raster.bottom - 8) < 1);
    checks.push({name: 'preprocessing_attribute_left_raster_geometry_right_gap_8px', status: 'PASS', evidence: layout});
    await page.screenshot({path: path.join(output, 'preprocessing-layout.png'), fullPage: true});
    await page.evaluate(() => openDocument('task', 'Attribute task', {taskId: 'attribute'}));
    // Use the same navigation entry as the task list if openDocument chooses the active task.
    await page.evaluate(() => {state.activeTaskId = 'attribute';renderTask();});
    await page.locator('.bandwidth-gif-heading').waitFor({state: 'visible'});
    const heading = await page.locator('.bandwidth-gif-heading').evaluate(element => ({
      title: element.querySelector('h3').getBoundingClientRect().toJSON(),
      button: element.querySelector('button').getBoundingClientRect().toJSON(),
      row: element.getBoundingClientRect().toJSON(),
      text: element.innerText
    }));
    assert(heading.text.includes('米'));
    assert(Math.abs(heading.title.y + heading.title.height / 2 - heading.button.y - heading.button.height / 2) < 2);
    assert(heading.title.x < heading.button.x);
    assert(Math.abs(heading.row.right - heading.button.right) < 2);
    checks.push({name: 'bandwidth_heading_one_row_button_right_units_metres', status: 'PASS'});
    await page.locator('.bandwidth-gif-heading').scrollIntoViewIfNeeded();
    await page.screenshot({path: path.join(output, 'bandwidth-task-layout.png'), fullPage: true});
    await page.evaluate(() => {activateSection('visual', true); setVisualTab('bandwidth');});
    assert.equal(await page.locator('#explorer-title').innerText(), '可视化');
    await page.waitForFunction(() => {const image = document.querySelector('#bandwidth-gif-image');return !image.hidden && image.complete && image.naturalWidth === 900;});
    assert(await page.locator('#visual-bandwidth-panel').isVisible());
    checks.push({name: 'visualization_name_and_real_attribute_gif_decoded', status: 'PASS'});
    await page.locator('#bandwidth-gif-select').selectOption('raster');
    await page.waitForFunction(() => {const image = document.querySelector('#bandwidth-gif-image');return !image.hidden && image.complete && image.naturalWidth === 900 && image.src.includes('raster.gif');});
    checks.push({name: 'real_raster_gif_decoded_after_selection', status: 'PASS'});
    await page.screenshot({path: path.join(output, 'bandwidth-visualization.png'), fullPage: true});
    await page.evaluate(() => {state.bandwidthGifs = [{id: 'missing', mode: 'raster', url: 'https://same-results.local/missing.gif'}];renderBandwidthGifs();});
    await page.waitForFunction(() => document.querySelector('#bandwidth-gif-status').textContent.includes('无法加载'));
    assert(await page.locator('#bandwidth-gif-image').isHidden());
    checks.push({name: 'missing_gif_reason_visible_and_image_hidden', status: 'PASS'});
    await page.setViewportSize({width: 760, height: 1000});
    await page.evaluate(() => activateSection('process', true));
    const columns = await page.locator('#process-tools').evaluate(element => getComputedStyle(element).gridTemplateColumns);
    assert.equal(columns.split(' ').length, 1);
    checks.push({name: 'narrow_screen_single_column', status: 'PASS'});
    assert.deepEqual(errors, []);
    const result = {generated_at: new Date().toISOString(), status: 'PASS', counts: {PASS: checks.length, FAIL: 0},
      browser: await browser.version(), checks, errors,
      limitation: 'Chrome verifies page behavior and real GIF decoding; native WebView2 dialogs are not automated.'};
    fs.writeFileSync(path.join(output, 'results.json'), JSON.stringify(result, null, 2));
    console.log(JSON.stringify(result, null, 2));
  } finally {await browser.close();}
}
main().catch(error => {console.error(error); process.exitCode = 1;});
