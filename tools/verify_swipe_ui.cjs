const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {execFile} = require('node:child_process');
const {pathToFileURL} = require('node:url');
const {chromium} = require(process.env.SAME_PLAYWRIGHT_MODULE || 'playwright');

async function main() {
  const root = path.resolve(__dirname, '..');
  const evidencePath = path.resolve(process.argv[2]);
  const evidence = JSON.parse(fs.readFileSync(evidencePath, 'utf8'));
  const output = path.dirname(evidencePath);
  const resultsRoot = path.join(evidence.project, 'results');
  const python = path.join(root, '.venv', 'Scripts', 'python.exe');
  const checks = [];
  const errors = [];
  let importCount = 0;
  let previewCount = 0;
  function bridge(operation, payload) {
    return new Promise((resolve, reject) => {
      const child = execFile(python, ['-X', 'utf8', path.join(root, 'client_bridge.py'), operation],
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
  }
  const browser = await chromium.launch({channel: 'chrome', headless: true});
  const page = await browser.newPage({viewport: {width: 1540, height: 1000}});
  page.on('pageerror', error => errors.push(error.message));
  try {
    await page.route('https://same-results.local/**', async route => {
      const relative = decodeURIComponent(new URL(route.request().url()).pathname).replace(/^\/+/, '');
      const file = path.resolve(resultsRoot, relative);
      assert(file.startsWith(resultsRoot + path.sep));
      await route.fulfill({status: 200, contentType: 'image/png', body: fs.readFileSync(file)});
    });
    await page.exposeFunction('__swipeBridge', async (method, payload) => {
      if (method === 'import') {
        const selected = importCount++ === 0 ? evidence.fixtures.raster : evidence.fixtures.vector;
        return bridge('import', {paths: selected.sources.map(source => source.path)});
      }
      if (method === 'swipePreview') {previewCount++; return bridge(method, {task: payload});}
      if (method === 'save') return {saved: true};
      if (method === 'rasterPreview' || method === 'vectorPreview') {
        const group = method === 'rasterPreview' ? evidence.fixtures.raster : evidence.fixtures.vector;
        const index = group.sources.findIndex(source => source.id === payload.id);
        return group.preview.layers[index < 0 ? 0 : index];
      }
      return {};
    });
    await page.goto(pathToFileURL(path.join(root, 'wwwroot', '工作台预览.html')).href);
    await page.waitForFunction(() => typeof loadProjectState === 'function');
    await page.evaluate(({project, sources}) => {
      window.chrome.webview = {postMessage() {}};
      desktopRequest = (method, payload) => window.__swipeBridge(method, payload);
      loadProjectState({project: '按需加载验收', projectLocation: project, data: sources});
    }, {project: evidence.project, sources: evidence.fixtures.raster.sources});
    assert.equal(previewCount, 0, 'Opening a project eagerly started spatial warping');
    checks.push('lazy_preview_no_warp_when_opening_project');
    await page.evaluate(project => {
      loadProjectState({project: '真实拉帘验收', projectLocation: project, data: []});
      activateSection('visual', true);
    }, evidence.project);
    assert.equal(await page.locator('#swipe-map .map-polygons').count(), 0);
    assert(await page.locator('#swipe-status').isVisible());
    assert(await page.locator('#swipe-position').isDisabled());
    checks.push('empty_state_without_demo_geometry');
    await page.locator('#visual-import').click();
    await page.waitForFunction(() => state.visual.ready, null, {timeout: 120000});
    assert(await page.locator('#page-visual').isVisible());
    assert.equal(await page.locator('#visual-a option').count(), 3);
    const images = await page.locator('#swipe-map img').evaluateAll(images => images.map(image => ({width: image.naturalWidth, height: image.naturalHeight, src: image.src})));
    assert(images.every(image => image.width === 1024 && image.height === 700 && image.src.includes('/previews/swipe/')));
    checks.push('import_real_wuhan_rasters_and_decode_backend_images');
    const range = await page.locator('#swipe-position').boundingBox();
    await page.mouse.move(range.x + range.width * .25, range.y + range.height / 2);
    await page.mouse.down();
    await page.mouse.move(range.x + range.width * .7, range.y + range.height / 2, {steps: 8});
    await page.mouse.up();
    const split = await page.evaluate(() => ({position: state.visual.position, left: document.querySelector('#swipe-layer-a').style.clipPath, right: document.querySelector('#swipe-layer-b').style.clipPath}));
    assert(split.position > 60 && split.position < 80);
    assert(split.left.includes('%') && split.right.includes('%'));
    await page.locator('#swipe-reset').click();
    assert.equal(await page.locator('#swipe-position').inputValue(), '50');
    checks.push('pointer_swipe_and_complementary_clipping_reset');
    await page.locator('#swipe-extent').click();
    await page.waitForFunction(() => state.visual.ready);
    assert((await page.locator('#swipe-note').textContent()).includes('联合范围'));
    checks.push('real_common_extent_reload');
    await page.screenshot({path: path.join(output, 'swipe-real-rasters.png'), fullPage: true});
    await page.locator('#visual-import').click();
    await page.waitForFunction(() => state.visual.ready && document.querySelector('#visual-kind').value === 'vector', null, {timeout: 120000});
    const vectorOptions = await page.locator('#visual-a option').allTextContents();
    assert(vectorOptions.some(name => name.endsWith('.geojson')) && vectorOptions.some(name => name.endsWith('.kml')));
    assert(vectorOptions.every(name => !name.endsWith('.csv') && !name.endsWith('.tif')));
    assert((await page.locator('#swipe-caption').textContent()).includes('.kml'));
    checks.push('import_real_geojson_kml_attributes_as_spatial_layers');
    await page.screenshot({path: path.join(output, 'swipe-real-vectors.png'), fullPage: true});
    await page.evaluate(() => {
      window.__realSwipeRequest = desktopRequest;
      desktopRequest = (method, payload) => method === 'swipePreview' ? Promise.reject(new Error('验收用加载错误')) : window.__realSwipeRequest(method, payload);
      state.visual.previewKey = ''; drawSwipe();
    });
    await page.waitForFunction(() => document.querySelector('#swipe-status').textContent.includes('验收用加载错误'));
    assert(await page.locator('#swipe-position').isDisabled());
    assert(await page.locator('#swipe-image-a').isHidden());
    await page.evaluate(() => {desktopRequest = window.__realSwipeRequest;});
    await page.locator('#swipe-retry').click();
    await page.waitForFunction(() => state.visual.ready, null, {timeout: 120000});
    checks.push('explicit_failure_no_stale_images_and_retry');
    await page.evaluate(() => {
      const original = desktopRequest;
      let first = true;
      desktopRequest = (method, payload) => {
        if (method === 'swipePreview' && first) {
          first = false;
          return new Promise((resolve, reject) => original(method, payload).then(value => {window.__releaseOldSwipe = () => resolve(value);}, reject));
        }
        return original(method, payload);
      };
      state.visual.previewKey = ''; drawSwipe();
      document.querySelector('#visual-kind').value = 'raster'; renderVisualSources();
    });
    await page.waitForFunction(() => state.visual.ready && typeof window.__releaseOldSwipe === 'function', null, {timeout: 120000});
    const key = await page.locator('#swipe-map').getAttribute('data-preview-key');
    await page.evaluate(() => window.__releaseOldSwipe());
    await page.waitForTimeout(150);
    assert.equal(await page.locator('#swipe-map').getAttribute('data-preview-key'), key);
    checks.push('late_response_cannot_replace_new_selection');
    assert.deepEqual(errors, []);
    const result = {status: 'PASS', checks, errors, browser: await browser.version(), nativeDialog: 'File choice simulated; actual Python import and preview APIs and PNG decoding exercised.'};
    fs.writeFileSync(path.join(output, 'ui-results.json'), JSON.stringify(result, null, 2));
    console.log(JSON.stringify(result, null, 2));
  } finally {await browser.close();}
}

main().catch(error => {console.error(error); process.exitCode = 1;});
