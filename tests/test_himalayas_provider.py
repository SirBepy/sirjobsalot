"""Runs the vendored Himalayas provider (a local change, see vendor/VENDORED.md) against a fake HTTP context.

The provider is JavaScript, so each test hands a small ES module to `node` and reads one JSON line back.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1] / "vendor" / "career-ops"

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")

PRELUDE = """
import provider from './providers/himalayas.mjs';

function job(slug, extra = {}) {
  return {
    title: `Dev ${slug}`, companyName: 'Acme', locationRestrictions: [],
    applicationLink: `https://himalayas.app/companies/acme/jobs/${slug}?utm_source=api`,
    pubDate: 1794000000, ...extra,
  };
}

// Search endpoint stand-in: `matches` maps a query to its full result list, 20 per page like the real one.
function searchCtx(matches, log, sleeps) {
  return {
    sleep: async (ms) => { sleeps.push(ms); },
    fetchJson: async (url) => {
      log.push(url);
      const u = new URL(url);
      const all = matches[u.searchParams.get('q')] ?? [];
      const page = Number(u.searchParams.get('page'));
      const offset = (page - 1) * 20;
      return { offset, limit: 20, totalCount: all.length, jobs: all.slice(offset, offset + 20) };
    },
  };
}

const range = (prefix, n) => Array.from({ length: n }, (_, i) => job(`${prefix}-${i}`));
"""


def run_js(body: str):
    script = PRELUDE + "\n(async () => {\n" + body + "\n})().catch(e => { console.log(JSON.stringify({ error: e.message })); });\n"
    result = subprocess.run(
        ["node", "--input-type=module"], input=script, cwd=ENGINE,
        capture_output=True, text=True, timeout=60, encoding="utf-8",
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout.strip().splitlines()[-1])


def test_search_mode_asks_the_search_endpoint_newest_first_page_by_page():
    out = run_js("""
      const log = [], sleeps = [];
      const jobs = await provider.fetch({ queries: ['flutter'], max_pages: 10 }, searchCtx({ flutter: range('f', 45) }, log, sleeps));
      console.log(JSON.stringify({ log, sleeps, count: jobs.length }));
    """)
    assert out["log"] == [
        "https://himalayas.app/jobs/api/search?q=flutter&sort=recent&page=1",
        "https://himalayas.app/jobs/api/search?q=flutter&sort=recent&page=2",
        "https://himalayas.app/jobs/api/search?q=flutter&sort=recent&page=3",
    ]
    assert out["count"] == 45


def test_search_mode_keeps_the_apply_link_and_the_himalayas_url():
    out = run_js("""
      const jobs = await provider.fetch({ queries: ['flutter'] }, searchCtx({ flutter: range('f', 2) }, [], []));
      console.log(JSON.stringify(jobs[0]));
    """)
    assert out["url"] == "https://himalayas.app/companies/acme/jobs/f-0?utm_source=api"
    assert out["company"] == "Acme"
    assert out["location"] == "Remote (worldwide)"


def test_every_query_runs_and_the_same_job_is_kept_once():
    out = run_js("""
      const log = [];
      const shared = job('both');
      const ctx = searchCtx({ flutter: [job('f1'), shared], react: [shared, job('r1')], 'full stack': [job('s1')] }, log, []);
      const jobs = await provider.fetch({ queries: ['flutter', 'react', 'full stack'] }, ctx);
      console.log(JSON.stringify({ queries: log.map(u => new URL(u).searchParams.get('q')), urls: jobs.map(j => j.url) }));
    """)
    assert out["queries"] == ["flutter", "react", "full stack"]
    assert len(out["urls"]) == 4
    assert len(set(out["urls"])) == 4


def test_max_pages_caps_each_query_not_the_whole_run():
    out = run_js("""
      const log = [];
      const ctx = searchCtx({ flutter: range('f', 100), react: range('r', 100) }, log, []);
      const jobs = await provider.fetch({ queries: ['flutter', 'react'], max_pages: 2 }, ctx);
      console.log(JSON.stringify({ requests: log.length, count: jobs.length }));
    """)
    assert out["requests"] == 4
    assert out["count"] == 80


def test_a_short_page_ends_a_query_even_when_totalcount_is_missing():
    out = run_js("""
      let calls = 0;
      const ctx = {
        sleep: async () => {},
        fetchJson: async () => { calls++; return { jobs: range(`x${calls}`, calls === 1 ? 20 : 3) }; },
      };
      const jobs = await provider.fetch({ queries: ['flutter'], max_pages: 10 }, ctx);
      console.log(JSON.stringify({ calls, count: jobs.length }));
    """)
    assert out == {"calls": 2, "count": 23}


def test_totalcount_ends_a_query_on_a_full_last_page():
    # 40 matches fill pages 1 and 2 exactly: without the totalCount rule a third, empty request would follow.
    out = run_js("""
      const log = [];
      const jobs = await provider.fetch({ queries: ['flutter'], max_pages: 10 }, searchCtx({ flutter: range('f', 40) }, log, []));
      console.log(JSON.stringify({ requests: log.length, count: jobs.length }));
    """)
    assert out == {"requests": 2, "count": 40}


def test_requests_refuse_redirects():
    out = run_js("""
      const options = [];
      const ctx = { sleep: async () => {}, fetchJson: async (url, opts) => { options.push(opts); return { jobs: [] }; } };
      await provider.fetch({ queries: ['flutter'] }, ctx);
      console.log(JSON.stringify(options));
    """)
    assert out == [{"redirect": "error"}]


def test_requests_are_spaced_at_least_a_second_apart():
    out = run_js("""
      const sleeps = [];
      await provider.fetch({ queries: ['flutter', 'react'] }, searchCtx({ flutter: range('f', 25), react: range('r', 5) }, [], sleeps));
      console.log(JSON.stringify({ sleeps }));
    """)
    # Three requests (2 flutter pages + 1 react page): a pause before each one after the first.
    assert len(out["sleeps"]) == 2
    assert min(out["sleeps"]) >= 1000


def test_a_job_with_a_foreign_link_is_dropped():
    out = run_js("""
      const bad = job('bad', { applicationLink: 'https://evil.example/jobs/1', guid: 'https://evil.example/jobs/1' });
      const jobs = await provider.fetch({ queries: ['flutter'] }, searchCtx({ flutter: [bad, job('ok')] }, [], []));
      console.log(JSON.stringify(jobs.map(j => j.url)));
    """)
    assert out == ["https://himalayas.app/companies/acme/jobs/ok?utm_source=api"]


@pytest.mark.parametrize("queries", [[], ["", "  "], "flutter", ["x" * 101], [f"q{i}" for i in range(11)]])
def test_bad_queries_are_refused_before_any_request(queries):
    out = run_js(f"""
      const log = [];
      try {{
        await provider.fetch({{ queries: {json.dumps(queries)} }}, searchCtx({{}}, log, []));
        console.log(JSON.stringify({{ error: null, requests: log.length }}));
      }} catch (e) {{ console.log(JSON.stringify({{ error: e.message, requests: log.length }})); }}
    """)
    assert out["error"]
    assert out["requests"] == 0


def test_without_queries_the_browse_feed_is_walked_by_cursor():
    out = run_js("""
      const log = [];
      const ctx = {
        sleep: async () => {},
        fetchJson: async (url) => {
          log.push(url);
          const cursor = new URL(url).searchParams.get('cursor');
          return cursor === null ? { jobs: [job('a')], nextCursor: 'c2' } : { jobs: [job('b')] };
        },
      };
      const jobs = await provider.fetch({}, ctx);
      console.log(JSON.stringify({ log, count: jobs.length }));
    """)
    assert out["log"] == ["https://himalayas.app/jobs/api?limit=20", "https://himalayas.app/jobs/api?limit=20&cursor=c2"]
    assert out["count"] == 2


def test_a_country_is_sent_with_every_search_request():
    out = run_js("""
      const log = [];
      await provider.fetch({ queries: ['flutter', 'react'], country: 'HR' }, searchCtx({ flutter: range('f', 25) }, log, []));
      console.log(JSON.stringify(log.map(u => new URL(u).searchParams.get('country'))));
    """)
    assert out == ["HR", "HR", "HR"]


@pytest.mark.parametrize("country", ["''", "7", "null"])
def test_an_unusable_country_is_refused_before_any_request(country):
    out = run_js(f"""
      const log = [];
      try {{ await provider.fetch({{ queries: ['flutter'], country: {country} }}, searchCtx({{}}, log, [])); console.log('{{}}'); }}
      catch (e) {{ console.log(JSON.stringify({{ error: e.message, requests: log.length }})); }}
    """)
    assert "country" in out["error"] and out["requests"] == 0
