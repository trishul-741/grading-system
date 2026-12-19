const assert = require('node:assert/strict');
const path = require('node:path');
const { chromium } = require('../frontend/node_modules/@playwright/test');

const objectiveId = '64687952-ea7b-4ec5-baf2-92def1875a7d';
const llmId = '98abe62c-cf36-4d27-85e6-a1b43acf05eb';
const workflow = {
  finalized: false,
  engines: [
    { engine: 'OBJECTIVE', required: false, configured: true, worker_status: 'UNKNOWN', can_queue: false, blockers: ['This engine is not required by the current rubric.'], latest_run: { id: objectiveId, status: 'COMPLETED' } },
    { engine: 'LLM', required: true, configured: true, worker_status: 'UNKNOWN', can_queue: true, blockers: [], latest_run: { id: llmId, status: 'FAILED' } },
  ],
  note: 'Review the evidence before finalizing the grade.',
};

const markup = `<!doctype html>
<html lang="en" data-theme="dark"><head><meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="stylesheet" href="/src/styles.css"><link rel="stylesheet" href="/src/polish.css">
<script type="module">
import RefreshRuntime from '/@react-refresh';
RefreshRuntime.injectIntoGlobalHook(window);
window.$RefreshReg$ = () => {};
window.$RefreshSig$ = () => type => type;
window.__vite_plugin_react_preamble_installed__ = true;
</script></head>
<body><main id="preview" style="max-width:1080px;margin:0 auto;padding:24px"></main>
<script type="module">
import React from '/node_modules/.vite/deps/react.js';
import ReactDOM from '/node_modules/.vite/deps/react-dom_client.js';
import { BrowserRouter } from '/node_modules/.vite/deps/react-router-dom.js';
import { QueryClient, QueryClientProvider } from '/node_modules/.vite/deps/@tanstack_react-query.js';
import { GradingWorkflow } from '/src/GradingWorkflow.tsx';
import { SessionContext } from '/src/ui.tsx';
const h = React.createElement;
const client = new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}});
ReactDOM.createRoot(document.getElementById('preview')).render(
  h(QueryClientProvider,{client},h(BrowserRouter,null,
    h(SessionContext.Provider,{value:{user:{role:'INSTRUCTOR'},demo:false,logout:()=>{}}},
      h(GradingWorkflow,{assignmentId:'layout-test',submissionId:'layout-test',onOpenRun:(engine,id)=>{window.openedRun={engine,id};}})))));
</script></body></html>`;

async function main() {
  const browser = await chromium.launch({ executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe', headless: true });
  try {
    const page = await browser.newPage({ viewport: { width: 1200, height: 900 }, reducedMotion: 'reduce' });
    const errors = [];
    let queuedEngine;
    page.on('pageerror', error => { errors.push(error.message); console.error('Browser error', error.message); });
    const uiModule = await (await page.request.get('http://127.0.0.1:5173/src/ui.tsx')).text();
    const dependencyVersion = uiModule.match(/react\.js\?v=([^"']+)/)[1];
    const previewMarkup = markup.replace(/(\/node_modules\/\.vite\/deps\/[^']+\.js)'/g, `$1?v=${dependencyVersion}'`);
    await page.route('**/workflow-preview', route => route.fulfill({ contentType: 'text/html', body: previewMarkup }));
    await page.route('**/api/assignments/layout-test/submissions/layout-test/grading-workflow', route => route.fulfill({ json: workflow }));
    await page.route('**/grading-workflow/dispatch', route => {
      queuedEngine = route.request().postDataJSON().engine;
      return route.fulfill({ json: { run_id: 'preview-queued-run' } });
    });
    await page.goto('http://127.0.0.1:5173/workflow-preview');
    await page.getByRole('heading', { name: 'Objective execution' }).waitFor();
    const cards = page.locator('.engine-card');
    assert.equal(await cards.count(), 2);
    assert.equal(await page.getByRole('button', { name: 'Queue objective tests' }).isDisabled(), true);
    assert.equal(await page.getByRole('button', { name: 'Queue LLM evaluation' }).isEnabled(), true);
    assert.equal(await page.getByText(objectiveId, { exact: true }).isVisible(), false);
    await cards.first().locator('summary').focus();
    await page.keyboard.press('Enter');
    assert.equal(await page.getByText(objectiveId, { exact: true }).isVisible(), true);
    await page.keyboard.press('Enter');
    await cards.nth(1).getByRole('button', { name: 'View run and evidence' }).click();
    assert.deepEqual(await page.evaluate(() => window.openedRun), { engine: 'llm', id: llmId });
    await page.getByRole('button', { name: 'Queue LLM evaluation' }).click();
    await page.waitForFunction(() => window.openedRun?.id === 'preview-queued-run');
    assert.equal(queuedEngine, 'LLM');

    for (const theme of ['dark', 'light']) {
      await page.evaluate(value => document.documentElement.dataset.theme = value, theme);
      for (const width of [1200, 960, 768, 390, 320]) {
        await page.setViewportSize({ width, height: 1000 });
        await page.mouse.move(0, 0);
        const layout = await page.evaluate(() => {
          const cards = [...document.querySelectorAll('.engine-card')];
          const buttons = cards.map(card => card.querySelector('.engine-card-actions .button').getBoundingClientRect());
          return {
            overflow: document.documentElement.scrollWidth > window.innerWidth,
            columns: getComputedStyle(document.querySelector('.workflow-engines')).gridTemplateColumns.split(' ').length,
            buttonDifference: Math.abs(buttons[0].y - buttons[1].y),
          };
        });
        assert.equal(layout.overflow, false, `${theme} ${width}px horizontal overflow`);
        assert.equal(layout.columns, width <= 760 ? 1 : 2);
        if (width > 760) assert.ok(layout.buttonDifference < 1, 'Card actions must align');
        if (width === 1200 || width === 390) {
          await page.screenshot({ path: path.join(__dirname, `workflow-${theme}-${width}.png`), fullPage: true });
        }
      }
    }

    workflow.engines[0].latest_run = null;
    workflow.engines[0].configured = false;
    workflow.engines[0].worker_status = 'OFFLINE';
    workflow.engines[0].blockers = ['Configuration is unavailable.', 'Worker configuration must be checked before queueing.'];
    workflow.engines[1].latest_run.status = 'QUEUED';
    workflow.engines[1].can_queue = false;
    await page.reload();
    await page.getByText('No run recorded.').waitFor();
    assert.equal(await page.getByText('Offline', { exact: true }).isVisible(), true);
    assert.equal(await page.getByText('Unavailable', { exact: true }).isVisible(), true);
    assert.equal(await page.getByText('Queued', { exact: true }).isVisible(), true);
    assert.equal(await page.getByRole('button', { name: 'Queue LLM evaluation' }).isDisabled(), true);
    assert.deepEqual(errors, []);
    console.log('PASS workflow cards, keyboard details, evidence navigation, queue dispatch, empty/unavailable/queued states, and ten responsive theme layouts');
  } finally {
    await browser.close();
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
