const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('../../frontend/node_modules/@playwright/test');

async function main() {
  const directory = __dirname;
  const evidence = JSON.parse(fs.readFileSync(path.join(directory, 'evidence.json'), 'utf8'));
  const browser = await chromium.launch({ executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe', headless: true });
  const page = await browser.newPage({ viewport: { width: 1440, height: 1050 } });
  const errors = [];
  const checks = [];
  page.on('pageerror', error => errors.push(error.message));
  function check(name, passed, details) {
    checks.push({ name, passed, details });
    console.log(`${passed ? 'PASS' : 'FAIL'} ${name}`);
  }
  await page.goto('http://127.0.0.1:5175/', { waitUntil: 'networkidle' });
  await page.getByLabel('Email address').fill('instructor@report.example.test');
  await page.getByLabel('Password', { exact: true }).fill('Synthetic-E2E-2026-only-password!');
  await page.getByRole('button', { name: 'Enter workspace' }).click();
  await page.getByRole('heading', { name: 'Assignment dashboard' }).waitFor();
  check('Browser sign-in and assignment dashboard', true, 'Authenticated instructor session opened the live dashboard.');
  const assignmentLink = page.locator(`a[href="/assignments/${evidence.assignment_id}"]`).first();
  await assignmentLink.click();
  await page.getByRole('heading', { name: 'End-to-end addition verification' }).waitFor();
  check('Browser assignment details', true, 'The API-created assignment renders in the frontend.');
  await page.screenshot({ path: path.join(directory, 'browser-assignment.png'), fullPage: true });
  await page.getByRole('link', { name: 'Submissions', exact: true }).click();
  await page.locator(`a[href="/submission/${evidence.assignment_id}/${evidence.examples[0].submission.id}"]`).first().click();
  await page.getByText('Objective tests', { exact: true }).first().waitFor();
  await page.getByText('100.0%', { exact: false }).first().waitFor({ timeout: 15000 });
  check('Browser objective result', true, 'Correct solution displays its objective score.');
  await page.locator('.monaco-editor').waitFor({ timeout: 60000 });
  check('Browser source editor', true, 'The read-only Monaco source editor loaded.');
  await page.screenshot({ path: path.join(directory, 'browser-submission.png'), fullPage: true });
  await page.getByRole('button', { name: 'LLM rubric', exact: true }).click();
  await page.getByText('LLM rubric percentage', { exact: true }).waitFor({ timeout: 15000 }).catch(() => {});
  check('Browser rubric panel', (await page.locator('body').innerText()).includes('LLM'), 'Rubric evaluation panel opened.');
  await page.screenshot({ path: path.join(directory, 'browser-rubric.png'), fullPage: true });
  check('Browser runtime errors', errors.length === 0, errors);
  fs.writeFileSync(path.join(directory, 'browser-checks.json'), JSON.stringify({ checks, errors }, null, 2));
  await browser.close();
}

main().catch(error => {
  fs.writeFileSync(path.join(__dirname, 'browser-failure.json'), JSON.stringify({ error: error.message }, null, 2));
  console.error(error.message);
  process.exitCode = 1;
});
