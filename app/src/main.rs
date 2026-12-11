//! sirjobsalot in the tray: shows the board page in its own window, keeps its server running and counts what needs the owner.
//!
//! The page is the board's own, loaded from 127.0.0.1 with no access to the app (no capability is granted to it).
//! Closing the window destroys it, so only the tray stays in memory.
//!
//! Environment, for trying a build against another folder: JOB_HUNT_ROOT, JOB_HUNT_PORT, JOB_HUNT_AUTOSTART=0.
//! Arguments: --hidden (no window, how Windows starts it), --quit (stops the running app).
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod badge;
mod board;

use std::io::Write;
use std::path::PathBuf;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::time::Duration;

use board::{Keeper, Needs, Probe, Status};
use tauri::image::Image;
use tauri::menu::{CheckMenuItem, Menu, MenuItem, PredefinedMenuItem};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::webview::NewWindowResponse;
use tauri::window::Color;
use tauri::{AppHandle, Manager, RunEvent, Theme, Url, WebviewUrl, WebviewWindow, WebviewWindowBuilder, Wry};
use tauri_plugin_autostart::{MacosLauncher, ManagerExt};

const WINDOW: &str = "board";
const TRAY: &str = "tray";
const GROUND: Color = Color(0x23, 0x28, 0x30, 0xFF); // the board's own --bg, so nothing flashes white
const WAITING: &str = "http://tauri.localhost/index.html"; // how Windows serves the app's own waiting page
/// Looks in a row without a ready board before an open window gives up the page: one slow answer changes nothing.
const LOST_AFTER: u32 = 3;

struct Shared {
    keeper: Mutex<Keeper>,
    url: Url,
    log: PathBuf,
    quitting: AtomicBool,
}

struct RestartItem(MenuItem<Wry>);
/// A greyed line in the tray menu saying where the person's data lives (the board's home folder).
struct DataItem(MenuItem<Wry>);

const NO_DATA: &str = "Data folder: waiting for the board";

fn env_or<T: std::str::FromStr>(name: &str, default: T) -> T {
    std::env::var(name).ok().and_then(|v| v.parse().ok()).unwrap_or(default)
}

fn note(shared: &Shared, line: &str) {
    let seconds = std::time::UNIX_EPOCH.elapsed().map(|d| d.as_secs()).unwrap_or(0);
    if let Ok(mut file) = std::fs::OpenOptions::new().create(true).append(true).open(&shared.log) {
        let _ = writeln!(file, "{seconds} {line}");
    }
}

fn tooltip(status: &Status) -> String {
    match status {
        Status::Starting => "Job hunt: starting the board".into(),
        Status::Ready(Needs { broken: true, .. }) => "Job hunt: the Needs you list has a mistake, open the board".into(),
        Status::Ready(Needs { open: 0, .. }) => "Job hunt: nothing needs you".into(),
        Status::Ready(Needs { open: 1, .. }) => "Job hunt: 1 thing needs you".into(),
        Status::Ready(Needs { open, .. }) => format!("Job hunt: {open} things need you"),
        Status::Blocked(_) | Status::Failed(_) => "Job hunt: the board is not running".into(),
    }
}

fn base_icon() -> Image<'static> {
    Image::from_bytes(include_bytes!("../icons/32x32.png")).expect("the bundled icon is a PNG")
}

fn paint_tray(app: &AppHandle, status: &Status) {
    let Some(tray) = app.tray_by_id(TRAY) else {
        return;
    };
    let base = base_icon();
    let needs = match status {
        Status::Ready(needs) => *needs,
        _ => Needs { open: 0, broken: false },
    };
    let pixels = badge::draw(base.rgba(), base.width(), needs);
    let _ = tray.set_icon(Some(Image::new_owned(pixels, base.width(), base.height())));
    let _ = tray.set_tooltip(Some(tooltip(status)));
}

fn is_board(url: &Url, board: &Url) -> bool {
    url.scheme() == board.scheme() && url.host_str() == board.host_str() && url.port() == board.port()
}

#[derive(Debug, PartialEq)]
enum Move {
    Stay,
    ToBoard,
    ToWaiting,
    /// Already on the waiting page: put the latest words on it.
    Say,
}

fn next_move(on_board: bool, ready: bool, misses: u32) -> Move {
    match (on_board, ready) {
        (false, true) => Move::ToBoard,
        (false, false) => Move::Say,
        (true, false) if misses >= LOST_AFTER => Move::ToWaiting,
        (true, _) => Move::Stay,
    }
}

/// Keeps the window on what is true: the board while it runs, the app's own page saying why while it does not.
/// `misses` counts the looks in a row that found no ready board.
fn follow(window: &WebviewWindow, board: &Url, status: &Status, misses: u32) {
    let on_board = window.url().map(|u| is_board(&u, board)).unwrap_or(false);
    match next_move(on_board, matches!(status, Status::Ready(_)), misses) {
        Move::Stay => return,
        Move::ToBoard => {
            let _ = window.navigate(board.clone());
            return;
        }
        Move::ToWaiting => {
            if let Ok(page) = Url::parse(WAITING) {
                let _ = window.navigate(page);
            }
            return;
        }
        Move::Say => {}
    }
    let (head, text) = match status {
        Status::Ready(_) | Status::Starting => ("Starting the board", "This takes a few seconds."),
        Status::Blocked(why) => ("The board is not running", why.as_str()),
        Status::Failed(why) => ("The board did not start", why.as_str()),
    };
    let quoted = |s: &str| serde_json::Value::from(s).to_string();
    let _ = window.eval(format!(
        "for (const [id, t] of [['head', {}], ['msg', {}]]) {{ const el = document.getElementById(id); if (el && el.textContent !== t) el.textContent = t; }}",
        quoted(head),
        quoted(text)
    ));
}

fn open_outside(url: &Url) {
    if matches!(url.scheme(), "http" | "https" | "mailto") {
        let _ = tauri_plugin_opener::open_url(url.as_str(), None::<&str>);
    }
}

/// Shows the board window, making it when there is none. Never called on the event loop: building a window there
/// deadlocks on Windows.
fn open_window(app: &AppHandle) {
    if let Some(window) = app.get_webview_window(WINDOW) {
        let _ = window.unminimize();
        let _ = window.show();
        let _ = window.set_focus();
        return;
    }
    let shared = app.state::<Arc<Shared>>();
    // A fresh look, not the last one: a server gone since then would leave the browser's error page in the window.
    let (port, root) = {
        let keeper = shared.keeper.lock().unwrap();
        (keeper.port, keeper.root.to_string_lossy().into_owned())
    };
    let ready = matches!(board::probe(port), Probe::Board(health) if board::same_folder(&health.root, &root));
    let page = if ready {
        WebviewUrl::External(shared.url.clone())
    } else {
        WebviewUrl::App("index.html".into())
    };
    let own = shared.url.clone();
    let built = WebviewWindowBuilder::new(app, WINDOW, page)
        .title("Job hunt")
        .inner_size(1320.0, 900.0)
        .min_inner_size(380.0, 500.0)
        .center()
        .theme(Some(Theme::Dark))
        .background_color(GROUND)
        // The window stays on the board: every other address opens in the owner's browser.
        .on_navigation(move |url| {
            let inside = is_board(url, &own) || url.scheme() == "tauri" || url.host_str() == Some("tauri.localhost") || url.scheme() == "about";
            if !inside {
                open_outside(url);
            }
            inside
        })
        .on_new_window(|url, _| {
            open_outside(&url);
            NewWindowResponse::Deny
        })
        .build();
    match built {
        Ok(window) => {
            let _ = window.set_focus();
        }
        Err(error) => note(&shared, &format!("window: {error}")),
    }
}

fn open_later(app: &AppHandle) {
    let app = app.clone();
    std::thread::spawn(move || open_window(&app));
}

fn watch(app: AppHandle) {
    std::thread::spawn(move || {
        let shared = app.state::<Arc<Shared>>().inner().clone();
        let port = shared.keeper.lock().unwrap().port;
        let mut shown: Option<(Status, bool)> = None;
        let mut misses = 0u32;
        while !shared.quitting.load(Ordering::SeqCst) {
            let found = board::probe(port);
            if let Probe::Board(health) = &found {
                let line = health.home.as_ref().map_or(NO_DATA.to_string(), |home| format!("Data folder: {home}"));
                let _ = app.state::<DataItem>().0.set_text(line);
            }
            let (status, owned) = {
                let mut keeper = shared.keeper.lock().unwrap();
                let status = keeper.step(found);
                (status, keeper.owns_server())
            };
            misses = if matches!(status, Status::Ready(_)) { 0 } else { misses.saturating_add(1) };
            if shown.as_ref() != Some(&(status.clone(), owned)) {
                note(&shared, &format!("{status:?} own_server={owned}"));
                paint_tray(&app, &status);
                let _ = app.state::<RestartItem>().0.set_enabled(owned);
                shown = Some((status.clone(), owned));
            }
            if let Some(window) = app.get_webview_window(WINDOW) {
                follow(&window, &shared.url, &status, misses);
            }
            let pause = if matches!(status, Status::Ready(_)) { 3000 } else { 700 };
            std::thread::sleep(Duration::from_millis(pause));
        }
    });
}

/// Starts with Windows from its first run on; after that the tray's tick is the owner's choice and is left alone.
fn first_autostart(app: &AppHandle) {
    if cfg!(debug_assertions) || env_or("JOB_HUNT_AUTOSTART", 1) == 0 {
        return;
    }
    let Ok(folder) = app.path().app_config_dir() else {
        return;
    };
    let chosen = folder.join("autostart-chosen");
    if !chosen.exists() && app.autolaunch().enable().is_ok() {
        let _ = std::fs::create_dir_all(&folder).and_then(|()| std::fs::write(chosen, "set on first run\n"));
    }
}

fn build_tray(app: &AppHandle) -> tauri::Result<()> {
    let open = MenuItem::with_id(app, "open", "Open board", true, None::<&str>)?;
    let restart = MenuItem::with_id(app, "restart", "Restart board server", false, None::<&str>)?;
    let starts = app.autolaunch().is_enabled().unwrap_or(false);
    let autostart = CheckMenuItem::with_id(app, "autostart", "Start with Windows", true, starts, None::<&str>)?;
    let quit = MenuItem::with_id(app, "quit", "Quit", true, None::<&str>)?;
    let data = MenuItem::with_id(app, "data", NO_DATA, false, None::<&str>)?;
    let menu = Menu::with_items(
        app,
        &[&open, &PredefinedMenuItem::separator(app)?, &data, &restart, &autostart, &PredefinedMenuItem::separator(app)?, &quit],
    )?;
    app.manage(RestartItem(restart));
    app.manage(DataItem(data));
    TrayIconBuilder::with_id(TRAY)
        .icon(base_icon())
        .tooltip(tooltip(&Status::Starting))
        .menu(&menu)
        .show_menu_on_left_click(false)
        .on_menu_event(move |app, event| match event.id().as_ref() {
            "open" => open_later(app),
            "restart" => {
                let shared = app.state::<Arc<Shared>>().inner().clone();
                std::thread::spawn(move || shared.keeper.lock().unwrap().restart());
            }
            "autostart" => {
                let launch = app.autolaunch();
                let on = launch.is_enabled().unwrap_or(false);
                let _ = if on { launch.disable() } else { launch.enable() };
                let _ = autostart.set_checked(launch.is_enabled().unwrap_or(false));
            }
            "quit" => app.exit(0),
            _ => {}
        })
        .on_tray_icon_event(|tray, event| {
            if let TrayIconEvent::Click { button: MouseButton::Left, button_state: MouseButtonState::Up, .. } = event {
                open_later(tray.app_handle());
            }
        })
        .build(app)?;
    Ok(())
}

fn main() {
    let has = |args: &[String], wanted: &str| args.iter().any(|a| a == wanted);
    let args: Vec<String> = std::env::args().collect();
    let hidden = has(&args, "--hidden");
    let quit_only = has(&args, "--quit");

    let app = tauri::Builder::default()
        // First, so a second launch hands over before anything else of it starts.
        .plugin(tauri_plugin_single_instance::init(move |app, args, _| {
            if has(&args, "--quit") {
                app.exit(0);
            } else if !has(&args, "--hidden") {
                open_later(app);
            }
        }))
        .plugin(tauri_plugin_autostart::init(MacosLauncher::LaunchAgent, Some(vec!["--hidden"])))
        .setup(move |app| {
            if quit_only {
                std::process::exit(0); // nothing was running to stop
            }
            let handle = app.handle().clone();
            let root = PathBuf::from(env_or("JOB_HUNT_ROOT", env!("JOB_HUNT_DEFAULT_ROOT").to_string()));
            let port = env_or("JOB_HUNT_PORT", board::DEFAULT_PORT);
            let logs = app.path().app_log_dir()?;
            std::fs::create_dir_all(&logs)?;
            let keeper = Keeper::new(root, port, logs.join("server.log"));
            let shared = Arc::new(Shared {
                url: Url::parse(&keeper.url())?,
                keeper: Mutex::new(keeper),
                log: logs.join("app.log"),
                quitting: AtomicBool::new(false),
            });
            app.manage(shared);
            first_autostart(&handle);
            build_tray(&handle)?;
            watch(handle.clone());
            if !hidden {
                open_later(&handle);
            }
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("the app could not start");

    app.run(|app, event| match event {
        // Closing the window leaves the tray running; only Quit (which gives a code) ends the app.
        RunEvent::ExitRequested { code: None, api, .. } => api.prevent_exit(),
        RunEvent::Exit => {
            if let Some(shared) = app.try_state::<Arc<Shared>>() {
                shared.quitting.store(true, Ordering::SeqCst);
                shared.keeper.lock().unwrap().close();
                note(&shared, "quit");
            }
        }
        _ => {}
    });
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_window_leaves_the_board_only_once_it_is_really_gone() {
        assert_eq!(next_move(false, true, 0), Move::ToBoard);
        assert_eq!(next_move(false, false, 1), Move::Say);
        assert_eq!(next_move(true, true, 0), Move::Stay);
        assert_eq!(next_move(true, false, LOST_AFTER - 1), Move::Stay);
        assert_eq!(next_move(true, false, LOST_AFTER), Move::ToWaiting);
    }
}
