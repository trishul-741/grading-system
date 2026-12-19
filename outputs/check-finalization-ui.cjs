const assert = require('node:assert/strict');
const path = require('node:path');
const { chromium } = require('../frontend/node_modules/@playwright/test');

const assignment = { id: 'approval-test', created_by: 'owner', title: 'Product Except Self' };
const readiness = {
  configuration_version: 11, aggregation_approval: null,
  engines: ['OBJECTIVE', 'LLM'].map(engine => ({ engine, required: true, latest_run: { id: engine === 'LLM' ? 'e38e1269-1889-40cd-a390-fbb447db31a8' : 'bd5b7465-c15d-472e-aec8-6d38d8136165', status: 'COMPLETED', configuration_version: 11 } })),
};
const rubrics = [
  { id: 'correctness', criterion: 'Functional correctness', description: 'Output correctness on the approved tests.', evaluation_type: 'TEST', weight: 60 },
  { id: 'complexity', criterion: 'Time complexity', description: 'Overall asymptotic time complexity.', evaluation_type: 'LLM', weight: 20 },
  { id: 'division', criterion: 'No-division requirement', description: 'Implementation avoids division.', evaluation_type: 'LLM', weight: 10 },
  { id: 'clarity', criterion: 'Readability', description: 'Naming and control-flow clarity.', evaluation_type: 'LLM', weight: 10 },
];

async function main() {
  const browser = await chromium.launch({ executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe', headless: true });
  try {
    const page = await browser.newPage({ viewport: { width: 1200, height: 1000 }, reducedMotion: 'reduce' });
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    const module = await (await page.request.get('http://127.0.0.1:5173/src/ui.tsx')).text();
    const version = module.match(/react\.js\?v=([^"']+)/)[1];
    let finalized = null;
    let receipt = null;
    let previewRequests = 0;
    let approvalBody;
    let submittedRuns;
    const html = `<!doctype html><html lang="en" data-theme="dark"><head><meta name="viewport" content="width=device-width, initial-scale=1">
      <link rel="stylesheet" href="/src/styles.css"><link rel="stylesheet" href="/src/polish.css">
      <script type="module">import R from '/@react-refresh';R.injectIntoGlobalHook(window);window.$RefreshReg$=()=>{};window.$RefreshSig$=()=>type=>type;window.__vite_plugin_react_preamble_installed__=true;</script></head>
      <body><main id="preview" style="max-width:1100px;margin:0 auto;padding:24px"></main><script type="module">
      import React from '/node_modules/.vite/deps/react.js?v=${version}';
      import ReactDOM from '/node_modules/.vite/deps/react-dom_client.js?v=${version}';
      import { BrowserRouter } from '/node_modules/.vite/deps/react-router-dom.js?v=${version}';
      import { QueryClient, QueryClientProvider } from '/node_modules/.vite/deps/@tanstack_react-query.js?v=${version}';
      import { GradeOutcome, AggregationSettings } from '/src/GradeManagement.tsx';
      import { SessionContext } from '/src/ui.tsx';
      const h=React.createElement;const assignment=${JSON.stringify(assignment)};
      const component=location.search.includes('mapping')?h(AggregationSettings,{assignment}):h(GradeOutcome,{assignment,submissionId:'submission'});
      ReactDOM.createRoot(document.getElementById('preview')).render(h(QueryClientProvider,{client:new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}})},h(BrowserRouter,null,h(SessionContext.Provider,{value:{user:{id:'owner',role:'INSTRUCTOR'},demo:false,logout:()=>{}}},component))));
      </script></body></html>`;
    await page.route('**/approval-preview*', route => route.fulfill({ contentType: 'text/html', body: html }));
    await page.route('**/api/**', route => {
      const request = route.request();
      const url = request.url();
      if (url.endsWith('/grading-workflow')) return route.fulfill({ json: readiness });
      if (url.endsWith('/final-grade/preview')) {
        previewRequests++;
        return route.fulfill({ json: {
          final_percentage: 99, configuration_version: 12,
          objective_run_id: readiness.engines[0].latest_run.id,
          llm_run_id: readiness.engines[1].latest_run.id,
          components: [{ source: 'OBJECTIVE', rubric_weight: 60, score_percentage: 100, weighted_contribution: 60 }, { source: 'LLM', rubric_weight: 40, score_percentage: 97.5, weighted_contribution: 39 }],
          checks: ['Rubric mapping approved', 'Required engines completed', 'Configuration and source verified', 'Rubric evidence sufficient', 'Human review requirements satisfied', 'Grading queue clear'],
        } });
      }
      if (url.endsWith('/final-grade/release')) {
        if (request.method() === 'POST') receipt = { id: 'release', released_at: '2026-12-11T10:01:00Z' };
        return receipt ? route.fulfill({ json: receipt }) : route.fulfill({ status: 404, json: { detail: 'Grade has not been released' } });
      }
      if (url.endsWith('/final-grade/')) {
        if (request.method() === 'POST') {
          submittedRuns = request.postDataJSON();
          finalized = { id: 'final', final_percentage: 99, configuration_version: 12, finalized_at: '2026-12-11T10:00:00Z' };
        }
        return finalized ? route.fulfill({ json: finalized }) : route.fulfill({ status: 404, json: { detail: 'No finalized grade' } });
      }
      if (url.endsWith('/rubrics/')) return route.fulfill({ json: rubrics });
      if (url.endsWith('/tests/')) return route.fulfill({ json: [{ id: 'public-1', status: 'APPROVED' }, { id: 'public-2', status: 'APPROVED' }] });
      if (url.endsWith('/grade-aggregation-approvals/')) {
        if (request.method() === 'POST') approvalBody = request.postDataJSON();
        return route.fulfill({ json: request.method() === 'POST' ? { id: 'approval', configuration_version: 12 } : [] });
      }
      return route.fulfill({ status: 404, json: { detail: 'Unexpected fixture request' } });
    });
    await page.goto('http://127.0.0.1:5173/approval-preview');
    await page.getByText('Approve the rubric-to-evidence mapping for configuration 11 before finalizing this grade.').waitFor();
    assert.equal(await page.getByRole('button', { name: 'Review and approve final grade', exact: true }).count(), 0);
    assert.equal(await page.getByRole('link', { name: 'Review and approve mapping' }).isVisible(), true);
    await page.screenshot({ path: path.join(__dirname, 'finalization-approval-required.png'), fullPage: true });
    readiness.configuration_version = 12;
    readiness.aggregation_approval = { id: 'approval', configuration_version: 12 };
    await page.reload();
    await page.getByText(/Run the required grading engines again for approved configuration 12/).waitFor();
    assert.equal(await page.getByRole('button', { name: 'Review and approve final grade', exact: true }).count(), 0);
    for (const engine of readiness.engines) engine.latest_run.configuration_version = 12;
    await page.reload();
    await page.getByRole('button', { name: 'Review and approve final grade', exact: true }).waitFor();
    assert.equal(await page.getByLabel('Objective run UUID').inputValue(), readiness.engines[0].latest_run.id);
    assert.equal(await page.getByLabel('LLM run UUID').inputValue(), readiness.engines[1].latest_run.id);
    await page.getByRole('button', { name: 'Review and approve final grade', exact: true }).click();
    await page.getByRole('heading', { name: 'Required checks passed' }).waitFor();
    assert.equal(previewRequests, 1);
    assert.equal(finalized, null);
    assert.equal(receipt, null);
    await page.screenshot({ path: path.join(__dirname, 'grade-approval-preview.png'), fullPage: true });
    await page.setViewportSize({ width: 390, height: 1000 });
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false);
    await page.screenshot({ path: path.join(__dirname, 'grade-approval-preview-mobile.png'), fullPage: true });
    await page.setViewportSize({ width: 1200, height: 1000 });
    await page.getByRole('button', { name: 'Approve final grade', exact: true }).click();
    await page.getByRole('button', { name: 'Release to student' }).waitFor();
    assert.deepEqual(submittedRuns, { objective_run_id: readiness.engines[0].latest_run.id, llm_run_id: readiness.engines[1].latest_run.id });
    assert.equal(receipt, null);
    await page.getByRole('button', { name: 'Release to student' }).click();
    await page.getByRole('button', { name: 'Confirm release' }).click();
    await page.getByText(/Released to the student/).waitFor();
    await page.reload();
    await page.getByText(/Released to the student/).waitFor();
    assert.equal(await page.getByRole('button', { name: 'Release to student' }).count(), 0);
    await page.goto('http://127.0.0.1:5173/approval-preview?mapping');
    await page.getByRole('button', { name: 'Approve current configuration' }).waitFor();
    assert.equal(await page.getByRole('checkbox').isChecked(), false);
    const fields = page.locator('input[name^="scope-"]');
    const scopes = await fields.evaluateAll(inputs => inputs.map(input => input.value));
    assert.equal(scopes.length, 4);
    assert.equal(new Set(scopes).size, 4);
    await page.setViewportSize({ width: 390, height: 1000 });
    await page.screenshot({ path: path.join(__dirname, 'aggregation-review-mobile.png'), fullPage: true });
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false);
    await page.getByRole('checkbox').check();
    await page.getByRole('button', { name: 'Approve current configuration' }).click();
    await page.waitForTimeout(250);
    assert.equal(approvalBody.semantic_non_overlap_confirmed, true);
    assert.equal(approvalBody.mappings.length, 4);
    assert.deepEqual(approvalBody.mappings[0].objective_test_ids, ['public-1', 'public-2']);
    assert.deepEqual(errors, []);
    console.log('PASS missing approval, stale runs, read-only score preview, explicit grade approval, explicit release, persisted receipt after reload, editable mapping suggestions, and mobile layout');
  } finally { await browser.close(); }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
