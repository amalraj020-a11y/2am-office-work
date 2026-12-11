#!/usr/bin/env node
// Submit a locally verified solution through HackerRank's ordinary public UI.
// No private endpoints, CAPTCHA handling, or login automation are used.
import { chromium } from 'playwright';
import { readFile, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';

const workDir = resolve('.hackarang-work');
const bundlePath = resolve(workDir, 'hackerrank-bundle.json');
const resultPath = resolve(workDir, 'hackerrank-result.json');
const encodedState = process.env.HACKERRANK_STORAGE_STATE_B64 || '';
if (!encodedState) throw new Error('Missing HACKERRANK_STORAGE_STATE_B64; no HackerRank action was attempted.');

function failOnSecurityGate(text, url) {
  const gate = /captcha|verify (that )?you are human|security challenge|unusual traffic|access denied/i.test(text) ||
    /captcha|challenge-platform|verify/i.test(url);
  if (gate) throw new Error('HackerRank presented a security check. Stopped without bypassing it.');
}

const bundle = JSON.parse(await readFile(bundlePath, 'utf8'));
const state = JSON.parse(Buffer.from(encodedState, 'base64').toString('utf8'));
delete process.env.HACKERRANK_STORAGE_STATE_B64;
if (!Array.isArray(state.cookies) || !state.cookies.some(cookie => String(cookie.domain).includes('hackerrank.com'))) {
  throw new Error('The configured browser state has no HackerRank session cookie.');
}

const browser = await chromium.launch({ headless: true });
try {
  const context = await browser.newContext({ storageState: state });
  const page = await context.newPage();
  page.setDefaultTimeout(20000);
  const problem = bundle.problem;
  const sourceUrl = new URL(problem.url);
  if (sourceUrl.hostname !== 'www.hackerrank.com' || !sourceUrl.pathname.includes(`/challenges/${problem.slug}/`)) {
    throw new Error('Challenge URL does not match the curated public task.');
  }
  await page.goto(problem.url, { waitUntil: 'domcontentloaded' });
  await page.waitForTimeout(1200);
  failOnSecurityGate(await page.locator('body').innerText(), page.url());
  if (/\/login|\/auth|\/signup/i.test(new URL(page.url()).pathname)) {
    throw new Error('HackerRank session expired or signed out. Refresh the secret after signing in manually.');
  }
  if (!(await page.getByRole('heading', { name: problem.title, exact: true }).count())) {
    throw new Error('The expected HackerRank problem page did not load.');
  }

  const language = page.locator('#select-language-input');
  await language.waitFor({ state: 'visible' });
  const labels = await language.locator('option').allTextContents();
  const pythonLabel = labels.map(x => x.trim()).find(x => /^Python 3\b/i.test(x));
  if (!pythonLabel) throw new Error('Python 3 is not offered for this challenge; no code was submitted.');
  await language.selectOption({ label: pythonLabel });
  await page.waitForTimeout(500);

  const editor = page.locator('.ace_editor').first();
  await editor.waitFor({ state: 'visible' });
  await editor.click();
  await page.keyboard.press('Control+A');
  await page.keyboard.insertText(bundle.solution.code);

  const runButton = page.getByRole('button', { name: 'Run Code', exact: true });
  await runButton.click();
  await page.getByText(/passed the sample test cases/i).waitFor({ state: 'visible', timeout: 60000 });
  failOnSecurityGate(await page.locator('body').innerText(), page.url());

  // Exactly one click: if the response is delayed, inspect submissions instead of retrying.
  await page.getByRole('button', { name: 'Submit Code', exact: true }).click();
  await page.waitForFunction(() => /your .{1,120} submission got [\d.]+ points|you have earned [\d.]+ points|you solved this challenge/i.test(document.body.innerText), { timeout: 60000 }).catch(() => {});
  let body = await page.locator('body').innerText();
  failOnSecurityGate(body, page.url());
  const acceptedToast = /your .{1,120} submission got [\d.]+ points|you have earned [\d.]+ points|you solved this challenge/i.test(body);
  const points = body.match(/(?:earned|got)\s+([\d.]+)\s+points/i)?.[1] || null;
  await page.goto('https://www.hackerrank.com/submissions/all', { waitUntil: 'domcontentloaded' });
  await page.waitForTimeout(1200);
  body = await page.locator('body').innerText();
  failOnSecurityGate(body, page.url());
  const row = page.getByRole('row').filter({ hasText: problem.title }).filter({ hasText: /Accepted/ }).first();
  if (!(await row.count())) throw new Error('No Accepted result is visible. The candidate was not published to GitHub.');
  if (!acceptedToast && !/Accepted/.test(await row.innerText())) throw new Error('HackerRank did not show an Accepted verdict; nothing will be published.');
  const resultLink = row.getByRole('link', { name: 'View results' }).first();
  const resultUrl = await resultLink.getAttribute('href');
  if (!resultUrl) throw new Error('The Accepted row has no View results link.');

  const submissionId = String(resultUrl).match(/\/code\/(\d+)/)?.[1] || null;
  if (!submissionId) {
    throw new Error('Accepted status could not be tied to a visible submission record.');
  }
  await writeFile(resultPath, JSON.stringify({
    accepted: true,
    result: 'Accepted',
    points,
    submission_id: submissionId,
    result_url: resultUrl.startsWith('http') ? resultUrl : new URL(resultUrl, 'https://www.hackerrank.com').href,
    observed_at: new Date().toISOString(),
  }, null, 2) + '\n', { mode: 0o600 });
  console.log(`HackerRank visibly accepted ${problem.title}; the accepted record is ready for publication.`);
  await context.close();
} finally {
  await browser.close();
}

