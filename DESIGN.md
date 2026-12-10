# Design

The visual system of the opportunities board (`src/job_hunt/board/static/`). Product truth lives in `PRODUCT.md`.
Mode: Operate. Direction was pinned by the owner's brief (calm, clear, dim not moody), so no direction roll was run. The owner
picked the dashboard layout from a mockup on 2026-12-04, after calling a busier first version ugly.

## Scene and theme
the owner triages the list in a bright room, wants a dark theme, and dislikes near-black and cramped text. The theme is a
dim slate (`--bg #232830`, blocks and pane `--s1 #2b313b`), lifted well above black, with near-white text
(`--text #eef1f6`). Dark only; `color-scheme: dark`.

## Color
Restrained: slate neutrals plus colour that carries meaning. A state is always said in words as well.
- Green `#6fd6a8`: Apply (the only filled button), a positive reply, AI encouraged.
- Amber `#f4aa5e`: wants the owner's eye (the "Needs you" count, also on the tray icon, an item's "Be careful", reply to
  read, waiting on him, check, unknown prize or rule, eligibility not stated, Later, in person, an end within 5 days).
- Red `#ff8f86`: rejected, blocked, AI banned, errors.
- Blue `#92bcff`: links, focus, the active tab and block, a set filter, calendar span, "New today".
- Chart channels, fixed per channel and checked for colour-vision separation on `--s1`: LinkedIn `#3987e5`, employer
  site `#199e70`, Toptal `#c98500`, Proxify `#d55181`, other `#9085e9`.

## Typography
Inter (vendored, 400/500/600), one family. Scale 12, 13, 14, 15, 17 (the Needs you heading), 19 (pane title), 25 (page
title), 36 (a block's big number). Nothing under 12px. Tabular numerals on every timer, date and count.

## Layout
- First run: a board with no jobs, no applications and no "Needs you" lines shows one quiet note under the title on how
  the page fills, gone with the first entry. An empty list or block says what lands there, never a bare zero or "no
  match" (a filter that hides everything says how to undo it). A skip link reaches the job list from the keyboard.
- Empty home: when the data home has no CV, answers or stack yet, a first-run screen replaces the empty page. Two lines
  say the user's AI will interview them, then the home folder path and the one sentence to tell the AI ("Read
  ONBOARDING.md ... and interview me."), each with a Copy word-button. Needs you stays above it when it has items. The owner's
  setup (no active home, vault notes) never sees it.
- Profile page (`/profile`, linked from the header as "Profile"): the pay floor, stack and years notes as cards, then the
  CV and form answers as folded notes, each with an Edit word-button that asks the board to open the file in the
  system's own editor (a closed set of keys, never a path from the page). A missing file says it is not there yet.
  Words, not icons: Phosphor has no pencil or copy glyph. Paths and commands only use one system monospace stack.
- Max 1360px, 1780px while the side pane is open, so a wide window keeps the page's shape beside the pane.
- "Needs you" first, under the title: one row each with a round tick, the title, what to do, an amber "Be careful" line
  where there is one, and a button that opens the link. Five show; the rest fold under "More", ticked ones under
  "Done". Under 520px of list the button moves below the text. A ticked row leaves like any list row, with Undo.
- Four blocks under it: applications (total, this week, today, one stacked bar per day for 14 days, legend), "In your
  jobs" (replies to read, forms waiting, checks; each line filters the list), competitions (count waiting for a
  decision, next deadline) and platforms (count of job platforms with a profile, their icons). The last two open in
  the pane. Under 960px of page the applications block takes a full row; under 560px every block does.
- Applied / Not applied tabs with counts, "Clear filters" at the end of that line ("Clear" on a phone); search plus
  status, platform, seniority and technology drop-downs; one line per job, 50 at a time, newest first. A third,
  quieter Archived tab appears once something is in it.
- The drop-downs are multiple choice: every box is ticked by default and there is no "All" entry. Each choice carries
  its count, which "only" covers on hover or focus; "Select all" sits in the menu's head. The button names the menu
  while everything is ticked, else the choice or "3 of 5" on a blue tint.
- A row is 46px: platform icons (hover names it, click opens the profile or the site), role and company, a dot and a
  word for the status, up to three technologies (blank when unknown), date. A job not applied to is 60px, with why on a
  second line. Technologies go under 940px of list; under 520px the row stacks, why takes up to two lines and the
  status is its dot (the word stays for screen readers).
- Archive and Restore are words, not icons: over the row's end on hover or focus (nothing moves for them), and under
  the status in the pane. Both offer Undo in the toast. Archiving the job open in the pane moves the pane to the next
  one.
- Side pane, 400px beside the list, over the page under 980px: one job, the platforms in groups, or the competitions as
  one line each that opens in place (timer, calendar, facts, the buttons).
- One job reads top down: title and status, the next step (one card, one button), the employer's mails as lines that open
  in place (newest open), why it was not applied or how it was sent, what was sent, the posting description folded, facts,
  where it was found, posting link, and Reject / Later / Apply on an open one. A safety verdict is said in words
  ("Looks fine", "Be careful", "Likely scam") with its reasons; the card takes an amber or red edge. A mail's link is a
  button only once Claude recorded how it checked it, which the card says under it. A likely scam gets no button, for its
  link or for a reply draft (the page still puts the warning in front of one, should it be handed one). Mail text is
  plain text, never linked.

## Components
Focus: 2px blue ring. Motion 150 to 240ms, exponential ease-out: the pane slides in and the page makes room (the row in
hand stays under the pointer), switching content in an open pane fades up, a competition unfolds by height, list rows
that leave fade where they were and the rest slide, a drop-down grows from its button and leaves the same way, bars
grow once on the first read. A data refresh patches in place
and replays nothing. Reduced motion keeps the timing and swaps movement for fades.
Icons: Phosphor Regular 2.1.1, vendored and subset to 27 glyphs (`vendor/Phosphor.woff2`, `vendor/phosphor.css`); a test
fails on an icon class `phosphor.css` has no rule for, and a new rule needs the font subset again. Platform icons are their favicons, vendored in `static/icons/`.
