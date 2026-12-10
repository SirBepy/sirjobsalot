// @ts-check
/** @typedef {import('./_types.js').Provider} Provider */

// Himalayas provider - remote jobs API.
//
// Two modes, picked by the entry:
//  - No `queries`: the board-wide browse feed (https://himalayas.app/jobs/api?limit=20),
//    which returns { jobs: [...], nextCursor? }. Walk its cursor pages so scan.mjs's
//    title_filter / location_filter can do the local gating consistently with other
//    zero-token board providers.
//  - `queries: [...]`: the search endpoint (https://himalayas.app/jobs/api/search?q=...&sort=recent)
//    once per query, newest first, 20 per page, page=1,2,... (no cursor). Returns
//    { jobs, offset, limit, totalCount }. Local change (see vendor/VENDORED.md): the browse feed
//    only reaches the newest few hundred jobs of all categories, which can hold no matching role.
//
// Himalayas' API terms: keep the applicationLink, name Himalayas as the source with a link,
// stay within the request limits. Its data refreshes every 24 hours, so one scan a day is enough.
//
// Wire in via a `job_boards:` entry with `provider: himalayas`.

import { fetchJsonWithRetry, sleep } from './_http.mjs';

const FEED_URL = 'https://himalayas.app/jobs/api?limit=20';
const SEARCH_URL = 'https://himalayas.app/jobs/api/search';
const TRUSTED_HOST = 'himalayas.app';
const DEFAULT_MAX_PAGES = 10;
const MAX_PAGES_CAP = 50;
const INTER_PAGE_DELAY_MS = 200;
// Search mode runs several queries of up to MAX_PAGES_CAP pages in a row. At 1.5 s per request that is
// about 40 requests a minute, under the 60 a minute Himalayas allows without an API key.
const SEARCH_DELAY_MS = 1500;
const MAX_QUERIES = 10;
const MAX_QUERY_LENGTH = 100;

/** @param {string} url */
function assertHimalayasUrl(url) {
  let parsed;
  try {
    parsed = new URL(url);
  } catch {
    throw new Error(`himalayas: invalid URL: ${url}`);
  }
  if (parsed.protocol !== 'https:') throw new Error(`himalayas: URL must use HTTPS: ${url}`);
  if (parsed.hostname !== TRUSTED_HOST) {
    throw new Error(`himalayas: untrusted hostname "${parsed.hostname}" - must be ${TRUSTED_HOST}`);
  }
  return url;
}

function cleanText(value) {
  return typeof value === 'string' ? value.trim() : '';
}

function cleanHimalayasUrl(value) {
  const raw = cleanText(value);
  if (!raw) return '';
  try {
    const parsed = new URL(raw);
    const host = parsed.hostname.toLowerCase();
    const trusted = host === TRUSTED_HOST || host.endsWith(`.${TRUSTED_HOST}`);
    return parsed.protocol === 'https:' && trusted ? parsed.href : '';
  } catch {
    return '';
  }
}

function locationText(value) {
  if (!Array.isArray(value)) return '';
  // Explicit [] means no country restriction; timezone restrictions are separate.
  if (value.length === 0) return 'Remote (worldwide)';
  return value
    .filter(v => typeof v === 'string' && v.trim())
    .map(v => v.trim())
    .join(', ');
}

// Himalayas pubDate is currently epoch seconds. Accept milliseconds and
// parseable date strings too so the parser survives small API shape changes.
function toEpochMs(value) {
  if (typeof value === 'number' && Number.isFinite(value)) {
    return value < 1_000_000_000_000 ? value * 1000 : value;
  }
  if (typeof value === 'string' && value.trim()) {
    const numeric = Number(value);
    if (Number.isFinite(numeric)) return numeric < 1_000_000_000_000 ? numeric * 1000 : numeric;
    const parsed = Date.parse(value);
    return Number.isNaN(parsed) ? undefined : parsed;
  }
  return undefined;
}

/**
 * One API request. No retry while probing: a probe-budget rejection has no status, so
 * the retry helper would read it as a transport error and spend the probe's remaining
 * requests on it. A normal scan keeps the default policy.
 */
async function fetchPage(ctx, url, probeCap) {
  const json = await fetchJsonWithRetry(
    ctx,
    url,
    { redirect: 'error' },
    probeCap === Infinity ? {} : { retries: 0 },
  );
  if (!json || !Array.isArray(json.jobs)) {
    throw new Error(`himalayas: unexpected API response - expected { jobs: [...] }, got keys: [${json ? Object.keys(json).join(', ') : 'null'}]`);
  }
  return json;
}

/** @param {unknown} queries */
function cleanQueries(queries) {
  if (!Array.isArray(queries)) throw new Error('himalayas: queries must be a list of strings');
  const cleaned = [...new Set(queries.map(q => cleanText(q)).filter(Boolean))];
  if (cleaned.length === 0) throw new Error('himalayas: queries must hold at least one non-empty string');
  if (cleaned.length > MAX_QUERIES) throw new Error(`himalayas: at most ${MAX_QUERIES} queries are allowed`);
  const tooLong = cleaned.find(q => q.length > MAX_QUERY_LENGTH);
  if (tooLong) throw new Error(`himalayas: query longer than ${MAX_QUERY_LENGTH} characters: ${tooLong.slice(0, 20)}...`);
  return cleaned;
}

/** @param {unknown} country */
function cleanCountry(country) {
  // A silently ignored value would widen the search back to every country.
  const cleaned = cleanText(country);
  if (!cleaned || cleaned.length > MAX_QUERY_LENGTH) throw new Error('himalayas: country must be a short non-empty string');
  return cleaned;
}

/**
 * Search mode: newest-first pages for every query, de-duplicated by posting URL.
 * A page shorter than `limit`, or one that reaches `totalCount`, is the last one.
 * `country` keeps jobs open to that country, worldwide ones included.
 */
async function fetchSearch(entry, ctx, pageLimit, probeCap) {
  const queries = cleanQueries(entry.queries);
  const country = entry.country === undefined ? null : cleanCountry(entry.country);
  const jobs = [];
  const seen = new Set();
  let requests = 0;
  for (const query of queries) {
    for (let page = 1; page <= pageLimit; page++) {
      if (requests++ > 0) await sleep(SEARCH_DELAY_MS, ctx);
      const url = new URL(SEARCH_URL);
      url.searchParams.set('q', query);
      url.searchParams.set('sort', 'recent');
      if (country) url.searchParams.set('country', country);
      url.searchParams.set('page', String(page));
      const json = await fetchPage(ctx, assertHimalayasUrl(url.href), probeCap);
      for (const job of parseHimalayasResponse(json)) {
        if (seen.has(job.url)) continue;
        seen.add(job.url);
        jobs.push(job);
      }
      const limit = Number.isInteger(json.limit) && json.limit > 0 ? json.limit : 20;
      const offset = Number.isInteger(json.offset) && json.offset >= 0 ? json.offset : (page - 1) * limit;
      const reachedEnd = json.jobs.length < limit
        || (Number.isInteger(json.totalCount) && offset + json.jobs.length >= json.totalCount);
      if (reachedEnd) break;
      if (page === pageLimit && probeCap === Infinity) {
        console.error(`⚠️  himalayas: query "${query}" truncated at max_pages=${pageLimit} (${json.totalCount ?? 'unknown'} matches)`);
      }
    }
  }
  return jobs;
}

/** @type {Provider} */
export default {
  id: 'himalayas',

  detect(entry) {
    return entry?.provider === 'himalayas' ? { url: FEED_URL } : null;
  },

  /**
   * Fetches and normalizes postings from the Himalayas public feed, or from its search
   * endpoint when the entry sets `queries`. `max_pages` counts pages per query in search mode.
   * @param {{ provider?: string, name?: string, max_pages?: number, queries?: string[] }} entry - The job_boards entry being processed.
   * @param {import('./_types.js').Context} ctx - HTTP context.
   * @returns {Promise<Array<{title: string, url: string, company: string, location: string, postedAt?: number}>>}
   */
  async fetch(entry, ctx) {
    const maxPages = Number.isInteger(entry.max_pages) && entry.max_pages > 0
      ? Math.min(entry.max_pages, MAX_PAGES_CAP) : DEFAULT_MAX_PAGES;
    const probeCap = Number.isInteger(ctx.maxPages) && ctx.maxPages > 0 ? ctx.maxPages : Infinity;
    const pageLimit = Math.min(maxPages, probeCap);
    if (entry.queries !== undefined) return fetchSearch(entry, ctx, pageLimit, probeCap);
    const jobs = [];
    const cursors = new Set();
    let cursor = null;
    for (let page = 0; page < pageLimit; page++) {
      if (page > 0) await sleep(INTER_PAGE_DELAY_MS, ctx);
      const url = new URL(FEED_URL);
      // A cursor is an opaque token, never a URL to follow. Encoding it as a
      // query value keeps every request on the same pinned endpoint.
      if (cursor !== null) url.searchParams.set('cursor', cursor);
      const json = await fetchPage(ctx, assertHimalayasUrl(url.href), probeCap);
      jobs.push(...parseHimalayasResponse(json));
      cursor = json.nextCursor;
      if (cursor === undefined || cursor === null || cursor === '') return jobs;
      if (typeof cursor !== 'string') throw new Error('himalayas: nextCursor must be a string');
      if (cursors.has(cursor)) throw new Error('himalayas: repeated cursor in API response');
      cursors.add(cursor);
    }
    if (probeCap === Infinity) {
      console.error(`⚠️  himalayas: ${entry.name || 'Himalayas'} truncated at max_pages=${maxPages} (${jobs.length} jobs)`);
    }
    return jobs;
  },
};

/**
 * Parse Himalayas' public jobs API response. Exported for unit tests.
 *
 * Shape: `{ jobs: [...] }`, where each job currently carries `title`,
 * `companyName`, `locationRestrictions`, `applicationLink`, `guid`,
 * `pubDate`, and `companySlug`. `applicationLink` is preferred over `guid`
 * and used as the dedup key after HTTPS + host validation.
 *
 * @param {unknown} json - raw parsed API response
 * @returns {Array<{title: string, url: string, company: string, location: string, postedAt?: number}>}
 */
export function parseHimalayasResponse(json) {
  if (!json || typeof json !== 'object' || !Array.isArray(json.jobs)) return [];

  const jobs = [];
  for (const item of json.jobs) {
    if (!item || typeof item !== 'object') continue;

    const title = cleanText(item.title);
    if (!title) continue;

    const url = cleanHimalayasUrl(item.applicationLink) || cleanHimalayasUrl(item.guid);
    if (!url) continue;

    jobs.push({
      title,
      url,
      company: cleanText(item.companyName),
      location: locationText(item.locationRestrictions),
      postedAt: toEpochMs(item.pubDate),
    });
  }

  return jobs;
}
