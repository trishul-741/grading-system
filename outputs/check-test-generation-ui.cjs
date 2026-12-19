const assert = require('node:assert/strict');
const path = require('node:path');
const { chromium } = require('../frontend/node_modules/@playwright/test');

async function main() {
  const browser = await chromium.launch({ executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe', headless: true });
  try {
    const page = await browser.newPage({ viewport: { width: 1200, height: 1000 }, reducedMotion: 'reduce' });
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    const module = await (await page.request.get('http://127.0.0.1:5173/src/ui.tsx')).text();
    const version = module.match(/react\.js\?v=([^"']+)/)[1];
    let jobs = [];
    let hasReference = false;
    let submitted;
    let tests = [];
    const html = `<!doctype html><html lang="en" data-theme="dark"><head><meta name="viewport" content="width=device-width, initial-scale=1">
      <link rel="stylesheet" href="/src/styles.css"><link rel="stylesheet" href="/src/polish.css">
      <script type="module">import R from '/@react-refresh';R.injectIntoGlobalHook(window);window.$RefreshReg$=()=>{};window.$RefreshSig$=()=>type=>type;window.__vite_plugin_react_preamble_installed__=true;</script></head>
      <body><main id="preview" style="max-width:1100px;margin:0 auto;padding:24px"></main><script type="module">
      import React from '/node_modules/.vite/deps/react.js?v=${version}';
      import ReactDOM from '/node_modules/.vite/deps/react-dom_client.js?v=${version}';
      import { BrowserRouter } from '/node_modules/.vite/deps/react-router-dom.js?v=${version}';
      import { QueryClient, QueryClientProvider } from '/node_modules/.vite/deps/@tanstack_react-query.js?v=${version}';
      import { TestGeneration } from '/src/TestGeneration.tsx';
      import { SessionContext } from '/src/ui.tsx';
      const h=React.createElement;
      ReactDOM.createRoot(document.getElementById('preview')).render(h(QueryClientProvider,{client:new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}})},h(BrowserRouter,null,h(SessionContext.Provider,{value:{user:{id:'owner',role:'INSTRUCTOR'},demo:false}},h(TestGeneration,{assignment:{id:'fixture',created_by:'owner',language:'CPP'}})))));
      </script></body></html>`;
    await page.route('**/generation-preview', route => route.fulfill({ contentType: 'text/html', body: html }));
    await page.route('**/api/**', route => {
      const request = route.request();
      if (request.url().endsWith('/reference-solution/')) return hasReference
        ? route.fulfill({ json: { id: 'reference', source_code: 'private-reference' } })
        : route.fulfill({ status: 404, json: { detail: 'No reference solution' } });
      if (request.url().endsWith('/test-generation/')) {
        if (request.method() === 'POST') {
          submitted = request.postDataJSON();
          jobs = [{ id: 'job', status: 'QUEUED', attempt_count: 0, generated_test_ids: [], skipped_duplicates: 0 }];
          return route.fulfill({ status: 202, json: jobs[0] });
        }
        return route.fulfill({ json: jobs });
      }
      if (request.url().endsWith('/tests/')) return route.fulfill({ json: tests });
      if (request.url().endsWith('/tests/case-1/approve')) {
        tests = tests.map(test => test.id === 'case-1' ? { ...test, status: 'APPROVED' } : test);
        return route.fulfill({ json: tests[0] });
      }
      return route.fulfill({ status: 404, json: { detail: 'Unexpected request' } });
    });
    await page.goto('http://127.0.0.1:5173/generation-preview');
    await page.getByRole('button', { name: 'Generate test cases', exact: true }).click();
    await page.getByText(/Add an instructor reference solution/).waitFor();
    assert.equal(await page.getByRole('button', { name: 'Queue test generation' }).count(), 0);
    await page.getByRole('button', { name: 'Close dialog' }).click();
    hasReference = true;
    await page.reload();
    await page.getByRole('button', { name: 'Generate test cases', exact: true }).click();
    await page.getByLabel('Number of test cases').fill('3');
    await page.getByLabel('Additional instructions').fill('Include zeros and negative numbers.');
    await page.screenshot({ path: path.join(__dirname, 'test-generation-form.png'), fullPage: true });
    await page.setViewportSize({ width: 390, height: 1000 });
    await page.screenshot({ path: path.join(__dirname, 'test-generation-form-mobile.png'), fullPage: true });
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false);
    await page.getByRole('button', { name: 'Queue test generation' }).click();
    await page.getByText(/Waiting for the test-generation worker/).waitFor();
    assert.equal(submitted.count, 3);
    assert.deepEqual(submitted.categories, ['NORMAL', 'EDGE', 'BOUNDARY']);
    assert.equal(submitted.instructions, 'Include zeros and negative numbers.');
    assert.match(submitted.request_id, /^[0-9a-f-]{36}$/);
    assert.equal(await page.getByRole('button', { name: 'Generate test cases', exact: true }).isDisabled(), true);
    jobs = [{ ...jobs[0], status: 'COMPLETED', attempt_count: 1, generated_test_ids: ['case-1', 'case-2', 'case-3'] }];
    tests = [{ id: 'case-1', input: '3\n1 2 3\n', expected_output: '6\n', category: 'NORMAL', source: 'LLM', visibility: 'HIDDEN', status: 'VALIDATED' }];
    await page.getByText(/3 tests were generated/).waitFor({ timeout: 12000 });
    await page.getByText('Awaiting instructor approval (1)').waitFor();
    await page.getByRole('button', { name: 'Approve' }).click();
    await page.getByText('Awaiting instructor approval (0)').waitFor();
    assert.equal(await page.getByRole('button', { name: 'Generate test cases', exact: true }).isEnabled(), true);
    assert.deepEqual(errors, []);
    console.log('PASS missing reference, generation controls, queued status, background polling, pending approval, and mobile layout');
  } finally { await browser.close(); }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
