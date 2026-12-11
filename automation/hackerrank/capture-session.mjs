#!/usr/bin/env node
// Create a GitHub Actions-ready HackerRank browser state after manual sign-in.
// Never prints or commits the resulting credential-bearing state.
import { createInterface } from 'node:readline/promises';
import { stdin, stdout } from 'node:process';
import { mkdir, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import { chromium } from 'playwright';

const outDir = resolve('.hackarang-private');
const statePath = resolve(outDir, 'hackerrank-state.json');
const secretPath = resolve(outDir, 'HACKERRANK_STORAGE_STATE_B64.txt');
const rl = createInterface({ input: stdin, output: stdout });
let browser;

try {
  browser = await chromium.launch({ headless: false });
  const context = await browser.newContext();
  const page = await context.newPage();
  await page.goto('https://www.hackerrank.com/dashboard', { waitUntil: 'domcontentloaded' });
  console.log('Sign in to your personal HackerRank account in the opened browser.');
  console.log('Use public practice only. If a CAPTCHA or security challenge appears, stop and handle it yourself.');
  await rl.question('After you can see your signed-in dashboard, press Enter here. ');

  const url = new URL(page.url());
  if (url.hostname !== 'www.hackerrank.com' || /login|auth|signup/i.test(url.pathname)) {
    throw new Error('A signed-in HackerRank dashboard was not detected; no state was saved.');
  }
  const state = await context.storageState();
  const json = JSON.stringify(state);
  if (!state.cookies?.some(cookie => cookie.domain.endsWith('hackerrank.com'))) {
    throw new Error('No HackerRank session cookie was found; no state was saved.');
  }

  await mkdir(outDir, { recursive: true });
  await writeFile(statePath, json, { mode: 0o600 });
  await writeFile(secretPath, Buffer.from(json, 'utf8').toString('base64'), { mode: 0o600 });
  console.log('Session state saved locally under .hackarang-private (git-ignored).');
  console.log('Do not paste it in chat. Add the contents of HACKERRANK_STORAGE_STATE_B64.txt directly as a GitHub Actions repository secret with that exact name.');
} finally {
  rl.close();
  await browser?.close();
}

