<p align="center">
  <img src="docs/readme/banner.png" alt="sirjobsalot: your AI finds the jobs, you stay in charge of what gets sent" width="100%">
</p>

<p align="center"><b>sirjobsalot is a local job-hunt pipeline you run with your own AI assistant: it finds and ranks remote jobs, you decide what gets sent.</b></p>

<p align="center">
  <a href="#-use-it-for-yourself">Use it for yourself</a> ·
  <a href="#-screenshots">Screenshots</a> ·
  <a href="#-safety-rules">Safety rules</a> ·
  <a href="ONBOARDING.md">ONBOARDING.md</a> ·
  <a href="FRIEND-APPLY.md">FRIEND-APPLY.md</a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/python-3.12%2B-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.12 or newer">
  <img src="https://img.shields.io/badge/runs-locally-92bcff?style=for-the-badge&logo=databricks&logoColor=white" alt="Runs locally">
  <img src="https://img.shields.io/badge/never-submits_for_you-f4aa5e?style=for-the-badge" alt="Never submits for you by default">
  <img src="https://img.shields.io/badge/license-MIT-6fd6a8?style=for-the-badge" alt="MIT license">
</p>

<p align="center">
  <img src="https://skillicons.dev/icons?i=python,js,html,css,rust,tauri&perline=6" alt="Python, JavaScript, HTML, CSS, Rust, Tauri">
</p>

## What is this

Job hunting is mostly the same chores every day: scan boards, skip what does not fit, type your details into yet
another form. sirjobsalot hands the chores to your AI assistant and keeps you in the loop. A daily scan ranks new remote
postings against your stack, a local board shows what was picked, what was sent and what still needs you, and a form
filler types your answers into an application and **stops before Submit**.

Everything personal (CV facts, form answers, the applications log) lives in one **home folder on your own machine**,
never in this repo and never in a cloud service.

## Features

<table>
  <tr>
    <td width="33%">🔎 <b>Daily ranked scan</b><br>Scans the boards you enable and ranks today's new postings against your stack.</td>
    <td width="33%">🗂️ <b>Local board</b><br>One page for jobs, replies, competitions and the things that need you. Loopback only, no CDN.</td>
    <td width="33%">✍️ <b>Form filler</b><br>Types a plan of answers into an application form and stops before Submit.</td>
  </tr>
  <tr>
    <td>🤖 <b>Your AI runs it</b><br>It interviews you once, then keeps the CV, answers and shortlist up to date.</td>
    <td>🏠 <b>Data stays home</b><br>One folder on your machine holds all your data. Nothing is invented, unknowns are marked <code>[CONFIRM]</code>.</td>
    <td>🛡️ <b>Safe by default</b><br>No logins, no CAPTCHA solving, no LinkedIn automation, no sending until you say so.</td>
  </tr>
</table>

## 📸 Screenshots

All screenshots use made-up sample data (invented companies, example.test links).

<p align="center">
  <img src="docs/readme/board.png" alt="The board: what needs you, applications sent, and the list of applied jobs with reply status" width="100%"><br>
  <sub>The board: what needs you first, then a weekly view of what was sent and how each application is doing.</sub>
</p>

<table>
  <tr>
    <td width="50%"><img src="docs/readme/job-pane.png" alt="A job's side pane showing what was sent, reply status and the original posting link"><br><sub>Open any job to see what was sent and jump to the original posting.</sub></td>
    <td width="50%"><img src="docs/readme/competitions.png" alt="The competitions pane listing hackathons, jams and grants with their AI rules and deadlines"><br><sub>Hackathons, jams and grants, with the AI rule and the deadline in plain words.</sub></td>
  </tr>
</table>

<p align="center">
  <img src="docs/readme/not-applied.png" alt="The Not applied tab with each skipped, blocked or waiting job and the reason" width="100%"><br>
  <sub>Not applied: every skipped or blocked job says why, so nothing silently disappears.</sub>
</p>

## 🚀 Use it for yourself

You do not fill in config files. Your AI assistant interviews you, writes your files, and sets up your home folder.

**You need:** [uv](https://docs.astral.sh/uv/) (it installs Python for you), [Node.js](https://nodejs.org/) for the form
filler, and an AI assistant that can read files and run commands (for example Claude Code).

1. **Get the code and install**
   ```
   git clone https://github.com/SirBepy/sirjobsalot.git
   cd sirjobsalot
   uv sync
   ```
2. **Create your home folder** from the fake-person templates and put it in use
   ```
   uv run python -m job_hunt.home init --activate
   ```
   It prints the folder's path. The default is `%APPDATA%\JobHunt` on Windows and `~/.job-hunt` elsewhere; set
   `JOB_HUNT_HOME` to choose another one.
3. **Open the board**
   ```
   uv run job-hunt-board
   ```
   It serves on a free local port and prints the URL. Until your interview is done it shows a first-run screen with
   your home folder path and the sentence to tell your AI.
4. **Tell your AI assistant:**
   > Read ONBOARDING.md in this checkout and interview me.

   It asks about 10 groups of questions (who you are, where you can work, your work history, your stack, your pay
   floor), shows each summary back, and writes only what you confirm. About 30 to 45 minutes, and you can stop and
   resume.
5. **Run your daily scan**
   ```
   uv run job-hunt              # scan the boards in career-data/portals.yml, then rank today's new postings
   uv run job-hunt --no-scan    # re-rank what was already scanned today
   ```

Your AI follows [`FRIEND-APPLY.md`](FRIEND-APPLY.md) when it applies for you: it fills forms and stops before Submit
until you tell it, in your own words, that it may submit. That permission is saved with the date in your
`profile.toml`.

> The owner's own standing permissions in `CLAUDE.md` apply to the owner only. Nothing there applies to you or your AI.

## 🔒 Safety rules

- The form filler stops before Submit. Your AI fills, you click Submit, until you grant more in your own words.
- No logging in for you, no typed credentials, no account creation, no CAPTCHA solving, no LinkedIn automation.
- CV and cover-letter facts come only from your own notes. Nothing is invented; unknowns are marked `[CONFIRM]`.
- Never apply to a job whose posting restricts by country, residency or work authorization you cannot meet.

## How it fits together

```mermaid
flowchart LR
    S[Daily scan<br>career-ops] --> R[Ranker<br>your stack]
    R --> B[Local board]
    H[(Home folder<br>your data)] --> R
    H --> B
    B --> A[Your AI]
    A --> F[Form filler<br>stops before Submit]
    F --> Y[You click Submit]
    classDef core fill:#6fd6a8,stroke:#6fd6a8,color:#232830
    classDef dark fill:#2b313b,stroke:#3a4250,color:#eef1f6
    class B core
    class S,R,H,A,F,Y dark
```

<details>
<summary><b>🧩 Pieces and project layout</b></summary>

- `src/job_hunt/`: the daily feed (`daily.py`, `rank.py`), the morning card, the home folder tools (`home.py`) and the
  CV text and PDF helpers.
- `src/job_hunt/board/`: the local opportunities board (jobs, competitions, Needs you, Profile). Python standard
  library only, loopback only, no CDN.
- `app/`: a Tauri tray app that shows the board in its own window (Windows build).
- `filler/fill-form.mjs`: types a plan of answers into an application form and stops before Submit. It never submits
  and refuses LinkedIn.
- `vendor/career-ops/`: a pinned, audited copy of [career-ops](https://github.com/career-ops-hq/career-ops) (MIT), used
  as the job-board scanner. Rules and local changes: `vendor/VENDORED.md`.
- `career-data/`: the scanner's user layer (`portals.yml` picks boards and title filters; edit it for your own stack).
- `templates/`: fake-person starting files for your home folder.
- `ONBOARDING.md`, `FRIEND-APPLY.md`: the interview your AI runs to set you up, and the rules it follows when it
  applies for you.

</details>

<details>
<summary><b>📰 Daily feed</b></summary>

```
uv run job-hunt              # scan the boards in career-data/portals.yml, then rank today's new postings
uv run job-hunt --no-scan    # re-rank what was already scanned today
```
Each row links to the original posting and names its board, as the boards' terms require. Check a board's terms
(rate limit, attribution, automated access) before enabling it in `career-data/portals.yml`.

The home folder is `JOB_HUNT_HOME`, else `%APPDATA%\JobHunt` on Windows and `~/.job-hunt` elsewhere. Until its
interview is done (`onboarded = true` in `profile.toml`) the board shows a first-run screen instead of empty lists.

</details>

<details>
<summary><b>🧪 Development</b></summary>

```
uv run pytest      # the test suite
```

</details>

## License

MIT for this repository's own code ([`LICENSE`](LICENSE)). Third-party material and its licenses: [`NOTICE`](NOTICE).
