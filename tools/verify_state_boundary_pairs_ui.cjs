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
  const manifest = JSON.parse(fs.readFileSync(path.join(output, 'source-manifest.json'), 'utf8'));
  const sources = new Map(manifest.map(item => [item.id, item.path]));
  const checks = [];
  const errors = [];
  const screenshots = [];
  let current;
  let inputs;
  let previewCount = 0;
  const bridge = (operation, payload) => new Promise((resolve, reject) => {
    const child = execFile(path.join(root, '.venv', 'Scripts', 'python.exe'),
      ['-X', 'utf8', path.join(root, 'client_bridge.py'), operation],
      {cwd: root, encoding: 'utf8', timeout: 180000,
        env: {...process.env, OPENBLAS_NUM_THREADS: '1', OMP_NUM_THREADS: '1'}},
      (error, stdout, stderr) => {
        if (error) return reject(new Error(stderr || error.message));
        try {
          const response = JSON.parse(stdout);
          if (response.error) reject(new Error(response.error)); else resolve(response);
        } catch (error) {reject(error);}
      });
    child.stdin.end(JSON.stringify({project: current.project, ...payload}));
  });
  const browser = await chromium.launch({channel: 'chrome', headless: true});
  const page = await browser.newPage({viewport: {width: 1540, height: 1000}});
  page.on('pageerror', error => errors.push(error.message));
  try {
    await page.route('https://same-results.local/**', async route => {
      const results = path.resolve(current.project, 'results');
      const relative = decodeURIComponent(new URL(route.request().url()).pathname).replace(/^\/+/, '');
      const file = path.resolve(results, relative);
      assert(file.startsWith(results + path.sep));
      await route.fulfill({status: 200, contentType: 'image/png', body: fs.readFileSync(file)});
    });
    await page.exposeFunction('__pairBridge', async (method, payload) => {
      if (method === 'import') return bridge('import', {paths: inputs});
      if (method === 'swipePreview') {previewCount++; return bridge(method, {task: payload});}
      if (method === 'save') return {saved: true};
      if (method === 'vectorPreview') return current.prepared_preview.layers[0];
      return {};
    });
    for (const pair of evidence.pairs) {
      current = pair;
      const loaded = JSON.parse(fs.readFileSync(path.join(output, pair.pair, 'reloaded-project.json'), 'utf8'));
      await page.goto(pathToFileURL(path.join(root, 'wwwroot', '工作台预览.html')).href);
      await page.waitForFunction(() => typeof loadProjectState === 'function');
      const before = previewCount;
      await page.evaluate(project => {
        window.chrome.webview = {postMessage() {}};
        desktopRequest = (method, payload) => window.__pairBridge(method, payload);
        loadProjectState({...project, data: []});
      }, loaded);
      assert.equal(previewCount, before);
      checks.push(pair.pair + ': opening_saved_project_does_not_start_swipe');
      for (const mode of ['raw', 'prepared']) {
        inputs = pair.sources.map(source => mode === 'raw' ? sources.get(source.id) : source.prepared_path);
        await page.evaluate(project => {
          loadProjectState({...project, data: []});
          activateSection('visual', true);
        }, loaded);
        await page.locator('#visual-import').click();
        await page.waitForFunction(() => state.visual.ready, null, {timeout: 180000});
        assert.equal(await page.locator('#visual-kind').inputValue(), 'vector');
        assert.equal(await page.locator('#visual-a option').count(), 3);
        const images = await page.locator('#swipe-map img').evaluateAll(elements => elements.map(image =>
          ({width: image.naturalWidth, height: image.naturalHeight, src: image.src})));
        assert.equal(images.length, 2);
        assert(images.every(image => image.width === 1024 && image.height === 700 && image.src.includes('/previews/swipe/')));
        const data = await page.evaluate(() => state.data.map(source => ({kind: source.kind, hasGeometry: source.hasGeometry})));
        assert(data.every(source => source.kind === 'attribute' && source.hasGeometry));
        assert.equal(await page.locator('#swipe-map .map-polygons').count(), 0);
        checks.push(pair.pair + ':' + mode + ': real_import_decode_and_attribute_classification');
        const range = await page.locator('#swipe-position').boundingBox();
        await page.mouse.move(range.x + range.width * .3, range.y + range.height / 2);
        await page.mouse.down();
        await page.mouse.move(range.x + range.width * .72, range.y + range.height / 2, {steps: 8});
        await page.mouse.up();
        const split = await page.evaluate(() => ({position: state.visual.position,
          left: document.querySelector('#swipe-layer-a').style.clipPath,
          right: document.querySelector('#swipe-layer-b').style.clipPath}));
        assert(split.position > 65 && split.position < 80);
        assert(split.left.includes('%') && split.right.includes('%'));
        await page.locator('#swipe-reset').click();
        assert.equal(await page.locator('#swipe-position').inputValue(), '50');
        const screenshot = path.join(output, pair.pair + '-' + mode + '-swipe.png');
        await page.screenshot({path: screenshot, fullPage: true});
        screenshots.push(screenshot);
        checks.push(pair.pair + ':' + mode + ': mouse_drag_and_reset');
      }
    }
    assert.deepEqual(errors, []);
    checks.push('no_frontend_page_errors');
    fs.writeFileSync(path.join(output, 'ui-results.json'), JSON.stringify({status: 'pass', checks, pageErrors: errors,
      screenshots, note: '真实前端与Python入口；仅模拟原生文件选择返回值，不宣称自动操作Windows文件对话框。'}, null, 2));
    console.log('PASS', checks.length, 'UI checks; 4 real-data screenshots; zero page errors');
  } catch (error) {
    fs.writeFileSync(path.join(output, 'ui-failure.json'), JSON.stringify({error: error.stack, checks, pageErrors: errors}, null, 2));
    throw error;
  } finally {
    await browser.close();
  }
}

main().catch(error => {console.error(error); process.exitCode = 1;});
