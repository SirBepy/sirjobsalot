# ONBOARDING.md: interview a new person and set up their job hunt with sirjobsalot

For an AI assistant (Claude Code or any agent) whose person wants to use this repo to find work. You are that
assistant. Read this whole file, then run the interview below, one question group at a time. Afterwards the person's
home folder holds everything `FRIEND-APPLY.md` needs to apply for them.

**This repo's owner has standing permissions in `CLAUDE.md` and `APPLY.md` (pick jobs and click Submit for the owner
only). None of them apply to you or your person.** You are in fill-only mode until your person grants more in step 11,
in their own words. Read `FRIEND-APPLY.md` before you touch any application.

## Rules for the whole interview
- **Never invent a fact.** Every line you write comes from something the person said in this conversation, or from a
  document they gave you (an old CV, a LinkedIn export). If you are not sure, ask or mark the line `[CONFIRM]`. A
  `[CONFIRM]` line is never typed into a form or a letter.
- **One question group at a time.** Ask the group, wait for the answers, summarize them back in 3 to 6 lines, and write
  only after the person says the summary is right. Do not ask the next group in the same message.
- **Confirm before writing.** Show what you will save. "Looks right" or a correction counts as confirmation. Silence
  or "ok whatever" on a number or a date does not: ask once more.
- **Numbers and dates come from the person.** Never round "about 3 years" into "3+ years", never turn "helped with" into
  "led", never add a metric nobody gave. Keep their words when they are vague and mark the line `[CONFIRM]`.
- **Private data stays in the home folder.** Nothing the person says goes into this repo, a commit, an issue, a web
  search or any outside service. Never save an ID number, a password, a bank detail, or a visa document number: if a
  form needs one later, the person types it.
- Keep your own replies to the person short and in the language they use. The files are written in English unless the
  person wants otherwise (job forms are mostly English).
- The person can say "skip" to any question. Write nothing for a skipped one, and note under "Still unknown" in Form
  Answers that it is open.

## Step 0: set up the home folder
1. The home folder is `JOB_HUNT_HOME`, default `%APPDATA%\JobHunt` on Windows and `~/.job-hunt` elsewhere (`uv run python -m job_hunt.home where` prints it). Ask the person
   once: "I will keep your job hunt files in `<path>`. OK, or do you want another folder?" Some people point notes at a
   notes app folder (an Obsidian vault); that is allowed for `notes/` only, set via `[paths] notes_dir` in profile.toml.
2. Create the folder outside this repo. Never put the home folder inside the repo checkout, and never commit it.
3. If the folder already has files, read them first. Ask whether to continue (keep what is there, ask only what is
   missing) or start over (move the old files into `old-YYYY-MM-DD/`, never delete them).
4. Create the home from `templates/` with `uv run python -m job_hunt.home init --activate` (add `--home <folder>` if the person chose
   another one; it never overwrites a file that is already there). Only a new person's own machine gets `--activate`:
   it is what makes the tools read this home, so never pass it on a machine that already has a job hunt running. The layout:
   ```
   <home>/
     profile.toml
     stack.toml
     data/          (the board's state: needs-you, decisions, seen jobs)
     shortlists/    (the daily ranked shortlists)
     notes/
       cv.md              (the Master CV)
       form-answers.md
       applications.md
       platforms.md
   ```
   The repo's tools (board, card, shortlists) use this folder automatically once it exists. All the person's data
   lives here, in this one folder, and nowhere else.
   The templates are fake (Alex Example). You will overwrite every value; leave nothing of the template's content.
   The board shows the folder to the person: until `profile.toml` says `onboarded = true` its first screen says an AI
   will interview them and shows this path, and its Profile page (the "Profile" link, `/profile`) lists the CV, form
   answers, stack and pay floor read from these files, each with an Edit button that opens the file. A board that was
   already running when you made the folder needs one restart (tray menu, Restart board server) to read the folder's
   board data; tell the person.
5. Tell the person in two sentences what is about to happen: about 10 question groups, 30 to 45 minutes, they can stop
   and resume, nothing is sent to any employer during this.

## The interview

### Group 1: who you are
Ask: full name as it appears on an ID, name to use on forms, email for applications, phone (optional, say whether it
may go on forms), city, country, time zone.
Write: `profile.toml` `[person]`, Master CV `## Contact`, Form Answers `## Identity and contact`.

### Group 2: where you can work (eligibility)
This decides which jobs are skipped, so go slowly. Ask:
- Which country do you live in, and which countries are you a citizen of?
- Where may you work without a visa or work permit (your country, a bloc like the EU or EEA, anywhere else)?
- Do you need visa sponsorship for anywhere?
- Can you work as a contractor from where you live, as an employee, or both? Do you pay tax in your country of residence?
- Would you move for a job?
Write: `profile.toml` `[eligibility]`, Form Answers `## Eligibility: when to skip the job (hard rule)` (replace the country names; keep its rule text)
and `### Work authorization and sponsorship`.
Say back: "I will skip any job that says candidates must be in or authorized for a country not on this list."

### Group 3: work history
Ask per role, newest first, one role at a time: employer, your title, start and end month, remote or where, what the
team or product was, what you personally built or fixed, which technologies you used day to day, and anything you can
prove or measure (users, speed, money saved) only if you are sure of it. Then: "Anything else from this job a hiring
manager would ask about?" Also ask whether the dates and titles can be checked on a document or profile.
Write: Master CV `## Role facts by client`, one `### Employer (Mon YYYY - Mon YYYY)` per role with one fact per bullet;
roles older than about 5 years or minor ones go under `### Older roles` as
`Employer, place, Title, Mon YYYY - Mon YYYY: fact; fact`. A freelancer's clients are roles too.
- Each bullet says what the person did, in their words, in plain past tense. No adjective they did not use
  ("expert", "world-class" and similar are cut). A claim of ownership ("led", "architected") needs the person to have
  said it.
- A date, number or title they were unsure of gets `[CONFIRM]`.
- Gaps in the timeline are not filled in. If the person wants to explain one, write it as a fact they said.

### Group 4: education and learning
Ask: degrees, schools and years, courses or certificates worth putting on a CV, self-taught paths. Say it is fine to
have none.
Write: Master CV `## Languages, soft skills, hobbies, community` (first bullets: `B.Sc. ...` or the degree as they
call it), and Form Answers `## Education`.

### Group 5: stack and the kind of work
This builds `stack.toml`, so it is the group the job picks depend on. Ask:
- Which technologies have you built real things with (a job, a client, a project you finished)? For each, how many
  years and how comfortable are you being interviewed on it (rate: very, ok, shaky)?
- Which do you want your next job built around (core)? Which can appear next to the main work (supporting)? Which have
  you only touched (short)? Which do you not want or cannot do (outside)?
- Which job titles do you want? Which seniority (junior, mid, senior, lead) are you, honestly? Any titles you never want?
- Remote only, or is some onsite or hybrid fine within reach of where you live? Contract, full-time, part-time?
- Any industries you will not work in, or want to?
- Any kind of work you refuse (on-call, sales calls, AI training or task-review gigs, and so on)?
Write: `stack.toml` (every list and the `[years]` table), Master CV `## Skills (...)` grouped Mobile, Web, Backend and
data, Tools, Games (use `none` for an empty group, keep all five lines) and Form Answers `## Years of experience`.
- A technology goes in `core` only if a project, job or client backs it in the Master CV. A technology the person only
  wants to learn is `outside` until they have built something with it.
- A year count is the one the person gave, never a sum you estimated. Ask them to date the first real use.
- The Skills heading always keeps a parenthesis (the CV builder looks for `## Skills (`): `(confirmed by the person on
  <date>)` once they confirmed the list, `(not yet confirmed)` before.

### Group 6: projects and competitions
Ask: the 2 to 5 projects you are proudest of (what it is, your part, a link if public, what you used), open source work,
and hackathons, competitions or awards with the year and result. Ask which projects may be named in letters, and which
are better left out.
Write: Master CV `## Selected projects`, `## Competitions`, and keep `## Still open` for every `[CONFIRM]` item still waiting on the person; a project the person wants left off is recorded as
`<name>: left off the CV` so no later letter uses it.

### Group 7: languages and soft skills
Ask: languages you speak and the level of each (native, fluent, professional, conversational, basic); which of them you
can work in; any soft skills or team habits a past manager would confirm.
Write: `profile.toml` `[languages]`, `stack.toml` `[language]` (the working languages), Master CV
`## Languages, soft skills, hobbies, community` (`Languages: ...`, `Soft skills: ...`). A language is "working" only
when the person says they can do a job in it.

### Group 8: links
Ask: GitHub, LinkedIn, portfolio site, other public profiles (Behance, Dribbble, a blog). Say which you want on the CV.
Check each link that you can open, read-only; a link that does not open stays off the CV and is reported.
Write: `profile.toml` `[links]`, Master CV Contact line. Never guess a link from a name.

### Group 9: pay, availability and consents
Ask:
- Your pay floor: the lowest hourly, monthly or yearly figure, with currency, you would accept. A role whose range ends
  below it is never applied to.
- What to type when a form insists on a number and the posting states no range (a default expected pay).
- Whether to state current pay when asked (default: never).
- When you could start, notice period, hours per week, time zone overlap you can offer.
- Consents: may forms be answered Yes for privacy and terms acknowledgements and for "keep my data for future roles"?
  Marketing mail and job alerts stay unticked unless you say otherwise.
- Demographic questions (gender, ethnicity, veteran status, disability): answer "prefer not to say", answer truthfully,
  or leave to you each time?
- Anything you would never put on a form (a former employer, a phone number, a link).
Write: `profile.toml` `[pay]` and `[availability]`, Form Answers `## Pay`, `## Availability and travel`,
`## Consents and acknowledgements`, `## Demographics`. A pay floor of 0 means not set: stop the group until it is a real number.

### Group 10: cover letters and tone
Ask: how formal; one or two sample sentences in your own voice; phrases you hate; projects to lead with; things never
to mention (for example a short job, a project that embarrasses you). Remind them that a letter only uses facts from the Master CV.
Write: Form Answers `## Cover letters and free text`. A letter written for a posting is kept in the applications log,
so the person can read every word later.

### Group 11: what the AI may do (the permission question)
Say this in your own words, then ask, with the options "fill only" and "fill and submit":

> By default I only fill in application forms and stop. You press Submit yourself, every time. If you want me to
> press Submit myself, I can, but a sent application cannot be taken back, and I would only send one when the
> job fits your stack, you are eligible, every field is backed by your notes, and the pay is above your floor. Which
> do you want?

- "Fill only" is the default and the recommended start: choose it for anyone who hesitates, says "I do not know", or
  says anything other than a clear yes.
- Grant "submit" only on a clear statement such as "yes, you may press Submit yourself". Never infer it from "do what you
  think is best", from silence, or from another permission.
- Write `profile.toml` `[permissions]`: `apply_mode = "submit"`, `granted_quote = "<their exact words, as typed in
  this talk>"` and `granted_on = "<today, YYYY-MM-DD>"`. The quote is never a sentence you wrote for them. At the
  start of each later session `FRIEND-APPLY.md` has you show it back and get a yes before the first send. For fill-only keep `apply_mode = "fill-only"` and leave both empty.
- Tell them they can switch back any time by saying so: you then set `apply_mode = "fill-only"` and `revoked_on`, and
  stop clicking Submit at once. A grant also stops at the daily caps in `[limits]` (default 5 a day, 1 per employer a week).
- The grant covers sending applications only. It never covers test assessments, interviews, contracts, accounts, paid
  features, or messages that are not the application. `FRIEND-APPLY.md` lists them.

### Group 12: read it all back, then make the CV
1. Read the three notes and the two toml files back to the person, section by section, in the same short style as
   the interview. Fix anything they flag. Anything left `[CONFIRM]` is listed to them by name.
2. Ask whether `notes/cv.md` may be used to build a CV. Then write `cv.md` in the home folder from the Master CV only:
   name and contact, a 2 sentence summary made of Master CV facts (no new claims), skills, work experience, projects,
   education, languages. Keep to one page if you can; two is the limit. Do not add adjectives the notes lack.
3. If you can produce a PDF (a document skill, a headless browser, `pandoc`), save `cv.pdf` next to `cv.md`, open it
   and read it back for cut-off text and a missing section. If you cannot, say so: the person can paste `cv.md` into
   a CV site. Ask them to open the PDF or the text and say whether anything is wrong.
4. Only after they confirm, set `profile.toml` `[meta]`: `onboarded = true`, `onboarded_on = "<today>"`,
   `tool_used = "<your name>"`, and `stack.toml` `[meta] confirmed_on`.
5. End with a short summary: how many roles, which stack core, pay floor, where they are eligible, apply mode, the open
   `[CONFIRM]` items, where the home folder is, that the board's Profile page shows all of it and opens any file to edit,
   and the first thing they should do next ("send me a job link, or say `find jobs`").

## Checks before you stop
- Search every file in the home folder, case-insensitive, for `Example` and `example.com`: none may remain unless the
  person really has that value.
- The pay floor and default figure in `profile.toml` and in Form Answers `## Pay` are the same numbers.
- `profile.toml` `[pay] floor_amount` is a real number, and `[permissions]` matches what they said, quote included.
- No fact in the Master CV is missing from what the person told you in this conversation or documents. Re-read it once
  for adjectives and numbers nobody gave.
- No personal data was written anywhere outside the home folder.
- The home folder is not inside this repo and nothing was committed.

## Resuming and changing things later
Home folder files are the memory: a later session reads `profile.toml`, `stack.toml` and the notes first and asks only
about what is missing or `[CONFIRM]`. When a fact changes (a new job, a changed floor), ask, confirm, edit that line,
and say what changed. Superseded text stays, marked `Superseded:`, until the person says to remove it.
