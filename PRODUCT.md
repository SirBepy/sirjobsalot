# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users
One person, the owner, a freelance developer looking for remote contract work and for hackathons,
game jams and grants worth entering. He opens the board once a day on a desktop browser, usually in a bright room, and
triages the day's list in a few minutes. The phone is a fallback, not the main device. He prefers a dark theme but
finds near-black, moody dark themes unpleasant, and finds dense, small-text layouts hard to scan.

## Product Purpose
A local page (`uv run job-hunt-board`, loopback only) with two jobs. Claude picks and sends job applications itself, so
for jobs the page shows what it did: which jobs it applied to for the owner, which it did not, and why. For competitions it
turns the opportunities into one list the owner can triage quickly: Apply, Later or Reject, decisions persisted, with nothing
important (a deadline, a missing prize, a banned AI rule, an in-person trip) easy to miss. Apply records a decision,
and on a competition also opens its page in a new tab for the owner; the board itself never contacts any site.

## Positioning
Built for exactly one person's rules: prize-first ordering, AI-use rule shown per event, eligibility checked, only
in-person events tagged, ineligible items hidden with a note. No job board or hackathon aggregator shows these
together.

## Operating Context
- One page: "Needs you" (what only the owner can do, ticked off by him), a dashboard of four blocks (applications, what
  waits in the jobs list, competitions, platforms), then every job Claude considered under Applied or Not applied. A job, the platforms and the competitions open in
  a side pane. The owner reaches it from a tray app that starts with Windows and shows the "Needs you" count.
- A silent application is only waiting: the board never asks the owner to follow up (the owner, 2026-12-06).
- Data is written by Claude from the source pages and the vault notes (applications, platforms); the board only draws it
  and orders it (competitions: prized first, then prize unknown, then "No prize", each by date; jobs: newest first).
- No network at runtime: fonts and icons are vendored. JSON API and CLI are fixed.

## Capabilities and Constraints
- One view only: no compact mode, no view toggle.
- Every item links out. Each competition line: name, kind, AI rule (allowed, encouraged, banned clearly distinct),
  prize or "No prize", end date. An "In person, city" tag appears only when the event is in person, and online is never
  labelled.
- Opening a competition shows a live timer, "starts in N days, ends in N days", start and end with weekday and ISO week,
  a month calendar with today ringed, prize, who may join, the AI rule quoted, the link.
- Ineligible items hidden with a one-line note. Apply, Later, Reject on every competition waiting for a decision and on
  every job still open, in the pane.
- The owner reads each job once: every job not applied to says why, and Archive puts it away for good until he restores it.
- The owner sees at a glance every place he has a profile, which ones only send jobs, and which were found and not scanned,
  with the reason.
- Keyboard shortcuts are not wanted for now.
- Icons: Phosphor (vendored). Font: Inter (vendored).

## Brand Commitments
Dark theme preferred, but soft and readable, not near-black or neon. Calm and clear over clever. A dashboard on top
(the owner, 2026-12-04), kept quiet: no stacked pill rows, no boxed tags, nothing decorative.

## Evidence on Hand
Real data in `career-data/data/competitions.json` (seeded from `src/job_hunt/board/seed.json`), shortlists in
`shortlists/*.json`, portal items in `career-data/data/portal-items.json`, the platforms note in the vault. Test
fixtures in `tests/fixtures/board/`.

## Product Principles
- The list is the product: every row answers "is this worth my time" without opening it.
- Warnings are loud, normal is quiet: unknown prize, banned AI, in-person, closing soon stand out; everything else rests.
- Decisions are one tap, reversible-looking but permanent: buttons say what they do, feedback confirms what was saved.
- Never invent or soften a fact the source page states; unknown is shown as unknown.

## Accessibility & Inclusion
Readable text size and contrast on a dim theme, visible keyboard focus, state never carried by color alone (statuses,
AI rules and prizes are said in words), respects reduced motion.
