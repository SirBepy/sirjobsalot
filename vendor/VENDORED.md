# Vendored: career-ops

- Upstream: https://github.com/career-ops-hq/career-ops (MIT, see `career-ops/LICENSE`)
- Pinned release: `career-ops-v1.40.0`, commit `9170fed51af6894753a9f520074529d15e38a004`, published 2026-11-10
- Vendored: 2026-11-12, from the codeload tarball of that commit

## Why vendored and pinned
the owner chose (2026-11-12) to use career-ops as the engine rather than build a fetcher: its scanner already covers
Himalayas, Remotive, RemoteOK, We Work Remotely, HN "Who is hiring?", Greenhouse and Lever, and its apply mode
fills forms and stops before Submit. Vendoring keeps one audited version and lets local fixes live in this repo's history.

## Local changes against upstream
- `tests/` and `web/` were not copied (about 25 MB, not used here).
- Agent config dirs: renamed to `dot-*` on 2026-11-12 so nothing loaded before the audit. Restored on 2026-11-13 after the
  apply-mode audit below (JH-4): `.claude`, `.agents`, `.codex-plugin`, `.cursor-plugin`, `.opencode`, `.qwen`, `.grok`,
  `.kimi`, `.omp`, `.antigravitycli` and `CLAUDE.md` (a one-line `@AGENTS.md` import, so a Claude session that reads files
  here loads the 100 KB AGENTS.md). **`dot-claude-plugin` stays renamed:** with it, the tree is installable as a Claude
  plugin, and a plugin install arms `hooks/hooks.json` (a SessionStart hook that runs `npm install` and creates
  `~/career-ops-data`). Never install this tree as a plugin.
- `package-lock.json` added (upstream ignores it), from `npm install --ignore-scripts`. `npm audit`: 0 vulnerabilities on 2026-11-12.
  The postinstall script (Playwright Chromium download) was skipped on purpose; run `npx playwright install chromium` by hand when the form filler needs it.
- `.gitignore` line `package-lock.json` removed so the lockfile is tracked.
- `providers/himalayas.mjs` (JH-2, 2026-11-12): optional search mode. The upstream browse feed (`/jobs/api`) reaches only the
  newest `max_pages` x 20 jobs of all categories; the first live run kept 0 of 500. An entry with `queries: [...]` now calls
  `/jobs/api/search?q=<query>&sort=recent&page=N` once per query instead (20 per page, `max_pages` per query, a short page or
  `offset + jobs >= totalCount` ends a query, jobs de-duplicated by URL). Without `queries` the upstream cursor walk is unchanged.
  Guards: at most 10 queries of at most 100 characters, same pinned host and HTTPS check, `redirect: 'error'`.
  Himalayas API terms (clause 113, read 2026-11-12): the apply link stays the `applicationLink` from the API (the parser already
  uses it), the shortlist names Himalayas and links each job, jobs are shown only to the owner (not passed to other boards), requests are
  spaced 1.5 s apart (about 40 a minute against the 60 a minute allowed without a key, 30 requests per daily run with our config),
  and the data refreshes every 24 hours so the feed runs once a day. Test: `tests/test_himalayas_provider.py`.
  Re-apply this change if the provider is replaced by a newer upstream version.
  2026-12-04: a search entry may set `country` (sent as the endpoint's `country` parameter, which keeps jobs open to that
  country, worldwide ones included); ours is `HR`. Terms re-read that day: clause 30A (`../the owner's private site notes).

- Apply-mode hardening (JH-4, 2026-11-13). Re-apply each one if a file is replaced by a newer upstream version:
  - `AGENTS.md`: a "Local rules for this install" section right under the title overrides everything else (never submit or
    click Apply/Save/Next/Continue, never touch LinkedIn, never update, never batch, nothing runs at session start, no
    community asks, no writes to `CLAUDE.md`/`MEMORY.md`, facts only from `cv.md` and the answers job-hunt passes in).
    Removed: the session-start "Update Check" section, the `update` and `contacto` rows of the mode table, the "paste your
    LinkedIn URL" onboarding option, the recurring-scan offer, the "Community asks" section and the Hired Wall share step;
    the "LinkedIn JD loading guard" now refuses LinkedIn instead of allowing one browser attempt; "Where rules live" no
    longer names `CLAUDE.md` or `MEMORY.md`.
  - `SKILL.md` (all 11 identical copies, `.claude/skills/career-ops/` is the one Claude loads): points to the Local rules;
    `batch`, `update` and `contacto` removed from the argument hint, routing table, menu and context lists; the
    "install career-ops with npx / plugin marketplace" offer replaced by a stop; the session-rename section removed.
  - `modes/update.md`, `modes/batch.md`, `modes/contacto.md`, `modes/tr/batch.md`, `modes/tr/contacto.md`: replaced by
    stubs that refuse.
  - `modes/apply.md`: a Local rule in Scope (open the form's own URL, never click Apply, Save, Next or Continue); the Step 7b
    hand-over, the "Job-board host" quirk and the Workday 404 quirk follow it; the `contacto` follow-up suggestion removed.
  - `modes/pipeline.md`, `auto-pipeline.md`, `oferta.md`: LinkedIn lines refuse instead of trying a browser; the
    `community-asks.mjs next` steps removed. `modes/agent-inbox.md`: runs only when invoked, never at session start.
    `modes/_shared.md`: WebSearch no longer lists "LinkedIn contacts".
  - `modes/nl/README.md` (4) and `modes/nl/_shared.md` (2): U+200B zero-width spaces stripped.
  - `liveness-api.mjs`: the `linkedin` rung (LinkedIn's guest job API) removed. Its now unused `classifyLinkedInPosting`
    and the two marker regexes stay in the file as dead code, to keep the diff against upstream small.
  - `liveness-browser.mjs`: `rejectPrivateOrInvalid` returns `linkedin_refused` for linkedin.com, lnkd.in and their
    subdomains, and `validateUrlSecurity` throws for them. Those two guards sit in front of the liveness, `browser-extract.mjs` and
    `archive-posting.mjs` paths and their route guards. `lib/jd-page-fetch.mjs` has its own LinkedIn refusal. One unguarded
    `page.goto` remains in `openrouter-runner.mjs`, which only the batch and OpenRouter paths use, and batch is banned here.
  - `modes/outcome.md`: the Hired Wall offer on a `hired` outcome removed.
  - Em dashes on lines this repo commits as changed are replaced by a comma or colon (the commit gate refuses em dashes):
    `AGENTS.md` "Where rules live" and the LinkedIn guard, the "Job-board host" quirk in `modes/apply.md`, and the
    `language.modes_dir` line of every SKILL.md copy.
  - Not edited: the other localized `modes/<lang>/` files. The Local rules in AGENTS.md override them; our profile uses
    the English modes.
  - Tests: `tests/test_vendor_local_changes.py`.
- Playwright Chromium installed 2026-11-13 with `npx playwright install chromium` (playwright 1.64.1 from the lockfile,
  Chrome for Testing 156.0.8078.4 from cdn.playwright.dev, `npm audit` 0 vulnerabilities that day). It went to the shared
  `%LOCALAPPDATA%\ms-playwright` cache, where Playwright's own clean-up removed browser builds 1243 and 1247 that no
  installed project still referenced.

## Apply-mode audit, 2026-11-13 (JH-4, read and grep only)
Scope: `AGENTS.md`, `CLAUDE.md`, `modes/apply.md`, `modes/_shared.md`, every SKILL.md copy, every `dot-*` folder, `hooks/`,
and the scripts apply mode runs (`apply-scope.mjs`, `application-answers.mjs`, `prepare-application.mjs`, `ats-payload.mjs`,
`application-artifacts.mjs` and their 52 transitive imports). Nothing malicious: no obfuscation, no exfiltration, no hook that
auto-approves, no permission-bypass flag in any instruction file, no bidi characters. None of the apply scripts can submit an
application. Verdict: **no unresolved FAIL** after the hardening above.
- FAIL, fixed: the session-start update check (AGENTS.md) and the `update` mode (git fetch + `update-system.mjs apply`).
- FAIL, fixed: LinkedIn automation (onboarding from a LinkedIn URL, one browser attempt per LinkedIn posting, the liveness
  rung on LinkedIn's guest API).
- FAIL, fixed: the `batch` mode, which runs `claude -p --dangerously-skip-permissions` and `grok --always-approve`.
- WARN, fixed: apply mode clicked the posting's Apply button and Save/Next/Continue; community asks and the Hired Wall open
  GitHub pages; a recurring-scan offer; agent-inbox drained at session start; rules written to `CLAUDE.md`/`MEMORY.md`;
  `contacto` LinkedIn outreach; the SKILL.md install offer (`npx`, an unpinned plugin marketplace) and session renames.
- WARN, kept: Canva export (`modes/pdf.md`) and `gh search` evidence (`modes/oferta.md`) run only when switched on in
  `config/profile.yml`, and ours does not switch them on. `set-status.mjs` to Interview runs `archive-posting.mjs`, which
  now refuses LinkedIn through the guard. The Ashby quirk in apply.md opens the form in the system browser.
- WARN, kept: `hooks/hooks.json` is inert unless the tree is installed as a Claude plugin; `dot-claude-plugin` stays renamed.
- Not read in full (grepped only): `modes/oferta.md`, `pipeline.md`, `auto-pipeline.md`, `pdf.md`, `expand.md`, the localized
  modes, `batch/*.md`, `docs/`, and the liveness and tracker scripts beyond their network and exec calls.

## Supply-chain audit, 2026-11-12 (read and grep only, nothing executed)
No FAIL. Scan path (scan.mjs plus all 142 providers it loads): no eval, no telemetry, network only to job boards and ATS APIs,
writes only under the data root, child_process only behind a user-written `parser:` entry (none in our portals.yml).
WARNs to respect:
- Never run `update-system.mjs`: it pulls new code from GitHub. Updating = vendor a newer tag and re-audit the diff.
- Never run `batch/batch-runner.sh` or `batch-tailor.mjs`: they start AI CLIs with permission checks off.
- Never `direnv allow` the `.envrc`.
- Before apply mode: AGENTS.md tells the agent to run the update check every session, and `modes/nl/*.md` contain
  zero-width spaces. Both fixed on 2026-11-13, see the apply-mode audit above.

## Running
The scanner never runs with career-ops as the Claude session's working folder. The Python wrapper runs it with
`CAREER_OPS_ROOT=<repo>/career-data` and `CAREER_OPS_NO_ASKS=1`: `uv run job-hunt`.
