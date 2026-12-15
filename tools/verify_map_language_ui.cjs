const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {execFile} = require('node:child_process');
const {pathToFileURL} = require('node:url');
const {chromium} = require(process.env.SAME_PLAYWRIGHT_MODULE || 'playwright');

async function main() {
  const root = path.resolve(__dirname, '..');
  const output = path.resolve(process.argv[2]);
  const evidence = JSON.parse(fs.readFileSync(path.join(output, 'results.json'), 'utf8'));
  assert.equal(evidence.status, 'pass');
  const checks = [];
  const errors = [];
  let requests = 0;
  const bridge = (operation, payload) => new Promise((resolve, reject) => {
    const child = execFile(path.join(root, '.venv', 'Scripts', 'python.exe'),
      ['-X', 'utf8', path.join(root, 'client_bridge.py'), operation],
      {cwd: root, encoding: 'utf8', timeout: 180000, env: {...process.env, OPENBLAS_NUM_THREADS: '1', OMP_NUM_THREADS: '1'}},
      (error, stdout, stderr) => {
        if (error) return reject(new Error(stderr || error.message));
        try {
          const result = JSON.parse(stdout);
          if (result.error) reject(new Error(result.error)); else resolve(result);
        } catch (error) {reject(error);}
      });
    child.stdin.end(JSON.stringify({project: evidence.project, ...payload}));
  });
  const browser = await chromium.launch({channel: 'chrome', headless: true});
  const page = await browser.newPage({viewport: {width: 1540, height: 1050}});
  page.on('pageerror', error => errors.push(error.message));
  const group = evidence.fixtures.disjoint;
  async function loadSources(sources) {
    await page.evaluate(({sources, project}) => {
      loadProjectState({project: 'Map registration test', projectLocation: project, data: sources});
    }, {sources, project: evidence.project});
  }
  async function showSources(sources) {
    await loadSources(sources);
    await page.evaluate(ids => {for (const id of ids) state.map.visibleIds.add(id); openData(ids[0]);}, sources.map(source => source.id));
    await page.waitForFunction(() => Boolean(state.map.preview), null, {timeout: 180000});
  }
  try {
    await page.route('https://same-results.local/**', async route => {
      const results = path.resolve(evidence.project, 'results');
      const relative = decodeURIComponent(new URL(route.request().url()).pathname).replace(/^\/+/, '');
      const file = path.resolve(results, relative);
      assert(file.startsWith(results + path.sep));
      await route.fulfill({status: 200, contentType: 'image/png', body: fs.readFileSync(file)});
    });
    await page.exposeFunction('__mapBridge', async (method, payload) => {
      if (method === 'mapPreview') {requests++; return bridge(method, {task: payload});}
      if (method === 'save') return {saved: true};
      return {};
    });
    await page.goto(pathToFileURL(path.join(root, 'wwwroot', '工作台预览.html')).href);
    await page.waitForFunction(() => typeof loadProjectState === 'function');
    await page.evaluate(() => {
      window.chrome.webview = {postMessage() {}};
      desktopRequest = (method, payload) => window.__mapBridge(method, payload);
    });
    await loadSources(group.sources);
    assert.equal(requests, 0);
    checks.push('project_open_is_lazy_no_hidden_layer_rendering');
    await showSources(group.sources);
    const alignment = await page.evaluate(() => {
      const images = [...document.querySelectorAll('#map-data-layers img')];
      return {images: images.map(image => ({width: image.naturalWidth, height: image.naturalHeight, url: image.src,
        rectangle: JSON.stringify(image.getBoundingClientRect().toJSON())}))};
    });
    assert.equal(evidence.checks.find(check => check.name === 'china_usa_vector_footprints_are_separate').evidence.overlapping_pixels, 0);
    assert.equal(alignment.images.length, 2);
    assert.equal(alignment.images[0].rectangle, alignment.images[1].rectangle);
    assert(alignment.images.every(image => image.width === 1024 && image.height === 700));
    assert(alignment.images.every(image => image.url.includes('/previews/map/')));
    checks.push('real_decoded_pngs_share_grid_without_false_country_overlap');
    await page.screenshot({path: path.join(output, 'china-usa-separated-zh.png'), fullPage: true});
    await page.locator('#map-layer-list input').nth(1).uncheck();
    await page.waitForFunction(() => state.map.preview?.layers.length === 1, null, {timeout: 180000});
    assert.equal(await page.locator('#map-data-layers img').count(), 1);
    await page.locator('#map-layer-list input').first().uncheck();
    assert.equal(await page.locator('#map-data-layers img').count(), 0);
    assert(await page.locator('#map-placeholder').isVisible());
    checks.push('uncheck_recomputes_extent_and_empty_selection_clears_images');
    await showSources(evidence.fixtures.rasters.sources);
    const rasterRects = await page.locator('#map-data-layers img').evaluateAll(images => images.map(image => JSON.stringify(image.getBoundingClientRect().toJSON())));
    assert.equal(rasterRects[0], rasterRects[1]);
    checks.push('raster_css_uses_same_geographic_canvas');
    await showSources(evidence.fixtures.real.sources);
    await page.screenshot({path: path.join(output, 'real-wuhan-usa-georeferenced.png'), fullPage: true});
    checks.push('actual_wuhan_raster_and_usa_geojson_display');
    await loadSources(evidence.fixtures.missing_crs.sources);
    await page.evaluate(id => openData(id), evidence.fixtures.missing_crs.sources[0].id);
    await page.waitForFunction(() => Boolean(state.map.error), null, {timeout: 180000});
    assert.equal(await page.locator('#map-data-layers img').count(), 0);
    assert((await page.locator('#map-status').textContent()).includes('坐标系'));
    checks.push('missing_crs_shows_error_without_stale_centered_preview');
    await showSources(group.sources);
    await page.evaluate(() => {
      window.realMapRequest = desktopRequest;
      desktopRequest = (method, payload) => method === 'mapPreview' ? Promise.reject(new Error('test preview failure')) : window.realMapRequest(method, payload);
    });
    await page.locator('#map-retry').click();
    await page.waitForFunction(() => state.map.error.includes('test preview failure'));
    assert.equal(await page.locator('#map-data-layers img').count(), 0);
    await page.evaluate(() => {desktopRequest = window.realMapRequest;});
    await page.locator('#map-retry').click();
    await page.waitForFunction(() => Boolean(state.map.preview), null, {timeout: 180000});
    checks.push('explicit_failure_and_refresh_recovery');
    await page.evaluate(preview => {
      const original = desktopRequest;let delayed = true;
      desktopRequest = (method, payload) => {
        if (method === 'mapPreview' && delayed) {delayed = false;return new Promise(resolve => {window.releaseOldMap = () => resolve({...preview, key: 'old-response'});});}
        return original(method, payload);
      };
    }, group.preview);
    await page.locator('#map-retry').click();
    await page.locator('#map-layer-list input').nth(1).uncheck();
    await page.waitForFunction(() => state.map.preview?.layers.length === 1, null, {timeout: 180000});
    await page.evaluate(() => window.releaseOldMap());
    await page.waitForTimeout(100);
    assert.equal(await page.evaluate(() => state.map.preview.layers.length), 1);
    assert.notEqual(await page.evaluate(() => state.map.preview.key), 'old-response');
    checks.push('late_response_cannot_replace_new_layer_selection');
    await page.evaluate(() => {desktopRequest = window.realMapRequest;changeLanguage('en');});
    await page.waitForTimeout(50);
    assert.equal(await page.locator('#map-layer-count').textContent(), 'Visible Map Layers · 1');
    assert.equal(await page.evaluate(() => translateValue('连接键 / state_id')), 'Join Key / state_id');
    assert.equal(await page.evaluate(() => translateValue('请选择两份空间数据用于拉帘对比')), 'Select two spatial datasets for swipe comparison');
    assert((await page.locator('#map-status').textContent()).startsWith('Visible layers share one CRS'));
    await page.evaluate(() => setStatus('项目已加载'));
    assert.equal(await page.locator('#status-label').textContent(), 'Project loaded.');
    checks.push('english_phrases_are_not_fragmented_and_slash_labels_preserved');
    await page.evaluate(() => {
      const element = document.createElement('p');element.id = 'language-regression';element.hidden = true;element.textContent = '当前地图图层 · 2';element.title = '参考数据';document.body.append(element);
    });
    await page.waitForFunction(() => document.querySelector('#language-regression').textContent === 'Visible Map Layers · 2');
    await page.evaluate(() => {const element = document.querySelector('#language-regression');element.firstChild.nodeValue = '当前地图图层 · 3';element.title = '比较数据';});
    await page.waitForFunction(() => document.querySelector('#language-regression').textContent === 'Visible Map Layers · 3');
    assert.equal(await page.locator('#language-regression').getAttribute('title'), 'Comparison Dataset');
    await page.evaluate(() => changeLanguage('zh-CN'));
    assert.equal(await page.locator('#language-regression').textContent(), '当前地图图层 · 3');
    assert.equal(await page.locator('#language-regression').getAttribute('title'), '比较数据');
    assert.equal(await page.locator('#status-label').textContent(), '项目已加载');
    checks.push('dynamic_text_attributes_and_language_roundtrip_keep_latest_values');
    await page.evaluate(() => {
      state.runs = [{id: 'language-check', taskName: '参考数据_中文.gpkg', kind: 'attribute', status: 'success', result: {
        metrics_by_pair: {'reference_area_km2_vs_comparison_area_km2': {samples: 49, dropped: 0, local_r2_median: .9993, lmae_median: 1728.3111, coefficient_median: .9835}}
      }}];state.activeReportId = 'language-check';openDocument('report');changeLanguage('en');
    });
    await page.waitForTimeout(50);
    const labels = await page.locator('.report-metric small').allTextContents();
    assert(labels.includes('Local R² (median)') && labels.includes('Valid Samples') && labels.includes('Local MAE (median)'));
    assert.equal(await page.locator('#report-summary h2').textContent(), 'reference_area_km2_vs_comparison_area_km2');
    assert.equal(await page.locator('#report-status').textContent(), 'Run Succeeded');
    assert((await page.locator('#report-run-title').textContent()).startsWith('参考数据_中文.gpkg'));
    await page.screenshot({path: path.join(output, 'english-report-metrics.png'), fullPage: true});
    checks.push('localized_metric_labels_preserve_original_field_identifiers');
    await page.evaluate(() => {openDocument('preprocess');changeLanguage('en');});
    await page.waitForTimeout(50);
    const untranslated = await page.evaluate(() => [...document.querySelectorAll('#page-preprocess *, #agent-panel *')]
      .filter(element => element.getClientRects().length && !element.closest('[translate="no"]'))
      .flatMap(element => [...element.childNodes].filter(node => node.nodeType === 3 && /[\u3400-\u9fff]/.test(node.nodeValue)).map(node => node.nodeValue.trim())).filter(Boolean));
    assert.deepEqual(untranslated, []);
    assert((await page.evaluate(() => getComputedStyle(document.querySelector('#page-preprocess')).fontFamily)).includes('Segoe UI'));
    checks.push('english_preprocessing_descriptions_and_font_are_consistent');
    await page.screenshot({path: path.join(output, 'english-preprocessing.png'), fullPage: true});
    await page.evaluate(() => {document.querySelector('#language-regression').remove();});
    assert.deepEqual(errors, []);
    checks.push('zero_frontend_runtime_errors');
    fs.writeFileSync(path.join(output, 'ui-results.json'), JSON.stringify({status: 'pass', checks, errors,
      browser: await browser.version(), note: 'Local frontend automated with Chrome; real Python mapPreview calls and actual PNG decoding; native WebView2 packaging validated separately.'}, null, 2));
    console.log('PASS', checks.length, 'map/language UI checks');
  } catch (error) {
    fs.writeFileSync(path.join(output, 'ui-failure.json'), JSON.stringify({error: error.stack, checks, errors}, null, 2));
    throw error;
  } finally {
    await browser.close();
  }
}

main().catch(error => {console.error(error);process.exitCode = 1;});
