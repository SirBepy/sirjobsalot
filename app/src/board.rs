//! The board server as the app sees it: asking the port who is there, starting `job_hunt.board.cli` when it is free,
//! and stopping what was started.
//!
//! One server: whoever holds the port is the board. The app starts its own only while nothing listens there, never
//! stops one it did not start, and Python refuses a second bind (board/server.py).

use std::fs::File;
use std::io::{Read, Write};
use std::net::{Ipv4Addr, SocketAddr, TcpStream};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::time::{Duration, Instant};

pub const DEFAULT_PORT: u16 = 42110;
const START_LIMIT: Duration = Duration::from_secs(45); // a first `uv run` may have to build the environment
const RETRY_AFTER: Duration = Duration::from_secs(15);
const STOP_LIMIT: Duration = Duration::from_secs(4);

#[derive(Debug, Clone, PartialEq)]
pub struct Health {
    pub root: String,
    pub stale: bool,
    pub needs: Needs,
    /// Where the person's data lives (the board's `home`): the home folder, or where it would be while the older paths are in use.
    pub home: Option<String>,
}

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Needs {
    pub open: u32,
    /// The list file has a mistake, so the count may be short.
    pub broken: bool,
}

#[derive(Debug, PartialEq)]
pub enum Probe {
    Free,
    Board(Health),
    Other,
}

/// Reads an HTTP answer to GET /api/health.
pub fn parse_health(answer: &[u8]) -> Probe {
    let text = String::from_utf8_lossy(answer);
    let Some((head, body)) = text.split_once("\r\n\r\n") else {
        return Probe::Other;
    };
    if head.split_whitespace().nth(1) != Some("200") {
        return Probe::Other;
    }
    let Ok(json) = serde_json::from_str::<serde_json::Value>(body) else {
        return Probe::Other;
    };
    match (json["app"].as_str(), json["root"].as_str()) {
        (Some("job-hunt-board"), Some(root)) => Probe::Board(Health {
            root: root.to_string(),
            stale: json["stale"].as_bool().unwrap_or(false),
            needs: Needs {
                open: json["needs_open"].as_u64().unwrap_or(0) as u32,
                broken: json["needs_broken"].as_bool().unwrap_or(false),
            },
            home: json["home"].as_str().map(str::to_string),
        }),
        _ => Probe::Other,
    }
}

pub fn probe(port: u16) -> Probe {
    let address = SocketAddr::from((Ipv4Addr::LOCALHOST, port));
    let Ok(mut stream) = TcpStream::connect_timeout(&address, Duration::from_millis(700)) else {
        return Probe::Free;
    };
    let _ = stream.set_read_timeout(Some(Duration::from_secs(4)));
    let request = format!("GET /api/health HTTP/1.0\r\nHost: 127.0.0.1:{port}\r\n\r\n");
    if stream.write_all(request.as_bytes()).is_err() {
        return Probe::Other;
    }
    let mut answer = Vec::new();
    // A reset after the whole answer still leaves it in the buffer, so the bytes decide, not the result.
    let _ = (&mut stream).take(65_536).read_to_end(&mut answer);
    parse_health(&answer)
}

/// Windows paths as Python and Rust write them, made comparable.
pub fn same_folder(a: &str, b: &str) -> bool {
    let plain = |p: &str| {
        p.trim_start_matches(r"\\?\")
            .replace('/', "\\")
            .trim_end_matches('\\')
            .to_lowercase()
    };
    plain(a) == plain(b)
}

#[derive(Debug, Clone, PartialEq)]
pub enum Status {
    Starting,
    Ready(Needs),
    /// The port is held by something this app must not touch.
    Blocked(String),
    /// Starting the server did not work; it is tried again.
    Failed(String),
}

/// A server this app started. Dropping it, or the app dying in any way, closes its stdin, and it stops.
struct Server {
    child: Child,
    /// When it was started or last answered: START_LIMIT of silence counts from here.
    since: Instant,
}

impl Server {
    fn alive(&mut self) -> bool {
        matches!(self.child.try_wait(), Ok(None))
    }

    fn stop(mut self) {
        drop(self.child.stdin.take()); // --exit-with-stdin: the end of stdin is the request to stop
        let asked = Instant::now();
        while asked.elapsed() < STOP_LIMIT {
            if !self.alive() {
                return;
            }
            std::thread::sleep(Duration::from_millis(50));
        }
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

pub struct Keeper {
    pub root: PathBuf,
    pub port: u16,
    log: PathBuf,
    own: Option<Server>,
    next_start: Instant,
    last_error: Option<String>,
    closed: bool,
}

impl Keeper {
    pub fn new(root: PathBuf, port: u16, log: PathBuf) -> Self {
        Keeper {
            root,
            port,
            log,
            own: None,
            next_start: Instant::now(),
            last_error: None,
            closed: false,
        }
    }

    pub fn url(&self) -> String {
        format!("http://127.0.0.1:{}/", self.port)
    }

    pub fn owns_server(&mut self) -> bool {
        self.own.as_mut().is_some_and(Server::alive)
    }

    /// One look at the port and whatever it calls for. `found` is the probe taken just before.
    pub fn step(&mut self, found: Probe) -> Status {
        if self.closed {
            return Status::Starting;
        }
        match found {
            Probe::Board(health) if same_folder(&health.root, &self.root.to_string_lossy()) => {
                self.last_error = None;
                if health.stale && self.owns_server() {
                    self.restart(); // its Python changed on disk, so the page files may no longer match it
                    return Status::Starting;
                }
                if let Some(server) = self.own.as_mut() {
                    server.since = Instant::now();
                }
                Status::Ready(health.needs)
            }
            Probe::Board(health) => Status::Blocked(format!(
                "Port {} serves the board of another folder, {}. Stop that server and this one starts by itself.",
                self.port, health.root
            )),
            Probe::Other => {
                if self.owns_server() {
                    return Status::Starting; // ours, too busy to answer in time
                }
                Status::Blocked(format!(
                    "Port {} is held by another program, or by a board server started before this app (the Conductor supervisor entry job-hunt:uv). Stop it and the board starts here by itself.",
                    self.port
                ))
            }
            Probe::Free => self.start_if_due(),
        }
    }

    fn start_if_due(&mut self) -> Status {
        if let Some(mut server) = self.own.take() {
            if server.alive() {
                if server.since.elapsed() < START_LIMIT {
                    self.own = Some(server);
                    return Status::Starting;
                }
                server.stop();
                self.last_error = Some("the board server did not answer in time".into());
            } else {
                self.last_error = Some(last_line(&self.log).unwrap_or_else(|| "the board server stopped".into()));
            }
        }
        if Instant::now() >= self.next_start {
            self.next_start = Instant::now() + RETRY_AFTER;
            match spawn(&self.root, self.port, &self.log) {
                Ok(child) => {
                    self.own = Some(Server { child, since: Instant::now() });
                    return Status::Starting;
                }
                Err(error) => self.last_error = Some(error),
            }
        }
        match &self.last_error {
            Some(error) => Status::Failed(format!("{error}. Trying again. Log: {}", self.log.display())),
            None => Status::Starting,
        }
    }

    /// Stops the server this app started, so the next step starts a fresh one. A server it did not start stays.
    pub fn restart(&mut self) {
        if let Some(server) = self.own.take() {
            server.stop();
            self.next_start = Instant::now();
        }
    }

    /// For good: nothing is started after this.
    pub fn close(&mut self) {
        self.closed = true;
        if let Some(server) = self.own.take() {
            server.stop();
        }
    }
}

fn last_line(log: &Path) -> Option<String> {
    let text = std::fs::read_to_string(log).ok()?;
    let line = text.lines().rev().find(|l| !l.trim().is_empty())?;
    Some(line.trim().chars().take(300).collect())
}

/// The repo's own environment when it is there; `uv run` builds one otherwise.
fn command(root: &Path) -> Command {
    let python = root.join(".venv").join("Scripts").join("python.exe");
    let mut command = if python.is_file() {
        Command::new(python)
    } else {
        let mut uv = Command::new("uv");
        uv.args(["run", "python"]);
        uv
    };
    command.args(["-m", "job_hunt.board.cli"]);
    command
}

fn spawn(root: &Path, port: u16, log: &Path) -> Result<Child, String> {
    if !root.join("pyproject.toml").is_file() {
        return Err(format!("the job-hunt folder {} was not found", root.display()));
    }
    let out = File::create(log).map_err(|e| format!("cannot write {}: {e}", log.display()))?;
    let err = out.try_clone().map_err(|e| e.to_string())?;
    let mut command = command(root);
    command
        .arg("--port")
        .arg(port.to_string())
        .arg("--root")
        .arg(root)
        .arg("--exit-with-stdin")
        .current_dir(root)
        .stdin(Stdio::piped())
        .stdout(out)
        .stderr(err);
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        command.creation_flags(0x0800_0000); // CREATE_NO_WINDOW: no console flashes up
    }
    command.spawn().map_err(|e| format!("the board server could not be started: {e}"))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn answer(status: &str, body: &str) -> Vec<u8> {
        format!("HTTP/1.0 {status}\r\nContent-Type: application/json\r\n\r\n{body}").into_bytes()
    }

    const OURS: &str = r#"{"app": "job-hunt-board", "root": "C:\\repo", "stale": false, "needs_open": 11, "needs_broken": true, "home": "C:\\data\\JobHunt", "home_active": true}"#;

    #[test]
    fn a_board_is_told_apart_from_anything_else_on_the_port() {
        let health = Health { root: r"C:\repo".into(), stale: false, needs: Needs { open: 11, broken: true }, home: Some(r"C:\data\JobHunt".into()) };
        assert_eq!(parse_health(&answer("200 OK", OURS)), Probe::Board(health));
        assert_eq!(parse_health(&answer("404 Not Found", r#"{"error": "not found"}"#)), Probe::Other);
        assert_eq!(parse_health(&answer("200 OK", r#"{"app": "something else"}"#)), Probe::Other);
        assert_eq!(parse_health(&answer("200 OK", "<html>")), Probe::Other);
        assert_eq!(parse_health(b""), Probe::Other);
    }

    #[test]
    fn a_board_that_does_not_say_where_its_data_lives_still_counts_as_a_board() {
        let old = r#"{"app": "job-hunt-board", "root": "C:\\repo", "stale": false, "needs_open": 0, "needs_broken": false}"#;
        match parse_health(&answer("200 OK", old)) {
            Probe::Board(health) => assert_eq!(health.home, None),
            other => panic!("expected a board, got {other:?}"),
        }
    }

    #[test]
    fn a_folder_is_the_same_however_it_is_written() {
        assert!(same_folder(r"C:\Repo", "c:/repo/"));
        assert!(same_folder(r"\\?\C:\repo", r"C:\repo"));
        assert!(!same_folder(r"C:\repo", r"C:\repo2"));
    }

    fn keeper(root: &str) -> Keeper {
        Keeper::new(root.into(), 1, std::env::temp_dir().join("job-hunt-test-server.log"))
    }

    fn board(root: &str, stale: bool) -> Probe {
        Probe::Board(Health { root: root.into(), stale, needs: THREE, home: None })
    }

    const THREE: Needs = Needs { open: 3, broken: false };

    #[test]
    fn a_server_that_answered_lately_gets_the_whole_limit_again() {
        let mut keeper = keeper(r"C:\repo");
        // Stands in for the server: it runs until its stdin closes.
        let child = Command::new("cmd").args(["/c", "pause"]).stdin(Stdio::piped()).stdout(Stdio::null()).spawn().unwrap();
        let long_ago = Instant::now().checked_sub(START_LIMIT * 2).expect("the machine has been up for two minutes");
        keeper.own = Some(Server { child, since: long_ago });
        assert_eq!(keeper.step(board(r"C:\repo", false)), Status::Ready(THREE));
        assert_eq!(keeper.step(Probe::Free), Status::Starting);
        assert!(keeper.owns_server(), "one missed look must not stop a server that just answered");
        keeper.close();
    }

    #[test]
    fn a_board_already_running_is_used_and_never_replaced() {
        let mut keeper = keeper(r"C:\repo");
        assert_eq!(keeper.step(board(r"C:\repo", false)), Status::Ready(THREE));
        // Stale, but not ours to restart.
        assert_eq!(keeper.step(board(r"C:\repo", true)), Status::Ready(THREE));
        assert!(!keeper.owns_server());
    }

    #[test]
    fn a_port_held_by_someone_else_starts_nothing() {
        let mut keeper = keeper(r"C:\repo");
        assert!(matches!(keeper.step(Probe::Other), Status::Blocked(_)));
        assert!(matches!(keeper.step(board(r"C:\other", false)), Status::Blocked(m) if m.contains(r"C:\other")));
        assert!(!keeper.owns_server());
    }

    #[test]
    fn a_missing_folder_is_said_and_nothing_starts_after_close() {
        let mut keeper = keeper(r"C:\no-such-job-hunt-folder");
        assert!(matches!(keeper.step(Probe::Free), Status::Failed(m) if m.contains("was not found")));
        keeper.close();
        assert_eq!(keeper.step(Probe::Free), Status::Starting);
        assert!(!keeper.owns_server());
    }
}
