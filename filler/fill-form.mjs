#!/usr/bin/env node
// Fills one job application form from a plan file, then stops and hands the window to the owner.
//
//   node filler/fill-form.mjs <plan.json> [--headless] [--close]
//
// The plan names each control by its DOM id (Greenhouse and Lever ids match the field names their
// public question APIs return) and gives either a `value` or a `file`. Every value must come from the
// Master CV (career-data/cv.md) or the owner's standard answers: the agent writing the plan owns that rule.
//
// It never submits. It clicks only combobox inputs and their options, refuses to click a button, link or
// anything labelled Submit/Apply/Send, and swallows any form submit while it is filling. Required controls
// it left empty are outlined so the owner sees what is missing. Then it prints a JSON report, saves a screenshot
// of the form, and keeps the browser open until the owner closes the window (unless --close or --headless).
//
// The browser is a fresh Playwright Chromium with a throwaway profile, launched with career-ops's own
// launch options (vendor/career-ops/apply-scope.mjs): never the owner's own browser or profile.

import { createRequire } from 'module';
import { readFileSync, mkdirSync, realpathSync } from 'fs';
import { dirname, extname, isAbsolute, relative, resolve } from 'path';
import { fileURLToPath } from 'url';
import { freshLaunchOptions } from '../vendor/career-ops/apply-scope.mjs';
import { isMainModule } from '../vendor/career-ops/lib/is-main-module.mjs';

const require = createRequire(new URL('../vendor/career-ops/package.json', import.meta.url));
const { chromium } = require('playwright');

const REPO = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const BLANK_CLASS = 'jh-left-blank';
const REFUSED_TEXT = /\b(submit|apply|send)\b/i;
const LINKEDIN = 'LinkedIn is never automated';
// Time for a page's own debounced or timed submit to fire while the guard still holds.
const SETTLE_MS = 1000;

export function refusedHost(rawUrl) {
  let u;
  try { u = new URL(rawUrl); } catch { return 'invalid URL'; }
  if (!['https:', 'http:', 'file:'].includes(u.protocol)) return `unsupported protocol ${u.protocol}`;
  const host = u.hostname.toLowerCase().replace(/\.$/, '');
  // LinkedIn's terms ban automated access (repo CLAUDE.md): never open it, not even to fill a form.
  if (host === 'linkedin.com' || host.endsWith('.linkedin.com') || host === 'lnkd.in' || host.endsWith('.lnkd.in')) return LINKEDIN;
  return null;
}

// Attaching a file uploads it to the ATS at once, so only CV PDFs from the publish folder may go.
// JOB_HUNT_UPLOAD_DIR exists for the tests, which must not write into the owner's career-data folder.
function uploadPath(file) {
  // The native realpath also folds case and 8.3 short names on Windows, so both sides compare alike.
  const dir = realpathSync.native(resolve(process.env.JOB_HUNT_UPLOAD_DIR || resolve(REPO, 'career-data', 'output')));
  const path = realpathSync.native(resolve(file));
  const inside = relative(dir, path);
  if (!inside || inside.startsWith('..') || isAbsolute(inside)) throw new Error(`refused to upload a file outside ${dir}`);
  if (extname(path).toLowerCase() !== '.pdf') throw new Error('refused to upload a file that is not a PDF');
  return path;
}

function cssId(id) {
  return `[id="${String(id).replace(/["\\]/g, '\\$&')}"]`;
}

// Throws before clicking anything that could submit or leave the form, itself or through an ancestor.
async function safeClick(locator) {
  const verdict = await locator.evaluate((el, refused) => {
    const tag = el.tagName.toLowerCase();
    const type = (el.getAttribute('type') || '').toLowerCase();
    const role = (el.getAttribute('role') || '').toLowerCase();
    const text = `${el.innerText || ''} ${el.value || ''} ${el.getAttribute('aria-label') || ''}`;
    const host = el.closest('a, button, [role="button"], [role="link"], label');
    if (host) return `a ${host.tagName.toLowerCase()} ${host.getAttribute('role') || ''}`.trim();
    if (tag === 'input' && ['submit', 'button', 'image', 'reset'].includes(type)) return `an input of type ${type}`;
    if (new RegExp(refused, 'i').test(text) && role !== 'option' && tag !== 'input') return `a control labelled "${text.trim().slice(0, 40)}"`;
    return null;
  }, REFUSED_TEXT.source);
  if (verdict) throw new Error(`refused to click ${verdict}`);
  await locator.click();
}

// What the control shows now: the picked option of a select, the chip of a react-select style combobox
// (Greenhouse's phone-country list shows only "+385" for the option "Croatia +385"), else the value.
async function shownValue(control) {
  return control.evaluate((el) => {
    if (el.tagName === 'SELECT') return el.selectedOptions[0]?.label || '';
    if (el.getAttribute('role') === 'combobox') {
      const box = el.closest('[class*="select__control"]');
      const chip = box?.querySelector('[class*="single-value"]');
      if (chip) return chip.innerText.trim();
      // A multi-select (Greenhouse's nationality list) adds one tag per pick; the newest is the last.
      const tags = box ? [...box.querySelectorAll('[class*="multi-value__label"]')] : [];
      if (tags.length) return tags[tags.length - 1].innerText.trim();
    }
    return el.value || '';
  });
}

async function fillField(page, field) {
  const control = page.locator(cssId(field.id));
  if ((await control.count()) !== 1) throw new Error(`no single control with id ${field.id}`);
  const { tag, type, role, listbox } = await control.evaluate((el) => ({
    tag: el.tagName.toLowerCase(),
    type: (el.getAttribute('type') || '').toLowerCase(),
    role: (el.getAttribute('role') || '').toLowerCase(),
    listbox: el.getAttribute('aria-controls') || '',
  }));

  if (field.file) {
    if (type !== 'file') throw new Error(`${field.id} is not a file input`);
    await control.setInputFiles(uploadPath(field.file));
    return;
  }
  if (typeof field.value !== 'string' || field.value === '') throw new Error(`${field.id} has no value`);
  // Typed control characters are keys: a line break is Enter (submits the form), a tab moves focus to the
  // next control, where a following space would press it.
  if (tag !== 'textarea' && /[\x00-\x1f\x7f]/.test(field.value)) throw new Error(`${field.id} value has a control character`);
  if (tag === 'select') {
    await control.selectOption({ label: field.value }, { timeout: 5000 });
  } else if (role === 'combobox') {
    // A multi-select keeps its old tags, so the newest tag only proves a pick if the count grew.
    const tagCount = () => control.evaluate((el) => el.closest('[class*="select__control"]')?.querySelectorAll('[class*="multi-value__label"]').length ?? 0);
    const tagsBefore = await tagCount();
    await safeClick(control);
    await control.pressSequentially(field.value, { delay: 60 });
    // The combobox's own menu when it names one, so a stale menu elsewhere cannot answer.
    const scope = listbox ? page.locator(cssId(listbox)) : page;
    const option = scope.getByRole('option', { name: field.value, exact: true });
    await option.first().waitFor({ timeout: 5000 });
    await safeClick(option.first());
    if (tagsBefore > 0 && (await tagCount()) <= tagsBefore) throw new Error(`${field.id} did not take the value`);
  } else if (tag === 'textarea' || (tag === 'input' && !['checkbox', 'radio', 'submit', 'button', 'image', 'reset', 'file'].includes(type))) {
    await control.fill(field.value);
  } else {
    // Checkboxes and radios are left to the owner: Lever answers clicks on them with hCaptcha (apply.md quirks).
    throw new Error(`${field.id} is a ${tag}${type ? ` ${type}` : ''}: left for the owner`);
  }
  const shown = await shownValue(control);
  // A combobox chip may show the last word of its option ("+385" for "Croatia +385"); everything else must match exactly.
  const took = role === 'combobox' && tag !== 'select'
    ? shown === field.value || (shown !== '' && field.value.endsWith(` ${shown}`))
    : shown === field.value;
  if (!took) throw new Error(`${field.id} did not take the value`);
}

// Required controls that are still empty, outlined in the page and returned as labels.
async function markRequiredBlanks(page) {
  return page.evaluate((blankClass) => {
    const style = document.createElement('style');
    style.textContent = `.${blankClass}{outline:3px solid #e0007a!important;outline-offset:4px;background:rgba(224,0,122,.07)!important;border-radius:6px}`;
    document.head.appendChild(style);
    const clean = (s) => (s || '').replace(/\s+/g, ' ').trim();
    const labelOf = (el) => {
      if (el.type === 'radio' || el.type === 'checkbox') {
        const legend = el.closest('fieldset')?.querySelector('legend');
        if (legend) return clean(legend.innerText);
      }
      const byFor = el.id ? document.querySelector(`label[for="${CSS.escape(el.id)}"]`) : null;
      return clean(byFor?.innerText || el.getAttribute('aria-label') || el.name || el.id);
    };
    const isEmpty = (el) => {
      if (el.type === 'file') return el.files.length === 0;
      if (el.type === 'radio' && el.name) return !document.querySelector(`input[type=radio][name="${CSS.escape(el.name)}"]:checked`);
      if (el.type === 'checkbox' || el.type === 'radio') return !el.checked;
      if (el.getAttribute('role') === 'combobox') {
        const box = el.closest('[class*="select__control"]');
        if (box) return !box.querySelector('[class*="single-value"],[class*="multi-value"]');
      }
      if (el.tagName === 'SELECT') return !el.value;
      return !String(el.value || '').trim();
    };
    const blanks = [];
    const seen = new Set();
    for (const el of document.querySelectorAll('input, textarea, select')) {
      const required = el.required || el.getAttribute('aria-required') === 'true';
      // A radio group is one question, keyed by its name; other controls by id, else name.
      const key = el.type === 'radio' && el.name ? `radio:${el.name}` : el.id || el.name;
      if (!required || !key || seen.has(key)) continue;
      // Hidden mirrors (zero-size, unnamed inputs some ATS widgets keep for native validation) are not controls.
      const r = el.getBoundingClientRect();
      if (!el.id && !el.name && r.width === 0 && r.height === 0) continue;
      seen.add(key);
      if (!isEmpty(el)) continue;
      const group = el.type === 'radio' || el.type === 'checkbox' ? 'fieldset, ' : '';
      const wrap = el.closest(`${group}.field-wrapper, .select, .input-wrapper, .application-question`) || el.parentElement || el;
      wrap.classList.add(blankClass);
      blanks.push({ id: el.id || el.name, label: labelOf(el) });
    }
    return blanks;
  }, BLANK_CLASS);
}

// Swallows every submit on this document while Claude fills. It lives in the page, not in an init script,
// so a reload or a new document starts without it and the owner's own Submit always works there.
async function armSubmitGuard(page) {
  await page.evaluate(() => {
    window.__jhFilling = true;
    window.__jhBlockedSubmits = 0;
    window.addEventListener('submit', (e) => {
      if (!window.__jhFilling) return;
      e.preventDefault();
      e.stopImmediatePropagation();
      window.__jhBlockedSubmits += 1;
    }, true);
    // form.submit() fires no submit event, so the listener above cannot see it.
    for (const name of ['submit', 'requestSubmit']) {
      const original = HTMLFormElement.prototype[name];
      HTMLFormElement.prototype[name] = function guarded(...args) {
        if (window.__jhFilling) { window.__jhBlockedSubmits += 1; return undefined; }
        return original.apply(this, args);
      };
    }
  });
}

async function fillPage(page, plan, blocked) {
  const writes = [];
  page.on('request', (req) => { if (req.method() !== 'GET') writes.push(`${req.method()} ${new URL(req.url()).host}`); });

  await page.goto(plan.url, { waitUntil: 'networkidle', timeout: 60000 });
  const startUrl = page.url();
  // A redirect can land somewhere the first check never saw.
  const landed = refusedHost(startUrl);
  if (landed) throw new Error(`refusing ${startUrl}: ${landed}`);
  await armSubmitGuard(page);
  // A new document while filling means the form went somewhere (or was sent): stop typing into it.
  // domcontentloaded fires only for a new document, not for a hash change or pushState of an SPA form.
  let navigated = false;
  page.on('domcontentloaded', () => { navigated = true; });

  const filled = [];
  const problems = [];
  for (const field of plan.fields || []) {
    if (navigated) {
      problems.push({ id: field.id, problem: 'not filled: the page navigated while filling' });
      continue;
    }
    try {
      await fillField(page, field);
      filled.push(field.id);
    } catch (err) {
      problems.push({ id: field.id, problem: err.message.split('\n')[0] });
    }
  }
  const blankRequired = navigated ? [] : await markRequiredBlanks(page);
  await page.waitForTimeout(SETTLE_MS);
  // On a document that replaced the form the guard is already gone: nothing to release or count.
  let blockedSubmits = null;
  try {
    blockedSubmits = await page.evaluate(() => {
      if (!('__jhFilling' in window)) return null;
      window.__jhFilling = false;
      window.scrollTo(0, 0);
      return window.__jhBlockedSubmits;
    });
  } catch {
    navigated = true;
  }

  let screenshot = null;
  let screenshotError = null;
  if (plan.screenshot && !navigated) {
    // A failed screenshot must not close the window holding the owner's filled form.
    try {
      screenshot = resolve(plan.screenshot);
      mkdirSync(dirname(screenshot), { recursive: true });
      // The form alone: a full Greenhouse page is mostly job description and about 9000 px tall.
      const form = page.locator('form').filter({ has: page.locator(filled.map(cssId).join(', ') || '#__none__') });
      if (filled.length && (await form.count()) === 1) await form.screenshot({ path: screenshot });
      else await page.screenshot({ path: screenshot, fullPage: true });
    } catch (err) {
      screenshotError = err.message.split('\n')[0];
      screenshot = null;
    }
  }
  return {
    url: startUrl, stillOnForm: !navigated, filled, problems, blankRequired,
    blockedSubmits, nonGetRequests: [...new Set(writes)], blockedLinkedInRequests: [...blocked],
    screenshot, screenshotError,
  };
}

export async function run(planPath, { headless = false, close = false } = {}) {
  const plan = JSON.parse(readFileSync(planPath, 'utf8'));
  const refused = refusedHost(plan.url);
  if (refused) throw new Error(`refusing ${plan.url}: ${refused}`);

  // freshLaunchOptions throws on anything that would attach to an existing browser or profile.
  const browser = await chromium.launch(freshLaunchOptions({ headless }));
  let report;
  const blocked = new Set();
  try {
    // Service workers would fetch outside context.route, so none may register.
    const context = await browser.newContext({ viewport: { width: 1280, height: 900 }, serviceWorkers: 'block' });
    // No request to LinkedIn leaves this browser, whether a redirect, a frame, a script or the owner's own click.
    await context.route('**/*', (route) => {
      const url = route.request().url();
      if (refusedHost(url) !== LINKEDIN) return route.continue();
      blocked.add(new URL(url).host);
      return route.abort('blockedbyclient');
    });
    // A routed WebSocket that never calls connectToServer() never reaches the server.
    const refusedSocket = (url) => refusedHost(String(url).replace(/^ws/, 'http')) === LINKEDIN;
    await context.routeWebSocket(refusedSocket, (ws) => {
      blocked.add(new URL(ws.url()).host);
      ws.close();
    });
    report = await fillPage(await context.newPage(), plan, blocked);
  } catch (err) {
    await browser.close();
    if (blocked.size) err.message += ` (LinkedIn requests blocked: ${[...blocked].join(', ')})`;
    throw err;
  }
  console.log(JSON.stringify(report, null, 2));
  if (close || headless) await browser.close();
  else await new Promise((done) => browser.on('disconnected', done));
  return report;
}

if (isMainModule(import.meta.url)) {
  const args = process.argv.slice(2);
  const planPath = args.find((a) => !a.startsWith('--'));
  if (!planPath) {
    console.error('usage: node filler/fill-form.mjs <plan.json> [--headless] [--close]');
    process.exit(2);
  }
  run(planPath, { headless: args.includes('--headless'), close: args.includes('--close') }).catch((err) => {
    console.error(err.message);
    process.exit(1);
  });
}
