const assert = require('node:assert/strict');
const { execFileSync } = require('node:child_process');
const { realpathSync } = require('node:fs');
const { createServer } = require('node:http');
const { createRequire } = require('node:module');

const cli = realpathSync(execFileSync('mise', ['which', 'playwright'], { encoding: 'utf8' }).trim());
const { chromium, firefox, webkit, request } = createRequire(cli)('@playwright/test');

async function main() {
  for (const [name, browserType] of Object.entries({ chromium, firefox, webkit })) {
    const browser = await browserType.launch({ headless: true });
    try {
      const page = await browser.newPage();
      await page.setContent(`<title>Testing image</title>
        <button onclick="document.querySelector('#status').textContent = 'ready'">Run</button>
        <p id="status">waiting</p>`);
      await page.getByRole('button', { name: 'Run' }).click();
      assert.equal(await page.title(), 'Testing image');
      assert.equal(await page.locator('#status').innerText(), 'ready');
      console.log(`ok: ${name} browser`);
    } finally {
      await browser.close();
    }
  }

  const server = createServer((_req, response) => {
    response.writeHead(200, { 'content-type': 'application/json' });
    response.end(JSON.stringify({ ok: true }));
  });
  await new Promise((resolve, reject) => {
    server.once('error', reject);
    server.listen(0, '127.0.0.1', resolve);
  });
  let api;
  try {
    api = await request.newContext();
    const response = await api.get(`http://127.0.0.1:${server.address().port}/health`);
    assert.equal(response.status(), 200);
    assert.deepEqual(await response.json(), { ok: true });
    console.log('ok: HTTP API request and JSON assertions');
  } finally {
    try {
      if (api) await api.dispose();
    } finally {
      await new Promise((resolve, reject) => server.close(error => error ? reject(error) : resolve()));
    }
  }
}

main().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
