"""HTTP server for the board: static page, JSON feed, POSTs for decisions, archiving and "Needs you" ticks. Stdlib
only, loopback only."""

from __future__ import annotations

import json
import mimetypes
import os
import re
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

from job_hunt import home as homes
from job_hunt.board import actions, applied, detail, feed, jobs, needs, platforms, profile
from job_hunt.board.store import STATUSES, Store

STATIC = Path(__file__).parent / "static"
JOB_ID = re.compile(r"i[0-9a-f]{12}x*")  # jobs.build adds an "x" when two jobs hash alike
mimetypes.add_type("font/woff2", ".woff2")
mimetypes.add_type("text/javascript", ".js")
HOST = "127.0.0.1"
APP = "job-hunt-board"  # /api/health says this, so the tray app (app/) knows the port holds a board
SOURCE = Path(__file__).parents[1]


def code_stamp() -> float:
    """Newest change to the Python the server runs: the page files are read per request, the code only at start."""
    return max(p.stat().st_mtime for p in SOURCE.rglob("*.py"))


class BoardServer(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows SO_REUSEADDR lets a second server take a port that is already served, and the two would then write the
    # same files behind separate locks. Elsewhere it only skips the wait after a restart.
    allow_reuse_address = os.name != "nt"

    def __init__(self, port: int, paths: feed.Paths, store: Store, clock=None, opener=None):
        super().__init__((HOST, port), Handler)
        self.paths, self.store = paths, store
        self.started_stamp = code_stamp()
        self.write_lock = threading.Lock()  # one request at a time: the vault note and seen store are read-modify-write files
        self.clock = clock or (lambda: datetime.now().astimezone())  # tests pin the day
        self.opener = opener or profile.open_path  # tests must never open a real file
        self.allowed_hosts = {f"{HOST}:{self.server_address[1]}", f"localhost:{self.server_address[1]}"}

    def board(self, record: bool = True) -> dict:
        return feed.build_board(self.paths, self.store, self.clock(), record)


class Handler(BaseHTTPRequestHandler):
    server: BoardServer
    timeout = 5  # a client that declares a body and never sends it must not hold a handler thread forever

    def log_message(self, fmt, *args):  # the chat reads this process's output: keep it to errors
        pass

    def _send(self, status: int, body: bytes, ctype: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, payload: dict) -> None:
        self._send(status, json.dumps(payload, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _host_ok(self) -> bool:
        # A page on another site could aim a request at 127.0.0.1 (DNS rebinding); only our own host name passes.
        return self.headers.get("Host", "") in self.server.allowed_hosts

    def _health(self) -> None:
        """What the tray app polls: whose board this is, whether its code changed since it started, and the count."""
        try:
            items, problems = needs.load(self.server.paths.needs)
            stale = code_stamp() != self.server.started_stamp
        except Exception as exc:  # a file vanishing mid-merge must not read as "no board here"
            return self._json(500, {"app": APP, "error": str(exc) or type(exc).__name__})
        home, restart = profile.effective_home(self.server.paths)
        return self._json(200, {"app": APP, "root": str(self.server.paths.root.resolve()), "stale": stale,
                                "needs_open": sum(1 for i in items if not i["done_on"]),
                                "needs_broken": bool(problems),
                                # Where the person's data lives: the home folder, or the place it would be (home_active
                                # false) while the older repo and vault paths are still in use. The tray app shows it.
                                "home": str(home or homes.home_dir()), "home_active": home is not None,
                                "home_restart": restart})

    def do_GET(self) -> None:
        if not self._host_ok():
            return self._json(403, {"error": "unknown host"})
        path = self.path.split("?", 1)[0]
        if path == "/api/health":
            return self._health()
        if path == "/api/needs":
            items, problems = needs.load(self.server.paths.needs)
            return self._json(200, {"items": items, "problems": problems})
        if path == "/api/board":
            try:
                with self.server.write_lock:  # building writes first_seen
                    return self._json(200, feed.public_board(self.server.board()))
            except Exception as exc:  # a JSON error beats an empty reply the page cannot explain
                return self._json(500, {"error": str(exc) or type(exc).__name__})
        if path == "/api/applied":
            try:  # read fresh each time, so a form sent a minute ago is already in the chart and the table
                now = self.server.clock()
                entries = applied.load(self.server.paths.vault_log)
                with self.server.write_lock:  # a decision posted meanwhile must not be read half applied
                    found, problems = jobs.build(self.server.paths, self.server.store, now,
                                                 self.server.paths.vault_log.read_text(encoding="utf-8"))
                listed, bad = platforms.load(self.server.paths.platforms_note)
                return self._json(200, {"entries": entries, "counts": applied.reply_counts(entries), "jobs": found,
                                        "platforms": listed, "problems": problems + bad})
            except Exception as exc:
                return self._json(500, {"error": str(exc) or type(exc).__name__})
        if path == "/api/job":
            wanted = parse_qs(self.path.partition("?")[2]).get("id", [""])[0]
            if not JOB_ID.fullmatch(wanted):
                return self._json(400, {"error": "ask for one job as /api/job?id=..."})
            try:
                now = self.server.clock()
                with self.server.write_lock:
                    found = detail.build(self.server.paths, self.server.store, now,
                                         self.server.paths.vault_log.read_text(encoding="utf-8"), wanted)
                if found is None:
                    return self._json(404, {"error": "that job is no longer in the list; reload the page"})
                return self._json(200, found)
            except Exception as exc:
                return self._json(500, {"error": str(exc) or type(exc).__name__})
        if path == "/api/profile":
            try:
                return self._json(200, profile.build(self.server.paths))
            except Exception as exc:
                return self._json(500, {"error": str(exc) or type(exc).__name__})
        if path == "/favicon.ico":
            return self._send(204, b"", "image/x-icon")
        rel = "index.html" if path == "/" else "profile.html" if path == "/profile" else path.lstrip("/")
        target = (STATIC / rel).resolve()
        if STATIC.resolve() not in target.parents or not target.is_file():
            return self._json(404, {"error": "not found"})
        ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        self._send(200, target.read_bytes(), ctype + ("; charset=utf-8" if ctype.startswith("text/") else ""))

    def _refuse(self, error: str) -> None:
        # Reading the small body first keeps the client from seeing a connection reset instead of the 403.
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if 0 < length <= 10_000:
                self.rfile.read(length)  # bounded by `timeout` when the client sends less than it declared
        except (ValueError, OSError):
            pass
        self._json(403, {"error": error})

    def _body(self):
        length = int(self.headers.get("Content-Length", "0"))
        if not 0 < length <= 10_000:
            raise ValueError("bad length")
        return json.loads(self.rfile.read(length))

    def _archive(self) -> None:
        try:
            body = self._body()
            wanted, archived, shown = body["id"], body["archived"], (body["company"], body["role"], body["date"])
            if not isinstance(wanted, str) or not JOB_ID.fullmatch(wanted) or not isinstance(archived, bool) \
                    or not all(isinstance(v, str) for v in shown):
                raise ValueError("bad id or flag")
        except (ValueError, KeyError, TypeError):
            return self._json(400, {"error": "body must be JSON like {\"id\": \"...\", \"company\": \"...\", \"role\": \"...\", \"date\": \"...\", \"archived\": true}"})
        try:
            with self.server.write_lock:
                now = self.server.clock()
                found, _ = jobs.build(self.server.paths, self.server.store, now,
                                      self.server.paths.vault_log.read_text(encoding="utf-8"))
                # Two jobs sharing every link get ids by position, so a newer log line can move an id to another job.
                job = next((j for j in found if j["id"] == wanted and (j["company"], j["role"], j["date"]) == shown), None)
                if job is None:
                    return self._json(404, {"error": "that job is no longer in the list; reload the page"})
                self.server.store.set_archived(set(job["archive_keys"]), archived, now.date())
        except Exception as exc:  # as for a decision: report it, nothing was recorded
            return self._json(500, {"error": str(exc) or type(exc).__name__})
        return self._json(200, {"ok": True, "archived": archived})

    def _tick(self) -> None:
        try:
            body = self._body()
            wanted, done = body["id"], body["done"]
            if not isinstance(wanted, str) or not needs.NEED_ID.fullmatch(wanted) or not isinstance(done, bool):
                raise ValueError("bad id or flag")
        except (ValueError, KeyError, TypeError):
            return self._json(400, {"error": "body must be JSON like {\"id\": \"...\", \"done\": true}"})
        try:
            with self.server.write_lock:
                found = needs.set_done(self.server.paths.needs, wanted, done, self.server.clock().date())
        except Exception as exc:  # a broken or locked file: report it, nothing was recorded
            return self._json(500, {"error": str(exc) or type(exc).__name__})
        if not found:
            return self._json(404, {"error": "that item is no longer on the list; reload the page"})
        return self._json(200, {"ok": True, "done": done})

    def _open(self) -> None:
        try:
            wanted = self._body()["what"]
            if not isinstance(wanted, str):
                raise ValueError("bad key")
        except (ValueError, KeyError, TypeError):
            return self._json(400, {"error": "body must be JSON like {\"what\": \"cv\"}"})
        known = profile.openable(self.server.paths)
        if wanted not in known:
            return self._json(404, {"error": "that is not a file the board opens"})
        target = known[wanted]
        if not target.exists():
            return self._json(404, {"error": f"{target.name} is not there yet. Your AI creates it during the interview."})
        try:
            self.server.opener(target)
        except Exception as exc:  # no program for the file type, or no desktop: say where the file is instead
            return self._json(500, {"error": f"could not open it ({str(exc) or type(exc).__name__}). It is at {target}"})
        return self._json(200, {"ok": True, "path": str(target)})

    def do_POST(self) -> None:
        if not self._host_ok():
            return self._refuse("unknown host")
        origin = self.headers.get("Origin")
        # JSON content type forces a CORS preflight from other sites; the Origin check closes the same-machine case.
        if self.path not in ("/api/decision", "/api/archive", "/api/needs", "/api/open") \
                or (origin and origin.removeprefix("http://") not in self.server.allowed_hosts) \
                or "application/json" not in self.headers.get("Content-Type", ""):
            return self._refuse("not allowed")
        if self.path == "/api/archive":
            return self._archive()
        if self.path == "/api/needs":
            return self._tick()
        if self.path == "/api/open":
            return self._open()
        try:
            body = self._body()
            wanted, status = body["id"], body["status"]
            if not isinstance(wanted, str) or not re.fullmatch(r"i[0-9a-f]{12}", wanted) or status not in STATUSES:
                raise ValueError("bad id or status")
        except (ValueError, KeyError, TypeError):
            return self._json(400, {"error": "body must be JSON like {\"id\": \"...\", \"status\": \"apply|later|reject\"}"})
        try:
            with self.server.write_lock:
                board = self.server.board(record=False)
                item = feed.find_item(board, wanted)
                if item is None:
                    return self._json(404, {"error": "that item is no longer on the board; reload the page"})
                note = actions.decide(self.server.paths, self.server.store, item, status, self.server.clock().date())
        except Exception as exc:  # vault locked, bad store file or odd data: report it, nothing was recorded
            return self._json(500, {"error": str(exc) or type(exc).__name__})
        return self._json(200, {"ok": True, "status": status, "note": note})
