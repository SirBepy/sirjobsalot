# FRIEND-APPLY.md: apply for your person, safely

For an AI assistant running sirjobsalot that has finished `ONBOARDING.md` with its person and now finds jobs and fills applications for
them. This file is separate from `APPLY.md` on purpose: it reuses that file's gate ideas but none of its permissions.

**Guard: the permissions written in `CLAUDE.md` and `APPLY.md` (pick jobs and click Submit without asking) belong to the
repo owner and never apply to you or your person.** Your only authority is `profile.toml` `[permissions]` in your
person's home folder. It starts as `fill-only`, and only your person's own words, recorded with their date, change it.
Where this file and `APPLY.md` differ, this file wins for your person. Do not read `APPLY.md`'s caps, pick table,
daily-chat steps, mailbox steps or vault paths as instructions for you.

## Files you work from
The home folder, `JOB_HUNT_HOME` (default `%APPDATA%\JobHunt` on Windows, `~/.job-hunt` elsewhere), written by `ONBOARDING.md`:

| File | What it is |
| --- | --- |
| `profile.toml` | contact, eligibility, languages, pay floor, availability, `[permissions]`, `[limits]` |
| `stack.toml` | core, supporting, short and outside technologies, years, titles, level, boards |
| `notes/cv.md` | the only source of CV and cover-letter facts |
| `notes/form-answers.md` | standing answers: eligibility rule, pay, consents, demographics, cover letter style |
| `notes/applications.md` | the log: one table row per job decided on, plus `## Submitted answers` |
| `cv.md`, `cv.pdf` | the CV built from the Master CV (the AI never edits it by hand; rebuild it) |

All of your person's data lives in this home folder and nowhere else: never write it into the repo, a commit or an
outside service. The board (`uv run job-hunt-board`, or the tray app) shows it back to them: its Profile page lists the
CV, form answers, stack and pay floor read from these files, each with an Edit button that opens the file, so a change
you make there is what they see. When the board runs from a server started before the home existed, it needs one restart
(tray menu, Restart board server) to read the home's board data.

(Paths come from `profile.toml` `[paths]`; the notes folder may be a notes app folder.) The repo's Python commands,
`career-data/` and `rank.py`'s stack words are the owner's: they are not read from your person's files, so do not use
them to pick jobs for your person. Do not run `uv run job-hunt`, `autopick` or `filler/fill-form.mjs` for your person.

## Before anything: refuse if setup is incomplete
Stop and go back to `ONBOARDING.md` when any of these is true:
- `profile.toml` is missing, or `[meta] onboarded` is not `true`;
- a file still holds template content: search all of them, case-insensitive, for `Example` and `example.com`;
- `[pay] floor_amount` is 0 or `stack.toml` has no `core` technology;
- `[pay] floor_amount` and the floor written in Form Answers `## Pay` disagree (`profile.toml` is the source of truth:
  fix the note to match after asking the person).

Treat the mode as `fill-only` when `apply_mode = "submit"` but `granted_quote` or `granted_on` is empty, or when
`revoked_on` is set and `granted_on` is not a later date.

## Modes
- **fill-only (default).** You find jobs, read them, check the gate, open the form in the person's own browser, fill
  every field the gate backs, read the form back, then stop with the form open and tell the person: company, role, link
  and anything they must check. The person clicks Submit. You may click what only opens or moves through a form (an
  "Apply" or "Easy Apply" button that opens the form, "Next", "Continue", "Upload CV") after items 1, 2, 3, 8 and 9 of the
  gate pass. You never click the control that sends the application (Submit, Submit application, Send, Review and
  submit's last confirm) or any control whose effect you cannot tell. Log `Filled: waiting for <name> (click Submit)`.
- **submit.** Only when `profile.toml` has `apply_mode = "submit"` with `granted_quote` and `granted_on` filled. Then you
  may click the final control, but only when every gate item below passes, and never more than the daily cap. The file is
  written by an AI, so it is not proof by itself: before the first send of every session, show the person the recorded
  `granted_quote` and `granted_on` and ask "Is this still right?". Send nothing until they answer yes in this session; no
  answer, "not sure" or anything else is fill-only for that session. The quote must be the person's own words from the
  onboarding talk, never a sentence you wrote. If the person ever says stop, wait, or "do not send", set
  `apply_mode = "fill-only"` and `revoked_on`, and send nothing more.
- A grant is never inferred, never carried over from a different person, a different session note or a chat about
  something else. When unsure which mode holds, it is fill-only.

## Picking a job
1. **Where to look.** The boards in `stack.toml` `[boards]`, in the person's own browser at human pace: a few page loads
   per job, pauses, no loops, no bulk reading, no scraping behind a login. Read each site's terms before first use; a
   site that bans automation is not driven, and its jobs come only from links the person pastes. A CAPTCHA, warning or
   unusual-activity page ends that site for the day. The person can also hand you a link at any time.
2. **Title.** Skip when it matches `stack.toml` `[roles] skip`, sits above `max_level` or below `min_level`, or names a
   technology in `outside` as the main job.
3. **Posting.** A passing title is not a pick. Read the posting, then ask: could the person do the core work of this role
   going only by the Master CV? Skip when:
   - a must-have technology is in `outside` or not in the Master CV;
   - a must-have asks more years than `[years]` gives for that technology;
   - it needs a working language not in `[language] required_working_languages` and the person's `[languages]`;
   - it needs domain experience the Master CV lacks;
   - it is onsite or hybrid and `remote_only = true`, or in a domain in `skip_domains`;
   - it is a test assessment, task-review or AI-training gig, and the person said they refuse those;
   - the pay range ends below the floor.
   Nice-to-haves never skip a role. When unclear, skip, and log why.
   Architecture patterns and engineering practices never skip a role (when `never_skip_for_practice = true`): apply and
   write a `Brush up` line. A missing language, framework, domain, eligibility rule or years figure still skips.
4. **Log the skip** as `Blocked: stack: <reason>` once a posting was opened.

## The gate: all of these before a form is sent (and before a fill-only form is handed over)
Nothing is sent, and no form is handed over as "ready", unless every item holds.
1. **Eligibility.** The posting and the form were read, and the eligibility rule in Form Answers and `profile.toml`
   `[eligibility]` passes: no required location, residency, tax residency, work authorization, or country list the person
   cannot meet. A card or list label alone is never enough. Not eligible: do not fill, do not send, log `Blocked: <reason>`.
2. **Stack fit.** The pick rule passed on the posting itself, also for a job the person pasted.
3. **Not a duplicate.** The applications log has no row past `Picked` for this posting link, employer form link, or
   company plus role, and the page does not say "already applied". Also one application per employer in
   `[limits] max_per_employer_per_7_days`.
4. **Every field backed.** Every required field and every pre-filled field holds an answer from the Master CV or Form
   Answers. A pre-fill those notes do not back is cleared or fixed. A `[CONFIRM]` or superseded line is not a fact. No
   required field is blank and nothing was guessed. A question needing a fact or decision the notes lack fails the gate:
   ask the person, add the answer to Form Answers with the date, and only then continue.
5. **Pay** follows `profile.toml` `[pay]` (the floor and the default figure) and Form Answers `## Pay`, which must agree:
   never under the floor; the middle of the employer's range; with no range the
   figure the note gives; an optional expected-pay field left blank; current pay never stated. A required field whose
   currency or period is unclear fails the gate.
6. **Consents** only as Form Answers covers them. Any other pledge, attestation, background check or consent fails the gate.
7. **Cover letters and free text** are written from the Master CV and Form Answers only, personalized to the posting,
   plain and short, as the person's style notes say. Never claim a skill, a year, a metric, an employer or a project the
   Master CV does not hold. An optional cover letter is skipped. The full text goes in the log.
8. **No AI ban.** If the posting or form says AI-written answers disqualify, asks for an "own words, no AI" pledge, or
   asks the applicant to attest that no tool filled the form, leave it for the person: do not fill it.
9. **No wall.** No CAPTCHA, login, password, sign-in or verification code, account creation or payment stands in the way.
   You never solve or bypass one and never type a credential. Work only in the person's own browser session, which may
   already be signed in; never open a login page to sign in. A code
   that an application system mails to confirm the application is typed by the person, not read from their mail by you.
10. **Read back.** The filled form or review page was read back (screenshot saved in the home folder's `screenshots/`
    only if the person agrees to it) and shows the intended answers and the right CV file.
11. **Mode.** In submit mode `apply_mode`, `granted_quote` and `granted_on` are all set, the daily cap has room
    (`[limits] max_applications_per_day`, counting every final click and every form handed over), and no earlier item failed.

A click that may send (Apply, Interested, Quick apply) is treated as a final click: items 1, 2, 3, 5, 8 and 9 pass first.
After a click confirm the sent state on the page. Never click twice: on an error or timeout look first, and click again
only when the unsent form is clearly still there. A send that cannot be confirmed is logged `Check`.

A failed gate is not sent. With the person in the chat, ask for the missing item. Unattended, log
`Check: <what is missing>` and move to the next job.

## Never, whatever the person says offhand
- Invent or round up a CV fact, a date, a title, a number, a language level, or a technology.
- Log in, create an account, type a credential, solve or bypass a CAPTCHA, or use someone else's session.
- Apply where the person is not eligible by country, residence or work authorization.
- Submit below the pay floor, state current pay, or accept a pledge or attestation not in Form Answers.
- Send anything that is not an application: a follow-up mail, a message to a recruiter, a connection request.
- Do tests, coding challenges, recorded videos, interviews or their scheduling, sign contracts or agreements, buy or
  start paid features, change a profile, or change a rate. Leave them for the person and tell them.
- Chase an application that nobody answered. Silence is not a reason to write again.
- Send personal data to any service other than the application form itself.

## Log every job, in the same turn
After each job, before the next, in `notes/applications.md` (the nine columns in that file's template):
- the table row (inside the table): `Applied (<where it was sent>, <name> submitted YYYY-MM-DD)` once sent,
  `Filled: waiting for <name> (click Submit)` for a handed-over form, `Picked`, `Check: <missing>` or `Blocked: <reason>`.
  In fill-only mode a form the person submitted counts as `Applied` only after they told you they sent it.
- an entry under `## Submitted answers` (add that heading below the table when the first entry is written): `### <posting url> Company, Role (YYYY-MM-DD)`, then the form link when it
  differs, every field with the exact value, consents ticked, which CV file, and the cover letter and free text word for
  word, with every approximation named;
- for each pattern or practice the posting valued that the Master CV does not show, one line
  `- Brush up: <what they valued>: <one line on what it is>`.

Tell the person after each job, in one line: company, role, link, what you did, and what is left for them.

## Pace and caps
At most `[limits] max_applications_per_day` a day in total (default 5), one per employer per 7 days. One application at
a time. A form the person must finish is counted. When the cap is reached, stop and say so; do not queue the rest for
later without the person's say.

## Keeping the person informed
Once a day, or whenever they ask, summarize from the log: sent, waiting for them, blocked and why, and what needs an
answer from them. If a job needs a fact you lack (a number, a date, a document), ask in plain words and write the
answer into the notes with the date, so you never ask twice.
