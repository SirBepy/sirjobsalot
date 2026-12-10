"""Pins the JH-4 local changes to vendored career-ops (see vendor/VENDORED.md): LinkedIn is never fetched,
the update check and the risky modes are gone, the zero-width spaces are stripped, the plugin manifest stays renamed."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1] / "vendor" / "career-ops"
# pathlib's "*" matches dot folders too, so this finds .claude, .agents and the *-directory copies.
SKILL_COPIES = sorted(ENGINE.glob("*/skills/career-ops/SKILL.md"))
LINKEDIN_URLS = [
    "https://www.linkedin.com/jobs/view/4012345678",
    "https://uk.linkedin.com/jobs/view/senior-dev-4012345678",
    "https://LinkedIn.com./jobs/view/4012345678",
    "https://lnkd.in/abc123",
    "https://www.lnkd.in/abc123",
]

node_only = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


def run_js(body: str):
    script = "(async () => {\n" + body + "\n})().catch(e => { console.log(JSON.stringify({ error: e.message })); });\n"
    result = subprocess.run(
        ["node", "--input-type=module"], input=script, cwd=ENGINE,
        capture_output=True, text=True, timeout=60, encoding="utf-8",
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout.strip().splitlines()[-1])


@node_only
def test_the_url_guard_refuses_every_linkedin_host():
    out = run_js(f"""
      const {{ rejectPrivateOrInvalid }} = await import('./liveness-browser.mjs');
      const urls = {json.dumps(LINKEDIN_URLS)};
      console.log(JSON.stringify({{
        refused: urls.map((u) => rejectPrivateOrInvalid(u)?.code),
        lookalike: rejectPrivateOrInvalid('https://linkedin.com.example.org/jobs/1'),
        greenhouse: rejectPrivateOrInvalid('https://job-boards.greenhouse.io/acme/jobs/5150422'),
      }}));
    """)
    assert out["refused"] == ["linkedin_refused"] * len(LINKEDIN_URLS)
    assert out["lookalike"] is None
    assert out["greenhouse"] is None


@node_only
def test_the_dns_guard_refuses_linkedin_before_resolving():
    out = run_js("""
      const { validateUrlSecurity, setHostResolver } = await import('./liveness-browser.mjs');
      const asked = [];
      setHostResolver(async (host) => { asked.push(host); return ['93.184.216.34']; });
      let error = null;
      try { await validateUrlSecurity('https://www.linkedin.com/jobs/view/1'); } catch (e) { error = e.message; }
      console.log(JSON.stringify({ error, asked }));
    """)
    assert "LinkedIn is never fetched" in out["error"]
    assert out["asked"] == []


@node_only
def test_the_browser_liveness_check_never_navigates_to_linkedin():
    out = run_js("""
      const { checkUrlLiveness } = await import('./liveness-browser.mjs');
      const visits = [];
      const page = { goto: async (u) => { visits.push(u); return null; }, url: () => 'about:blank', evaluate: async () => null, route: async () => {} };
      const verdict = await checkUrlLiveness(page, 'https://www.linkedin.com/jobs/view/1');
      console.log(JSON.stringify({ verdict, visits }));
    """)
    assert out["verdict"]["result"] == "uncertain"
    assert out["verdict"]["code"] == "linkedin_refused"
    assert out["visits"] == []


@node_only
def test_the_api_liveness_check_has_no_linkedin_rung_and_sends_nothing():
    out = run_js(f"""
      const calls = [];
      globalThis.fetch = async (u) => {{ calls.push(String(u)); throw new Error('no network in tests'); }};
      const {{ resolveAtsApi, checkLivenessViaApi }} = await import('./liveness-api.mjs');
      const urls = {json.dumps(LINKEDIN_URLS)};
      const resolved = urls.map((u) => resolveAtsApi(u));
      const verdicts = [];
      for (const u of urls) verdicts.push(await checkLivenessViaApi(u));
      console.log(JSON.stringify({{ resolved, verdicts, calls }}));
    """)
    assert out["resolved"] == [None] * len(LINKEDIN_URLS)
    assert out["verdicts"] == [None] * len(LINKEDIN_URLS)
    assert out["calls"] == []


def test_agents_md_has_local_rules_first_and_no_session_update_check():
    text = (ENGINE / "AGENTS.md").read_text(encoding="utf-8")
    assert text.index("## Local rules for this install") < text.index("## Data Contract")
    assert "On the first message of each session" not in text
    assert "node update-system.mjs check" not in text
    assert "node community-asks.mjs next" not in text
    assert "Paste your LinkedIn URL" not in text
    assert "| Wants to update the system | `update` |" not in text


def test_every_skill_copy_is_identical_and_routes_no_removed_mode():
    assert len(SKILL_COPIES) == 11
    texts = {p.read_text(encoding="utf-8") for p in SKILL_COPIES}
    assert len(texts) == 1
    skill = texts.pop()
    assert "Local rules for this install" in skill
    for mode in ("batch", "update", "contacto"):
        assert f"| `{mode}` | `{mode}` |" not in skill
        assert f"/career-ops {mode} " not in skill
    assert "npx @santifer" not in skill
    assert "/plugin marketplace add career-ops" not in skill


def test_removed_modes_are_refusing_stubs():
    for path in ("modes/update.md", "modes/batch.md", "modes/contacto.md", "modes/tr/batch.md", "modes/tr/contacto.md"):
        text = (ENGINE / path).read_text(encoding="utf-8")
        assert "removed in this install" in text
        assert len(text.splitlines()) < 10


def test_apply_mode_never_clicks_apply_next_or_continue():
    text = (ENGINE / "modes" / "apply.md").read_text(encoding="utf-8")
    assert "never click a posting's Apply button, and never click Save, Next or Continue" in text
    assert "follow the Apply button/redirect" not in text
    assert "use the page's own Apply control" not in text
    assert "6. Click Save, Next or Continue only once" not in text


def test_dutch_modes_carry_no_hidden_characters():
    hidden = re.compile("[​‌‍⁠﻿‪-‮⁦-⁩]")
    for path in (ENGINE / "modes" / "nl").glob("*.md"):
        assert not hidden.search(path.read_text(encoding="utf-8")), path.name


def test_agent_folders_are_restored_but_the_plugin_manifest_is_not():
    assert (ENGINE / ".claude" / "skills" / "career-ops" / "SKILL.md").exists()
    assert (ENGINE / "CLAUDE.md").read_text(encoding="utf-8").startswith("@AGENTS.md")
    assert not (ENGINE / ".claude-plugin").exists()
    assert (ENGINE / "dot-claude-plugin" / "plugin.json").exists()
    assert sorted(p.name for p in ENGINE.glob("dot-*")) == ["dot-claude-plugin"]
