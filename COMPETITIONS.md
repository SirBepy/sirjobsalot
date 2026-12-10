# Competitions: how Claude refreshes `competitions.json`

The board's Competitions area (Hackathons, Game jams, Grants) shows what is in
`career-data/data/competitions.json` (gitignored, machine state). Claude writes that file by reading sources like a
person would. The board never fetches anything itself.

The first `uv run job-hunt-board` copies `src/job_hunt/board/seed.json` to that path when the file does not exist.
After that the file is Claude's: refresh it, never delete the seed copy blindly.

## Refresh steps (the 14:00 chat, see the owner's private daily-run notes)

1. Read `career-data/data/competitions.json`. Keep every entry whose `end` is still in the future. Entries that have
   ended can stay or go: the board hides them.
2. For each source in the "Sources and terms" table whose verdict says Allowed (not Grey, never one in "Rejected or
   unusable sources"), open its pages one at a time, like a person: one page per jam or event, no crawling, no API,
   no parallel fetches, no script that loops over pages. Stop at the first sign that a page refuses automated reading
   and note the source as blocked in the final message.
3. For every new or changed event, fill the fields below from the real page. Never copy a value from a listing page,
   an aggregator or memory.
4. Write the file as one JSON list. Run `uv run job-hunt-board --summary`: any `problem:` line on stderr names the entry
   and the field to fix. Fix it before continuing.
5. Set `checked_on` to today for every entry whose page you re-read.

## Fields

| Field | Required | Meaning |
| --- | --- | --- |
| `name` | yes | The event's own name |
| `kind` | yes | `hackathon`, `jam` or `grant` (named on its line; a grant is dated by its deadline) |
| `url` | yes | The page you read, `http://` or `https://` |
| `start` | no | ISO date and time **with timezone**, e.g. `2026-12-04T18:00:00+01:00` or `...Z`. Leave out when not announced |
| `end` | grants: yes | ISO with timezone. For a grant this is the application deadline |
| `prize` | no | Exact text of what is offered, as the page states it. See "Prize" below |
| `ai_rule` | no | `allowed`, `encouraged`, `banned` or `unknown` (missing means `unknown`) |
| `ai_quote` | when `ai_rule` is not `unknown` | One line quoted word for word from the rules page |
| `eligibility` | no | Who may join, in the page's own words, short |
| `eligible` | no | `false` hides the item (age limit, residents only, and so on). Missing means shown |
| `in_person` | no | `true` only when the owner must travel. Online events leave it out or `false` |
| `city` | with `in_person` | City of the event |
| `source` | yes | Where it was read, e.g. `itch.io`, `nlnet.nl`, an organiser's site name |
| `checked_on` | yes | `YYYY-MM-DD` of the day the page was read |
| `host` | no | Organiser |
| `prize_items` | no | List of the individual prizes, shown in the detail view |
| `prize_note` | no | For a no-prize event, the page's own wording |
| `note` | no | One short extra fact for the card (for example "The form has an AI disclosure section") |

### Prize

Anything of value is a prize: cash, tokens, credits, licences, vouchers, hardware, a flight. Write exactly what the
page says, with amounts and currency as written ("$300 cash + licences and vouchers"). Never write a bare number you
guessed, and never convert a currency.

- The page states there is no prize: `"prize": "none"` (and quote it in `prize_note` if the page does).
- You could not find or read the prize: leave `prize` out. The board shows "Prize unknown, check the page" and ranks
  the item between prizes and no-prize, so it is never hidden and never passed off as "no prize".

### AI rule

Read the rules or FAQ section, not the description. `ai_quote` is the line that decides it.

- `banned`: AI use in entries is forbidden.
- `encouraged`: the event asks for or rewards AI use.
- `allowed`: AI is permitted. Also use this when it is allowed with limits (the quote carries the limits).
- `unknown`: the page says nothing about AI. Leave `ai_quote` out. Never guess.

### Eligibility

Quote who may join. Set `eligible: false` for age-limited, student-only, country-limited (Croatia not included) or
invite-only events; the board then shows one line such as "1 hidden: Harvest, ages 13 to 18". If the page never says
who may join, leave `eligibility` out: the card shows "Eligibility not stated, check the page" and stays visible.

### Dates

Use the timezone the page states. If a page gives a date line with no timezone, store it as UTC and say so in `note`.
Never invent an end date: leave `end` out when the page has none.

## Sources and terms

A source is added only after its terms were read and the verdict written in this table. A site with no terms page is
judged on `robots.txt` and its footer, and the row says so. **Never use** Devpost,
DoraHacks, Taikai, Luma or Algora: their terms ban scraping or automated access (decision D53, 2026-11-19). Sites
checked later that ban, refuse or object to automated reading, or that gave nothing usable, are in "Rejected or
unusable sources" below.

| Source | Used for | Terms read | Verdict |
| --- | --- | --- | --- |
| itch.io jam pages (`https://itch.io/jam/<name>`) | Game jams | 2026-11-19: Terms of Service (updated April 15 2023) and `robots.txt` | Allowed to read one page at a time. The terms have no sentence on bots or scraping; `robots.txt` does not disallow `/jam/`. Use the page like a person, no API, no crawling |
| nlnet.nl (`https://nlnet.nl/propose/`) | Grants | 2026-11-19: `robots.txt`, privacy statement (no terms-of-use page found) | Allowed to read the pages one at a time. `robots.txt` does not disallow `/propose/` or `/foundation/policies/` |
| sheepai.app (`https://www.sheepai.app/`) | Croatian AI hackathon series | 2026-11-19: `robots.txt` (`User-Agent: *`, `Allow: /`). No terms page: the footer links only Past Events, Sponsor, Wall of Fame, Reviews, contact and cookie settings | Allowed, one page at a time. No automation clause found. No upcoming event: the newest is "Summer 2026 / May 16th, 2026 - Split" and the page says "We'll notify you when the next SheepAI hackathon opens" |
| dev.events (`https://dev.events/EU/HR`) | Finding Croatian events only | 2026-11-19: `robots.txt` (`User-agent: *`, `Allow: /`; only `meta-externalagent` and `meta-webindexer` are disallowed). No terms page: footer has RSS, FAQ and a contact address | Allowed to read the Croatia list. No automation clause found. The list held 3 conferences and no hackathon, so nothing was added |
| split-techcity.com (`https://split-techcity.com/kalendar/...`), the Startup.hr event calendar | Croatian hackathons posted by organisers | 2026-11-19: `robots.txt` has no Disallow line, only `Crawl-delay: 10`. No terms page: the footer links only news, community, events, jobs, projects, about, contact | Allowed, one page at a time, wait at least 10 seconds between pages. No automation clause found. Gave NeoData 2027 |
| hackathon.com (`https://hackathon.com/`, `/online`, `/country/Croatia`, `/event/...`) | Online hackathons | 2026-11-19: `robots.txt` (`User-agent: *`, empty `Disallow:`) and `https://hackathon.com/terms` (last updated October 25, 2017) | Grey, ask the owner before adding events from it. No bot clause found, but the nearest line is "You may not distribute, modify, transmit, reuse, download, repost, copy, or use said Content, ... for commercial purposes or for personal gain, without express advance written permission from us." That could cover the owner's own prize hunting. The two events already in the file from it are hidden (`eligible: false`). The listing is thin (4 upcoming, 2 online) and Croatia shows "no upcoming hackathons" |
| mlh.io (`https://mlh.io/seasons/2027/events`, redirects to mlh.com) | Student hackathons | 2026-11-19: `robots.txt` on mlh.com (disallows `/account/`, `/graphql` and similar, not `/seasons/`) and `https://www.mlh.com/terms` (last updated June 16th, 2021) | Allowed for personal use, one page. No bot clause; the licence is "solely for your personal purposes and non-commercial use". All 24 listed events were "In-Person" outside Croatia, so nothing was added |
| codeweek.eu (`https://codeweek.eu/blog/...`) | EU Code Week hackathon in Croatia | 2026-11-19: `robots.txt` (`User-agent: *`, empty `Disallow:`). No terms page: the footer has a privacy policy and a cookies policy only | Allowed, one page at a time. No terms-of-use page exists to read; the pages named hold no automation clause. Its only Croatian hackathon is 20 December 2025 for pupils aged 15 to 19, so nothing was added |
| hackclub.com | Hack Club programs | 2026-11-19: `robots.txt` (`Allow: /`) and `https://hackclub.com/privacy-and-terms` | Allowed, one page at a time. No automation clause found. No event page was read, nothing added |
| hub385.com | Zagreb tech hub | 2026-11-19: `robots.txt` is empty. No terms page: the footer has contact details, social links and award logos | Allowed, one page at a time. No automation clause found. The homepage shows no hackathon, nothing added |

### Rejected or unusable sources (do not read their event pages)

| Source | Checked | Why |
| --- | --- | --- |
| hackathons.cassini.eu (`/croatia`) | 2026-11-19 | `robots.txt` is a 404 and the page answered HTTP 403 Forbidden to an automated fetch, so it blocks automated reading at least from this client |
| eventornado.com | 2026-11-19 | `https://eventornado.com/terms-of-service` (modified September 15, 2026), section 5: "collecting the content or information belonging to our users or Pristine Agency, or otherwise accessing the Services, using automated means without our permission;" |
| eestec.hr (EESTEC LC Zagreb, NeoData's organiser) | 2026-11-19 | `robots.txt` has `Disallow: /` for ClaudeBot, anthropic-ai and Claude-Web, plus `Content-Signal: search=yes,ai-train=no,use=reference`. Only the homepage and `robots.txt` were fetched, once, before this was seen; the event page was not read. NeoData comes from split-techcity.com |
| gdg.community.dev (GDG Zagreb) | 2026-11-19 | Google Terms of Service, `https://policies.google.com/terms`: "using automated means to access content from any of our services in violation of the machine-readable instructions on our web pages". `robots.txt` allows the event page and sets `Crawl-delay: 2`; whether the Google terms govern this site is unclear and its Zagreb event was in March, so left out |
| lablab.ai | 2026-11-19 | `robots.txt` has `Content-Signal: search=yes,ai-train=no,use=reference` and `Disallow: /` for ClaudeBot and other AI agents. The homepage redirects to starfieldlabs.ai and no terms were read |
| qnx.com (QNX Global Hackathon 2026) | 2026-11-19 | The site redirects through blackberry.qnx.com to qnx.software, which was not checked. No terms or hackathon page was read |
| hackjunction.com, sprint-zagreb.odoo.com | 2026-11-19 | Nothing to read: hackjunction.com returns an empty stub, sprint-zagreb.odoo.com returns HTTP 404 |
| dnevnik.hr | 2026-11-19 | Article pages answered HTTP 403 Forbidden to an automated fetch |
| Luma pages found through web search (Treblle "Ship Happens", Cursor Hackathon Zagreb) | 2026-11-19 | Luma is on the never-use list; not opened. Search results marked the Treblle event a past event |

Add a row per new source with the exact date the terms were read and a one-line quote or "no automation clause found".
A source whose terms or `robots.txt` forbid automated reading, or that gave nothing usable, goes in "Rejected or
unusable sources" above (or the "never use" list when it is a known scraping ban).

## Where the sources are not enough

Hackathons are the thinnest kind: there is no Croatian aggregator, so a hackathon appears only when Claude has read the
organiser's own page and recorded the terms verdict above. A list with no hackathon is correct when nothing was found.

State on 2026-11-19: no open, eligible hackathon was found on a source that passes. Web search snippets (pages not
read, dates unverified) dated these Croatian events before today: HACKL, Space Tech Hackathon, Engage 2, Junction,
Cursor Hackathon, Hacknite. SheepAI Split and the Code Week finals were read and are past. The owner finished university, so
student-only, school-pupil and country-limited events are stored with `eligible: false` and show as hidden. Three such hackathons are in the file (NeoData 2027, AI Builders Challenge North
America, Xylem Global Student Innovation Challenge). Re-check sheepai.app and split-techcity.com `/kalendar/` at each
refresh: SheepAI says it will announce the next edition there.
