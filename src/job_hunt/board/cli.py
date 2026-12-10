"""Entry point: `uv run job-hunt-board` serves the board, `--summary` prints the 4 line preview for the morning chat.

Usage:
    uv run job-hunt-board [--port N] [--summary] [--root DIR] [--vault-log FILE] [--exit-with-stdin]
"""

from __future__ import annotations

import argparse
import shutil
import sys
import threading
from datetime import datetime
from pathlib import Path

from job_hunt import card
from job_hunt.board import applied, dashboard, feed, jobs, needs
from job_hunt.board.model import BoardDataError
from job_hunt.board.server import HOST, BoardServer
from job_hunt.board.store import Store

SEED = Path(__file__).with_name("seed.json")


def seed_competitions(paths: feed.Paths) -> bool:
    """First run only: copies the committed seed so the board shows real data before Claude's first refresh.

    Never overwrites: competitions.json is what Claude keeps current from then on (COMPETITIONS.md)."""
    if paths.competitions.exists():
        return False
    paths.competitions.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(SEED, paths.competitions)
    return True


def stop_on_eof(server: BoardServer, stream) -> threading.Thread:
    """Shuts the server down when `stream` ends. The tray app holds the other end of this process's stdin, so the server
    goes with it however the app ends, a crash or a kill included, and is never left running on its own."""
    def watch() -> None:
        try:
            while stream.read(1024):
                pass
        except (OSError, ValueError):
            pass
        server.shutdown()

    thread = threading.Thread(target=watch, daemon=True)
    thread.start()
    return thread


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", type=int, default=0, help="port to listen on (default: any free port)")
    ap.add_argument("--summary", action="store_true", help="print the 4 line daily preview (3 board lines, 1 application reply line) and exit")
    ap.add_argument("--dashboard-html", type=Path, metavar="OUT", help="write the static stats page to OUT and exit")
    ap.add_argument("--push", action="store_true", help="with --dashboard-html: push the page to the preview panel (main chat only)")
    ap.add_argument("--root",type=Path, default=card.ROOT, help="repo folder holding shortlists/ and career-data/")
    ap.add_argument("--vault-log", type=Path, default=card.DEFAULT_LOG, help="vault Applications note that Apply appends to")
    ap.add_argument("--exit-with-stdin", action="store_true", help="stop when stdin closes (the tray app starts the board this way)")
    args = ap.parse_args(argv)
    if args.push and not args.dashboard_html:
        ap.error("--push needs --dashboard-html OUT")
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")  # same reason as card.py: piped output on Windows is not UTF-8

    paths = feed.Paths.current(args.root, args.vault_log)
    try:
        if seed_competitions(paths):
            print(f"seeded {paths.competitions} from the committed seed", file=sys.stderr)
        store = Store.load(paths.state)
        if args.summary:
            now = datetime.now().astimezone()
            board = feed.build_board(paths, store, now)
            print("\n".join(feed.summary_lines(board, now)))
            try:
                print(applied.counts_line(applied.load(paths.vault_log)))
            except FileNotFoundError as exc:  # the board itself still works without the note
                print(f"problem: {exc}", file=sys.stderr)
            for problem in board["problems"]:
                print(f"problem: {problem}", file=sys.stderr)
            return 0
        if args.dashboard_html:
            now = datetime.now().astimezone()
            board = feed.build_board(paths, store, now)
            problems = list(board["problems"])
            try:
                entries = applied.load(paths.vault_log)
                log_text = paths.vault_log.read_text(encoding="utf-8")
            except FileNotFoundError as exc:
                entries, log_text = [], ""
                problems.append(str(exc))
            found, more = jobs.build(paths, store, now, log_text)
            needs_items, odd = needs.load(paths.needs)
            problems += [p for p in dict.fromkeys(more + odd) if p not in problems]
            args.dashboard_html.parent.mkdir(parents=True, exist_ok=True)
            args.dashboard_html.write_text(dashboard.render(board, entries, found, needs_items, now, problems), encoding="utf-8")
            print(f"Dashboard: {args.dashboard_html}")
            return dashboard.push(args.dashboard_html) if args.push else 0
        server = BoardServer(args.port, paths, store)
    except (BoardDataError, card.CardError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"Board: http://{HOST}:{server.server_address[1]}/  (Ctrl+C to stop)", flush=True)
    if args.exit_with_stdin:
        stop_on_eof(server, sys.stdin.buffer)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        # A save already under way finishes first. The lock is never given back: a queued save must not start on the way
        # out, where the end of the process would cut it off.
        server.write_lock.acquire()
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
